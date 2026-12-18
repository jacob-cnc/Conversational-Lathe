# Rev 5 follow-up round · workstreams N1–N6

Source: `agent-sync/codex-lathe.md` "Rev 5 follow-up · 35 approved responses
and G83" (b7622b4). Jacob approved the answers, the priority order and this
split (2026-12-18). Same conventions as `docs/build/rev5-workstreams.md`:
own session branch, merge `claude/project-thread-nzq8j0` often, PR into it,
merge once the tests you touched pass and there are no conflicts, report to
the lead thread "Execute Codex lathe revision plan". Questions under
"Rev 5 follow-up · <stream>" in `agent-sync/claude-lathe.md`. Never loosen an
equivalence check or tolerance to get green.

## N1 · G83 posting precision and threading answers (priority 1, R9-Q1..Q5)
* Keep the 5 mm peck in inch output as a regression (Q0.1969 → 5.00126 mm,
  ~.0053 mm drift near Z−17, CYCLE_EQUIVALENCE). Raise precision of
  dimensional cycle words as needed; expand the actual posted values and
  compare every peck, return and final depth in both units incl. long
  sequences. Report worst residual and emitted Q. Check G73/G81/G76 words too.
* R9-Q1..Q5 as written (full-depth Z across starts, accel correction rounded
  up to .020 in / .5 mm, Target/Stock/Overlay styling).

## N2 · Profile finishing and face stock (priorities 2, 3, 5; R2-Q1..Q5, R6-Q5)
* Qualify intermediate finish geometry (R2-Q2): prove intermediate cuts keep
  the next allowance after simplification and posting, check block counts,
  detect overhangs before the height field, refuse unsupported combinations
  with an alternative, prefer analytic lines/arcs; disclose mixed comp.
* Replace the fixed .5 mm integrated-face extension (R2-Q5): front reach from
  local stock, tool and approach; no residual ring; no extra skim.
* Finish-only multiple cuts from reliable incoming material with explicit
  Manual X/Z incoming stock (R2-Q3); unknown ≠ air messaging (R2-Q4); show
  Auto front/source/removal in the inspector when available (R6-Q5).

## N3 · Entry tightening (priority 4, R3-Q1..Q5)
* Chip-break .2 mm exception only for tagged same-tool groove retract
  retracing the just-cut path (planner intent + geometry). Verify actual
  rounded posted motion, refine locally where uncertain. Extend/tighten
  straight entries only through established clear air. ENTRY_COMP_UNVERIFIED
  wording; refusal with requested/available/extendable distance.

## N4 · Help, corners and small UI answers (priority 6; R1, R7, R8 answers)
* Missing Help examples (internal groove, ID thread, custom thread; reuse
  examples/profile-ranges.json for A–D). Remove Sharp from the corner
  selector (blank = sharp); refuse breaks next to arcs with a remedy (R7-Q4);
  gap reporting (R7-Q5); R7-Q6 messaging.
* R1-Q1..Q4, R8-Q2 (advisory T comparison fields), R8-Q3 (file replacement
  confirmations), R8-Q4/Q5, R6-Q2/Q3/Q4.

## N5 · CLI/desktop creation and undo (priority 7, R6-Q1)
* CLI quick turning uses api.quick_profile like the desktop; one creation
  path for all operations. Move undo merge keys, labels and clean-state into
  `model/service.py` (forms/document stop touching private stacks).

## N6 · Material precision study (separate proposal; report before changing)
* Assess the ≤.001 mm target for motion-critical stock boundaries and contact
  decisions vs today's .05 mm columns (+ half-column and .005 mm chord terms
  in entry.py). Compare exact boundaries / local refinement against a fine
  reference: sub-column features at several grid alignments, shallow tapers,
  arcs, near-tangent entries, long jobs. Report worst boundary and contact
  errors, changed motion decisions, regeneration time and memory. Prototype
  behind a flag; do not change the global grid until Jacob/Codex choose.
  Write the report to docs/build/precision-study.md.
