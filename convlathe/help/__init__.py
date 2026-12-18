"""Info/Help catalog (rev 5 R8, ux-review-5 §3 H). Stdlib only.

Topics live in ``topics.json`` beside this module. Each topic is organised
around an operator action ("Turn a stepped shaft", "Bore a sleeve") and
answers, in order:

1. ``cuts``      What will this operation cut?
2. ``enter``     What do I enter?
3. ``accepts``   What does the planner accept?
4. ``see``       What should I see?
5. ``mistakes``  What goes wrong most often?

and names its versioned example jobs (``examples``: file names under the
repository's ``examples/`` folder). The same files are the Templates picker's
example jobs, so Help and Templates open the same editable job as a copy and
no dimension is maintained twice (Q6).

**Example values come from the job.** Topic text writes a value as a
placeholder that is resolved against the topic's first example when the
topic is shown, with the shared unit formatter (``units.display``)::

    {{feature:0.d|dia}}            Ø of the first feature        -> "Ø28 mm"
    {{op:0.rough.doc|ddia}}        nested operation parameter    -> "ΔØ1.5 mm"
    {{tool:T1.nose_radius|r}}      tool by T number              -> "0.8 mm"
    {{blank.d_outer|dia}}          setup blank                   -> "Ø40 mm"
    {{feature:0.vertices.1.z|z}}   list items by index           -> "Z-20 mm"

Formats: ``dia`` (Ø), ``ddia`` (ΔØ), ``z`` (axial, with Z), ``len``, ``r``
(radius), ``feed``, ``pitch``, ``n`` (plain number), ``text``. An unresolved
placeholder renders as "?" and is reported by :func:`check_catalog`, which
the tests run, so a changed example cannot silently leave stale numbers.

Search matches titles, actions, synonyms and body text, and expands the
operator synonym index (bore/ID, DOC/depth of cut, corner break/fillet,
TPI/pitch …) so planner names are never required.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[1] / "examples"
SECTIONS = (("cuts", "What will this operation cut?"),
            ("enter", "What do I enter?"),
            ("accepts", "What does the planner accept?"),
            ("see", "What should I see?"),
            ("mistakes", "What goes wrong most often?"))
CAPABILITY_TEXT = {"available": "Available", "provisional": "Provisional: works in planning; machine "
                   "behaviour not yet qualified", "planned": "Planned: not built yet"}

# Operator synonyms: any word on a line finds the others.
SYNONYMS: Tuple[Tuple[str, ...], ...] = (
    ("bore", "id", "inside", "internal", "boring"),
    ("od", "outside", "external", "turn", "turning"),
    ("doc", "depth of cut", "step", "stepdown", "cut depth"),
    ("corner break", "fillet", "radius", "chamfer"),
    ("tpi", "pitch", "threads per inch", "lead"),
    ("part", "parting", "cutoff", "cut off", "part off"),
    ("groove", "grooving", "recess", "undercut", "neck"),
    ("face", "facing", "stock end", "front"),
    ("allowance", "stock to leave", "leave", "finish stock"),
    ("drill", "drilling", "hole", "peck", "centre drill", "center drill"),
    ("stop", "m0", "pause", "inspection", "measure"),
    ("custom", "g-code", "gcode", "custom block"),
    ("comp", "compensation", "g41", "g42", "nose radius"),
)


@dataclass
class Topic:
    id: str
    title: str
    actions: List[str] = field(default_factory=list)
    synonyms: List[str] = field(default_factory=list)
    op_types: List[str] = field(default_factory=list)
    presets: List[str] = field(default_factory=list)
    fields: Dict[str, str] = field(default_factory=dict)     # field key -> one-line help
    codes: List[str] = field(default_factory=list)            # finding codes
    capability: str = "available"
    examples: List[str] = field(default_factory=list)
    sections: Dict[str, str] = field(default_factory=dict)
    changed: str = ""                                         # "What changed?" text
    related: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict) -> "Topic":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def example_paths(self) -> List[Path]:
        return [EXAMPLES / n for n in self.examples]


_CACHE: Optional[Dict[str, Topic]] = None


def topics() -> Dict[str, Topic]:
    global _CACHE
    if _CACHE is None:
        data = json.loads((HERE / "topics.json").read_text(encoding="utf-8"))
        _CACHE = {d["id"]: Topic.from_dict(d) for d in data["topics"]}
    return _CACHE


def topic(tid: str) -> Optional[Topic]:
    return topics().get(tid)


def contents() -> List[Topic]:
    return list(topics().values())


# ---- lookup ----------------------------------------------------------------------

STOP_WORDS = frozenset({"a", "an", "the", "of", "to", "on", "in", "for", "and", "or", "with", "how", "do", "i"})


def _terms(query: str) -> List[List[str]]:
    """Search terms, each a list of alternatives: a synonym phrase found in
    the query becomes one term with its whole group; other words keep their
    group when they are a member, else stand alone."""
    q = " " + re.sub(r"[\s,/]+", " ", query.lower().strip()) + " "
    terms: List[List[str]] = []
    for group in SYNONYMS:
        for g in sorted(group, key=len, reverse=True):
            if " " in g and f" {g} " in q:
                terms.append(list(group))
                q = q.replace(f" {g} ", " ")
                break
    for w in q.split():
        if w in STOP_WORDS:
            continue
        alts = {w}
        for group in SYNONYMS:
            if w in group:
                alts.update(group)
        terms.append(sorted(alts))
    return terms


def _has(text: str, alt: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(alt) + r"(?![a-z0-9])", text) is not None


def search(query: str) -> List[Topic]:
    """Topics matching every term of ``query`` (or a synonym of it) as whole
    words; title, action and synonym hits rank first."""
    terms = _terms(query)
    if not terms:
        return contents()
    scored = []
    for t in contents():
        head = " ".join([t.title] + t.actions + t.synonyms).lower()
        body = " ".join(list(t.sections.values()) + list(t.fields.values()) + t.op_types + t.codes).lower()
        score = 0
        ok = True
        for alts in terms:
            if any(_has(head, a) for a in alts):
                score += 2
            elif any(_has(body, a) for a in alts):
                score += 1
            else:
                ok = False
                break
        if ok:
            scored.append((-score, t.title, t))
    return [t for _s, _n, t in sorted(scored, key=lambda x: (x[0], x[1]))]


def for_operation(op_type: str, preset: str = "") -> Optional[Topic]:
    """The topic for an operation (preset first, then planner type)."""
    if preset:
        for t in contents():
            if preset in t.presets:
                return t
    for t in contents():
        if op_type in t.op_types:
            return t
    return None


def for_field(key: str, op_type: str = "", preset: str = "") -> Tuple[Optional[Topic], str]:
    """(topic, one-line field help) for the focused field ``key``."""
    t = for_operation(op_type, preset) if op_type else None
    if t is not None and key in t.fields:
        return t, t.fields[key]
    for x in contents():
        if key in x.fields:
            return (t or x), x.fields[key]
    return t, ""


def for_code(code: str) -> Optional[Topic]:
    for t in contents():
        if code in t.codes:
            return t
    for t in contents():
        if any(code.startswith(c.rstrip("*")) for c in t.codes if c.endswith("*")):
            return t
    return topic("findings")


# ---- example values ----------------------------------------------------------------

_PH = re.compile(r"\{\{([a-z_]+)(?::([^.}|]+))?((?:\.[^.}|]+)*)(?:\|([a-z]+))?\}\}")
_FMT = {"dia": ("DIAMETER", "Ø"), "ddia": ("DIAMETRAL_DEPTH", "ΔØ"), "z": ("AXIAL", "Z"),
        "len": ("LENGTH", ""), "r": ("RADIUS", ""), "feed": ("FEED_PER_REV", ""), "pitch": ("PITCH", "")}


def load_example(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def _walk(obj, path: List[str]):
    for p in path:
        if isinstance(obj, list):
            obj = obj[int(p)]
        elif isinstance(obj, dict):
            if p in obj:
                obj = obj[p]
            elif p in (obj.get("params") or {}):
                obj = obj["params"][p]
            else:
                raise KeyError(p)
        else:
            raise KeyError(p)
    return obj


def _root(job: dict, kind: str, sel: Optional[str]):
    if kind == "feature":
        return job["features"][int(sel or 0)]
    if kind == "op":
        return job["operations"][int(sel or 0)]
    if kind == "tool":
        n = int(str(sel).lstrip("Tt"))
        return next(t for t in job["tools"] if t["number"] == n)
    if kind == "blank":
        return job["setup"]["blank"]
    if kind == "setup":
        return job["setup"]
    if kind == "job":
        return job
    raise KeyError(kind)


def value(job: dict, kind: str, sel: Optional[str], path: List[str], fmt: Optional[str]) -> str:
    from ..units import Kind, Units, display
    v = _walk(_root(job, kind, sel), path)
    if fmt in (None, "text") or not isinstance(v, (int, float)) or isinstance(v, bool):
        return str(v)
    if fmt == "n":
        return f"{v:g}"
    units = Units.parse(job.get("units", "mm"))
    kname, prefix = _FMT[fmt]
    s = display(float(v), Kind[kname], units)
    return prefix + s if prefix in ("Ø", "ΔØ") else (f"Z{s}" if prefix == "Z" else s)


def render(text: str, job: Optional[dict]) -> Tuple[str, List[str]]:
    """Resolve placeholders in ``text`` against ``job``. Returns the text and
    the placeholders that could not be resolved (shown as "?")."""
    bad: List[str] = []

    def sub(m):
        if job is None:
            bad.append(m.group(0))
            return "?"
        kind, sel, path, fmt = m.group(1), m.group(2), [p for p in m.group(3).split(".") if p], m.group(4)
        try:
            return value(job, kind, sel, path, fmt)
        except (KeyError, IndexError, ValueError, StopIteration, TypeError):
            bad.append(m.group(0))
            return "?"
    return _PH.sub(sub, text), bad


def example_job(t: Topic) -> Optional[dict]:
    for n in t.examples:
        try:
            return load_example(n)
        except (OSError, ValueError):
            continue
    return None


def check_catalog() -> List[str]:
    """Problems in the catalog: missing example files, placeholders that do
    not resolve against the topic's example, unknown related topics."""
    probs = []
    ids = set(topics())
    for t in contents():
        for n in t.examples:
            if not (EXAMPLES / n).is_file():
                probs.append(f"{t.id}: example {n} missing")
        job = example_job(t)
        for key, text in list(t.sections.items()) + [("changed", t.changed)]:
            _s, bad = render(text, job)
            probs += [f"{t.id}.{key}: unresolved {b}" for b in bad]
        for r in t.related:
            if r not in ids:
                probs.append(f"{t.id}: related topic {r} unknown")
    return probs


