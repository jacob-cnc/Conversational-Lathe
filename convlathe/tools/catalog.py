"""Offline tool catalog export and import (architecture A12, M11).

A catalog carries cutting definitions only: units, machine, revision, export
date, definitions and custom profiles. It never carries offsets or wear;
an incoming entry that does is refused. Import never overwrites and never
renumbers: identical entries are reused, occupied numbers are flagged, and
choosing a free number is left to deliberate editing.
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass, field
from typing import List

from ..model.document import ProjectTool

FORMAT = "convlathe-tool-catalog"
VERSION = 1
_FORBIDDEN = ("offset", "wear", "x_off", "z_off", "xwear", "zwear", "tlo")


def _offset_keys(d: dict) -> List[str]:
    return [k for k in d if any(f in k.lower() for f in _FORBIDDEN)]


def _geometry(t: ProjectTool) -> dict:
    d = t.to_dict()
    for k in ("id", "source"):
        d.pop(k, None)
    for k in _offset_keys(d):
        d.pop(k)
    return d


def export_catalog(tools: List[ProjectTool], machine: str, revision: int = 0,
                   units: str = "mm", exported: str = "") -> dict:
    return {
        "format": FORMAT, "version": VERSION, "machine": machine, "units": units,
        "storage_units": "mm", "revision": revision,
        "exported": exported or _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "tools": [_geometry(t) for t in sorted(tools, key=lambda t: t.number)],
    }


def dumps(catalog: dict) -> str:
    return json.dumps(catalog, indent=2, sort_keys=True) + "\n"


@dataclass
class ImportReport:
    added: List[ProjectTool] = field(default_factory=list)
    identical: List[int] = field(default_factory=list)
    occupied: List[int] = field(default_factory=list)      # number taken by a different tool
    refused: List[str] = field(default_factory=list)


def import_catalog(catalog: dict, existing: List[ProjectTool]) -> ImportReport:
    """Plan an import; the caller applies ``added``. Nothing is overwritten."""
    rep = ImportReport()
    if catalog.get("format") != FORMAT:
        rep.refused.append("not a Conversational Lathe tool catalog")
        return rep
    if int(catalog.get("version", 0)) > VERSION:
        rep.refused.append(f"catalog version {catalog.get('version')} is newer than this program")
        return rep
    have = {t.number: t for t in existing}
    for raw in catalog.get("tools", []):
        bad = _offset_keys(raw)
        n = raw.get("number")
        if bad:
            rep.refused.append(f"T{n}: carries offsets or wear ({', '.join(bad)})")
            continue
        try:
            t = ProjectTool.from_dict({**raw, "id": f"lib_T{n}", "source": "library"})
        except TypeError as e:
            rep.refused.append(f"T{n}: {e}")
            continue
        cur = have.get(t.number)
        if cur is None:
            rep.added.append(t)
            have[t.number] = t
        elif _geometry(cur) == _geometry(t):
            rep.identical.append(t.number)
        else:
            rep.occupied.append(t.number)
    return rep
