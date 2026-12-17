"""Independent NGC interpreter for review (architecture A8).

    replay(text, profile, tools=None) -> ReplayResult

Written separately from the post: it reads only the NGC text. It tracks
units (G20/G21), diameter/radius mode (G7/G8), distance mode (G90/G91),
feed mode (G93/G94/G95), plane (G17/G18), cutter compensation (G40/G41/G42),
the modal motion group and the active tool, and records every motion with its
source line in (z, r) millimetres of the *programmed* point.

When ``tools`` (number -> ProjectTool) is given, each move also gets
``nose_end``: the nose centre implied by the programmed point. With comp off
that is the programmed point minus ``nose_radius * tip_dir`` (none for Q0/Q9);
with G41/G42 it is the programmed point offset by the nose radius to the
compensation side of the segment at its end.

Not evaluated: o-word control flow and parameters. ``if`` bodies are skipped
and the skip is recorded in ``notes``; anything else unsupported is recorded
in ``problems``.
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from .base import ReplayMove, ReplayResult

_WORD = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
MM = 25.4

_SUPPORTED_G = {0, 1, 2, 3, 4, 7, 8, 17, 18, 20, 21, 33, 40, 41, 42, 43, 49, 54, 55, 56, 57,
                58, 59, 73, 76, 80, 81, 82, 83, 90, 91, 93, 94, 95}
_SUPPORTED_M = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 30}


def strip_comments(line: str) -> Tuple[str, List[str]]:
    """Remove ``( ... )`` and ``;`` comments; return (code, comments)."""
    comments, out, depth, buf = [], [], 0, []
    i = 0
    while i < len(line):
        ch = line[i]
        if depth == 0 and ch == ";":
            comments.append(line[i + 1:].strip())
            break
        if ch == "(":
            depth += 1
            if depth == 1:
                buf = []
                i += 1
                continue
        elif ch == ")" and depth:
            depth -= 1
            if depth == 0:
                comments.append("".join(buf).strip())
                i += 1
                continue
        if depth:
            buf.append(ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out), comments


def _nose(prog, tool, comp, seg_dir):
    nr = getattr(tool, "nose_radius", 0.0) or 0.0
    if tool is None or nr == 0:
        return prog
    if comp == "off":
        q = getattr(tool, "orientation", None)
        if q in (0, 9):
            return prog
        dz, dr = tool.tip_dir()
        return (prog[0] - dz * nr, prog[1] - dr * nr)
    if seg_dir is None:
        return None
    tz, tr = seg_dir
    n = math.hypot(tz, tr)
    if n < 1e-12:
        return None
    tz, tr = tz / n, tr / n
    lz, lr = -tr, tz                       # left normal
    s = 1.0 if comp == "left" else -1.0
    return (prog[0] + s * lz * nr, prog[1] + s * lr * nr)


def replay(text: str, profile=None, tools: Optional[Dict[int, object]] = None) -> ReplayResult:
    res = ReplayResult()
    st = {
        "units": None, "dia": bool(getattr(profile, "diameter_mode", True)), "abs": True,
        "feed_mode": "per_min", "plane": 18, "comp": "off", "motion": None, "f": None,
        "s": None, "tool": None, "pending": None, "spindle": False,
    }
    pos: Optional[Tuple[float, float]] = None      # programmed (z, r) mm
    entry: Optional[ReplayMove] = None              # comp lead move awaiting the next direction
    pend: Optional[ReplayMove] = None               # comp move awaiting the next segment (corner)
    skip_depth = 0
    seen_percent = 0
    lines = text.splitlines()
    for ln, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if stripped == "%":
            seen_percent += 1
            if seen_percent == 2:
                break
            continue
        code, comments = strip_comments(raw)
        code = code.strip()
        if not code:
            continue
        low = code.lower()
        if low.startswith("o"):
            m = re.match(r"o\s*(\S+)\s+(\w+)", low)
            kw = m.group(2) if m else ""
            if kw == "if":
                skip_depth += 1
                res.notes.append(f"line {ln}: o-word if not evaluated, body skipped")
            elif kw == "endif":
                skip_depth = max(0, skip_depth - 1)
            else:
                res.problems.append(f"line {ln}: unsupported o-word control flow {code!r}")
            continue
        if skip_depth:
            continue
        if "[" in code or "#" in code:
            res.problems.append(f"line {ln}: expressions and parameters are not evaluated: {code!r}")
            continue
        words = _WORD.findall(code)
        rest = _WORD.sub("", code).strip()
        if rest:
            res.problems.append(f"line {ln}: could not read {rest!r}")
        gs, ms, vals = [], [], {}
        for letter, num in words:
            L = letter.upper()
            if L == "G":
                gs.append(float(num))
            elif L == "M":
                ms.append(int(float(num)))
            elif L == "N":
                continue
            else:
                if L in vals:
                    res.problems.append(f"line {ln}: word {L} repeated")
                vals[L] = float(num)
        # modal groups first
        for g in gs:
            gi = int(round(g)) if abs(g - round(g)) < 1e-9 else None
            if gi is None or gi not in _SUPPORTED_G:
                res.problems.append(f"line {ln}: unsupported G{g:g}")
                continue
            if gi in (20, 21):
                u = "in" if gi == 20 else "mm"
                st["units"] = u
                if not res.units_seen or res.units_seen[-1] != u:
                    res.units_seen.append(u)
            elif gi in (7, 8):
                st["dia"] = gi == 7
            elif gi in (90, 91):
                st["abs"] = gi == 90
            elif gi in (93, 94, 95):
                st["feed_mode"] = {93: "inverse", 94: "per_min", 95: "per_rev"}[gi]
            elif gi in (17, 18):
                st["plane"] = gi
            elif gi == 40:
                st["comp"] = "off"
            elif gi == 41:
                st["comp"] = "left"
            elif gi == 42:
                st["comp"] = "right"
            elif gi in (0, 1, 2, 3, 33):
                st["motion"] = gi
            elif gi == 80:
                st["motion"] = None
        if st["units"] is None and (vals.keys() & {"X", "Z", "I", "K", "F"}):
            res.problems.append(f"line {ln}: dimension before any G20/G21; assumed mm")
            st["units"] = "mm"
        k = MM if st["units"] == "in" else 1.0
        if "F" in vals:
            st["f"] = vals["F"] * (1.0 if st["feed_mode"] == "inverse" else k)
        if "S" in vals:
            st["s"] = vals["S"]
        if "T" in vals:
            st["pending"] = int(vals["T"])
        for mcode in ms:
            if mcode not in _SUPPORTED_M:
                res.problems.append(f"line {ln}: unsupported M{mcode}")
            elif mcode == 6:
                if st["pending"] is None:
                    res.problems.append(f"line {ln}: M6 without a T word")
                else:
                    st["tool"] = st["pending"]
                    res.tools_called.append(st["tool"])
                    res.moves.append(ReplayMove(ln, "tool_change", pos, pos, tool=st["tool"],
                                                comp=st["comp"]))
            elif mcode in (0, 1):
                res.moves.append(ReplayMove(ln, "stop", pos, pos, tool=st["tool"], comp=st["comp"]))
            elif mcode in (3, 4):
                st["spindle"] = True
            elif mcode == 5:
                st["spindle"] = False
        tool = (tools or {}).get(st["tool"]) if tools else None

        if 4 in [int(g) for g in gs if abs(g - round(g)) < 1e-9]:
            res.moves.append(ReplayMove(ln, "dwell", pos, pos, feed=vals.get("P"), tool=st["tool"],
                                        comp=st["comp"]))
            continue
        for g in gs:
            if abs(g - 98) < 1e-9:
                st["retract"] = 98
            elif abs(g - 99) < 1e-9:
                st["retract"] = 99
        cycle = next((int(g) for g in gs if int(g) in (73, 76, 81, 82, 83)), None)
        if cycle is not None:
            end = pos
            z_end = None
            if "Z" in vals:
                z = vals["Z"] * k
                z_end = z if st["abs"] or pos is None else pos[0] + z
            if cycle == 76:
                # LinuxCNC 2.9.10 finishes G76 with a traverse to (start X, Z end)
                if z_end is not None and pos is not None:
                    end = (z_end, pos[1])
            else:
                if st["plane"] != 17:
                    res.problems.append(f"line {ln}: G{cycle} in G{st['plane']} drills along the wrong axis")
                # drilling ends at the R plane (G99) or max(initial Z, R) (G98)
                if "R" in vals and pos is not None:
                    r_plane = vals["R"] * k if st["abs"] else pos[0] + vals["R"] * k
                    z_ret = r_plane if st.get("retract", 98) == 99 else max(pos[0], r_plane)
                    end = (z_ret, pos[1])
            rm = ReplayMove(ln, "cycle", pos, end, tool=st["tool"], comp=st["comp"], feed=st["f"])
            rm.cycle = f"G{cycle}"
            res.moves.append(rm)
            res.notes.append(f"line {ln}: G{cycle} recorded as one cycle move, detail not expanded "
                             "(limited coverage)")
            pos = end
            continue

        if not (vals.keys() & {"X", "Z"}):
            continue
        if st["motion"] is None:
            res.problems.append(f"line {ln}: coordinates with no active motion mode")
            continue
        start = pos
        xs = vals.get("X")
        zs = vals.get("Z")
        if st["abs"]:
            r = (xs * k / (2.0 if st["dia"] else 1.0)) if xs is not None else (start[1] if start else None)
            z = zs * k if zs is not None else (start[0] if start else None)
        else:
            if start is None:
                res.problems.append(f"line {ln}: incremental move with unknown start")
                continue
            r = start[1] + ((xs * k / (2.0 if st["dia"] else 1.0)) if xs is not None else 0.0)
            z = start[0] + (zs * k if zs is not None else 0.0)
        if r is None or z is None:
            res.problems.append(f"line {ln}: first move must give both X and Z")
            pos = (z if z is not None else 0.0, r if r is not None else 0.0)
            continue
        end = (z, r)
        mo = st["motion"]
        center = None
        kind = {0: "rapid", 1: "feed", 2: "arc_cw", 3: "arc_ccw", 33: "thread"}[mo]
        feed = None if mo == 0 else st["f"]
        if mo in (1, 2, 3) and st["f"] is None:
            res.problems.append(f"line {ln}: feed move with no F")
        if mo == 33:
            if "K" not in vals:
                res.problems.append(f"line {ln}: G33 without K")
            feed = vals.get("K", 0.0) * k
        if mo in (2, 3):
            if start is None:
                res.problems.append(f"line {ln}: arc with unknown start")
                pos = end
                continue
            if "R" in vals:
                center = _center_from_r(start, end, vals["R"] * k, mo == 3)
                if center is None:
                    res.problems.append(f"line {ln}: arc radius too small for its chord")
            else:
                ii = vals.get("I", 0.0) * k      # radial, never doubled
                kk = vals.get("K", 0.0) * k
                center = (start[0] + kk, start[1] + ii)
                r0 = math.hypot(start[0] - center[0], start[1] - center[1])
                r1 = math.hypot(end[0] - center[0], end[1] - center[1])
                if abs(r0 - r1) > 0.002 * max(1.0, k):
                    res.problems.append(f"line {ln}: arc end radius differs from start by "
                                        f"{abs(r0 - r1):.4f} mm")
        rm = ReplayMove(ln, kind, start, end, center=center, feed=feed, tool=st["tool"],
                        comp=st["comp"])
        if mo in (1, 2, 3, 33) and not st["spindle"] and st["feed_mode"] == "per_rev":
            res.problems.append(f"line {ln}: feed per revolution with the spindle off")
        if tools is not None:
            if pend is not None:
                nxt = _tangent(rm, at_end=False) if st["comp"] == pend.comp else None
                pend.nose_end = _junction(pend, nxt, tool)
                pend = None
            if st["comp"] == "off":
                rm.nose_end = _nose(end, tool, "off", None)
                entry = None
            else:
                if entry is not None:
                    # LinuxCNC ends the lead move offset to the start of the next segment
                    entry.nose_end = _nose(entry.end, tool, entry.comp, _tangent(rm, at_end=False))
                    entry = None
                comp_was_off = not res.motions() or res.motions()[-1].comp == "off"
                if comp_was_off:
                    entry = rm
                else:
                    pend = rm
        res.moves.append(rm)
        pos = end
    if pend is not None and tools is not None:
        pend.nose_end = _junction(pend, None, (tools or {}).get(pend.tool))
    if seen_percent == 1:
        res.problems.append("program has an opening % but no closing %")
    if not res.units_seen:
        res.problems.append("program never states G20 or G21")
    return res


def _junction(m: ReplayMove, nxt, tool):
    """Nose centre at the end of compensated move ``m`` given the start
    direction of the following compensated segment (None: no follower).
    Inside corners stop where the two offsets meet; outside corners leave the
    nose at this segment's own offset end (the controller then rounds)."""
    t1 = _tangent(m, at_end=True)
    p1 = _nose(m.end, tool, m.comp, t1)
    if nxt is None or p1 is None:
        return p1
    p2 = _nose(m.end, tool, m.comp, nxt)
    if p2 is None or math.hypot(p1[0] - p2[0], p1[1] - p2[1]) < 1e-9:
        return p1
    a = math.hypot(*t1)
    b = math.hypot(*nxt)
    if a < 1e-12 or b < 1e-12:
        return p1
    u1 = (t1[0] / a, t1[1] / a)
    u2 = (nxt[0] / b, nxt[1] / b)
    den = u1[0] * u2[1] - u1[1] * u2[0]
    if abs(den) < 1e-12:
        return p1
    wz, wr = p2[0] - p1[0], p2[1] - p1[1]
    t = (wz * u2[1] - wr * u2[0]) / den
    if t < 0:      # the offsets cross before this segment's end: inside corner
        return (p1[0] + u1[0] * t, p1[1] + u1[1] * t)
    return p1


def _tangent(m: ReplayMove, at_end: bool):
    if m.kind in ("arc_cw", "arc_ccw") and m.center is not None:
        p = m.end if at_end else m.start
        rz, rr = p[0] - m.center[0], p[1] - m.center[1]
        return (-rr, rz) if m.kind == "arc_ccw" else (rr, -rz)
    if m.start is None:
        return None
    return (m.end[0] - m.start[0], m.end[1] - m.start[1])


def _center_from_r(a, b, R, ccw):
    dz, dr = b[0] - a[0], b[1] - a[1]
    c = math.hypot(dz, dr)
    if c < 1e-12 or c > 2 * abs(R) + 1e-9:
        return None
    h = math.sqrt(max(0.0, R * R - (c / 2) ** 2))
    mz, mr = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    uz, ur = dz / c, dr / c
    lz, lr = -ur, uz
    # small arc: centre to the left of the chord for CCW (R > 0); R < 0 picks the large arc
    s = 1.0 if ccw else -1.0
    if R < 0:
        s = -s
    return (mz + s * lz * h, mr + s * lr * h)
