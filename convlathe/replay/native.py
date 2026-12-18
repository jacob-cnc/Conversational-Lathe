"""Native replay: run posted NGC through LinuxCNC's own interpreter.

    native_replay(text, profile, tools=None, rs274=None, ini=None) -> NativeResult

The standalone ``rs274`` program (LinuxCNC's ``src/emc/sai``) runs the real
rs274ngc interpreter and prints every canonical machine call. This module
writes the program, a lathe INI and a tool table built from the job's tools
to a temporary folder, runs ``rs274 -g``, and turns the canonical calls back
into a :class:`ReplayResult` in (z, r) millimetres so the existing
``compare(plan, post, result)`` works on it unchanged.

What the canonical calls are: positions of the controlled point in program
coordinates (radius for X, active length units), after the interpreter's own
cutter compensation, canned-cycle expansion (G76, G81/G83/G73) and G7
handling. Tool length offsets are not applied to them. The nose centre is
therefore ``end - nose_radius * tip_dir`` for every move, compensated or not
(checked against compensated arcs, whose centres come out concentric).

Line attribution needs the ``#LINE n`` lines added by
``tools/native/patch_saicanon.py``: under G41/G42 the stock printer labels a
queued move with the line read *after* it. Without the patch the result
falls back to the N word labels and says so in ``notes``.

Evidence status: a simulator run checks how the interpreter of that build
reads the text. It is **not** qualification evidence (Jacob, PR 2): only
traces from the real target controller count.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from ..tools.kinds import effective

from .base import ReplayMove, ReplayResult

MM = 25.4
EVIDENCE_NOTE = "native simulator replay: not qualification evidence (only real target traces count)"

_CANON = re.compile(r"^\s*(\d+)\s+(N\S*|N\.\.\.\.\.)\s+([A-Z_0-9]+)\((.*)\)\s*$")
_LINE = re.compile(r"^#LINE\s+(-?\d+)\s*$")


@dataclass
class NativeResult(ReplayResult):
    binary: Optional[str] = None
    binary_sha256: Optional[str] = None
    version: Optional[str] = None
    returncode: Optional[int] = None
    error: Optional[str] = None          # interpreter error text, if it stopped
    error_line: Optional[int] = None
    canon: List[str] = field(default_factory=list)
    ini_text: str = ""
    tool_table: str = ""
    line_attribution: str = "patched"    # patched (#LINE) | nword (fallback)

    @property
    def available(self) -> bool:
        return self.binary is not None and self.returncode is not None

    @property
    def completed(self) -> bool:
        return self.available and self.error is None and self.returncode == 0


# --------------------------------------------------------------- locating

def find_rs274(explicit: Optional[str] = None) -> Optional[str]:
    """``explicit``, then ``$CONVLATHE_RS274``, then ``rs274`` on PATH."""
    for cand in (explicit, os.environ.get("CONVLATHE_RS274"), shutil.which("rs274"),
                 "/usr/bin/rs274"):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _version(binary: str) -> Optional[str]:
    label = os.environ.get("CONVLATHE_RS274_VERSION")
    if label:
        return label
    stamp = binary + ".version"            # written by tools/native/build_rs274.sh
    if os.path.isfile(stamp):
        with open(stamp, encoding="utf-8") as fh:
            return fh.read().strip() or None
    var = os.path.join(os.path.dirname(binary), "linuxcnc_var")
    if os.path.isfile(var):
        try:
            out = subprocess.run([var, "LINUXCNCVERSION"], capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return None


# --------------------------------------------------------------- inputs

def make_ini(profile=None) -> str:
    """A minimal lathe INI for the standalone interpreter.

    Mirrors the [RS274NGC] facts of industry-cam.ini (startup ``G7 G18``,
    ``FEATURES = 30``) and the machine's base length units. Pass ``ini=`` to
    :func:`native_replay` to use the real controller INI instead.
    """
    units = getattr(getattr(profile, "base_units", None), "value", "in")
    startup = "G7 G18" if getattr(profile, "diameter_mode", True) else "G8 G18"
    return ("[RS274NGC]\n"
            f"RS274NGC_STARTUP_CODE = {startup}\n"
            "FEATURES = 30\n"
            "[TRAJ]\n"
            f"LINEAR_UNITS = {'inch' if units == 'in' else 'mm'}\n"
            "COORDINATES = X Z\n"
            "[DISPLAY]\n"
            "LATHE = 1\n")


def make_tool_table(tools: Optional[Dict[int, object]], profile=None) -> str:
    """Geometry-only table (zero offsets) in machine units, built with the
    same Q mapping the post uses."""
    from ..tools.tooltable import entry_from_project_tool
    from ..units import Units
    mu = getattr(profile, "base_units", None) or Units.INCH
    lines = []
    for num in sorted(tools or {}):
        t = tools[num]
        try:
            lines.append(entry_from_project_tool(t, profile, mu).to_line())
        except Exception as exc:   # a tool the table writer cannot express
            lines.append(f"T{num} P{num} X0 Z0 D0 ;{type(exc).__name__}: {exc}")
    return "\n".join(lines) + ("\n" if lines else "")


# --------------------------------------------------------------- running

def native_replay(text: str, profile=None, tools: Optional[Dict[int, object]] = None,
                  rs274: Optional[str] = None, ini: Optional[str] = None,
                  tool_table: Optional[str] = None, timeout: float = 60.0) -> NativeResult:
    """Run ``text`` through LinuxCNC's interpreter and read it back.

    ``ini``: path of a controller INI to use instead of :func:`make_ini`.
    ``tool_table``: path of a tool table to use instead of the job's tools.
    If no ``rs274`` is found the result has ``available == False`` and says
    why in ``problems``.
    """
    binary = find_rs274(rs274)
    if binary is None:
        res = NativeResult()
        res.problems.append("rs274 not found: set CONVLATHE_RS274 or put LinuxCNC's rs274 on PATH "
                            "(tools/native/build_rs274.sh builds one)")
        return res
    with tempfile.TemporaryDirectory(prefix="convlathe-native-") as tmp:
        prog = os.path.join(tmp, "program.ngc")
        with open(prog, "w", encoding="ascii", errors="replace", newline="\n") as fh:
            fh.write(text if text.endswith("\n") else text + "\n")
        if ini is None:
            ini_text = make_ini(profile)
            ini = os.path.join(tmp, "lathe.ini")
            with open(ini, "w", encoding="ascii", newline="\n") as fh:
                fh.write(ini_text)
        else:
            with open(ini, encoding="utf-8", errors="replace") as fh:
                ini_text = fh.read()
        if tool_table is None:
            tbl_text = make_tool_table(tools, profile)
            tool_table = os.path.join(tmp, "tool.tbl")
            with open(tool_table, "w", encoding="ascii", errors="replace", newline="\n") as fh:
                fh.write(tbl_text)
        else:
            with open(tool_table, encoding="utf-8", errors="replace") as fh:
                tbl_text = fh.read()
        # -g batch mode; the default -n 2 stops at the first error
        cmd = [binary, "-g", "-i", ini, "-t", tool_table, prog]
        try:
            run = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=tmp,
                                 stdin=subprocess.DEVNULL)
            out, rc = run.stdout + run.stderr, run.returncode
        except subprocess.TimeoutExpired as exc:
            out = (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            rc = None
        res = parse_canon(out, tools, text)
    res.binary, res.binary_sha256, res.version = binary, _sha256(binary), _version(binary)
    res.returncode, res.ini_text, res.tool_table = rc, ini_text, tbl_text
    if rc is None:
        res.problems.append(f"rs274 timed out after {timeout:g} s")
    elif rc != 0 and res.error is None:
        res.error = f"rs274 exited with status {rc}"
    if res.error:
        where = f"line {res.error_line}: " if res.error_line else ""
        res.problems.append(f"{where}LinuxCNC interpreter error: {res.error}")
    res.notes.append(EVIDENCE_NOTE)
    return res


# --------------------------------------------------------------- parsing

def _floats(args: str) -> List[float]:
    out = []
    for a in args.replace(" ", ",").split(","):
        a = a.strip()
        if a:
            try:
                out.append(float(a))
            except ValueError:
                pass
    return out


def _nose(end, tool):
    if tool is None or end is None:
        return None
    nr = getattr(tool, "nose_radius", 0.0) or 0.0
    q = tool.q() if hasattr(tool, "q") else getattr(tool, "orientation", None)
    if q in (0, 9, None):
        return end
    dz, dr = tool.tip_offset() if hasattr(tool, "tip_offset") else (tool.tip_dir()[0] * nr, tool.tip_dir()[1] * nr)
    return (end[0] - dz, end[1] - dr)


def parse_canon(output: str, tools: Optional[Dict[int, object]] = None,
                source: Optional[str] = None) -> NativeResult:
    """Read ``rs274`` canonical output into a :class:`NativeResult`."""
    res = NativeResult()
    src_lines = source.splitlines() if source else []
    k = MM                              # canon length units -> mm (the SAI starts in inches)
    plane = "XZ"
    comp = "off"
    tool = selected = None
    feed = None
    synch = None                        # units per rev while spindle-synchronised
    pos: Optional[Tuple[float, float]] = None
    pending_line: Optional[int] = None
    saw_line_marks = False
    lines = output.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        i += 1
        m = _LINE.match(raw)
        if m:
            pending_line, saw_line_marks = int(m.group(1)), True
            continue
        m = _CANON.match(raw)
        if not m:
            s = raw.strip()
            if not s or s == "executing":
                continue
            # an interpreter error: message, then the offending source text
            if res.error is None:
                res.error = s
                nxt = lines[i].strip() if i < len(lines) else ""
                res.error_line = _locate(nxt, src_lines)
                if nxt and not _CANON.match(lines[i]) and not _LINE.match(lines[i]):
                    i += 1
            continue
        res.canon.append(raw.strip())
        label, name, args = m.group(2), m.group(3), m.group(4)
        nline = int(label[1:]) if label[1:].isdigit() else None
        line = pending_line if pending_line is not None else (nline or 0)
        pending_line = None
        if name == "USE_LENGTH_UNITS":
            k = 1.0 if "MM" in args else MM if "INCH" in args else k
            u = "mm" if k == 1.0 else "in"
            if not res.units_seen or res.units_seen[-1] != u:
                res.units_seen.append(u)
        elif name == "SELECT_PLANE":
            plane = args.replace("CANON_PLANE_", "").strip()
        elif name == "COMMENT" and "cutter radius compensation" in args:
            comp = "left" if "on left" in args else "right" if "on right" in args else "off"
        elif name == "SELECT_TOOL":
            selected = int(_floats(args)[0])
        elif name in ("CHANGE_TOOL", "CHANGE_TOOL_NUMBER"):
            tool = selected if name == "CHANGE_TOOL" and selected is not None else int(_floats(args)[0])
            res.tools_called.append(tool)
            res.moves.append(ReplayMove(line, "tool_change", pos, pos, tool=tool, comp=comp))
        elif name == "SET_FEED_RATE":
            f = _floats(args)
            feed = f[0] * k if f else feed
        elif name == "START_SPEED_FEED_SYNC":
            f = _floats(args)
            synch = f[0] * k if f else None
        elif name == "STOP_SPEED_FEED_SYNCH":
            synch = None
        elif name in ("PROGRAM_STOP", "OPTIONAL_PROGRAM_STOP"):
            res.moves.append(ReplayMove(line, "stop", pos, pos, tool=tool, comp=comp))
        elif name == "DWELL":
            f = _floats(args)
            res.moves.append(ReplayMove(line, "dwell", pos, pos, feed=f[0] if f else None,
                                        tool=tool, comp=comp))
        elif name in ("STRAIGHT_TRAVERSE", "STRAIGHT_FEED", "STRAIGHT_PROBE", "RIGID_TAP"):
            f = _floats(args)
            end = (f[2] * k, f[0] * k)
            if abs(f[1]) > 1e-9:
                res.problems.append(f"line {line}: native motion leaves Y = {f[1]:g}")
            kind = "rapid" if name == "STRAIGHT_TRAVERSE" else "thread" if synch is not None else "feed"
            if name in ("STRAIGHT_PROBE", "RIGID_TAP"):
                res.problems.append(f"line {line}: native {name} is not modelled by the lathe post")
            rm = ReplayMove(line, kind, pos, end, feed=None if kind == "rapid" else
                            (synch if kind == "thread" else feed), tool=tool, comp=comp)
            rm.nose_end = _nose(end, (tools or {}).get(tool))
            res.moves.append(rm)
            pos = end
        elif name == "ARC_FEED":
            f = _floats(args)
            if plane != "XZ":
                res.problems.append(f"line {line}: native arc in plane {plane}, expected XZ (G18)")
                continue
            end, center = (f[0] * k, f[1] * k), (f[2] * k, f[3] * k)
            rot = int(f[4])
            kind = "arc_ccw" if rot > 0 else "arc_cw"
            if abs(rot) != 1:
                res.problems.append(f"line {line}: native arc with {abs(rot)} turns")
            rm = ReplayMove(line, kind, pos, end, center=center, feed=feed, tool=tool, comp=comp)
            rm.nose_end = _nose(end, (tools or {}).get(tool))
            res.moves.append(rm)
            pos = end
    if res.canon and not saw_line_marks:
        res.line_attribution = "nword"
        res.notes.append("rs274 without #LINE marks: lines come from N words and moves queued "
                         "under G41/G42 are attributed to the following line")
    return res


def _locate(text: str, src_lines: List[str]) -> Optional[int]:
    """1-based line of the error text in the source, when it is unique enough."""
    t = text.strip()
    if not t:
        return None
    for n, s in enumerate(src_lines, 1):
        if s.strip() == t:
            return n
    return None


# --------------------------------------------------------------- comparisons

@dataclass
class LineDiff:
    line: int
    what: str
    ours: object = None
    native: object = None
    error: float = 0.0


@dataclass
class NativeCompare:
    """Our replay against the native interpreter, line by line."""
    lines_checked: int = 0
    max_error: float = 0.0
    diffs: List[LineDiff] = field(default_factory=list)
    cycles_checked: int = 0
    tol: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.diffs


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def compare_replays(ours: ReplayResult, native: NativeResult, tol: float = 0.005) -> NativeCompare:
    """Compare our replay with the native one, per source line.

    * Plain lines: motion kind, compensation side, controlled-point end
      (comp off) or implied nose centre (G41/G42, where our replay estimates
      the offset path), and arc centres. A convex corner under G41/G42 gives
      the native side an extra arc on the line; that is expected.
    * Lines our replay records as one ``cycle`` move (G76, G8x): the final
      position only (the sub-moves are checked against the plan by
      :func:`compare_plan`).
    """
    out = NativeCompare(tol=tol)
    nat: Dict[int, List[ReplayMove]] = {}
    for m in native.motions():
        nat.setdefault(m.line, []).append(m)
    seen = set()
    for om in ours.moves:
        if om.kind not in ("rapid", "feed", "arc_cw", "arc_ccw", "thread", "cycle"):
            continue
        seen.add(om.line)
        nm = nat.get(om.line, [])
        if om.kind == "cycle":
            if not nm:
                out.diffs.append(LineDiff(om.line, "cycle produced no native motion", om.cycle, None))
                continue
            out.lines_checked += 1
            out.cycles_checked += 1
            if om.end is not None and nm[-1].end is not None:
                e = _dist(om.end, nm[-1].end)
                out.max_error = max(out.max_error, e)
                if e > tol:
                    out.diffs.append(LineDiff(om.line, f"{om.cycle} final position", om.end, nm[-1].end, e))
            continue
        corner = om.comp != "off" and len(nm) == 2 and nm[0].kind in ("arc_cw", "arc_ccw")
        if len(nm) != 1 and not corner:
            out.diffs.append(LineDiff(om.line, "motion count", 1, len(nm)))
            continue
        n = nm[-1]
        out.lines_checked += 1
        if n.kind != om.kind:
            out.diffs.append(LineDiff(om.line, "motion kind", om.kind, n.kind))
        if om.comp != n.comp:
            out.diffs.append(LineDiff(om.line, "compensation side", om.comp, n.comp))
        if om.comp == "off":
            a, b, what = om.end, n.end, "end point"
        else:
            a, b, what = om.nose_end, n.nose_end, "nose centre under compensation"
        if a is None or b is None:
            continue
        e = _dist(a, b)
        out.max_error = max(out.max_error, e)
        if e > tol:
            out.diffs.append(LineDiff(om.line, what, a, b, e))
        if om.kind in ("arc_cw", "arc_ccw") and om.comp == "off" and om.center and n.center:
            e = _dist(om.center, n.center)
            if e > tol:
                out.diffs.append(LineDiff(om.line, "arc centre", om.center, n.center, e))
    for ln, nm in sorted(nat.items()):
        if ln not in seen:
            out.diffs.append(LineDiff(ln, "native motion with no motion in our replay", None, len(nm)))
    return out


def compare_plan(plan, post_result, native: NativeResult, tol: Optional[float] = None):
    """Plan against the native interpreter, move by move on each line.

    Every native motion on a line is paired, in order, with the plan's
    motion moves the post's ``line_map`` puts on that line; for a native
    cycle line the plan's ``CYCLE.expand`` supplies the expected sub-moves.
    Nose centres are compared, or the controlled point for ``ref == "tip"``
    moves with compensation off. Returns ``compare.CompareResult``; count
    differences are reported as mismatches with ``replayed = None``.
    """
    from .compare import CompareResult, Mismatch
    if tol is None:
        tol = 1.5 * (10 ** -post_result.units.decimals) * post_result.units.to_mm
    tol = max(tol, 2e-4 * (MM if post_result.units.value == "in" else 1.0))   # canon prints 4 decimals
    by_id = {m.move_id: m for m in plan.moves if m.move_id}
    out = CompareResult(tol=tol)
    nat: Dict[int, List[ReplayMove]] = {}
    for m in native.motions():
        nat.setdefault(m.line, []).append(m)
    for ln in sorted(nat):
        nm = nat[ln]
        ids = [i for i in post_result.line_map.get(ln, []) if i in by_id]
        planned = []
        for i in ids:
            pm = by_id[i]
            if pm.kind.value == "cycle" and pm.expand:
                planned += [e for e in pm.expand if e.is_motion() and e.end is not None]
            elif pm.is_motion() and pm.end is not None:
                planned.append(pm)
        if not planned:
            out.unchecked_lines.append(ln)
            continue
        if len(planned) != len(nm):
            # the interpreter opens a canned cycle with a traverse to the R
            # plane even when it is already there; zero-length moves change nothing
            nm = [m for m in nm if m.start is None or _dist(m.start, m.end) > 1e-9]
        if len(planned) != len(nm):
            out.mismatches.append(Mismatch(ln, planned[-1].move_id or "",
                                           tuple(planned[-1].end), None, float(abs(len(planned) - len(nm)))))
            continue
        for pm, rm in zip(planned, nm):
            got = rm.end if getattr(pm, "ref", "centre") == "tip" and rm.comp == "off" else rm.nose_end
            if got is None:
                out.unchecked_lines.append(ln)
                continue
            err = _dist(pm.end, got)
            out.checked += 1
            out.max_error = max(out.max_error, err)
            if err > tol:
                out.mismatches.append(Mismatch(ln, pm.move_id or "", tuple(pm.end), got, err))
    # planned motion the interpreter never produced (it stopped early, or a
    # line it read differently)
    cycle_lines: Dict[str, List[int]] = {}
    for ln in sorted(post_result.line_map):
        for i in post_result.line_map[ln]:
            pm = by_id.get(i)
            if pm is None or pm.end is None:
                continue
            if pm.kind.value == "cycle":
                cycle_lines.setdefault(i, []).append(ln)      # G17/G80 lines share the id
            elif pm.is_motion() and ln not in nat:
                out.mismatches.append(Mismatch(ln, i, tuple(pm.end), None, 0.0))
                break
    for i, lns in cycle_lines.items():
        if not any(ln in nat for ln in lns):
            out.mismatches.append(Mismatch(lns[0], i, tuple(by_id[i].end), None, 0.0))
    return out


# --------------------------------------------------------------- one call

@dataclass
class NativeReport:
    plan: object
    post: object
    ours: ReplayResult
    native: NativeResult
    vs_plan: object                  # compare.CompareResult
    vs_ours: NativeCompare

    @property
    def ok(self) -> bool:
        return self.native.completed and self.vs_plan.ok and self.vs_ours.ok and not self.native.problems

    def summary(self) -> dict:
        n = self.native
        return {
            "ok": self.ok,
            "evidence": EVIDENCE_NOTE,
            "rs274": n.binary, "rs274_sha256": n.binary_sha256, "linuxcnc_version": n.version,
            "line_attribution": n.line_attribution,
            "units": self.post.units.value, "post_digest": self.post.digest,
            "completed": n.completed, "error": n.error, "error_line": n.error_line,
            "native_motions": len(n.motions()),
            "plan_vs_native": {"checked": self.vs_plan.checked, "max_error_mm": round(self.vs_plan.max_error, 6),
                               "tol_mm": round(self.vs_plan.tol, 6),
                               "mismatches": [vars(m) for m in self.vs_plan.mismatches]},
            "ours_vs_native": {"lines": self.vs_ours.lines_checked, "cycles": self.vs_ours.cycles_checked,
                               "max_error_mm": round(self.vs_ours.max_error, 6),
                               "diffs": [vars(d) for d in self.vs_ours.diffs]},
            "problems": list(n.problems),
        }


def check_job(job, profile=None, units=None, rs274: Optional[str] = None,
              ini: Optional[str] = None) -> NativeReport:
    """Plan, post, replay with our interpreter and with LinuxCNC's, compare."""
    from ..plan.job_planner import plan_job
    from ..post.linuxcnc import post
    from ..profiles import get_profile
    from .interp import replay
    profile = profile or get_profile(job.machine)
    plan = plan_job(job, profile)
    res = post(plan, job, profile, units)
    tools = {t.number: effective(t) for t in job.tools}
    ours = replay(res.text, profile, tools)
    nat = native_replay(res.text, profile, tools, rs274=rs274, ini=ini)
    return NativeReport(plan, res, ours, nat, compare_plan(plan, res, nat), compare_replays(ours, nat))
