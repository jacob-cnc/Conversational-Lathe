# Native trace capture for qualification (G76, G81, G83, G73)

This kit produces the target-specific evidence that
[qualification.md](qualification.md) asks for. It runs every fixture program
through the **standalone interpreter of the installed LinuxCNC** (`rs274`),
compares each cycle's canonical motion with the planned expansion, and writes
`verified` evidence records. It never moves the machine: LinuxCNC does not
need to be running, and nothing talks to the Mesa card.

Code: `convlathe/qualify/` · tests: `tests/qualify/` (a stand-in `rs274`, so
CI proves the plumbing only).

## What it proves, and what it does not

| Proves | Does not prove |
|---|---|
| The 2.9.x interpreter on this build turns each posted G76/G81/G83/G73 into exactly the moves the plan predicts (every pass entry, cutting end, exit, link and final return; every peck and retract) | Trajectory planning, spindle synchronisation, following error or timing (that needs separately authorised machine evidence) |
| Negative cases: a changed I sign, Q angle, J depth, peck, cycle type or depth gives a trace the comparison rejects | Anything about cycles not in the matrix (tapered G76 E/L, G82, tapping) |
| The native model of the posted words (`threads/g76.py`, `replay/cycles.py`) predicts the trace, mutated programs included | The shop's tool offsets: traces use a zero-offset table |

## Fixture matrix (104 programs)

* **G76**, 64 positive: mm/in × OD/ID × Q0/Q29.5 × 1/2 starts × 3.175/1.5 mm
  pitch × G7/G8, from `examples/two-start.json`. 12 negative: reversed I,
  Q29.5→Q0 (same pass count), J +20 %, on the OD Q29.5 single-start fixture in
  mm/in and G7/G8.
* **Drilling**, 20 positive: G81, G83, G73 × mm/in × G7/G8, with pecks that
  divide the depth exactly (the float edge case for the last peck) and
  unevenly; R, Z and Q are exact in both units. 8 negative: G83 Q +25 %,
  G83↔G73 swapped, G81 Z 10 % short.

`python3 -m convlathe.qualify list` prints every fixture id.

## Machine-side checklist (Jacob, on the migrated Debian build)

Allow about 10 minutes; the run itself takes 2 to 4 minutes on the lathe PC.

1. **Build check.** In a terminal:
   `linuxcnc_var LINUXCNCVERSION` should print `2.9.10` (or the version you
   mean to qualify) and `which rs274` should print a path. For a
   run-in-place build, first run `. <linuxcnc-dev>/scripts/rip-environment`
   in the same terminal.
2. **Code check.** `cd ~/Conversational-Lathe && git fetch origin && git checkout
   claude/project-thread-nzq8j0 && git pull` then `git status` must show no
   changes under `convlathe/` (the records carry the commit and code digest).
   `python3 --version` must be 3.11 or newer.
3. **Run.**

   ```sh
   python3 -m convlathe.qualify run ~/qual-runs/$(date +%F) \
       --ini ~/linuxcnc/configs/industry-cam/industry-cam.ini --reviewer Jacob
   ```

   `--ini` defaults to that path when it exists. If the INI makes `rs274`
   fail (a remap or subroutine path it cannot load), re-run with `--no-ini`
   and say so in the thread: the record notes which was used.
4. **Read the summary.** One line per cycle, for example
   `G76  positive 64/64  negatives detected 12/12  errors 0  -> VERIFIED record`.
   Exit status 0 means every cycle verified.
5. **Send the run back.** Zip the run folder
   (`tar czf qual-$(date +%F).tgz -C ~/qual-runs $(date +%F)`) and drop it in
   the project, or push it to a branch under `qualification/runs/`. Everything
   in it is plain text: `manifest.json`, the programs, the raw traces,
   `report.md` and `evidence/*.json`.
6. **Do not mark anything qualified.** The records are `verified`. Turning
   any of them into `qualified` is a separate, explicit decision (G76 stays
   unqualified until you say otherwise).

### If something fails

* `rs274 not found`: step 1 (package not installed, or RIP environment not
  sourced). `--rs274 /path/to/rs274` also works.
* `error` results: read `traces/<id>.stderr`; the interpreter's message is
  there. Paste it raw in the thread.
* `fail` results: `report.md` lists, per cycle, the first step where the trace
  and the plan differ, and whether the native model of the posted words
  agreed with the trace. "Trace = model, trace ≠ plan" points at the planner;
  "trace ≠ model" points at the model in `threads/g76.py` or
  `replay/cycles.py`. Either way the cycle gets no record and stays
  `available`.
* `planner/post code changed since prepare`: the checkout moved between
  steps; run `run` again into a new folder.

## Running the steps separately

`prepare` (plan and post, any machine) → `capture` (needs `rs274`) →
`evaluate` (any machine with the same checkout). `evaluate` refuses when the
code digests, the profile digest or any posted program differ from the
manifest, so a trace is only ever compared with the plan that produced it.
`--fixture ID ...` limits a run to some fixtures (for a quick re-check);
evidence is still written only for a capability whose subset includes
positive and negative fixtures that all pass.

## How a trace is read

`rs274` prints one canonical call per line (`src/emc/sai/saicanon.cc`):
motion in program units with 4 decimals, X as a radius, offsets not applied.
The kit traces a copy of each program with `N<line>` added to every block, so
each call maps back to its source line; nothing else in the program changes.
Moves inside `START_SPEED_FEED_SYNC`/`STOP_SPEED_FEED_SYNCH` count as thread
passes. Zero-length moves are ignored. For drilling, the interpreter's
positioning rapids before the first feed are skipped and the position they
reach is reported. Tolerance per step is one output digit plus trace
rounding: 0.0011 mm in mm programs, 0.0002 in (0.0051 mm) in inch programs.

## Records

Each passing capability gets `evidence/<cap>.json`, a record as defined in
`convlathe/qualification.py`: capability, `level: verified`, scope (units,
side, infeed, starts, pitch, G7/G8, peck variant as tested), controller build
(LinuxCNC version, `rs274` path and SHA-256, INI path and SHA-256, OS,
kernel), profile and code digests, commit, fixture ids with program hashes,
expected vs observed per fixture, trace paths with hashes, limitations,
reviewer, date, `machine_evidence: false`.

`qualification.load_records(dir)` reads them and
`qualification.with_evidence(profile, records)` returns a profile copy that
counts them. Where accepted records live for the application is open (TC-1
in `agent-sync/claude-lathe.md`).
