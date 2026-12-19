"""Capability evidence records (Jacob's qualification policy, PR 2 follow-up).

A lightweight, reproducible record per capability and build/configuration;
no signatures. A record is honoured only while its dependencies are
unchanged: the relevant profile facts (``profile_digest``) and the source of
the modules the capability depends on (``code_digest``). Unrelated edits do
not touch either digest, so they never force requalification.

Levels:
* available  - development and explicit inspection (no record needed).
* verified   - reproducible target-specific comparisons of the claimed
               behaviour, including negative cases. An offline model alone
               cannot establish native execution.
* qualified  - explicit acceptance of passing evidence for automatic output
               within ``scope``; hardware-dependent claims (e.g. spindle
               tracking) need separately authorised machine evidence.

Record fields: capability, level (verified | qualified), scope
({"combinations": [exact tested combination dicts]}, TC-4),
controller_build, profile_digest, code_digest, planner_post_revision,
fixtures, expected_vs_observed, traces, limitations, reviewer, date,
machine_evidence (bool, required when the claim depends on hardware).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional

_PKG = Path(__file__).resolve().parent

# modules whose behaviour each capability's claims depend on
DEPENDENCIES: Dict[str, List[str]] = {
    "g33": ["planners/thread.py", "threads/sync.py", "post/linuxcnc.py"],
    "g76": ["planners/thread.py", "threads/g76.py", "post/linuxcnc.py", "replay/cycles.py"],
    "g81": ["planners/drill.py", "post/linuxcnc.py", "replay/cycles.py"],
    "g83": ["planners/drill.py", "post/linuxcnc.py", "replay/cycles.py"],
    "g73": ["planners/drill.py", "post/linuxcnc.py", "replay/cycles.py"],
    "control_comp": ["planners/finish.py", "post/linuxcnc.py"],
    "feed_per_rev": ["post/linuxcnc.py"],
}

# profile facts that change what any capability means on the target
_PROFILE_KEYS = ("id", "controller_build", "base_units", "diameter_mode", "x_limits_r_mm", "z_limits_mm",
                 "max_vel_mm_s", "max_acc_mm_s2", "spindle")


def code_digest(capability: str) -> str:
    h = hashlib.sha256()
    for rel in DEPENDENCIES.get(capability, []):
        p = _PKG / rel
        h.update(rel.encode())
        h.update(p.read_bytes() if p.exists() else b"<missing>")
    return h.hexdigest()[:16]


def profile_digest(profile) -> str:
    facts = {}
    for k in _PROFILE_KEYS:
        v = getattr(profile, k, None)
        facts[k] = getattr(v, "value", v)
    return hashlib.sha256(json.dumps(facts, sort_keys=True, default=list).encode()).hexdigest()[:16]


def record_status(rec: dict, capability: str, profile) -> Optional[str]:
    """None when the record still holds; otherwise why it was invalidated."""
    if rec.get("profile_digest") != profile_digest(profile):
        return "machine profile changed since the evidence was recorded"
    if rec.get("code_digest") != code_digest(capability):
        return "planner/post code this capability depends on changed"
    return None


def evidence_level(capability: str, profile, records: List[dict], combo: Optional[dict] = None) -> str:
    """Best level from current records. With ``combo`` (TC-4) a record counts
    only if it covers that exact operation combination."""
    best = "available"
    for rec in records or []:
        if record_status(rec, capability, profile) is not None:
            continue
        if combo is not None and not in_scope(rec, **combo):
            continue
        if rec.get("level") == "qualified":
            return "qualified"
        if rec.get("level") == "verified":
            best = "verified"
    return best


def _norm(v):
    return round(float(v), 6) if isinstance(v, float) else v


def in_scope(rec: dict, **combo) -> bool:
    """TC-4: a record covers only the exact combinations it lists
    (``scope = {"combinations": [{...}, ...]}``): every key of a listed
    combination must be given and equal, and no extra key may be asked about.
    Independent per-key lists would imply untested combinations (OD/inch and
    ID/mm must never authorise OD/mm), so a dict-of-lists scope covers nothing."""
    scope = rec.get("scope") or {}
    combos = scope.get("combinations") if isinstance(scope, dict) else None
    if not isinstance(combos, list):
        return False
    want = {k: _norm(v) for k, v in combo.items()}
    return any(isinstance(c, dict) and {k: _norm(v) for k, v in c.items()} == want for c in combos)


def new_record(capability: str, level: str, profile, **fields) -> dict:
    rec = {"capability": capability, "level": level,
           "profile_digest": profile_digest(profile), "code_digest": code_digest(capability)}
    if "environment" not in fields:
        # PK2: sanitized doctor inventory, diagnostic only (not an invalidation key)
        try:
            from .environment import sanitized_inventory
            rec["environment"] = sanitized_inventory()
        except Exception as exc:          # pragma: no cover - never block a record on this
            rec["environment"] = {"error": str(exc)}
    rec.update(fields)
    return rec


def load_records(path) -> List[dict]:
    """Evidence records from a JSON file (one record or a list) or a directory
    of them, e.g. the ``evidence/`` folder a trace-capture run writes."""
    p = Path(path)
    files = sorted(p.glob("*.json")) if p.is_dir() else [p]
    out: List[dict] = []
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        out.extend(data if isinstance(data, list) else [data])
    return out


def with_evidence(profile, records: List[dict]):
    """A copy of ``profile`` with ``records`` attached to their capabilities.
    Records still count only while their digests match (``record_status``)."""
    import copy
    p = copy.deepcopy(profile)
    for rec in records:
        cap = p.capabilities.get(rec.get("capability"))
        if isinstance(cap, dict):
            cap.setdefault("evidence", []).append(rec)
    return p


# ---- promotion (TC-5) -------------------------------------------------------

# Claims whose automatic use depends on the machine (spindle tracking and
# synchronisation): promotion needs machine_evidence (Jacob: G76 stays
# unqualified until he says otherwise).
HARDWARE_DEPENDENT = {"g33", "g76", "feed_per_rev"}

_REQUIRED = ("capability", "level", "scope", "controller_build", "profile_digest", "code_digest",
             "planner_post_revision", "fixtures", "expected_vs_observed", "traces", "limitations", "date")


def promotion_problems(rec: dict, profile) -> List[str]:
    """Why ``rec`` may not be promoted to ``qualified`` for ``profile``
    (the exact profile variant it was recorded for). Empty = promotable."""
    out = []
    cap = rec.get("capability", "")
    missing = [k for k in _REQUIRED if rec.get(k) in (None, "", [], {})]
    if missing:
        out.append("incomplete: missing " + ", ".join(missing))
    if rec.get("level") != "verified":
        out.append(f"level is {rec.get('level')!r}; only a verified record can be promoted")
    if not (rec.get("scope") or {}).get("combinations"):
        out.append("scope lists no exact tested combinations")
    why = record_status(rec, cap, profile) if cap else "no capability"
    if why:
        out.append("stale: " + why)
    eo = rec.get("expected_vs_observed") or []
    failed = [e.get("fixture") for e in eo if e.get("result") != "pass"]
    if failed:
        out.append("failed fixtures: " + ", ".join(map(str, failed)))
    fx = rec.get("fixtures") or []
    if not any(f.get("negative") for f in fx) or not any(not f.get("negative") for f in fx):
        out.append("needs both positive and negative fixtures")
    if cap in HARDWARE_DEPENDENT and not rec.get("machine_evidence"):
        out.append(f"{cap} depends on spindle synchronisation: needs separately authorised machine evidence")
    return out


def promote(rec: dict, profile, reviewer: str, accepted_scope: bool, accepted_limitations: bool,
            date: Optional[str] = None) -> dict:
    """A new ``qualified`` record from a passing ``verified`` one. The
    original stays untouched (and is referenced by hash); nothing is signed
    and no Git operation is involved."""
    import copy
    import datetime as _dt
    problems = promotion_problems(rec, profile)
    if not reviewer:
        problems.append("a reviewer name is required")
    if not (accepted_scope and accepted_limitations):
        problems.append("the reviewer must accept the scope and the limitations explicitly")
    if problems:
        raise ValueError("; ".join(problems))
    new = copy.deepcopy(rec)
    new["level"] = "qualified"
    new["promotion"] = {
        "reviewer": reviewer,
        "date": date or _dt.date.today().isoformat(),
        "accepted_scope": True,
        "accepted_limitations": True,
        "from_level": rec.get("level"),
        "from_record_sha256": hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest(),
        "from_reviewer": rec.get("reviewer"),
        "from_date": rec.get("date"),
    }
    new["reviewer"] = reviewer
    return new
