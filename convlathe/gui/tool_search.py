"""Searchable tool picker, number collisions and tool replacement (no Qt).

Rev 5 R8, ux-review-5 §3 C:

* One list of candidates from every source the Add tool menu already has:
  project tools, the machine snapshot / controller table (with its source and
  age, read offline), populated templates and a blank custom tool.
* Search by T number, description, insert designation, operation words
  (``bore``, ``groove``, ``part`` ...) and minimum bore (``ø16`` or
  ``bore 16`` keeps tools that enter a Ø16 bore).
* Each candidate carries the operator sentences from ``quick.tool_problems``
  for the operation being edited, and the picker suggests the first
  compatible alternative beside an incompatible one.
* Number collision: "Library T1 is occupied. Add this copy as T6?".
* Tool deletion: "Replace in N operations" / "Leave unassigned" as one edit;
  renumbering previews the affected operations and never writes offsets.

``gui/tool_picker.py`` is the dialog; everything here is testable headless.
"""

from __future__ import annotations

import datetime as _dt
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..model.document import Job, Operation, ProjectTool

# Operator words per tool kind, for "operation" matches.
KIND_WORDS: Dict[str, str] = {
    "turn_od": "turn turning od outside rough finish face facing profile contour",
    "bore": "bore boring bar id inside internal rough finish profile",
    "groove_od": "groove grooving od outside blade",
    "groove_id": "groove grooving id inside internal blade bore",
    "groove_face": "groove grooving face facial blade",
    "part": "part parting off cutoff cut-off blade",
    "drill": "drill drilling hole centre center peck",
    "thread_od": "thread threading od outside external",
    "thread_id": "thread threading id inside internal",
    "form": "form shaped",
    "custom": "custom",
}

SOURCE_ORDER = ("project", "machine", "template", "custom")
SOURCE_LABELS = {"project": "This job", "machine": "Machine library", "template": "Template",
                 "custom": "New"}


@dataclass
class Candidate:
    source: str                         # project | machine | template | custom
    data: dict                          # ProjectTool.from_dict input (no id unless project)
    tool_id: Optional[str] = None       # project tools only
    source_label: str = ""              # e.g. "machine snapshot, exported 2026-12-01"
    age: str = ""                       # "17 days old", read offline
    problems: List[str] = field(default_factory=list)

    @property
    def number(self) -> Optional[int]:
        n = self.data.get("number")
        return n if isinstance(n, int) else None

    @property
    def kind(self) -> str:
        return str(self.data.get("kind") or "custom")

    def title(self) -> str:
        from .schema import TOOL_KIND_LABELS
        desc = self.data.get("description") or TOOL_KIND_LABELS.get(self.kind, self.kind)
        t = f"T{self.number}  " if self.number is not None and self.source in ("project", "machine") else ""
        return t + desc

    def tool(self) -> ProjectTool:
        d = dict(self.data)
        d.setdefault("id", self.tool_id or "_probe")
        d.setdefault("number", 0)
        return ProjectTool.from_dict(d)

    def haystack(self) -> str:
        d = self.data
        bits = [str(d.get("description") or ""), str(d.get("insert") or ""), self.kind.replace("_", " "),
                KIND_WORDS.get(self.kind, ""), SOURCE_LABELS.get(self.source, "")]
        return " ".join(bits).lower()


def age_text(stamp: str, now: Optional[_dt.datetime] = None) -> str:
    """'exported today' / '17 days old' from an ISO time, '' when unknown."""
    if not stamp:
        return ""
    try:
        t = _dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if t.tzinfo is None:
        t = t.replace(tzinfo=_dt.timezone.utc)
    now = now or _dt.datetime.now(_dt.timezone.utc)
    days = (now - t).days
    if days <= 0:
        return "from today"
    return f"{days} day{'s' if days != 1 else ''} old"


def library_candidates(src, now=None) -> List[Candidate]:
    """Machine library entries (``tools.library.LibrarySource``) as candidates.
    The age comes from the snapshot's export stamp, else the file's mtime."""
    if src is None:
        return []
    stamp = src.exported
    if not stamp and src.path and os.path.isfile(src.path):
        stamp = _dt.datetime.fromtimestamp(os.path.getmtime(src.path), _dt.timezone.utc).isoformat()
    age = age_text(stamp, now)
    return [Candidate("machine", dict(d), None, src.label, age) for d in src.tools]


def template_candidates() -> List[Candidate]:
    from ..tools import inserts
    from .schema import TOOL_KIND_LABELS
    out = []
    for tpl in inserts.load_templates():
        d = inserts.tool_data_from_template(tpl)
        d.setdefault("description", TOOL_KIND_LABELS.get(d.get("kind"), d.get("kind")))
        out.append(Candidate("template", d, None, "shipped template"))
    return out


def candidates(job: Job, library_src=None, now=None) -> List[Candidate]:
    """Every source, project first. Reading never contacts the controller:
    the library source was resolved from files on disk."""
    out = [Candidate("project", t.to_dict(), t.id, "this job")
           for t in sorted(job.tools, key=lambda t: t.number)]
    out += library_candidates(library_src, now)
    out += template_candidates()
    out.append(Candidate("custom", {"kind": "custom", "description": "Custom tool", "source": "project"},
                         None, "blank custom tool"))
    return out


_BORE_RE = re.compile(r"^(?:ø|⌀|d|<)(\d+(?:\.\d+)?)$")
_T_RE = re.compile(r"^t(\d+)$")


