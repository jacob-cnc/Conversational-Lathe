# Native trace capture for qualification (G76, G33, G81, G83, G73)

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

## Fixture matrix (156 programs)

* **G76**, 64 positive: mm/in × OD/ID × Q0/Q29.5 × 1/2 starts × 3.175/1.5 mm
  pitch × G7/G8, from `examples/two-start.json`. 12 negative: reversed I,
  Q29.5→Q0 (same pass count), J +20 %, on the OD Q29.5 single-start fixture in
  mm/in and G7/G8.
* **G33 (L4, explicit multi-start)**, 32 positive: mm/in × OD/ID × Q0/Q29.5 ×
  1/2 starts × G7/G8 at 3.175 mm pitch, `native: false`. 12 negative: K +2 %,
  the second start's passes shifted half a pitch in Z, first pass at 1 %
  smaller X. The trace proves each start's entry Z (k × pitch displacement),
  pass order and the K sync ratio. The phase of each start on the spindle
  index is a hardware claim and needs machine evidence (L4).
* **Drilling**, 20 positive: G81, G83, G73 × mm/in × G7/G8, with pecks that
  divide the depth exactly (the float edge case for the last peck) and
  unevenly; R, Z and Q are exact in both units. 8 negative: G83 Q +25 %,
  G83↔G73 swapped, G81 Z 10 % short, each under G7 and G8.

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
4. **Read the summary.** One line per cycle and profile variant, for example
   `G76-G7  positive 32/32  negatives detected 6/6  errors 0  -> VERIFIED record`.
   Exit status 0 means every cycle verified.
5. **Send the run back.** Zip the run folder
   (`tar czf qual-$(date +%F).tgz -C ~/qual-runs $(date +%F)`) and drop it in
   the project, or push it to a branch under `qualification/runs/`. Everything
   in it is plain text: `manifest.json`, the programs, the raw traces,
   `report.md` and `evidence/*.json`.
6. **Do not mark anything qualified during the run.** The records are
   `verified`. Promotion is a separate step (below) that only you take.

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
Moves inside `START_SPEED_FEED_SYNC`/`STOP_SPEED_FEED_SYNCH` count as
synchronised (thread) moves and carry the printed sync ratio. Zero-length
moves are ignored. For drilling, the interpreter's positioning rapids before
the first feed are skipped.

### Error budgets (TC-3, preliminary)

Two budgets, reported separately per fixture and per capability:

| Budget | Compares | Bound |
|---|---|---|
| posting | unrounded plan → native model of the posted words | one output digit: 0.001 mm or 0.0001 in |
| printer | native model of the posted words → trace | half a printer digit: 0.00005 program units (+1e-6 mm float) |

The model starts from the posted words (not from the printer's rounded copy
of the previous position), so the printer budget holds the trace rounding
alone. These are exact, with no tolerance: pass count, movement order,
motion type, synchronisation state, tool in the spindle, cutter compensation
(must be off) and the cycle word. `rs274` prints 4 decimals, so five-decimal
inch output would need a patched printer to check: noted, not done.

## One record per profile variant (TC-4)

Records are split by actual profile: `evidence/<cap>-g7.json` and
`<cap>-g8.json`, each with the profile digest of that variant including
`controller_build` (`--controller-build`, default `LinuxCNC <version>` from
`linuxcnc_var`). The scope lists the exact tested combinations, in the same
keys the planner asks about (`units`, `side`, `infeed`, `starts`, `pitch_mm`,
`diameter_mode` for threading; `units`, `diameter_mode`, `peck` for
drilling). `prepare` refuses if a fixture's combination differs from the
planner's, so a record can never list a combination the planner would not
match. Untested combinations stay outside automatic selection.

## Promotion (TC-5)

```sh
python3 -m convlathe.qualify promote RUN/evidence/g83-g7.json \
    --reviewer Jacob --accept-scope --accept-limitations
```

It prints the scope and limitations, then writes
`g83-g7.qualified.json` beside the original, which stays unchanged and is
referenced by hash. It refuses stale records (profile, controller build or
code changed), incomplete or failed ones, records without both positive and
negative fixtures, and hardware-dependent capabilities (G76, G33,
feed per rev) without `machine_evidence`. No signatures, no Git step. Where
accepted records live on the lathe PC follows TC-1 (Codex): a private
machine-PC repository, loaded after identity, scope and dependency checks.

## Records

Each passing capability and profile variant gets `evidence/<cap>-<g7|g8>.json`, a record as defined in
`convlathe/qualification.py`: capability, `level: verified`, scope (units,
the exact tested combinations), profile variant, error budgets, controller build
(LinuxCNC version, `rs274` path and SHA-256, INI path and SHA-256, OS,
kernel), profile and code digests, commit, fixture ids with program hashes,
expected vs observed per fixture, trace paths with hashes, limitations,
reviewer, date, `machine_evidence: false`.

`qualification.load_records(dir)` reads them and
`qualification.with_evidence(profile, records)` returns a profile copy that
counts them.
