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
    p = sub.add_parser("run", help="prepare + capture + evaluate")
    common(p)
    p.add_argument("--only", nargs="+", choices=kit.CAPS)
    p.add_argument("--fixture", nargs="+", help="only these fixture ids")
    p.add_argument("--reviewer", default="")
    p = sub.add_parser("list", help="list fixture ids")
    p.add_argument("--only", nargs="+", choices=kit.CAPS)
    a = ap.parse_args(argv)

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
        rep = kit.evaluate(a.run_dir, a.reviewer)
        for cap, s in rep["summary"].items():
            print(f"{cap.upper():4} positive {s['positive']:>7}  negatives detected {s['negative_detected']:>5}"
                  f"  errors {s['errors']}  -> {'VERIFIED record' if s['verified'] else 'no record'}")
        print(f"report: {a.run_dir / 'report.md'}")
        return 0 if all(s["verified"] for s in rep["summary"].values()) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