def parse_query(query: str) -> Tuple[List[str], Optional[int], Optional[float]]:
    """(words, T number, bore Ø mm) from the search text. ``bore 16`` and
    ``ø16`` both ask for tools that enter a Ø16 bore; ``t3`` or a bare ``3``
    asks for T3."""
    words, tnum, bore = [], None, None
    toks = query.lower().replace(",", " ").split()
    i = 0
    while i < len(toks):
        tok = toks[i]
        m = _T_RE.match(tok)
        b = _BORE_RE.match(tok)
        if m:
            tnum = int(m.group(1))
        elif b:
            bore = float(b.group(1))
        elif tok in ("bore", "min", "minimum") and i + 1 < len(toks) and _num(toks[i + 1]) is not None:
            bore = _num(toks[i + 1])
            if tok == "bore":
                words.append("bore")
            i += 1
        elif tok.isdigit():
            tnum = int(tok)
        else:
            words.append(tok)
        i += 1
    return words, tnum, bore


def _num(s: str) -> Optional[float]:
    try:
        return float(s)
    except ValueError:
        return None


def matches(c: Candidate, query: str) -> bool:
    words, tnum, bore = parse_query(query)
    if tnum is not None and c.number != tnum:
        return False
    if bore is not None:
        mb = c.data.get("min_bore")
        if c.kind not in ("bore", "groove_id", "thread_id", "drill", "custom"):
            return False
        if isinstance(mb, (int, float)) and mb > bore + 1e-9:
            return False
    hay = c.haystack()
    return all(w in hay for w in words)


def rate(job: Job, op: Optional[Operation], cands: Sequence[Candidate]) -> List[Candidate]:
    """Fill each candidate's ``problems`` for ``op`` (empty = fits)."""
    from . import quick
    for c in cands:
        c.problems = quick.tool_problems(job, op, c.tool()) if op is not None else []
    return list(cands)


def search(job: Job, op: Optional[Operation], query: str, cands: Sequence[Candidate]) -> List[Candidate]:
    """Matching candidates, compatible first, then by source and T number.
    Incompatible tools stay listed (with their reasons) so the operator can
    still choose one deliberately."""
    hits = [c for c in rate(job, op, cands) if matches(c, query)]
    return sorted(hits, key=lambda c: (bool(c.problems), SOURCE_ORDER.index(c.source),
                                       c.number if c.number is not None else 999))


def suggestion(job: Job, op: Optional[Operation], cands: Sequence[Candidate],
               exclude: Optional[Candidate] = None) -> Optional[Candidate]:
    """The first compatible alternative, preferring the job's own tools."""
    for c in search(job, op, "", cands):
        if c is not exclude and not c.problems and c.source != "custom":
            return c
    return None


def explain(c: Candidate, alt: Optional[Candidate]) -> str:
    """Incompatibility beside a suggested alternative, for the picker."""
    if not c.problems:
        return "Fits this operation."
    text = " ".join(c.problems)
    if alt is not None:
        text += f"  Suggested: {alt.title()} ({SOURCE_LABELS[alt.source].lower()})."
    return text


# ---- numbers ----------------------------------------------------------------------

def next_free(used, start: int = 1) -> int:
    used = set(used)
    return next(i for i in range(max(1, start), 10000) if i not in used)


def collision(data: dict, used) -> Optional[Tuple[str, int]]:
    """(question, suggested number) when ``data``'s T number is taken, else
    None. Templates carry no number and never collide."""
    n = data.get("number")
    if not isinstance(n, int) or n not in set(used):
        return None
    free = next_free(used)
    origin = "Library" if data.get("source") == "library" else "Project"
    return f"{origin} T{n} is occupied. Add this copy as T{free}?", free


def ops_using(job: Job, tool_id: str) -> List[Operation]:
    return [o for o in job.operations if o.tool_id == tool_id]


def renumber_preview(job: Job, tool_id: str, new: int) -> str:
    """What a T number change touches. Offsets stay in the controller."""
    t = job.tool(tool_id)
    if t is None:
        return ""
    users = ops_using(job, tool_id)
    other = job.tool_by_number(new)
    head = f"T{t.number} → T{new}"
    if other is not None and other.id != tool_id:
        return f"{head}: T{new} is already {other.description or other.kind} in this job."
    names = ", ".join(o.name or o.type for o in users)
    body = (f" changes {len(users)} operation{'s' if len(users) != 1 else ''}: {names}." if users
            else " changes no operations.")
    return head + body + " Machine offsets are not written; touch off T%d on the controller." % new


def replace_tool(job: Job, old_id: str, new_id: Optional[str], delete: bool = True) -> List[str]:
    """One edit for tool deletion: point every operation using ``old_id`` at
    ``new_id`` (None = leave unassigned) and drop the old tool. Returns the
    changed operation ids."""
    changed = []
    for o in job.operations:
        if o.tool_id == old_id:
            o.tool_id = new_id
            changed.append(o.id)
    if delete:
        job.tools = [t for t in job.tools if t.id != old_id]
    return changed


def replacement_for(job: Job, old_id: str) -> Optional[ProjectTool]:
    """A same-kind tool in the job that fits every operation now using
    ``old_id``; else any other same-kind tool; else None."""
    from . import quick
    old = job.tool(old_id)
    if old is None:
        return None
    same = [t for t in sorted(job.tools, key=lambda t: t.number) if t.id != old_id and t.kind == old.kind]
    users = ops_using(job, old_id)
    for t in same:
        if all(not quick.tool_problems(job, o, t) for o in users):
            return t
    return same[0] if same else None
