"""Command line front end (headless). ``convlathe --help``."""

from __future__ import annotations

import argparse
import json
import sys

from .model import io
from .plan.job_planner import plan_job
from .profiles import get_profile


def _post(job, plan, units=None):
    try:
        from .post.linuxcnc import post
    except ImportError:
        sys.exit("the LinuxCNC post is not available in this build yet")
    return post(plan, job, get_profile(job.machine), units)


def cmd_plan(a):
    job = io.load(a.job)
    plan = plan_job(job)
    for f in plan.findings:
        print(f"[{f.severity.value:11}] {f.code}: {f.message}")
    print(f"{len(plan.moves)} moves, {plan.tool_changes} tool changes, {len(plan.ops)} operations planned")
    return 1 if any(f.severity.value == "refuse" for f in plan.findings) else 0


def cmd_post(a):
    """R1: the CLI obeys the same output decision as the GUI. Blocked output
    (plan or post refusal, unacknowledged finding) is never written as the
    normal program; ``--draft`` writes the labelled text to ``<name>.draft.ngc``."""
    from .output import OutputRefused, WriteFailed, decide, write_ngc
    from .replay.cycles import check_native_cycles
    from .validation.findings import blocking
    job = io.load(a.job)
    profile = get_profile(job.machine)
    plan = plan_job(job, profile)
    findings = list(plan.findings)
    res = None
    if not blocking(findings, set(job.acknowledged)) or a.draft:
        res = _post(job, plan, a.units)
        from .plan.entry import check_posted          # R3: entries re-measured on the posted moves
        findings += list(res.findings) + check_native_cycles(plan, res) + check_posted(plan, job, profile, res)[0]
    d = decide(job, profile, a.units, plan=plan, findings=findings, post=res)
    for f in findings:
        if f not in d.reasons:
            print(f"[{f.severity.value:11}] {f.code}: {f.message}")
    for f in d.reasons:
        print(f"BLOCKED {f.code}: {f.message}", file=sys.stderr)
    out = a.output or a.job.rsplit(".", 1)[0] + ".ngc"
    try:
        if d.can_write:
            d = write_ngc(d, res.text, out, job=job, profile=profile, units=a.units)
            print(f"wrote {out} ({res.units.value}, sha256 {res.digest[:12]})")
            return 0
        print(f"not written: {d.summary()}", file=sys.stderr)
        if a.draft and res is not None:
            from .output import draft_path
            write_ngc(d, res.text, out, draft=True)
            print(f"wrote draft {draft_path(out)} (review only, not for machining)")
    except (OutputRefused, WriteFailed) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 2


def cmd_journal(a):
    """Quick Turning from the command line: the same creator as the desktop
    Quick Turning bar (api.quick_turning), so both make ONE OD/ID Profile."""
    from .api import new_job, quick_turning
    job = new_job(a.units, a.name)
    k = 25.4 if a.units == "in" else 1.0
    try:
        ids = quick_turning(job, a.d * k, a.z_front * k, a.z_back * k,
                            a.stock * k if a.stock else None, side=a.side, stages=a.stages,
                            rough_tool=a.rough_tool, finish_tool=a.finish_tool,
                            direction=a.direction, name_units=a.units)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    io.save(job, a.output)
    print(f"wrote {a.output}")
    for tid in ids["new_tools"]:
        print(f"T{job.tool(tid).number} was added as an assumed template: check it before machining")
    return 0


def cmd_sheet(a):
    try:
        from .review.setup_sheet import setup_sheet_html
    except ImportError:
        sys.exit("setup sheets are not available in this build yet")
    job = io.load(a.job)
    html = setup_sheet_html(job, get_profile(job.machine), plan_job(job))
    out = a.output or a.job.rsplit(".", 1)[0] + "-setup.html"
    open(out, "w", encoding="utf-8").write(html)
    print(f"wrote {out}")
    return 0


def cmd_doctor(a):
    from . import environment as env
    inv = env.inventory()
    bad = env.problems(inv, need_gui=not a.headless)
    if a.json:
        print(json.dumps({"inventory": inv, "problems": bad, "notes": env.notes(inv)}, indent=2))
    else:
        print(env.format_inventory(inv))
        for n in env.notes(inv):
            print(f"note: {n}")
        for b in bad:
            print(f"PROBLEM: {b}")
        print("ok" if not bad else f"{len(bad)} problem(s)")
    return 1 if bad else 0

