#!/usr/bin/env python3
"""Computational accuracy study (N6, docs/build/contracts.md#computational-accuracy).

    python3 tools/precision_study.py [--base PATH] [--json out.json] [--quick]

Runs every case against the analytic reference in
tests/material/accuracy_ref.py with this checkout's convlathe and, with
``--base``, with another checkout (e.g. a worktree of the integration branch
before N6) for comparison. Each case runs in its own process per checkout.
Prints a Markdown report (the tables in docs/build/precision-study.md).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
import tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REF_DIR = os.path.join(ROOT, "tests", "material")

LIMIT_UM = 1.0


# ---------------------------------------------------------------------------
# cases (run inside a child process with sys.path set to one checkout)
# ---------------------------------------------------------------------------

def _geometry_cases(quick: bool):
    from accuracy_ref import Prim
    cases = []
    # thin ribs between two plunges, several grid alignments (nominal dz .05)
    for w in (0.013, 0.003):
        for j in range(0 if not quick else 3, 7 if not quick else 4):
            c = -5.0 + j * 0.05 / 7
            R = 0.2
            za, zb = c - w / 2 - R, c + w / 2 + R
            path = [Prim("line", (za, 12.0), (za, 8.0)), Prim("line", (zb, 12.0), (zb, 8.0))]
            cases.append(dict(name=f"rib {w * 1000:.0f} um, offset {j}/7 col", group="thin",
                              blank=(-10, 0, 0, 10), R=R, path=path, window=(c - 0.6, c + 0.6),
                              probe=(c, 9.0)))
    # shallow and steep tapers (one pass, nose .4)
    for slope in (0.001, 0.01, 0.1, 1.0, 5.0):
        L = 20.0 if slope < 1 else 3.0
        r0 = 9.5
        path = [Prim("line", (1.0, r0), (-L, r0 - slope * L))]
        cases.append(dict(name=f"taper slope {slope:g}", group="taper", blank=(-25, 0, 0, 10), R=0.4,
                          path=path, window=(-L - 1, 0.5)))
    # path arcs (convex and concave), with lines on both sides
    for rho in (0.5, 3.0, 25.0):
        for ccw in (False, True):
            p0 = (-2.0, 8.0)
            sw = math.pi / 2 if rho <= 5 else math.radians(15.0)
            if not ccw:          # centre above: fillet into a shoulder
                c = (p0[0], p0[1] + rho)
                ang = -math.pi / 2 - sw
            else:                # centre below: rounded corner
                c = (p0[0], p0[1] - rho)
                ang = math.pi / 2 + sw
            q = (c[0] + rho * math.cos(ang), c[1] + rho * math.sin(ang))
            path = [Prim("line", (1.0, 8.0), p0),
                    Prim("arc", p0, q, c=c, ccw=ccw),
                    Prim("line", q, (q[0] - 3.0, q[1]))]
            nm = "G2 fillet" if not ccw else "G3 round"
            cases.append(dict(name=f"arc R{rho:g} {nm}", group="arc", blank=(-40, 0, 0, 10), R=0.4,
                              path=path, window=(q[0] - 3.5, 0.5)))
    # roughing layers + finish over a chamfer, taper and fillet
    path = []
    for k in range(6):
        r = 9.4 - 0.5 * k
        path.append(Prim("line", (1.0, r), (-12.0, r)))
        path.append(Prim("line", (-12.0, r), (-12.0, r + 0.6)))
    fin = [Prim("line", (1.0, 5.4), (-0.6, 6.2)), Prim("line", (-0.6, 6.2), (-8.0, 6.05)),
           Prim("arc", (-8.0, 6.05), (-9.0, 7.05), c=(-8.0, 7.05), ccw=False),
           Prim("line", (-9.0, 7.05), (-12.0, 7.05))]
    cases.append(dict(name="roughing + finish (chamfer, taper, fillet)", group="profile",
                      blank=(-20, 0, 0, 10), R=0.4, path=path + fin, window=(-13, 0.5)))
    return cases


def run_geometry(quick: bool):
    sys.path.insert(0, REF_DIR)
    from accuracy_ref import Truth, hausdorff, moves_for, nose, section_for
    from convlathe.material.section import CellState
    out = []
    for cs in _geometry_cases(quick):
        tr = Truth(*cs["blank"], cs["R"], cs["path"])
        sec = section_for(tr)
        t = time.perf_counter()
        sec.apply(moves_for(cs["path"]), nose(cs["R"]))
        dt = time.perf_counter() - t
        rep = hausdorff(sec, tr, cs["window"], step=0.004)
        row = dict(name=cs["name"], group=cs["group"], worst_um=round(rep.worst * 1000, 3),
                   c2t_um=round(rep.worst_computed_to_true * 1000, 3),
                   t2c_um=round(rep.worst_true_to_computed * 1000, 3),
                   at=rep.at_computed if rep.worst_computed_to_true >= rep.worst_true_to_computed else rep.at_true,
                   columns=getattr(sec, "nf", sec.n), apply_ms=round(dt * 1000, 1))
        if "probe" in cs:
            row["rib_kept"] = sec.state(*cs["probe"]) is CellState.MATERIAL
        out.append(row)
    return out


def run_grazing():
    """First contact of a nose disk approaching (a) a straight boundary and
    (b) a chorded arc boundary, at shrinking angles, against the analytic
    contact distance."""
    sys.path.insert(0, REF_DIR)
    from accuracy_ref import Prim, Truth, moves_for, nose, section_for
    from convlathe.plan import entry
    R = 0.4
    out = []
    # (a) flat top surface r = 8 left by a pass at nose centre r = 8.4
    flat = [Prim("line", (1.0, 8.4), (-20.0, 8.4))]
    # (b) concave fillet: material outside radius rho + R around c, left by a G2 path arc
    c = (-10.0, 12.0)
    rho = 3.0
    arcp = [Prim("line", (1.0, 9.0), (-10.0, 9.0)),
            Prim("arc", (-10.0, 9.0), (-13.0, 12.0), c=c, ccw=False)]
    for label, path, surf, ro in (("straight boundary", flat, "flat", 8.4),
                                  ("chorded arc boundary", arcp, "arc", 9.2)):
        tr = Truth(-30, 0, 0, ro, R, path)
        sec = section_for(tr)
        sec.apply(moves_for(path), nose(R))
        comps = entry.cutting_components(nose(R))
        u = entry.uncertainty(sec)
        for deg in (90.0, 30.0, 10.0, 3.0, 1.0, 0.3):
            th = math.radians(deg)
            if surf == "flat":
                # start 0.5 mm above contact height, moving -Z and -X at angle th to the surface
                h = min(0.5, 10.0 * math.sin(th))
                start = (-2.0, 8.4 + h)
                d = (-math.cos(th), -math.sin(th))
                true = h / math.sin(th)
            else:
                # inside the fillet's removed region, heading toward the wall at angle th to its tangent
                # nose centre must stay at distance >= rho from c; start at distance rho - .5
                # the wall is the arc-swept circle where it lies inside the blank (225..270 deg)
                phi = math.radians(265.0)
                p = (c[0] + (rho - 0.2) * math.cos(phi), c[1] + (rho - 0.2) * math.sin(phi))
                tang = (math.sin(phi), -math.cos(phi))
                nrm = (math.cos(phi), math.sin(phi))
                d = (tang[0] * math.cos(th) + nrm[0] * math.sin(th), tang[1] * math.cos(th) + nrm[1] * math.sin(th))
                start = p
                # analytic: |p + t d - c| = rho
                bx, by = p[0] - c[0], p[1] - c[1]
                bb = bx * d[0] + by * d[1]
                cc = bx * bx + by * by - rho * rho
                true = -bb + math.sqrt(bb * bb - cc)
            L = true + 2.0
            pts = [start, (start[0] + d[0] * L, start[1] + d[1] * L)]
            hit = entry.first_contact(sec, comps, pts, limit=L)
            cc = getattr(entry, "conservative_contact", None)      # not before N6
            cons = cc(sec, comps, pts, L, u)[1] if cc else None
            meas = hit.distance if hit else None
            out.append(dict(surface=label, angle=deg, true=round(true, 6),
                            measured=None if meas is None else round(meas, 6),
                            err_um=None if meas is None else round((meas - true) * 1000, 3),
                            avail_um=None if meas is None else round((meas - u - true) * 1000, 3),
                            cons_um=None if cons is None else round((cons - true) * 1000, 3),
                            bound_um=round(u / math.sin(th) * 1000, 3)))
    return out


def run_long():
    """300 mm part: roughing in 1 mm layers over the full length with 12
    shoulders, then a finish with tapers and fillets. Time, memory, columns
    and boundary error over the whole part."""
    sys.path.insert(0, REF_DIR)
    from accuracy_ref import Prim, Truth, hausdorff, moves_for, nose, section_for
    R = 0.8
    path = []
    steps = [(-25.0 * k, 24.0 - 1.5 * k) for k in range(12)]
    for layer in range(6):
        r = 24.6 - 1.0 * layer
        path.append(Prim("line", (1.0, r), (-300.0, r)))
        path.append(Prim("line", (-300.0, r), (-300.0, r + 1.2)))
    prev = (1.0, 15.0)
    fin = []
    for z, r in steps:
        q = (z - 2.0, 14.0 + 0.05 * (z / -25.0))
        fin.append(Prim("line", prev, q))
        prev = q
    fin.append(Prim("line", prev, (-300.0, prev[1])))
    tr = Truth(-305, 0, 0, 25, R, path + fin)
    sec = section_for(tr)
    tracemalloc.start()
    t = time.perf_counter()
    sec.apply(moves_for(path + fin), nose(R))
    dt = time.perf_counter() - t
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    rep = hausdorff(sec, tr, (-305, 0.5), step=0.05)
    return dict(columns=getattr(sec, "nf", sec.n), apply_s=round(dt, 3), peak_mb=round(peak / 1e6, 2),
                worst_um=round(rep.worst * 1000, 3), points=rep.n_computed + rep.n_true)


def run_examples():
    """Every example job: planning + checks time, peak memory, outgoing
    columns, and the move list for decision comparison."""
    import glob
    from convlathe.model import io
    from convlathe.plan.job_planner import plan_job
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "examples", "*.json"))):
        name = os.path.basename(path)
        try:
            job = io.load(path)
        except Exception as exc:  # pragma: no cover - reported
            out[name] = dict(error=str(exc))
            continue
        tracemalloc.start()
        t = time.perf_counter()
        plan = plan_job(job)
        dt = time.perf_counter() - t
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        sec = plan.section
        moves = [(m.op_id, m.kind.value, None if m.end is None else [round(m.end[0], 6), round(m.end[1], 6)])
                 for m in plan.moves]
        out[name] = dict(time_s=round(dt, 2), peak_mb=round(peak / 1e6, 1),
                         columns=None if sec is None else getattr(sec, "nf", sec.n),
                         findings=sorted(f.code for f in plan.findings), moves=moves)
    return out


def child(what: str, quick: bool):
    fn = {"geometry": lambda: run_geometry(quick), "grazing": run_grazing, "long": run_long,
          "examples": run_examples}[what]
    print(json.dumps(fn()))


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

def _run(root: str, what: str, quick: bool):
    env = dict(os.environ, PYTHONPATH=root)
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", what] + (["--quick"] if quick else []),
                       cwd=root, env=env, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"{what} failed in {root}:\n{p.stderr[-3000:]}")
    return json.loads(p.stdout.strip().splitlines()[-1])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--child")
    ap.add_argument("--base")
    ap.add_argument("--json")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="geometry,grazing,long,examples")
    a = ap.parse_args(argv)
    if a.child:
        sys.path.insert(0, os.getcwd())
        return child(a.child, a.quick)
    res = {}
    for what in a.only.split(","):
        res[what] = {"new": _run(ROOT, what, a.quick)}
        if a.base:
            res[what]["base"] = _run(os.path.abspath(a.base), what, a.quick)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=1)
    print(report(res))


def report(res) -> str:
    L = []
    if "geometry" in res:
        g = res["geometry"]
        base = {r["name"]: r for r in g.get("base", [])}
        L.append("| case | worst error (um) | computed→true / true→computed | columns | apply (ms) | before N6 (um) |")
        L.append("|---|---|---|---|---|---|")
        for r in g["new"]:
            b = base.get(r["name"])
            extra = "" if "rib_kept" not in r else (" · rib kept" if r["rib_kept"] else " · **rib lost**")
            bt = "" if b is None else f"{b['worst_um']:g}" + ("" if "rib_kept" not in b else
                                                              (" · rib kept" if b["rib_kept"] else " · rib lost"))
            L.append(f"| {r['name']} | {r['worst_um']:g}{extra} | {r['c2t_um']:g} / {r['t2c_um']:g} | "
                     f"{r['columns']} | {r['apply_ms']:g} | {bt} |")
        L.append("")
    if "grazing" in res:
        g = res["grazing"]
        base = {(r["surface"], r["angle"]): r for r in g.get("base", [])}
        L.append("| surface | angle (deg) | analytic (mm) | measured error (um) | available − analytic (um) | "
                 "angle-aware bound − analytic (um) | u/sin θ (um) | before N6: measured error (um) |")
        L.append("|---|---|---|---|---|---|---|---|")
        for r in g["new"]:
            b = base.get((r["surface"], r["angle"]))
            L.append(f"| {r['surface']} | {r['angle']:g} | {r['true']:.4f} | {r['err_um']} | {r['avail_um']} | "
                     f"{r['cons_um']} | {r['bound_um']:g} | {'' if b is None else b['err_um']} |")
        L.append("")
    if "long" in res:
        n, b = res["long"]["new"], res["long"].get("base")
        L.append("| 300 mm part | worst error (um) | columns | apply (s) | peak memory (MB) |")
        L.append("|---|---|---|---|---|")
        L.append(f"| N6 | {n['worst_um']:g} | {n['columns']} | {n['apply_s']:g} | {n['peak_mb']:g} |")
        if b:
            L.append(f"| before N6 | {b['worst_um']:g} | {b['columns']} | {b['apply_s']:g} | {b['peak_mb']:g} |")
        L.append("")
    if "examples" in res:
        n, b = res["examples"]["new"], res["examples"].get("base", {})
        L.append("| example | plan + checks (s) | peak memory (MB) | columns | moves changed | findings changed |")
        L.append("|---|---|---|---|---|---|")
        for name, r in n.items():
            if "error" in r:
                L.append(f"| {name} | error: {r['error']} | | | | |")
                continue
            o = b.get(name)
            if o and "error" not in o:
                t = f"{r['time_s']:g} ({o['time_s']:g})"
                m = f"{r['peak_mb']:g} ({o['peak_mb']:g})"
                c = f"{r['columns']} ({o['columns']})"
                ch = _move_changes(o["moves"], r["moves"])
                fd = _finding_changes(o["findings"], r["findings"])
            else:
                t, m, c, ch, fd = f"{r['time_s']:g}", f"{r['peak_mb']:g}", f"{r['columns']}", "", ""
            L.append(f"| {name} | {t} | {m} | {c} | {ch} | {fd} |")
        L.append("")
        L.append("Values in brackets: before N6.")
    return "\n".join(L)


def _move_changes(old, new) -> str:
    if len(old) != len(new):
        ops = sorted({m[0] for m in new if m not in old} | {m[0] for m in old if m not in new}, key=str)
        return f"{len(new) - len(old):+d} moves ({', '.join(str(o) for o in ops)})"
    diff, worst = [], 0.0
    for a, b in zip(old, new):
        if a[0] != b[0] or a[1] != b[1]:
            diff.append(b[0])
            continue
        if (a[2] is None) != (b[2] is None):
            diff.append(b[0])
        elif a[2] is not None:
            d = max(abs(a[2][0] - b[2][0]), abs(a[2][1] - b[2][1]))
            if d > 1e-6:
                diff.append(b[0])
                worst = max(worst, d)
    if not diff:
        return "none"
    ops = sorted(set(str(d).split("#")[-1] if "#" in str(d) else "op" for d in diff))
    return f"{len(diff)}, up to {worst * 1000:.1f} um ({', '.join(ops)})"


def _finding_changes(old, new) -> str:
    from collections import Counter
    a, b = Counter(old), Counter(new)
    plus = b - a
    minus = a - b
    if not plus and not minus:
        return "none"
    parts = [f"+{k}×{v}" for k, v in sorted(plus.items())] + [f"−{k}×{v}" for k, v in sorted(minus.items())]
    return ", ".join(parts)


if __name__ == "__main__":
    main()