def example_topics() -> Dict[str, List[str]]:
    """Example file name -> titles of the topics that teach with it (the
    Templates picker shows these beside each example job)."""
    out: Dict[str, List[str]] = {}
    for t in contents():
        for n in t.examples:
            out.setdefault(n, []).append(t.title)
    return out


def inputs_summary(job: dict) -> List[str]:
    """Show inputs: the example's entries in entry order, without opening it."""
    from ..units import Kind, Units, display
    u = Units.parse(job.get("units", "mm"))
    lines = [f"Units: {u.value}"]
    b = (job.get("setup") or {}).get("blank")
    if b:
        lines.append(f"Blank: Ø{display(b['d_outer'], Kind.DIAMETER, u)}"
                     + (f" bore Ø{display(b['d_inner'], Kind.DIAMETER, u)}" if b.get("d_inner") else "")
                     + f", Z{display(b['z_front'], Kind.AXIAL, u)} to Z{display(b['z_back'], Kind.AXIAL, u)}")
    for s in (job.get("setup") or {}).get("stock") or []:
        lines.append(f"Stock {s.get('kind', '').upper()} Ø{display(s['d'], Kind.DIAMETER, u)}")
    for f in job.get("features", []):
        p = f.get("params") or {}
        if p.get("vertices"):
            pts = ", ".join(f"Z{display(v['z'], Kind.AXIAL, u, unit=False)} Ø{display(v['d'], Kind.DIAMETER, u, unit=False)}"
                            + (f" ({v['corner']['type']})" if v.get("corner") else "")
                            for v in p["vertices"])
            lines.append(f"Feature {f.get('name')}: {pts}")
        else:
            vals = ", ".join(f"{k} {v:g}" for k, v in p.items() if isinstance(v, (int, float)) and not isinstance(v, bool))
            lines.append(f"Feature {f.get('name')} ({f.get('kind')}, {f.get('side')}): {vals}")
    for t in job.get("tools", []):
        lines.append(f"T{t['number']} {t.get('description') or t.get('kind')}"
                     + (f", nose r {t['nose_radius']:g}" if t.get("nose_radius") else ""))
    for o in job.get("operations", []):
        flat = ", ".join(f"{k} {v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else f"{k} {v}"
                         for k, v in (o.get("params") or {}).items() if not isinstance(v, (dict, list)))
        lines.append(f"Operation {o.get('name')}" + ("" if o.get("enabled", True) else " (disabled)")
                     + (f": {flat}" if flat else ""))
    return lines
