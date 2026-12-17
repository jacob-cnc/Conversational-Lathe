# Native replay with LinuxCNC's rs274 (simulator)

Code: `convlathe/replay/native.py`, `convlathe native`, `tools/native/`.
Tests: `tests/post/test_native_replay.py` (example runs skip without rs274).

**Evidence status.** A simulator run shows how one interpreter build reads
the posted text. It is **not** qualification evidence: only traces from the
real target controller count (Jacob, PR 2). Every result carries that note,
and nothing here writes `qualification` records.

## What it does

1. Writes the posted NGC, a lathe INI and a tool table to a temp folder.
   * INI (`make_ini`): `RS274NGC_STARTUP_CODE = G7 G18`, `FEATURES = 30`,
     machine base units, `LATHE = 1`, the `[RS274NGC]` facts of
     `industry-cam.ini`. `--ini` uses the real controller INI instead; on
     all 8 examples it gives identical results.
   * Tool table (`make_tool_table`): the job's tools through
     `tools.tooltable.entry_from_project_tool` (zero offsets, D = 2 × nose
     radius, Q from the same mapping the post uses).
2. Runs `rs274 -g -i lathe.ini -t tool.tbl program.ngc`, which drives the
   real rs274ngc interpreter (G7, G41/G42, G76, G8x expansion, errors) and
   prints the canonical machine calls.
3. Reads the calls back into a `ReplayResult` in (z, r) mm. Canonical
   positions are the controlled point in program coordinates, after the
   interpreter's compensation and cycle expansion; tool length offsets are
   not in them. So the nose centre is `end − nose_radius · tip_dir` for
   every move, compensated or not (compensated arc centres come out
   concentric with the programmed ones, which confirms it).
4. Compares:
   * `compare_plan(plan, post, native)`: every native motion on a line,
     in order, against the plan's motion moves the `line_map` puts there,
     or the `CYCLE.expand` sub-moves for a native G76/G8x line. Planned
     motion with no native motion is a mismatch too (an interpreter stop).
   * `compare_replays(ours, native)`: our replay against the native one,
     line by line (kind, comp side, end or nose centre, arc centre, cycle
     end).

`check_job(job, units=None, rs274=None, ini=None)` does all of it.
CLI: `python3 -m convlathe native examples/*.json [--native-cycles]
[--units in] [--ini industry-cam.ini] [--json out/]`; exit 1 on any
difference, 3 when no rs274 is found.

## Line numbers: the `#LINE` patch

The stock SAI printer labels each call with the N word of the line being
*read*. Under G41/G42 the interpreter queues a move until it has read the
next one, so the label names the wrong line. The canonical motion calls
already receive the true source line; `tools/native/patch_saicanon.py`
makes `saicanon.cc` print it (`#LINE n`) before each motion call. The
interpreter itself is unchanged. With an unpatched rs274 (for example a
packaged `/usr/bin/rs274`) the result falls back to N labels and says so
in `notes`; compensated lines will then be misattributed.

## Building rs274

`tools/native/build_rs274.sh [prefix] [tag]` (default
`~/.cache/convlathe/linuxcnc`, `v2.9.10`): shallow clone, patch, minimal
`configure --with-realtime=uspace` without GTK, modbus or libusb, and
`make ../bin/rs274`. About 30 s on 4 cores after the apt packages. It
pins configure to the distribution Python that boost-python was built for.
Then `export CONVLATHE_RS274=<prefix>/bin/rs274`.

## Results, 17 December 2026 (LinuxCNC 2.9.10 source build, Ubuntu 24.04)

All 8 examples, three variants (default explicit output; native G76/G83
requested in mm; the same in inch): **24 of 24 clean**, plan vs native and
our replay vs native.

| Check | Result |
|---|---|
| Plan vs native, explicit output | 1,125 motions, max 0.0003 mm (mm) / 0.0029 mm (inch, 4-decimal output) |
| G41/G42 finish (bead-contour, bead-recess) | Native inserts the same convex corner arcs the plan has; nose centres match |
| Native G76 (two-start, 2 starts, mm and inch) | 122 sub-moves per unit system (two G76 lines) match `Move.expand` move for move |
| Native G83 (sleeve-solid) | Pecks, retracts and 0.010 in rapid delta match; the interpreter adds one zero-length traverse to R (ignored) |
| Negative cases | G42→G41, G2→G3 and an illegal Q word are all caught (13, 3 mismatches; interpreter error at the right line) |

**Fixed on the way:** our own replay modelled the G41/G42 lead-in as
ending offset to the *next* segment. LinuxCNC 2.9.10
(`convert_straight_comp1`) ends it perpendicular to its *own* direction,
then rounds the corner on the next line. Our replay was 0.31 mm off at the
lead-in end of the bead examples (the plan was already right; the old
compare hid it by also accepting the next arc's end). `replay/interp.py`
now treats the lead-in like any compensated move.
