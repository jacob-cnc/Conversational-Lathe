"""Machine tool library sources and offline snapshots (TE-5).

Where the "Machine library" comes from, in order of preference:

1. ``CONVLATHE_TOOL_TABLE`` - explicit development override (a tool.tbl).
2. The connected controller: the machine's LinuxCNC ``tool.tbl`` when this
   computer is the controller (Industry config path).
3. The selected machine snapshot: a path the operator chose (for example a
   file in a local machine repository).
4. The default machine snapshot,
   ``%LOCALAPPDATA%\\ConversationalLathe\\machines\\Industry-ZX\\tool-library.json``
   on Windows (``~/.local/share/ConversationalLathe/machines/...`` elsewhere).
5. A dated cache for the same machine (``tool-library.cache.json`` next to it).
6. Nothing: the editor offers the factory templates.

A snapshot is the tool catalog format (``tools/catalog.py``: geometry only,
offsets and wear are refused) plus profile identity and source/freshness
metadata. Snapshots are written only when the operator asks
(``save_snapshot``); reading never writes, and adding a library tool to a
job never overwrites one (direct T numbers are kept when free; a conflict is
shown and the operator picks).
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from ..model.document import ProjectTool
from . import catalog

CONTROLLER_TABLES = ("~/linuxcnc/configs/industry-cam/tool.tbl",)
_MACHINE_DIR = {"industry-zx": "Industry-ZX"}


def machine_dir(profile_id: str = "industry-zx") -> Path:
    name = _MACHINE_DIR.get(profile_id, profile_id)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "ConversationalLathe" / "machines" / name


def default_snapshot(profile_id: str = "industry-zx") -> Path:
    return machine_dir(profile_id) / "tool-library.json"


def cache_path(profile_id: str = "industry-zx") -> Path:
    return machine_dir(profile_id) / "tool-library.cache.json"


@dataclass
class LibrarySource:
    kind: str                 # override | controller | snapshot | default-snapshot | cache
    path: str
    label: str
    tools: List[dict] = field(default_factory=list)
    exported: str = ""        # freshness of a snapshot / cache
    notes: List[str] = field(default_factory=list)


def candidates(profile_id: str = "industry-zx", selected: Optional[str] = None) -> List[tuple]:
    out = []
    env = os.environ.get("CONVLATHE_TOOL_TABLE")
    if env:
        out.append(("override", env, "CONVLATHE_TOOL_TABLE"))
    for p in CONTROLLER_TABLES:
        out.append(("controller", os.path.expanduser(p), "controller tool table"))
    if selected:
        out.append(("snapshot", selected, "selected machine snapshot"))
    out.append(("default-snapshot", str(default_snapshot(profile_id)), "machine snapshot"))
    out.append(("cache", str(cache_path(profile_id)), "cached copy"))
    return out


def _from_table(path: str) -> List[dict]:
    from . import tooltable
    out = []
    for e in tooltable.read(path).entries:
        d = tooltable.to_project_tool(e).to_dict()
        d.pop("id", None)
        d["source"] = "library"
        out.append(d)
    return out


def _from_snapshot(path: str, profile_id: str) -> LibrarySource:
    with open(path, encoding="utf-8") as fh:
        snap = json.load(fh)
    src = LibrarySource("snapshot", path, "")
    if snap.get("profile") and snap["profile"] != profile_id:
        src.notes.append(f"snapshot is for {snap['profile']}, not {profile_id}")
        return src
    rep = catalog.import_catalog(snap, [])
    src.notes += rep.refused
    src.exported = str(snap.get("exported", ""))
    for t in rep.added:
        d = t.to_dict()
        d.pop("id", None)
        d["source"] = "library"
        src.tools.append(d)
    return src


def resolve(profile_id: str = "industry-zx", selected: Optional[str] = None) -> Optional[LibrarySource]:
    """The first usable source in preference order, or None (templates)."""
    for kind, path, label in candidates(profile_id, selected):
        if not path or not os.path.isfile(path):
            continue
        try:
            if path.endswith(".json"):
                src = _from_snapshot(path, profile_id)
                if src.notes and not src.tools:
                    continue
            else:
                src = LibrarySource(kind, path, label, _from_table(path))
        except (OSError, ValueError) as exc:
            # an unreadable source is skipped, never fatal
            continue
        src.kind, src.label = kind, label + (f", exported {src.exported[:10]}" if src.exported else "")
        return src
    return None


def save_snapshot(tools: List[ProjectTool], path, profile_id: str = "industry-zx",
                  source: str = "", revision: int = 0) -> dict:
    """Operator-initiated write of a geometry-only snapshot (no offsets)."""
    snap = catalog.export_catalog(tools, machine=profile_id, revision=revision)
    snap.update({"profile": profile_id, "source": source,
                 "kind": "machine-tool-snapshot"})
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(catalog.dumps(snap))
    os.replace(tmp, path)
    return snap


def number_conflict(data: dict, used) -> Optional[str]:
    n = data.get("number")
    if isinstance(n, int) and n in used:
        return f"T{n} is already used in this job"
    return None


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
