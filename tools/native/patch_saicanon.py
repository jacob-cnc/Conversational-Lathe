"""Make LinuxCNC's standalone rs274 (src/emc/sai/saicanon.cc) report the
source line of every motion call.

The stock SAI printer labels each canonical call with the N word of the
line the interpreter is *reading*. Under cutter compensation the
interpreter queues a move until it reads the next one, so the label then
names the wrong line. The canonical motion calls already receive the true
source line (``line_number``); this patch prints it as ``#LINE n`` on its
own line just before the call. Nothing in the interpreter changes.

Usage: python3 patch_saicanon.py <linuxcnc>/src/emc/sai/saicanon.cc
Idempotent.
"""

import re
import sys

FUNCS = ("STRAIGHT_TRAVERSE", "STRAIGHT_FEED", "ARC_FEED", "STRAIGHT_PROBE", "RIGID_TAP")
MARK = "/* convlathe: #LINE */"


def main(path):
    src = open(path, encoding="utf-8").read()
    if MARK in src:
        print("already patched")
        return 0
    n = 0
    for f in FUNCS:
        pat = re.compile(r"(void %s\s*\(\s*int line_number,[^{]*\{)" % f)
        src, k = pat.subn(r'\1\n  fprintf(_outfile ? _outfile : stdout, "#LINE %d\\n", line_number); ' + MARK, src, count=1)
        n += k
    if n != len(FUNCS):
        print(f"patched {n} of {len(FUNCS)} functions; saicanon.cc layout changed", file=sys.stderr)
        return 1
    open(path, "w", encoding="utf-8").write(src)
    print(f"patched {n} functions")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