def cmd_native(a):
    """Replay through LinuxCNC's own interpreter (rs274) and compare."""
    from .replay.native import check_job
    rc = 0
    for path in a.jobs:
        job = io.load(path)
        if a.native_cycles:
            for op in job.operations:
                if op.type in ("thread", "drill"):
                    op.params["native"] = True
                    op.params.pop("chip_break", None)
        rep = check_job(job, units=a.units, rs274=a.rs274, ini=a.ini)
        s = rep.summary()
        if not rep.native.available:
            print(f"{path}: {'; '.join(rep.native.problems)}", file=sys.stderr)
            return 3
        p, o = s["plan_vs_native"], s["ours_vs_native"]
        print(f"{'OK  ' if rep.ok else 'FAIL'} {path} [{s['units']}]: {s['native_motions']} native moves; "
              f"plan {p['checked']} checked, {len(p['mismatches'])} mismatches, max {p['max_error_mm']:.4f} mm; "
              f"our replay {o['lines']} lines, {len(o['diffs'])} diffs")
        for prob in s["problems"]:
            print(f"     problem: {prob}")
        for m in p["mismatches"][:a.show]:
            print(f"     plan line {m['line']} {m['move_id']}: planned {m['planned']} native {m['replayed']}")
        for d in o["diffs"][:a.show]:
            print(f"     replay line {d['line']} {d['what']}: ours {d['ours']} native {d['native']}")
        if a.json:
            import os
            out = a.json if len(a.jobs) == 1 else os.path.join(a.json, os.path.basename(path).rsplit(".", 1)[0] + ".native.json")
            if len(a.jobs) > 1:
                os.makedirs(a.json, exist_ok=True)
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(s, fh, indent=1, default=str)
        rc = rc or (0 if rep.ok else 1)
    print("(simulator replay: not qualification evidence)")
    return rc


def main(argv=None):
    from . import __version__
    ap = argparse.ArgumentParser(prog="convlathe", description="Conversational Lathe (headless)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="plan a job and list findings")
    p.add_argument("job")
    p.set_defaults(fn=cmd_plan)
    p = sub.add_parser("post", help="plan and generate NGC")
    p.add_argument("job")
    p.add_argument("-o", "--output")
    p.add_argument("--units", choices=["mm", "in"])
    p.add_argument("--draft", action="store_true", help="when output is blocked, write the labelled draft to <name>.draft.ngc (review only)")
    p.set_defaults(fn=cmd_post)
    p = sub.add_parser("journal", help="Quick Turning job (one OD/ID Profile) from Ø, Z front, Z back")
    p.add_argument("d", type=float)
    p.add_argument("z_front", type=float)
    p.add_argument("z_back", type=float)
    p.add_argument("--stock", type=float)
    p.add_argument("--units", default="mm", choices=["mm", "in"])
    p.add_argument("--side", default="od", choices=["od", "id"])
    p.add_argument("--stages", default="both", choices=["both", "rough", "finish"])
    p.add_argument("--rough-tool", type=int, help="default: first turning/boring tool, else T1")
    p.add_argument("--finish-tool", type=int, help="default: the rough tool")
    p.add_argument("--direction", default="z", choices=["z", "x"], help="roughing layers")
    p.add_argument("--name", default="Journal")
    p.add_argument("-o", "--output", default="journal.json")
    p.set_defaults(fn=cmd_journal)
    p = sub.add_parser("sheet", help="print a setup sheet (HTML)")
    p.add_argument("job")
    p.add_argument("-o", "--output")
    p.set_defaults(fn=cmd_sheet)
    p = sub.add_parser("doctor", help="check this install and print runtime versions")
    p.add_argument("--json", action="store_true", help="machine-readable output for evidence records")
    p.add_argument("--headless", action="store_true", help="do not require PyQt5")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("native", help="replay posted NGC through LinuxCNC's rs274 and compare")
    p.add_argument("jobs", nargs="+")
    p.add_argument("--units", choices=["mm", "in"])
    p.add_argument("--native-cycles", action="store_true", help="request native G76/G8x for threads and drilling")
    p.add_argument("--rs274", help="rs274 binary (default: $CONVLATHE_RS274, then PATH)")
    p.add_argument("--ini", help="controller INI to use instead of the generated lathe INI")
    p.add_argument("--json", help="write the summary here (a folder when several jobs)")
    p.add_argument("--show", type=int, default=5, help="differences to print per job")
    p.set_defaults(fn=cmd_native)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
