"""Stand-in for LinuxCNC's ``rs274`` in tests (LinuxCNC is not installed in CI).

Same command line and the same canon print format as src/emc/sai, but the
motion comes from this repo's own native models, so it only proves the kit's
plumbing, never native behaviour. ``FAKE_RS274_BUG`` injects a deviation:
``g76_full_z`` sends every G76 pass to the final Z (the pre-2f1eb46 model).
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from convlathe.replay.cycles import drill_points  # noqa: E402
from convlathe.threads.g76 import g76_motion  # noqa: E402

W = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")


def main(argv):
    args = [a for a in argv if not a.startswith("-")]
    skip = {"-t", "-v", "-i", "-p", "-n", "-l"}
    pos, i = [], 0
    while i < len(argv):
        if argv[i] in skip:
            i += 2
            continue
        if not argv[i].startswith("-"):
            pos.append(argv[i])
        i += 1
    src, dst = pos[0], pos[1]
    out = open(dst, "w")
    seq = [1]
    bug = os.environ.get("FAKE_RS274_BUG", "")
    st = {"units": "mm", "dm": False, "x": 0.0, "z": 0.0, "mode": "G0", "n": None}

    def pr(text):
        n = st["n"]
        tag = f"N{n}" + " " * max(0, 6 - len(str(n))) if n is not None else "N..... "
        out.write(f"{seq[0]:5d} {tag}{text}\n")
        seq[0] += 1

    def mv(kind, x, z, k_sync=1.0):
        name = "STRAIGHT_TRAVERSE" if kind == "rapid" else "STRAIGHT_FEED"
        if kind == "thread":
            pr(f"START_SPEED_FEED_SYNC({k_sync:f},0)")
        pr(f"{name}({x:.4f}, 0.0000, {z:.4f}, 0.0000, 0.0000, 0.0000)")
        if kind == "thread":
            pr("STOP_SPEED_FEED_SYNCH()")
        st["x"], st["z"] = x, z

    for raw in open(src).read().split("\n"):
        code = re.sub(r"\(.*?\)", "", raw.split(";")[0]).upper().strip()
        if not code or code.startswith("%"):
            continue
        m = re.match(r"N(\d+)\s*", code)
        st["n"] = int(m.group(1)) if m else None
        code = code[m.end():] if m else code
        gs = re.findall(r"G\s*(\d+(?:\.\d+)?)", code)
        words = {a: float(b) for a, b in W.findall(re.sub(r"G\s*\d+(?:\.\d+)?", "", code))}
        k = 25.4 if st["units"] == "in" else 1.0
        if "T" in words:
            pr(f"SELECT_TOOL({int(words['T'])})")
            st["sel"] = int(words["T"])
        if re.search(r"\bM0*6\b", code) and st.get("sel") is not None:
            pr(f"CHANGE_TOOL({st['sel']})")
        for g in gs:
            if g == "20":
                st["units"] = "in"
                pr("USE_LENGTH_UNITS(CANON_UNITS_INCHES)")
            elif g == "21":
                st["units"] = "mm"
                pr("USE_LENGTH_UNITS(CANON_UNITS_MM)")
            elif g == "7":
                st["dm"] = True
            elif g == "8":
                st["dm"] = False
            elif g in ("0", "1", "33"):
                st["mode"] = "G" + g
        k = 25.4 if st["units"] == "in" else 1.0
        half = 0.5 if st["dm"] else 1.0
        cyc = next((g for g in gs if g in ("76", "81", "83", "73")), None)
        if cyc == "76":
            to_mm = k
            steps = g76_motion((st["z"] * to_mm, st["x"] * to_mm), words["Z"] * to_mm,
                               words["I"] * half, words["J"] * half,
                               words["K"] * half, words.get("Q", 0.0), words.get("R", 1.0),
                               int(words.get("H", 0)), unit=to_mm)
            for kind, z, r in steps:
                if bug == "g76_full_z" and kind == "thread":
                    z = words["Z"] * to_mm
                mv(kind, r / k, z / k)
        elif cyc in ("81", "83", "73"):
            r_ = words["R"]
            x = words.get("X", st["x"] / half) * half if "X" in words else st["x"]
            if st["z"] < r_:
                mv("rapid", st["x"], r_)
            mv("rapid", x, st["z"])
            mv("rapid", x, r_)
            for kind, z in drill_points("G" + cyc, r_ * k, words["Z"] * k, words.get("Q", 0.0) * k, 0.254):
                mv(kind, x, z / k)
        elif ("X" in words or "Z" in words) and st["mode"] in ("G0", "G1", "G33"):
            x = words["X"] * half if "X" in words else st["x"]
            z = words.get("Z", st["z"])
            mv({"G0": "rapid", "G1": "feed", "G33": "thread"}[st["mode"]], x, z, words.get("K", 1.0))
    out.close()
    print("executing", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
