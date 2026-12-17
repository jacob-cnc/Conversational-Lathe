"""Versioned, bounded messages between CAM and the controller (A10).

Transport-agnostic: messages are JSON dicts. The controller side lives in
the lathe GUI; ``MockController`` here implements the same rules for
offline tests and the P2 mock (M07, M08).

Rules enforced on library writes (A12, J3):
* only explicit ``library.add`` and ``library.renumber`` are accepted;
* every write carries the expected library revision (stale -> reject);
* reject busy controller, active tool, occupied number;
* reject any payload carrying offsets or wear;
* nothing is replayed after reconnect: requests are single-use by id.
"""

from __future__ import annotations

import copy
import hmac
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

PROTOCOL = "convlathe-exchange"
VERSION = 1
MAX_BYTES = 256 * 1024
FEATURES = {"snapshot.read", "library.add", "library.renumber", "program.offer"}
FORBIDDEN_TOOL_KEYS = {"x_offset", "z_offset", "xwear", "zwear", "wear", "offset", "x", "z",
                       "x_wear", "z_wear"}


def make(kind: str, body: dict, secret: Optional[bytes] = None) -> dict:
    msg = {"protocol": PROTOCOL, "version": VERSION, "id": uuid.uuid4().hex,
           "kind": kind, "body": body}
    if secret:
        msg["mac"] = _mac(msg, secret)
    return msg


def _mac(msg: dict, secret: bytes) -> str:
    blob = json.dumps({k: v for k, v in msg.items() if k != "mac"}, sort_keys=True).encode()
    return hmac.new(secret, blob, hashlib.sha256).hexdigest()


def validate(msg: dict, secret: Optional[bytes] = None) -> Optional[str]:
    """Return an error string or None."""
    if len(json.dumps(msg).encode()) > MAX_BYTES:
        return "message too large"
    if msg.get("protocol") != PROTOCOL:
        return "wrong protocol"
    if int(msg.get("version", 0)) > VERSION:
        return "unsupported protocol version"
    if secret and not hmac.compare_digest(str(msg.get("mac", "")), _mac(msg, secret)):
        return "authentication failed"
    return None


@dataclass
class LibraryTool:
    number: int
    identity: str                 # durable record identity; never translates T calls
    definition: dict              # cutting geometry only
    offsets: dict = field(default_factory=dict)   # controller-owned, never exported


@dataclass
class MockController:
    """Controller library service with the A12 safeguards (for tests and P2)."""

    tools: Dict[int, LibraryTool] = field(default_factory=dict)
    revision: int = 1
    active_tool: Optional[int] = None
    busy: bool = False
    read_only: bool = False
    units: str = "in"
    seen: set = field(default_factory=set)

    def snapshot(self) -> dict:
        return {"revision": self.revision, "units": self.units, "active_tool": self.active_tool,
                "tools": [{"number": t.number, "identity": t.identity, **copy.deepcopy(t.definition)}
                          for t in sorted(self.tools.values(), key=lambda t: t.number)],
                "features": sorted(FEATURES - ({"library.add", "library.renumber"} if self.read_only else set()))}

    def handle(self, msg: dict) -> dict:
        err = validate(msg)
        if err:
            return {"ok": False, "error": err}
        if msg["id"] in self.seen:
            return {"ok": False, "error": "duplicate request (not replayed)"}
        self.seen.add(msg["id"])
        kind, body = msg["kind"], msg.get("body", {})
        if kind == "snapshot.read":
            return {"ok": True, "snapshot": self.snapshot()}
        if kind in ("library.add", "library.renumber"):
            if self.read_only:
                return {"ok": False, "error": "peer is read-only"}
            if self.busy:
                return {"ok": False, "error": "controller busy (program running)"}
            if int(body.get("expected_revision", -1)) != self.revision:
                return {"ok": False, "error": "stale library revision", "revision": self.revision}
            if kind == "library.add":
                return self._add(body)
            return self._renumber(body)
        return {"ok": False, "error": f"unsupported request {kind!r}"}

    def _add(self, body: dict) -> dict:
        t = body.get("tool", {})
        bad = FORBIDDEN_TOOL_KEYS & set(k.lower() for k in t)
        if bad:
            return {"ok": False, "error": f"offsets and wear are controller-owned ({', '.join(sorted(bad))})"}
        n = int(t.get("number", 0))
        if n <= 0:
            return {"ok": False, "error": "tool number must be positive"}
        if n in self.tools:
            return {"ok": False, "error": f"T{n} is occupied"}
        ident = uuid.uuid4().hex[:12]
        self.tools[n] = LibraryTool(n, ident, {k: v for k, v in t.items() if k != "number"})
        self.revision += 1
        return {"ok": True, "identity": ident, "revision": self.revision}

    def _renumber(self, body: dict) -> dict:
        old, new = int(body.get("from", 0)), int(body.get("to", 0))
        ident = body.get("identity")
        t = self.tools.get(old)
        if t is None:
            return {"ok": False, "error": f"T{old} does not exist"}
        if ident and ident != t.identity:
            return {"ok": False, "error": "tool identity changed since the snapshot"}
        if old == self.active_tool:
            return {"ok": False, "error": f"T{old} is the active tool"}
        if new in self.tools:
            return {"ok": False, "error": f"T{new} is occupied"}
        del self.tools[old]
        t.number = new
        self.tools[new] = t
        self.revision += 1
        return {"ok": True, "revision": self.revision,
                "notice": f"programs calling T{old} are not rewritten; regenerate or edit them"}


def program_offer(path: str, text: str, job_revision: int, units: str, target: str,
                  findings: List[dict]) -> dict:
    """Send to Edit (A11): identity, digest, revision, units, target and review
    evidence. The receiver protects unsaved edits; it never loads or starts."""
    return make("program.offer", {
        "path": path, "digest": hashlib.sha256(text.encode()).hexdigest(),
        "job_revision": job_revision, "units": units, "target": target,
        "findings": findings, "actions_allowed": ["edit"],
    })
