"""``python3 -m convlathe.qualify {prepare,capture,evaluate,run} RUN_DIR``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import kit


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m convlathe.qualify",
                                 description="Capture native rs274 traces for G76/G81/G83/G73 "
                                             "and write qualification evidence records.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, cap=True):
        p.add_argument("run_dir", type=Path)
        if cap:
            p.add_argument("--rs274", help="rs274 executable (default: from PATH)")
            g = p.add_mutually_exclusive_group()
            g.add_argument("--ini", type=Path, help=f"machine INI (default: {kit.DEFAULT_INI} if present)")
            g.add_argument("--no-ini", action="store_true", help="trace without an INI file")

    p = sub.add_parser("prepare", help="plan and post every fixture")
    p.add_argument("run_dir", type=Path)
    p.add_argument("--only", nargs="+", choices=kit.CAPS)
    p.add_argument("--fixture", nargs="+", help="only these fixture ids")
    p = sub.add_parser("capture", help="run each fixture through rs274")
    common(p)
    p = sub.add_parser("evaluate", help="compare traces with the plans, write evidence")
    p.add_argument("run_dir", type=Path)
    p.add_argument("--reviewer", default="")
    p.add_argument("--controller-build", help="profile controller_build label (default: LinuxCNC <version>)")
    p = sub.add_parser("promote", help="promote a verified record to qualified (explicit acceptance)")
    p.add_argument("record", type=Path, help="evidence/<cap>-<g7|g8>.json from a run")
    p.add_argument("--reviewer", required=True)
    p.add_argument("--accept-scope", action="store_true", help="I accept the listed combinations")
    p.add_argument("--accept-limitations", action="store_true", help="I accept the listed limitations")
    p.add_argument("-o", "--output", type=Path, help="default: <record>.qualified.json beside it")
    p = sub.add_parser("run", help="prepare + capture + evaluate")
    common(p)
    p.add_argument("--only", nargs="+", choices=kit.CAPS)
    p.add_argument("--fixture", nargs="+", help="only these fixture ids")
    p.add_argument("--reviewer", default="")
    p.add_argument("--controller-build", help="profile controller_build label (default: LinuxCNC <version>)")
    p = sub.add_parser("list", help="list fixture ids")
    p.add_argument("--only", nargs="+", choices=kit.CAPS)
    a = ap.parse_args(argv)

    if a.cmd == "promote":
        return _promote(a)
    if a.cmd == "list":
        from .fixtures import all_fixtures
        for f in all_fixtures():
            if not a.only or f.capability in a.only:
                print(f.id + (f"   (negative: {f.note})" if f.negative else ""))
        return 0
    if a.cmd in ("prepare", "run"):
        man = kit.prepare(a.run_dir, a.only, a.fixture)
        print(f"prepared {len(man['fixtures'])} fixtures in {a.run_dir}")
    if a.cmd in ("capture", "run"):
        man = kit.capture(a.run_dir, a.rs274, a.ini, a.no_ini)
        bad = [r for r in man["capture"]["results"] if r["returncode"] not in (0,)]
        cb = man["capture"]["controller_build"]
        print(f"captured {len(man['capture']['results'])} traces with {cb['rs274']} "
              f"({cb.get('linuxcnc_version') or cb.get('dpkg_linuxcnc') or 'version unknown'})"
              + (f"; {len(bad)} exited non-zero" if bad else ""))
    if a.cmd in ("evaluate", "run"):
        rep = kit.evaluate(a.run_dir, a.reviewer, controller_build=a.controller_build)
        for cap, s in rep["summary"].items():
            print(f"{cap.upper():7} positive {s['positive']:>7}  negatives detected {s['negative_detected']:>5}"
                  f"  errors {s['errors']}  -> {'VERIFIED record' if s['verified'] else 'no record'}")
        print(f"report: {a.run_dir / 'report.md'}")
        return 0 if all(s["verified"] for s in rep["summary"].values()) else 1
    return 0


def _promote(a) -> int:
    import json
    from .. import qualification as Q
    rec = json.loads(a.record.read_text(encoding="utf-8"))
    pv = rec.get("profile_variant") or {}
    prof = kit.variant_profile(bool(pv.get("diameter_mode", True)), pv.get("controller_build", ""))
    print(f"Capability {rec.get('capability')} on {pv}")
    print("Scope (exact tested combinations):")
    for c in (rec.get("scope") or {}).get("combinations", []):
        print("  ", c)
    print("Limitations:")
    for x in rec.get("limitations") or []:
        print("  -", x)
    try:
        new = Q.promote(rec, prof, a.reviewer, a.accept_scope, a.accept_limitations)
    except ValueError as exc:
        print(f"NOT PROMOTED: {exc}", file=sys.stderr)
        return 2
    out = a.output or a.record.with_suffix(".qualified.json")
    out.write_text(json.dumps(new, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out} (the verified record is unchanged)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
