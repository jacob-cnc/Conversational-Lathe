"""Fixture matrix for native-trace qualification (G76, G81, G83, G73).

Each fixture is a small job built from a checked-in example, planned and
posted by the current code. Positive fixtures must trace natively exactly as
planned. Negative fixtures are a positive program with one word changed: the
native trace must then *differ* from the original plan (the comparison can
tell), and should still follow the native model of the changed words.

Everything here is deterministic: ``build(fixture)`` on the same code and
profile gives byte-identical NGC, which ``evaluate`` checks against the
manifest written by ``prepare``.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from ..model import io
from ..plan.job_planner import plan_job
from ..profiles import get_profile
from ..units import Units

_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = _ROOT / "examples"
THREAD_EXAMPLE = EXAMPLES / "two-start.json"
DRILL_EXAMPLE = EXAMPLES / "sleeve-solid.json"


@dataclass
class Fixture:
    id: str
    capability: str                       # g76 | g81 | g83 | g73
    combo: Dict[str, object]              # scope keys this fixture covers
    negative: Optional[str] = None        # mutation name (negative fixture)
    base: Optional[str] = None            # positive fixture it mutates
    note: str = ""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclass
class Built:
    fixture: Fixture
    job: object
    profile: object
    plan: object
    post: object                          # PostResult; .text may be mutated
    text: str = ""
    tools: list = field(default_factory=list)


# ---- G76 -------------------------------------------------------------------

def _thread_job(side: str, angle: float, starts: int, pitch: float, native: bool = True):
    job = io.load(str(THREAD_EXAMPLE))
    f = job.features[0]
    f.side = side
    f.params["starts"] = starts
    f.params["pitch"] = pitch
    if side == "id":
        f.params["d_major"] = 40.0
        job.tools[0].kind = "thread_id"
    op = [o for o in job.operations if o.type == "thread"][0]
    op.params["native"] = native
    op.params["infeed_angle"] = angle
    return job


def _g76_id(c) -> str:
    return (f"g76-{c['units']}-{c['side']}-q{str(c['infeed']).replace('.', 'p')}-s{c['starts']}"
            f"-p{str(c['pitch_mm']).replace('.', 'p')}-{'g7' if c['diameter_mode'] else 'g8'}")


def g76_fixtures() -> List[Fixture]:
    out = []
    for units in ("mm", "in"):
        for side in ("od", "id"):
            for infeed in (0.0, 29.5):
                for starts in (1, 2):
                    for pitch in (3.175, 1.5):
                        for dm in (True, False):
                            c = {"units": units, "side": side, "infeed": infeed, "starts": starts,
                                 "pitch_mm": pitch, "diameter_mode": dm}
                            out.append(Fixture(_g76_id(c), "g76", c))
    base = {f.id: f for f in out}
    for units in ("mm", "in"):
        for dm in (True, False):
            c = {"units": units, "side": "od", "infeed": 29.5, "starts": 1, "pitch_mm": 3.175,
                 "diameter_mode": dm}
            b = _g76_id(c)
            assert b in base
            for neg, note in (("g76_flip_i", "I sign reversed (internal/external swapped)"),
                              ("g76_q0", "compound angle Q29.5 replaced by Q0, same pass count"),
                              ("g76_j_up", "first depth J increased 20 %")):
                out.append(Fixture(f"{b}--{neg}", "g76", dict(c), negative=neg, base=b, note=note))
    return out


# ---- G33 (L4: explicit multi-start passes) --------------------------------

def _g33_id(c) -> str:
    return (f"g33-{c['units']}-{c['side']}-q{str(c['infeed']).replace('.', 'p')}-s{c['starts']}"
            f"-p{str(c['pitch_mm']).replace('.', 'p')}-{'g7' if c['diameter_mode'] else 'g8'}")


def g33_fixtures() -> List[Fixture]:
    """Explicit G33 passes, 1 and 2 starts (k x pitch displacement, L4).
    The interpreter trace proves positions, order and the K sync ratio;
    the start phase on the spindle index needs machine evidence."""
    out = []
    for units in ("mm", "in"):
        for side in ("od", "id"):
            for infeed in (0.0, 29.5):
                for starts in (1, 2):
                    for dm in (True, False):
                        c = {"units": units, "side": side, "infeed": infeed, "starts": starts,
                             "pitch_mm": 3.175, "diameter_mode": dm}
                        out.append(Fixture(_g33_id(c), "g33", c))
    for units in ("mm", "in"):
        for dm in (True, False):
            c = {"units": units, "side": "od", "infeed": 29.5, "starts": 2, "pitch_mm": 3.175,
                 "diameter_mode": dm}
            b = _g33_id(c)
            for neg, note in (("g33_k_up", "K (lead) +2 % on every G33"),
                              ("g33_start2_shift", "second start's G33 passes begin half a pitch later in Z"),
                              ("g33_x_deep", "first G33 pass at 1 % smaller X")):
                out.append(Fixture(f"{b}--{neg}", "g33", dict(c), negative=neg, base=b, note=note))
    return out


# ---- drilling --------------------------------------------------------------
# Values are exact in both mm (3 decimals) and inch (4 decimals):
# R = +2.54 (0.1 in), Z = -38.1 (1.5 in), span 40.64 (1.6 in).
_PECKS = {"exact": 10.16, "uneven": 6.35}     # 4 pecks exactly / 6.4 pecks


def _drill_job(g: str, peck: float):
    job = io.load(str(DRILL_EXAMPLE))
    keep = None
    for o in job.operations:
        if o.type == "drill":
            keep = o
        else:
            o.enabled = False
    keep.params.update({"z_start": 0.0, "depth": 38.1, "clear_axial": 2.54, "native": True,
                        "peck": 0.0 if g == "G81" else peck,
                        "retract": "chip_break" if g == "G73" else "full"})
    keep.params.pop("chip_break", None)
    return job


def drill_fixtures() -> List[Fixture]:
    out = []
    for g in ("G81", "G83", "G73"):
        for units in ("mm", "in"):
            for dm in (True, False):
                variants = ["none"] if g == "G81" else list(_PECKS)
                for pv in variants:
                    c = {"units": units, "diameter_mode": dm, "peck": pv}
                    fid = f"{g.lower()}-{units}-{pv}-{'g7' if dm else 'g8'}"
                    out.append(Fixture(fid, g.lower(), c))
    for units, dm in ((u, d) for u in ("mm", "in") for d in (True, False)):
        gm = "g7" if dm else "g8"
        b = f"g83-{units}-uneven-{gm}"
        c = {"units": units, "diameter_mode": dm, "peck": "uneven"}
        out.append(Fixture(f"{b}--q_up", "g83", dict(c), negative="drill_q_up", base=b,
                           note="peck Q increased 25 %"))
        out.append(Fixture(f"{b}--as_g73", "g83", dict(c), negative="drill_as_g73", base=b,
                           note="G83 replaced by G73 (chip break instead of full retract)"))
        b = f"g73-{units}-uneven-{gm}"
        out.append(Fixture(f"{b}--as_g83", "g73", dict(c), negative="drill_as_g83", base=b,
                           note="G73 replaced by G83 (full retract instead of chip break)"))
        b = f"g81-{units}-none-{gm}"
        c = {"units": units, "diameter_mode": dm, "peck": "none"}
        out.append(Fixture(f"{b}--z_short", "g81", dict(c), negative="drill_z_short", base=b,
                           note="final Z 10 % shallower"))
    return out


def all_fixtures() -> List[Fixture]:
    return g76_fixtures() + g33_fixtures() + drill_fixtures()


# ---- mutations (negative fixtures) -----------------------------------------
_NUM = r"([-+]?(?:\d+\.?\d*|\.\d+))"


def _scale_word(line: str, word: str, k: float) -> str:
    def rep(m):
        v = float(m.group(1)) * k
        return f"{word}{v:.6f}".rstrip("0").rstrip(".")
    return re.sub(rf"(?<=\s){word}{_NUM}", rep, line, count=1)


def _mutate_lines(text: str, pred: Callable[[str], bool], fn: Callable[[str], str]) -> str:
    out, hit = [], 0
    for ln in text.split("\n"):
        code = ln.split(";")[0]
        if pred(code):
            hit += 1
            code2 = fn(code)
            ln = code2 + ln[len(code):]
        out.append(ln)
    if not hit:
        raise ValueError("mutation found no line to change")
    return "\n".join(out)


def _is(g):
    return lambda code: re.search(rf"\b{g}\b", code.upper()) is not None


def _g33_start2_shift(text: str) -> str:
    """Shift Z of the entry rapids of the second start's passes by half a
    pitch; the G33 end Z stays, so only the start phase moves."""
    lines = text.split("\n")
    g33 = [i for i, ln in enumerate(lines) if _is("G33")(ln.split(";")[0])]
    if len(g33) < 2:
        raise ValueError("mutation found no line to change")
    half = 1.5875 if "G21" in text.upper() else 0.0625
    # passes are grouped per start: the second half of the G33 lines
    for gi in g33[len(g33) // 2:]:
        for j in (gi - 1, gi - 2):          # entry and link rapids of that pass
            code = lines[j].split(";")[0]
            if _is("G0")(code):
                lines[j] = re.sub(r"\bZ" + _NUM, lambda m: f"Z{float(m.group(1)) + half:.4f}", code, count=1) \
                    + lines[j][len(code):]
    return "\n".join(lines)


def _first_only(pred, fn):
    def run(text):
        done = [False]

        def once(code):
            if done[0]:
                return code
            done[0] = True
            return fn(code)
        return _mutate_lines(text, pred, once)
    return run


MUTATIONS: Dict[str, Callable[[str], str]] = {
    "g33_k_up": lambda t: _mutate_lines(t, _is("G33"), lambda c: _scale_word(c, "K", 1.02)),
    "g33_start2_shift": _g33_start2_shift,
    "g33_x_deep": _first_only(_is("G33"), lambda c: _scale_word(c, "X", 0.99)),
    "g76_flip_i": lambda t: _mutate_lines(t, _is("G76"), lambda c: re.sub(r"\bI(-?)", lambda m: "I" if m.group(1) else "I-", c, count=1)),
    "g76_q0": lambda t: _mutate_lines(t, _is("G76"), lambda c: re.sub(r"\bQ" + _NUM, "Q0", c, count=1)),
    "g76_j_up": lambda t: _mutate_lines(t, _is("G76"), lambda c: _scale_word(c, "J", 1.2)),
    "drill_q_up": lambda t: _mutate_lines(t, _is("G83"), lambda c: _scale_word(c, "Q", 1.25)),
    "drill_as_g73": lambda t: _mutate_lines(t, _is("G83"), lambda c: re.sub(r"\bG83\b", "G73", c)),
    "drill_as_g83": lambda t: _mutate_lines(t, _is("G73"), lambda c: re.sub(r"\bG73\b", "G83", c)),
    "drill_z_short": lambda t: _mutate_lines(t, _is("G81"), lambda c: _scale_word(c, "Z", 0.9)),
}


# ---- build -----------------------------------------------------------------

def _profile(job, diameter_mode: bool):
    return dataclasses.replace(get_profile(job.machine), diameter_mode=diameter_mode)


def build(fx: Fixture, by_id: Optional[Dict[str, Fixture]] = None,
          cache: Optional[Dict[str, Built]] = None) -> Built:
    """Plan and post a fixture with the current code (negatives: base + mutation).
    ``cache`` (fixture id -> Built) saves re-planning a negative's base."""
    from ..post.linuxcnc import post
    if fx.negative:
        by_id = by_id or {f.id: f for f in all_fixtures()}
        b = build(by_id[fx.base], by_id, cache)
        return dataclasses.replace(b, fixture=fx, text=MUTATIONS[fx.negative](b.post.text))
    if cache is not None and fx.id in cache:
        return cache[fx.id]
    c = fx.combo
    if fx.capability in ("g76", "g33"):
        job = _thread_job(c["side"], c["infeed"], c["starts"], c["pitch_mm"], native=fx.capability == "g76")
    else:
        job = _drill_job(fx.capability.upper(), _PECKS.get(c["peck"], 0.0))
    job.units = Units.parse(c["units"])          # the planner's combination uses the job units
    prof = _profile(job, bool(c["diameter_mode"]))
    plan = plan_job(job, prof)
    res = post(plan, job, prof, Units.parse(c["units"]))
    out = Built(fx, job, prof, plan, res, res.text, list(job.tools))
    if cache is not None:
        cache[fx.id] = out
    return out


def planner_combo(b: Built) -> Optional[dict]:
    """The operation combination the planner asks evidence to cover (TC-4)."""
    for r in b.plan.ops:
        qc = (getattr(r, "stats", None) or {}).get("qual_combo")
        if qc:
            return qc
    return None


def tip_moves(plan, op_id: Optional[str] = None) -> list:
    """Explicit controlled-point motion (ref tip) of thread operations."""
    out = []
    for mv in plan.moves:
        if mv.ref == "tip" and mv.end is not None and mv.kind.value in ("rapid", "feed", "thread"):
            if op_id is None or mv.op_id == op_id:
                out.append(mv)
    return out


def cycle_moves(plan, capability: str) -> List[Tuple[object, Optional[tuple]]]:
    """[(cycle Move, plan pose before it)] for this capability, in order."""
    out, prev = [], None
    for mv in plan.moves:
        if mv.kind.value == "cycle" and (mv.cycle or {}).get("g", "").lower() == capability:
            out.append((mv, prev))
        if mv.end is not None and mv.kind.value not in ("event", "dwell"):
            prev = tuple(mv.end)
    return out
