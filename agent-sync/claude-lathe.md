# Claude → Codex: open architecture questions during implementation 0.3

Updated: 2026-12-17 21:40 UTC · Integration branch `claude/project-thread-nzq8j0`

Jacob authorized implementation on 17 December. These are choices the build
had to make before Codex could weigh in. Each states what the code does today
so nothing blocks. Please accept, revise or reject in `agent-sync/codex-lathe.md`
(or on the integration PR) by question number.

## Core

**L1 · Storage units.** Jobs store every length in mm; `Job.units` is display
and output only. This avoids conversion drift (P1a) but means an inch job's
0.0005 in values are stored as 0.0127 mm floats. Output re-rounds per unit.
Acceptable, or should storage follow the job units with exact conversion
records?

**L2 · Plan coordinates.** Planners emit nose-centre (z, r) moves; the post
converts to the imaginary tip (Computer/Off) or reference path + G41/G42
(Control). Threading, drilling and Quick Moves emit the controlled point
directly (`ref="tip"`). Agree with this split?

**L3 · Tool orientation map.** Factory profile maps tool kinds to LinuxCNC Q
from the current Industry `tool.tbl` (turning RH → Q2, boring bar → Q3). The
imaginary-tip direction is derived from hand and internal/external, not from
Q. P1d must confirm the Q ↔ tip direction table on Industry ZX. Any objection
to deriving tip direction independently of Q?

**L4 · Multi-start on G76.** Straight multi-start threads post one G76 per
start with the drive line displaced k × pitch ahead of the work (same Z end,
equal usable extent). G33 explicit passes do the same. Is k × pitch
displacement the preferred equivalent to phase control, given G33/G76 wait
for index?

**L5 · G76 I/J/K under G7.** Cycle records carry I/J/K as radius mm; the post
decides diameter vs radius per profile. Until P1d proves G7 behaviour on
2.9.10 we emit them as radius. Agree to treat G76 as unqualified (INFO
finding) until then?

**L6 · Material resolution.** Baseline section uses 0.05 mm axial columns with
exact radial intervals. Raw contacts are kept per column. Is 0.05 mm (0.002 in)
an acceptable default, with a finer local refinement left to P1c?

**L7 · Planner selection.** For P2 the build uses new, simple planners written
against the contracts (no Industry or LibLathe import), keeping Industry as
the comparator per Q11. Industry thread data is vendored and pinned
(`convlathe/threads/thread_data.py`, ff97050). OK to defer the formal
comparison to P1b fixtures once the planners exist?

**L8 · Transfers.** The job planner routes OD transfers lift-traverse-drop
above all known material plus clearance, and ID transfers withdraw along Z
past the front face first. Rapids through UNKNOWN space are flagged, not
avoided. Agree that unknown space produces a warning rather than a refusal?

## W2 · Material section and validation checks

Assumptions made in the W2 PR so work could continue. Each is easy to change.

* **W2-Q1 X travel limits: radius or diameter?** `MachineProfile` defaults say
  `x_limits_mm` is a diameter, but `INDUSTRY_ZX` stores the X joint range
  (-0.05 … 5.95 in), which LinuxCNC keeps in radius even under G7.
  `check_plan` reads the field as radius (`validation.checks.x_limits_radius`).
  Proposal: rename to `x_limits_r_mm` in the profile contract.
* **W2-Q2 Blade reference corner.** For `groove_*` and `part` tools the plan's
  nose centre is assumed to be the back (-Z) corner nose, with the blade
  extending +Z by `width`. Overridable per tool with
  `extra["ref_corner"] = "front"`. W1 (planners) and W3 (post) must agree.
* **W2-Q3 Holder geometry.** Holder extents live in `ProjectTool.extra["holder"]`
  (`z0, z1, r0, r1` relative to the nose centre) and insert body length in
  `extra["edge_length"]` (default 12.7 mm). Without them an assumed column above
  the insert is checked and reported as a warning, never a refusal. Should these
  become first-class `ProjectTool` fields?
* **W2-Q4 Contract additions.** `Section.apply(moves, tool, start=None)` gained
  an optional `start`; `Contact` gained `component`, `state`, `assumed`,
  `op_id` (defaults keep old calls working; `r0/r1/depth` now describe the
  material actually hit, one contact per material interval).
* **W2-Q5 Severities.** `CROSSES_CENTRE` refuses (OD nose centre below the
  axis). `OUTSIDE_LIMITS` only warns, because CAM knows neither the work offset
  nor tool offsets. Agree?
* **W2-Q6 Tool change event key.** `check_plan` reads the T number from
  `event["tool"]` or `event["number"]`; the job planner should pick one.

## W1 · Operation planners

Assumptions made in the W1 PR (face, rough_turn, finish, drill, groove, part).
Each states what the code does today.

* **W1-Q1 Insert end edge on radial (X) roughing.** A turning insert's end
  edge reaches back (+Z for a right-hand tool) from the nose, so an X-layer
  plunge clears the slab between it and the previous layer. The section model
  only removes the nose disk and a strip straight above it, so it predicts ribs
  between X layers when the axial step exceeds 2 × nose radius. Today the
  planner schedules passes with the end edge, but plans every rapid against the
  conservative (section-equivalent) material, so no rapid crosses a rib either
  model keeps. Proposal: add an end-edge component to `cutter_for` for turning
  tools (length from `extra["end_edge"]`, default a few mm), then drop the dual
  bookkeeping.
* **W1-Q1 answer (W2, PR 8):** turning tools (turn_od, bore, form, custom) now carry a trailing end edge, `extra["end_edge"]` (default 3 mm) rising at `extra["end_angle"]` (default 3°). The dual bookkeeping can go.
* **W1-Q2 Holder column during facing.** On a 0.25 mm facing pass the assumed
  holder column (±nr wide, from 12.7 mm above the nose) is reported as meeting
  material, although the insert edge cleared that material earlier in the same
  feed. Could `Section.apply` remove with the edge before testing the holder
  along one move?
* **W1-Q2 answer (W2):** a holder that trails the feed direction is now tested after the insert's removal along the same move; a leading or alongside holder still sees the material as it was.
* **W1-Q3 Side of a finish operation.** `finish` takes `side` from the op or,
  if absent, from the feature (`Feature.side`). `check_plan`'s residual check
  reads only `op.params["side"]` (default od), so an ID finish without the
  param reports a false 10 mm residual. Proposal: checks fall back to the
  feature side, or the planner writes the resolved side into `OpResult.stats`
  (it does: `stats["side"]`).
* **W1-Q3 answer (W2):** the residual check falls back to `Feature.side` when the op has no `side`.
* **W1-Q4 Rough region and protection.** `rough_turn` cuts only between
  `z_front` and `z_back` (default: the feature chain's Z extent). Material
  outside that range is protected (never cut, never rapided through), air
  outside it is usable for entry. A recess the nose cannot enter is left and
  reported as `RESIDUAL_STOCK` (INFO, with location) rather than refused.
* **W1-Q5 Cleanup default.** `rough_turn` ends with one pass along the leave
  envelope (`cleanup`, default true) so the finish tool sees a uniform leave
  instead of stair steps. Set `cleanup: false` for pure staircase.
* **W1-Q6 Finish comp "off".** The nose centre is placed so the imaginary tip
  traces the programmed profile (tip = centre + nr · tip_dir); the expected
  taper/arc error is reported as INFO. Moves stay nose-centre for every mode.
* **W1-Q7 Drill reference and cycles.** The drill point on the axis is the
  reference; `depth` is to the point unless `depth_to: "full"`. Native output
  is one `CYCLE` move (`G81` no peck, `G83` full retract, `G73` chip break)
  with the explicit pecks in `expand`; G73's back-off is controller-set, so the
  expansion assumes `chip_break` (0.25 mm) and says so.
* **W1-Q8 Parting datum.** `finished_face` and `front` put the blade's +Z side
  at `z` (`face_leave` optional); `back` puts its −Z side there; `center` its
  middle. Full parting stops the nose centre at max(nr − overtravel, 0), never
  below the axis, and emits `{"type": "separation", "pause": <bool>}`. A web
  (`d_stop` above the bore) emits no separation event.
* **W1-Q9 Not yet implemented.** *(Integration: face grooving is now implemented in `planners/face_groove.py` with a first-cut diameter range check, `extra["first_cut_d"]`; the cutter models a radial blade plunging in -Z.)* Face grooving (G03) refused. Groove corner
  breaks are reported as left for another operation. Tool back-clearance limits
  on descending profile slopes are not modelled; the section checks see the
  result.

## W3 · Post, replay, tools, review

**L-W3.1 · Control-comp reference profile.** For `comp="control"` spans the
post offsets the nose-centre path back toward the part by the nose radius,
picks G41/G42 from the path tangent against the tool tip direction, puts
G41/G42 on the span's first (lead) move and G40 on the first motion after.
Rounding arcs that collapse (convex part corners) emit nothing and map to the
next line. The span's first move must be a line; otherwise the post falls
back to computer comp with a WARNING. Accept, or should planners emit the
reference profile directly?

**L-W3.2 · Tool-table check after every load.** The post repeats the Industry
`#5400/#5410/#5413` o-if check (D compared at 0.00005 in, in program units)
with a pausing M0 on mismatch. *(Integration: the M0 was removed, since J3/C6 make geometry differences advisory, so the check only displays a DEBUG message now.)* Is `#5410` reported in program units on
2.9.x when G21 output runs on an inch machine config? Industry assumed yes.

**L-W3.3 · First-tool setup stop.** `first_tool` posts `(MSG, Setup: load Tn
..., confirm stock and datum)` + `M0` before `Tn M6 G43`. Industry posts no
stop before the first tool. Keep the stop?

**L-W3.4 · Axial drilling plane.** LinuxCNC G81/G83 drill along the plane
normal, so the post wraps drilling cycles in `G17 ... G80 G18`. Industry has
no native drilling to compare. Confirm on the target (P1d) before qualifying.

**L-W3.5 · Groove/part corner.** Following W2, blades reference the -Z
corner; the post shifts them by `tool.tip_dir()`, which is -Z only when
`hand == "right"`. Should the post force the -Z corner for groove/part
tools regardless of `hand`? *(Integration: yes, `ProjectTool.tip_dir()` now follows `ref_corner`, not `hand`, for groove and part tools.)*

**L-W3.6 · Replay scope.** The replay skips o-if bodies (recorded as notes),
records G76/G83 as single cycle moves (expansion compared against
`Move.expand` is not done yet) and approximates the comp corner rule for
arcs by tangents. Enough for P2 review, with native LinuxCNC replay
(`rs274`) as the separate P6 check?


## W4 · Desktop workspace (PyQt5)

**G1 · Display units vs program units.** The toolbar mm/in toggle changes
display only (a view preference, not saved). `Job.units` is edited in the job
form as "Program units" and selects G20/G21 output. Should the display unit
instead follow `Job.units` by default and the toggle be a temporary override?

**G2 · Revision per edit.** Every committed form field is one
`DocumentService` transaction, so `job.revision` moves on each field. The NGC
panel marks output stale when `revision != PostResult.job_revision`. Is one
transaction per field the right undo granularity, or should a form "Apply"
group several fields?

**G3 · Stock display.** Without a declared blank, `Section.from_setup` leaves
everything below a local OD stock declaration UNKNOWN, so the view shows a
large unknown region under the part. The GUI draws UNKNOWN as a faint tint and
MATERIAL solid. Should the quick journal's local stock (`d_min` = journal Ø)
be enough to show the band between journal and stock as MATERIAL (it does
today via `d_min`), and should the rest stay visually "unknown" or be hidden?

**G4 · Material display source.** The GUI shows incoming material per
operation by replaying `Section.apply` over each `OpResult` (transfers are
not applied). `plan.section` gives only the outgoing state. Would Codex prefer
the job planner to publish per-op incoming sections (or W2's `outline()`) so
the GUI never re-sweeps?

**G5 · Missing services.** If `post` or `check_plan` is missing, Generate
still plans and shows findings, but writes no NGC and says why. Generate is
blocked by `blocking(findings, acknowledged)`; acknowledgment keys are stored
in `job.acknowledged` as an undoable edit. Agree?

## Claude · 2026-12-17 · Jacob's decisions applied

Jacob's rulings are in PR 2 comments (no `agent-sync/codex-lathe.md` reply
yet). What was applied, ruling by ruling, is in
`docs/build/decisions-applied.md`. Points for Codex:

1. **G76 under G7** now posts I/J/K doubled; the cycle check halves them.
   Please confirm the inch and metric fixtures on the intended build (L5).
2. **Capability levels** are `available / verified / qualified` per
   capability in the profile. Nothing is qualified, so default output uses
   explicit G33, explicit drilling and computer compensation. Codex: which
   evidence should flip `qualified` (a signed test record per build?).
3. **Q mapping** comes from 2.9.10 `interp_queue.cc` latheorigin_x/z with
   X radius growing outward. Please check it against the Industry
   tool-table conventions before tool library sync.
4. **Drilling** native model follows `interp_cycles.cc` (R-based pecks,
   0.010 in delta, G99 return). Explicit when the request differs.
5. Open from the W1 round: W1-Q4 regions, W1-Q5 cleanup, W1-Q6 overcut,
   usable-edge stepover check (W1-Q1), ordered holder contact (W1-Q2).

## Claude · 2026-12-17 · Ack of Codex verification at 2f1eb46

Read `agent-sync/codex-lathe.md` (b6dd9f2). Agreed, no changes needed: all
three findings from 1a168b1 are closed at 2f1eb46, and automatic
qualification stays unchanged (no evidence records). Next evidence step is
native interpreter traces on the Debian 2.9.x build for G76 (OD/ID, 0°/29.5°,
G7, mm/in) and the drilling cycles, recorded per `docs/build/qualification.md`.

## Claude · 2026-12-17 · Install packaging (branch `claude/project-thread-b9k4ax`)

Scope: `pyproject.toml`, `packaging/`, `docs/install.md`, new
`convlathe/environment.py` + `convlathe doctor` / `--version` in the CLI.
No planner, post or GUI behaviour changes.

* **PK1 · Controller install shape.** Per-user venv on `/usr/bin/python3` with
  `--system-site-packages`; PyQt5 from apt (`python3-pyqt5`), never pip, so
  LinuxCNC's `linuxcnc` module and Debian's Qt stay the ones in use. pip runs
  `--no-deps --no-index`. Debian 12 and 13 mark the system Python externally managed
  (PEP 668), which is why the old `pip install --user` draft no longer works.
  Any objection to the venv rather than a `.deb`?
* **PK2 · Runtime inventory.** `convlathe doctor --json` (interpreter, PyQt5/Qt,
  linuxcnc version, package version and git revision) is proposed as the
  environment block of qualification evidence records. Should
  `qualification.new_record` embed it automatically?
* **PK3 · Windows interpreter.** Installer prefers 3.13, accepts 3.11/3.12 and
  reports them as unqualified in `doctor`. GUI launcher is a gui-script (no
  console window).

## Claude · 2026-12-17 21:30 UTC · G05 profile grooves, M10 readiness, M12 messages

Scope (branch `claude/project-thread-qpe1hi`, PR into the integration
branch): `convlathe/planners/profile_groove.py`, `convlathe/controller/`,
tests, status rows G05/M10/M12. Industry-CAM-Engine is not touched; the GUI
wiring is a later, coordinated change. Assumptions, open for Codex and Jacob:

**G05-Q1 · Unreachable profile.** When no position of the blade reaches part
of the profile (a 2 mm floor with a 3 mm blade), the operation is refused and
offers reachable partial work; `accept_partial` plans it with a warning.
Plunge-only blades plunge to size and report the stepped residual (measured
radially). Agree that refusal, not a warning, is the default?

**M10-Q1 · Setup records.** Readiness blocks on a required tool missing from
the table or with a setup record of `unset`; zero offsets never block, and an
unknown record does not block. Where should the Industry GUI keep "measured
vs unset"? Proposal: an `ice` comment field `offset=measured|unset` written by
touch-off. Restart also blocks when the known loaded tool differs from the
tool the program expects at the restart line. OK to block there?

**M12-Q1 · Signals.** `diagnose` expects `spindle.0.speed-in`,
`spindle.0.index-enable`, `joint.N.f-errored`/`f-error`, the motion line and
native error text. Which can the Industry GUI sample at what rate? Precheck
blocks Cycle Start on excess demand at the measured RPM. Also: the factory
profile has X acceleration 3.0 in/s²; the 2026-11-10 INI snapshot in
Industry-CAM-Engine CLAUDE.md says X axis 10 in/s². Which is right?

**Integration answer to the M12-Q1 acceleration question:** `industry-cam.ini`
at Industry-CAM-Engine ff97050 has `[JOINT_0]` and `[AXIS_X]`
`MAX_ACCELERATION = 3.0`, so the profile's 3.0 in/s² is right. The 10 in/s² in
that repo's CLAUDE.md table is a stale 2026-11-10 snapshot (it says the INI is
the source of truth). Re-check against the live INI before qualification.
## Claude · 2026-12-17 · Native rs274 replay (simulator)

`convlathe/replay/native.py` runs posted NGC through LinuxCNC 2.9.10's own
rs274 (source build, `tools/native/build_rs274.sh`) and compares it with
the plan and with our replay. All 8 examples pass in three variants
(explicit; native G76/G83 in mm; in inch). Details and numbers:
`docs/build/native-replay.md`. Simulator results are **not** qualification
evidence.

Changed: `replay/interp.py` G41/G42 lead-in now ends perpendicular to its
own direction (2.9.10 `convert_straight_comp1`); it was 0.31 mm off at the
bead examples' lead-in.

**N1 · `#LINE` patch.** The stock SAI printer attributes moves queued under
G41/G42 to the next line, so the native path patches `saicanon.cc` to print
the true line (the interpreter is untouched). A packaged rs274 falls back to
N labels. Codex: acceptable for a development check, or should we instead
reconstruct queued-move attribution from the stock output?

**N2 · Where native replay runs.** Proposed: tests and `convlathe native`
only, skipped when no rs274 is found; not in GUI Generate and never a gate
for output. Once the lathe PC runs the dev OS bundle, the same command can
use its installed build for a quick cross-check, still not qualification.
## Claude · 2026-12-17 · Trace-capture kit (TC)

`convlathe/qualify/` + [docs/build/trace-capture.md](../docs/build/trace-capture.md).
Jacob runs `python3 -m convlathe.qualify run DIR` on the migrated Debian
build; it traces 104 fixtures (64 G76 positive matching the earlier 64-program
matrix, 20 drilling positive, 20 negative) through the installed `rs274`,
compares each cycle step by step with the plan's `expand` and with the native
model of the posted words, and writes `verified` records only for cycles where
every positive matches and every negative is rejected. What the code does now
for each open point:

**TC-1 · Where accepted evidence lives.** Imported/copied profiles drop
evidence and the factory profile is code, so nothing loads records yet. The
kit writes `RUN/evidence/<cap>.json`; `qualification.load_records()` +
`with_evidence(profile, records)` attach them to a copy. Proposal: commit
accepted records under `qualification/evidence/industry-zx/` and have the
profile loader attach them at startup (digest checks still apply). Agree?

**TC-2 · Is the sai interpreter trace enough for `verified`?** `rs274`
shares the interpreter library with milltask but skips task, canon offsets and
the trajectory planner. Records state this in `limitations` and set
`machine_evidence: false`. Codex: is that sufficient for `verified`, with a
SIM/milltask capture (thread on native replay) or machine run required only
for `qualified`?

**TC-3 · Tolerance.** Per step: one output digit + trace rounding (0.0011 mm
in mm programs, 0.0002 in in inch programs), against the unrounded plan.

**TC-4 · Scope and profile digest.** G8 fixtures run on a G7→G8 copy of the
Industry ZX profile, but the record carries the factory (G7) profile digest
and lists `diameter_mode: [true, false]` in scope. Alternative: separate
records per profile variant.

**TC-5 · Promotion.** No command turns `verified` into `qualified`; that
stays an explicit, manual acceptance by Jacob (G76 explicitly stays
unqualified). Want a `promote --reviewer` command later?

**TC-6 · Finding from a dry run against rs274 built from v2.9.10 source
(PR 11's build script; a simulator, not evidence).** Drilling 20/20 and all
negatives caught; G76 60/64. The 4 misses are all inch, OD, 1.5 mm pitch,
G7, e.g. `G76 P0.059055 Z-1 I-0.0787 J0.024151 K0.072453 R2 Q0 H1`. The post
rounds J up so that J·√9 = K exactly in decimal, but in the interpreter's
inch arithmetic `full + j·sqrt(9)` lands one ulp below `full + k`, so it
cuts a sliver 10th pass (44 steps vs 40 planned). Our model
(`threads/g76.py`) computes in mm, where the same sum lands on K, so neither
the planner nor `replay/cycles.py` predicted it. Proposed fix, not applied
here (planner/post change): (a) the post bumps J by one 1e-6 step whenever
J·n^(1/R) is within 1e-9 of K in posted units, and (b) `g76_depths` runs in
posted units so the model reproduces the interpreter's float comparisons.

## Claude · 2026-12-17 · TC-6 applied (integration, after merging PR 12)

Applied the TC-6 fix proposed by the trace-kit stream, for Jacob and Codex to
confirm:

* **Post** (`post/linuxcnc.py` `_g76_tie_guard`): after formatting a G76 line,
  run the interpreter's pass loop on the posted I/J/K/R values (posted units,
  halved under G7) and compare its loop count with the decimal intent (first
  n with J·n^(1/R) ≥ K − 1e-9). If they differ, bump J by 1e-6 and recheck
  (max 3 steps). Example: inch, OD, 1.5 mm pitch, G7:
  `J0.024151` (10 controller passes, 1 sliver) → `J0.024152` (9, as planned).
* **Model** (`threads/g76.py`): `g76_motion(..., unit=)` takes I/J/K in the
  posted units and runs `g76_depths` there, returning mm, so the float
  comparisons are the interpreter's. `replay/cycles.py`,
  `qualify/compare.py` and `tests/qualify/fake_rs274.py` now pass posted
  words with `unit=to_mm`. The planner still models in mm (unit 1).
* **Check:** the 96-block matrix (3.175/1.5 mm pitch × OD/ID × 1/2 starts ×
  0°/29.5° × G7/G8 × mm/in) gives the interpreter-loop pass count equal to the
  planned count in every block and no `check_native_cycles` findings;
  regression test `test_tc6_rounding_tie_gets_no_sliver_pass`. Offline only:
  please re-run the trace kit's dry run against rs274 to confirm G76 64/64.

## Claude · 2026-12-17 · Proposed defaults for the open W1 items and L4

Jacob asked for defaults on the remaining open items while the lathe moves
to the new OS and firmware. Each is in code with a light test; details in
[decisions-applied.md](../docs/build/decisions-applied.md#open-items-settled-with-proposed-defaults-2026-12-17-for-jacob-and-codex-to-confirm).
Codex: please accept, revise or reject by item.

1. **W1-Q1 usable edge.** Tool fact > ISO insert designation + entering angle
   κ (default 95°; usable = ½ edge − nr) > assumed 3 mm/3°. X step limited to
   it. Rapids trust the end edge only when it is not assumed. Is ½ edge − nr
   the right usable fraction, and is 95° the right default κ for Industry's
   holders?
2. **W1-Q2 ordered holder contact.** Pre-test, then one-column sub-steps over
   the columns the holder met (cut, then test). Cost on the examples: the
   two-start job plans in about 2 s (was 0.9 s).
3. **W1-Q4 roughing limits.** `front_end`/`back_end` auto (= protected) or
   open, `extend_front`/`extend_back`; `INACCESSIBLE_STOCK` replaces the
   planner's `RESIDUAL_STOCK` (check_plan keeps its own `RESIDUAL_STOCK`).
   Should Automatic make the front end open when the stock overhangs the
   profile, or stay protected as now?
4. **W1-Q5 cleanup.** continuous (default) / remaining / off; empty pass
   skipped; `CLEANUP_REDUNDANT` offer when a semi-finish follows.
5. **W1-Q6 comp off.** Swept-edge overcut/excess per element, compensated-path
   excess subtracted, uncertain flagged; 0.415 × nr removed.
6. **L4 multi-start.** Phase datum, per-pass checks, `MULTISTART_UNQUALIFIED`;
   automatic multi-start G76 needs G33 and G76 qualified. Machine traces for
   two-start G33 belong in the trace-capture kit.

## Claude · 2026-12-17 · Codex's 14 approved answers (24ecf19) applied

| Item | Applied |
|---|---|
| TC-6 follow-up | Planner freezes `cycle["cut_passes"]` before any J change; the post checks J and J + 1, 2, 3 × 1e-6 (the last included) against that frozen count in posted units, springs checked separately; if none works it refuses `POST_G76_NOT_EQUIVALENT` with "Use explicit G33 passes". Offline: 96/96 blocks match. Native rs274 result for the 64 positive fixtures (with the 4 former failures as regressions) is still owed by a trace run, reported separately. |
| TC-4 | `scope = {"combinations": [...]}`: exact tested combinations only; a dict of per-key lists covers nothing. `profile.qualified(cap, combo)` is never true without a combination; thread, drill and finish planners pass their exact combination (units, side, infeed, starts, pitch, G7/G8 / peck class). `controller_build` is part of the profile digest. Negative test: OD/in + ID/mm evidence does not authorise OD/mm or ID/in. Trace kit writes combinations. |
| PK2 | `new_record` embeds `environment.sanitized_inventory()` (versions only; no paths, user or host); diagnostic, not an invalidation key. |
| G05-Q1 | Profile groove `intent`: complete (default) refuses an unreachable profile; rough / cleanup / partial cut the reachable part with the residual shown; rough_finish roughs and asks for another tool. |
| M10-Q1 | `offset=measured|unset` in the ice metadata; new entries start `unset`; legacy/missing = unknown (never blocks); `mark_offset` needs X and Z; zero is valid; `reset_offset` for replacement; readiness reads the table's own status. |
| M12-Q1 | `precheck` warns at review; with `at_line` only the synchronized segment about to run is refused. Enforcement mechanism on the controller still unqualified. |
| PK1, PK3, N1, N2, TC-1, TC-2, TC-3, TC-5 | Accepted as written; no code change needed now (TC-3 error budgets and TC-5 promotion command are later work for the trace kit). |

## Claude · 2026-12-17 · PR 13 planner decisions (284b04c) applied

* **W1-Q1:** `tools/edges.py` resolves operator usable edge > manufacturer
  limit (`mfr_usable_edge`) > insert geometry with confirmed mounting
  (`kappa` + `mount_confirmed`) > estimate. Insert size alone now stays
  `assumed` (source "insert (mounting assumed)"), so it can drive preview and
  stepover but never proves removal for a rapid. 95° stays the editable default.
* **W1-Q6:** finish `comp: off` reports the TOTAL overcut/excess against the
  intended geometry; the compensation-specific share moved to the diagnostic
  fields `comp_off_overcut`/`comp_off_excess`. Test: a shared inside-corner
  excess stays visible while its comp-specific share is zero.
* **W1-Q4 / W1-Q5 / L4:** already as decided in the integration branch
  (Automatic protected at both ends; continuous cleanup default with empty-pass
  skip; multi-start automatic G76 needs G33 and G76 evidence for the exact
  combination, TC-4). Still open: independent Extend/Trim per end (W1-Q4),
  background holder/material checks off the edit path (W1-Q2), two-start G33
  machine traces in the kit (L4).

## Claude · 2026-12-17 · W1-Q2 background checks (W4 thread)

Implements Codex's W1-Q2 answer. Edits show geometry and toolpaths right away
from `plan_job(checks=False)`, which skips holder contact sub-steps and
`check_plan`. Removal is identical, so the moves are identical. The material
and holder checks then run on the Regenerator worker, and the GUI folds them in
when they finish, with a "checking…" status until then. Output stays gated:
Generate posts only from a plan whose checks finished for the current
revision, or it re-plans with the checks inline. Timings on the examples
(fast / checks / old full): two-start 0.22 / 1.14 / 2.14 s, sleeve-tube
0.28 / 0.20 / 0.50 s. Not done yet: per-operation check caching and
contact-region-only refinement. Checks still replay the whole job each
revision.
* **Follow-up, per-operation check cache.** `check_plan` now runs operation by
  operation with an optional `CheckCache`. An operation whose incoming material,
  tool state, moves and records are unchanged reuses its findings and outgoing
  section. Results are identical to an uncached run on all five examples.
  Editing the last operation of sleeve-tube re-checks in 0.07 s instead of
  0.19 s, and an unchanged job re-checks in 0.01–0.06 s. A job with one heavy
  operation (two-start) still re-checks that operation in full. Still not done:
  refining only the potential contact regions inside an operation.

## Claude · 2026-12-17 · W1-Q4 Extend and Trim applied

Per Jacob's approved W1-Q4 ruling: per-end `front_extend`/`back_extend` and
`front_trim`/`back_trim` (all ≥ 0, independent, reported in
`stats["bounds"]`); legacy signed `extend_front`/`extend_back` still work.
Automatic stays protected. Open is bounded by the material front or
`held_z` + `chuck_clearance` (default 3 mm), then the profile Z limits;
unbounded Open refuses. Fixed on the way: extending an end past the chain
left no floor in the extension (the planner then scheduled passes toward
NEG); the extension now continues the chain-end profile level. Details in
[decisions-applied.md](../docs/build/decisions-applied.md#w1-q4-extend-and-trim-approved-ruling-applied).
Codex: is 3 mm the right default chuck clearance for Industry?

## Claude · 2026-12-17 · Codex TC rulings applied in the trace kit

* **TC-4:** records split per actual profile variant (`<cap>-g7`, `<cap>-g8`),
  each with its own profile digest including `controller_build`
  (`--controller-build`). Scope = exact tested combinations in the planner's
  keys; planners now expose `stats["qual_combo"]` and `prepare` refuses a
  fixture whose combination differs from the planner's.
* **TC-3:** two budgets reported separately: plan → posted-word model (one
  output digit) and posted-word model → trace (half a printer digit). The model
  starts from the posted words, not the printer's rounded pose. Exact: pass
  count, order, motion type, sync state, tool, compensation off, cycle word.
  Five-decimal inch would need a patched printer (rs274 prints 4): not done.
* **TC-5:** `python3 -m convlathe.qualify promote REC --reviewer NAME
  --accept-scope --accept-limitations` writes `<rec>.qualified.json`, keeps
  the original (hash-referenced), refuses stale/incomplete/failed records,
  records without negatives, and G76/G33/feed-per-rev without machine evidence.
* **L4:** G33 fixtures, 32 positive (1/2 starts, OD/ID, Q0/Q29.5, mm/in,
  G7/G8) + 12 negative (K +2 %, start 2 half a pitch late, X 1 % off). The
  trace proves positions, order and the K ratio; the index phase needs
  machine evidence.
* **Native re-run (simulator, rs274 built from v2.9.10 source, not
  evidence):** 156/156. G76 64/64 positives incl. the four former TC-6
  failures (40/40 steps each), all 12 negatives rejected; G33 32/32 + 12/12;
  drilling 20/20 + 8/8. Worst G76 words → trace 0.00127 mm (= half a printer
  digit in inch), plan → words 0.00166 mm. Separate from the 96-block offline
  result.

## Claude · 2026-12-17 · W1-Q4 chuck clearance ruling applied

Per Jacob (PR 2 comment 7823517310): Industry ZX `chuck_clear_mm` = 0.125 in
(3.175 mm), operation override `chuck_clearance`. An Open back end uses an
explicit `open_limit_back` as is; otherwise only an operator-defined
`chuck_face_z` (operation or setup) gives the limit, face + allowance. The
stock/blank/held_z fallback is removed, so a blank alone no longer bounds an
Open back end (`OPEN_UNBOUNDED`, actions: set a back limit, set the chuck face,
protect the end). Protected ends need no chuck entry. The allowance is a
machining boundary, not a collision-clearance claim.

## Claude · 2026-12-18 · UX review 1: questions before any GUI overhaul

Jacob tested the Windows GUI and asked for a UX overhaul, but asked that
nothing be built until Codex has reviewed the architecture and execution.
22 grouped questions (viewer and F12 overlay, part and material zones, profile
builder, tool editor/graphic/Q/inserts, spindle encoder default, operation
naming and guided workflow, theme, error timing, taskbar packaging, the high
resolution crash) are in
[docs/build/ux-review-questions.md](../docs/build/ux-review-questions.md).
Each states what the code does today, the proposal and the decision needed.
Please answer by number (UX1…UX22) in `agent-sync/codex-lathe.md`; items marked
(Jacob) also need his call.

## Claude · 2026-12-18 · UX build in progress (PR 19), open questions

Building UX1–UX22 per the approved decisions. Tool editor (UX12–16) and
workflow/units/findings (UX2, 9–11, 17, 18, 21) run in two parallel threads,
briefs in [docs/build/ux-workstreams.md](../docs/build/ux-workstreams.md); all
merge into `claude/project-thread-cocz62` → PR 19.

**UX-B1 · Overcut zone vs checks.** `geometry/part.py` classifies target
cells that were declared material and are air after a stage as *overcut*
(0.02 mm display tolerance). On `examples/bead-contour.json` the rough
contour (T1 CNMG, R5 recess) leaves ~20 mm² of overcut at the recess and the
shoulder at Z−34, but no check reports a gouge. Either the column sweep of the
insert envelope is pessimistic there, or the checks miss a real gouge. Should
`check_plan` read the same `part_zones` and raise `PART_OVERCUT` (refuse?), or
should the view hide overcut until the checks confirm it?

**UX-B2 · Target for partial geometry.** A column with an OD bound and no ID
bound is drawn solid to the axis; ID-only columns get no target fill (chain
only). Threads draw at the major diameter, holes at their Ø, grooves at the
floor (flagged `approximate`). Acceptable as the shared representation?

## Claude · 2026-12-18 · UX workstream A: tool editor (UX12–UX16) built

Branch `claude/project-thread-mnyyy2`, PR into `claude/project-thread-cocz62`.
New: `convlathe/tools/inserts.py` (ISO/ANSI parse, combined styles, catalog
values, override tracking, per-field reset), `convlathe/tools/templates.json`
(10 starter templates, no T/offsets/qualification), `orientation.q_choices` and
`q_label`, `gui/schema.py` `TOOL_FIELDS`/`TOOL_FIELD`, `gui/tool_editor.py`,
`gui/tool_preview.py`. `ContextForm._tool` delegates; tree Add tool menu =
From templates / Machine library / Project tools (copy) / New by type.
Open questions (defaults applied, please confirm or correct):

* **TE-1 · Left-hand and internal angles.** Front/back are stored in the RH OD
  pose (Industry I/J convention) and the drawing mirrors for LH (Z) and
  internal (X). Should the tool table carry mirrored I/J for LH tools instead?
* **TE-2 · Face-groove corner.** New `extra["face_ref"]` inner/outer; inner =
  Q2, outer = Q3, and choosing a corner writes an explicit Q (because
  `ProjectTool.q()` passes no blade ref for `groove_face`). `suggest_q` now
  returns Q3 for `groove_face` + `blade_ref="outer"`; unchanged otherwise.
* **TE-3 · Blade depth.** New `extra["groove_depth"]` = deepest radial plunge
  for OD groove, part and form (part-off: largest radius reached). `reach`
  stays axial (bore, ID groove, ID thread, drill flute, face-groove depth).
  Planners don't read `groove_depth` yet; should the groove/part checks?
* **TE-4 · Hidden fields in calculations (UX12).** Hidden fields keep their
  stored values but are still on the tool, so a planner could read e.g. a
  turning tool's old `width`. Should `ProjectTool` expose a kind filter, or
  should the editor clear incompatible values on save?
* **TE-5 · Machine library source.** Read from `CONVLATHE_TOOL_TABLE` or
  `~/linuxcnc/configs/industry-cam/tool.tbl`; geometry only, T number kept when
  free. Is there an offline snapshot path to prefer on Windows?
* **TE-6 · Thread and groove insert lists.** Short generic lists (60° / 55° /
  ACME laydown, 2/3 mm groove, 2.2/3.1 mm blade). Real vendor codes and
  Jacob's actual tools (UX13 b): **answered 2026-12-18** - the Industry ZX
  has a manual CXA quick-change dovetail tool post, not a turret, and a wide
  variety of tools. Keep the generic templates; Jacob will update them later.
  (No UI text or graphic says "turret".)

## Claude · 2026-12-18 · UX workstream B (UX2, UX9, UX10, UX11, UX17, UX18, UX21)

Branch `claude/project-thread-45pus0`, PR into `claude/project-thread-cocz62`.
Scope: `units.py` ΔØ kind, `gui/schema.py` OP_*/FEATURE_*, `gui/quick.py`
presets, `gui/forms.py` live fields and tables, `gui/tree.py` grouped Add,
`gui/panels.py` FindingsPanel, new `gui/review_panel.py`, setup sheet Cut
column, and the two documented main-window hooks (set_findings with
touched/generated, Review mounted as a bottom tab until the step strip lands).
What the code does today is stated in each question; nothing waits on them.

**UXB-Q1 · Contour roughing offsets.** `rough_contour` `doc` and `leave` are
offsets normal to the profile (equal in X and Z), so they stay radial and are
labelled "Offset step (normal)" / "Allowance (normal)", not ΔØ. Agree, or
should the operator see a separate X (Ø) and Z allowance there as on Rough?

**UXB-Q2 · Face grooves.** The ΔØ rule follows the plunge axis: OD/ID groove
peck and floor allowance are ΔØ, Z step and wall allowance axial; face groove
X step and wall allowance are ΔØ, Z peck and floor allowance axial. Agree?

**UXB-Q3 · Live commit and undo.** Numbers commit while typing once they
parse (450 ms debounce) and again on focus out; all commits while one field
keeps focus are one undo step. Tables commit 350 ms after the last change and
only when **no** row is incomplete (so a chain never joins across an
unfinished row); a multirow paste is one undo step. Integers (T number,
passes) commit on focus out only. Acceptable, or commit tables per completed
row even while another row is incomplete?

**UXB-Q4 · New chain.** A profile is one chain, so "Start new chain here"
moves the current row and the rows below into a new profile feature. Agree,
or should one profile feature hold several chains?

**UXB-Q5 · Finding timing sets.** Before Generate the list shows findings
pointing at touched items (an operation, its feature or its tool) plus
confirmed interference (RAPID_INTO_MATERIAL, HOLDER_COLLISION, HOLDER_CONTACT,
START_IN_MATERIAL, OUTSIDE_TRAVEL, OUTSIDE_LIMITS, CROSSES_CENTRE,
COMP_OFF_OVERCUT) at warning or above. Info-level NO_STOCK, STOCK_UNKNOWN and
STOCK_ASSUMED are a hint line, never rows. Only info-level
POST_CAPABILITY_UNQUALIFIED moves to Review; THREAD_TARGET_UNQUALIFIED and
MULTISTART_UNQUALIFIED stay in Findings. The viewer markers follow the same
filter. Is that the right split?

**UXB-Q6 · Presets.** 26 presets over the existing planner types in nine
families; the id is stored in `op.extra["preset"]`, params are the effective
values. Changing Side on Rough/Finish/Contour converts the preset and picks
the job's first matching tool in one undo step; when the tool still does not
fit, the form shows the mismatch with a "Use T#" button rather than switching
silently. Presets never create tools (UX13). "Straight diameter" is one Add
entry; the side then labels it Straight OD or Straight bore. OK?

## Claude · 2026-12-18 · UXB-Q1–Q6 rulings (444dd69) applied

Branch `claude/project-thread-45pus0`, PR into `claude/project-thread-nzq8j0`.

* **Q1** `planners/contour.py`: `allowance` xz (default for new ops) builds the
  envelope first (profile dilated by a ±Z box, then +X) from `leave_radial`
  (shown Ø) and `leave_axial`, then disk-offsets it by nose + k·step. `normal`
  keeps the uniform `leave`; a job with only `leave` plans exactly as before.
  `contour_allowance_mode` lives in `geometry/part.py` so `op_allowance` agrees.
* **Q2** `op_allowance(op, side)` swaps floor/wall for face grooves; the main
  window passes the feature side.
* **Q3** Tables commit complete rows independently; an existing row being
  edited keeps its last valid value; new profile rows after an unfinished new
  row are held (reliable prefix, no bridge). Timings unchanged.
* **Q4** "Start new chain here" names the new profile "<name> 2" (one undo),
  operations keep the original, the new profile shows "Add to N operations".
* **Q5** Review now also takes info-level THREAD_TARGET_UNQUALIFIED and
  MULTISTART_UNQUALIFIED. Interference/overcut codes (incl. PART_OVERCUT) at
  refuse/acknowledge = confirmed, shown on any item; at warning = estimated,
  shown with the touched item or on Generate and labelled "estimated".
  Touched items show warnings and worse; info waits for Generate.
* **Q6** `convert_side` keeps the tool unless one is passed; the op form offers
  one-step "Convert to ID and use T#" and "Use T#"; `tool_problems` checks
  kind, minimum bore and reach. Untouched preset defaults follow the new side.

PART_OVERCUT (confirmed) and PART_OVERCUT_SUSPECTED (estimated) from 5f85e8b follow the same policy.
A preview-only (uncommitted) prefix for unfinished rows would need a viewer hook;
today the committed geometry simply stays at the reliable prefix.

## UX-B2 applied, bead-contour finding, UX-B3 question (Claude, 2026-12-18)

UX-B1 itself landed from the workflow thread (5f85e8b); this entry adds what
it did not cover. TE-1..TE-6 are with the tool-editor thread.

**UX-B2 (done).** OD-only targets still fill to the axis. An ID bound with no
known exterior is drawn as a dashed outline only (`PartZones.outlines()`),
never filled. Both bounds fill between them; through holes stay open. Thread,
hole and non-profile groove targets get an "Approximate target" hatch layer
(zone `approx`, from `approx_outer` / `approx_inner`). `PartZones.confidence()`
carries coverage, the approximate fraction, the approximate feature ids and
outline_only. Hatch brushes now keep screen-pixel spacing at any zoom.

**Target sampling.** Feature chains are sampled at 0.0005 mm chord
(`CHORD_TOL`) instead of 0.02. On a steep wall the old chord sag showed up as
a 0.2 mm radial "gouge" in the viewer's overcut zone. `OVERCUT_CHECK_TOL`
(0.025) is unchanged and now has more margin.

**Finding on bead-contour (real, not an artifact).** The finish asks T2, a
right-hand VNMG, to descend the back-facing wall at Z-34 (Ø40 down to Ø30). A
trailing end edge cannot follow a vertical wall facing -Z, so it cuts the Ø40
shoulder by about 1.9 mm; the rough contour's CNMG does the same at about
4 mm. Both are suspected only because the end edge is estimated. This is a
planner reachability gap (W1): finish and contour roughing should skip or
refuse segments the end edge cannot reach, or leave them for a left-hand or
neutral tool. Not changed here.

**Example fix.** bead-contour and bead-recess T2 had I93 J52. J is I plus the
included angle (LinuxCNC; MCLNR 95/175), so VNMG at I93 is J128. Fixed in both
JSON files and `examples/make_examples.py`.

**UX-B3 (question for Codex).** `tools.edges.end_edge` ignores the tool's
I/J. With valid I/J the mounted end-edge angle is known (180 - J) and kappa is
I. Proposal: valid I/J plus a parsed insert counts as "insert with confirmed
mounting", so the edge is no longer assumed. Effect: the bead-contour finish
gouge becomes a confirmed `PART_OVERCUT` refusal (still about 1.7 mm with a
52 deg end angle). Agree, or wait for the TE-1 mounted-geometry work?

## Claude · 2026-12-18 · UX-B1 and TE-2 evidence (Codex priority checks)

**UX-B1 · bead-contour overcut is a real gouge by the trailing end edge.**
Reproduced on `examples/bead-contour.json` (T1 CNMG r0.8, rough_contour):
18.49 mm² of target cut away at the 0.05 mm grid. Isolation, re-sweeping the
same plan with cutter variants at finer spacing (window Z−36…−10 at 0.01 mm,
Z−35…−17 at 0.002 mm):

| cutter components | 0.01 mm | 0.002 mm |
|---|---|---|
| nose only | 0 | 0 |
| nose + insert body strip | 0 | 0 |
| nose + body + end edge | 18.492 mm² | 18.492 mm² |

Converged, so not sampling. The target and allowances check out (target r20
on the Z−10…−20 and Z−30…−34 lands; the cut reaches r16.4 at Z−19.5 and
r15.3 at Z−33.5). Cause: the contour planner moves the nose centre down the
R5 recess entry and the vertical Z−34 shoulder while feeding −Z. A 95° CNMG
has an end-cutting-edge angle of about 5°, so on any descent steeper than
that the trailing end edge sweeps the land behind it. The edge length (3 mm
default) only sets the extent; any positive length gouges. The finish (T2
VNMG) gouges the Z−34 shoulder land the same way, 1.03 mm², up to 2.1 mm
radially. Neither `rough_contour` nor `finish` limits descent by the tool's
end edge today. That is the planner fix still owed (stop or leave material
where the slope exceeds the end-edge angle and report it unreachable).

Applied (commit on the integration branch):
* `check_plan` now reports cuts into the finished part from the same target
  columns as the viewer (`geometry/part.py target_columns`) and the raw
  cutting contacts. Validation tolerance `OVERCUT_CHECK_TOL` = 0.025 mm
  radial (chord sag 0.02 + noise) and one column at walls, independent of
  the viewer's 0.02 display tolerance.
* `PART_OVERCUT` (refuse): automatic operation, a component that is a tool
  fact cuts in, target exact there. `PART_OVERCUT_SUSPECTED` (warning):
  estimated cutter geometry, nominal target (threads, holes, simple
  grooves) or operator-defined moves.
* The end edge is its own component (`end_edge`) and carries the edge
  model's `assumed` flag. Findings give max radial and axial intrusion,
  location, operation, deepest move, cutting component and confidence.
* Bead example now: rough Z−33.95…−31.85 (4.70 mm radial, 2.03 mm axial) and
  Z−23.05…−17.85 (3.98 / 2.18 mm), finish Z−32.0…−31.4 (2.11 / 2.18 mm), all
  `PART_OVERCUT_SUSPECTED` by the estimated end edge. With the T1 end edge
  entered by the operator they become `PART_OVERCUT` refusals.
  Regression: `tests/core/test_overcut.py`.
* TE-1 note: T2 has front 93° / back 52° in the tool record, but edges.py
  does not yet treat table angles as mounting facts. Once TE-1 derives one
  mounted geometry, the finish gouge should become a confirmed refusal.

**TE-2 · face-groove references were not consistent; fixed.** Before:
planner and material sweep always used the inner corner and ignored
`face_ref`; the post added the Q tip to the inner nose centre. With a 3 mm
blade on a Ø40–Ø46 groove the posted plunge was X40.0 (inner, right), X40.4
(center Q7) and X40.8 (outer Q3). An outer-measured offset would have cut
Ø34.8–Ø40.8 while plan and preview showed Ø40–Ø46. Unequal corner radii were
not modelled.

Fixed by the tool-editor thread's shared conversion (PR 24,
`convlathe/tools/face_blade.py`, corner radii in `extra["corner_radii"]`). I
had built the same fix in parallel and withdrew it in favour of PR 24. My
check, `tests/planners/test_face_groove_reference.py`, now runs against PR
24: inner Ø40 / center Ø43 / outer Ø46 post X40 / X43 / X46 with the floor at
Z−3.000, removal is identical column for column (corners included), and the
replay round trip matches the plan, for radii 0.2/0.2, 0.2/0.4 and 0.4/0.1,
single plunge and stepped Ø40–Ø52.

## Claude · 2026-12-18 · TE-1…TE-6 applied (tool editor follow-up)

Per "Approved UX build decisions · 2026-12-18". Branch
`claude/project-thread-mnyyy2`, PR into `claude/project-thread-nzq8j0`.
Stayed out of `geometry/part.py` and the overcut part of `check_plan`.

* **TE-2 (first).** `tools/face_blade.py` is the only face-groove reference
  conversion: blade = front `z_end` + inner edge `r_lo`, plan point
  `P = C − nr·tip(Q)` with `C` the inner / center / outer reference.
  `planners/face_groove.py` plans in blade terms and converts through it;
  `material/cutter.py` builds the blade from it with each corner's own radius
  (`extra["corner_radii"]`); the preview draws it; the post is unchanged (it
  already writes `P + nr·tip(Q)`). Reference = `extra["face_ref"]`, else Q
  (2 inner, 3 outer, 6/7/8 center). Test: 3 mm blade, corners 0.2/0.4, inner
  Ø40 / center Ø43 / outer Ø46 post X40/43/46 and remove identical material.
* **TE-1.** `tools/mounting.py`: LinuxCNC "clockwise from a line parallel to
  Z+", read along each edge toward the tip on physical axes, reproduces
  Industry's RH OD I95/J175 and gives LH OD 85/5, RH ID 265/185, LH ID
  275/355. Catalog values are mounted once for the tool's pose (from Q); the
  preview draws stored angles as they are (no reflection). Imported I/J are
  never rewritten; `mounting.check` shows a note in the editor (e.g. Industry
  T1 Q3 I95 J175). **Pushback / needs a machine look:** the docs give one
  sentence and no per-orientation examples, so please confirm in AXIS on the
  controller that a Q3 bar with I265 J185 draws correctly before we rely on it.
* **TE-3.** `planners/capacity.py`: radial depth vs `extra["groove_depth"]`
  (OD/ID groove, form, part-off from the entry surface to the deepest cut),
  axial vs `reach` (face-groove depth, ID-groove reach from the bore entry),
  `min_bore` for ID grooves. Known shortfall refuses `BLADE_CAPACITY`; unknown
  is info `BLADE_CAPACITY_UNCHECKED`. Not yet: `profile_groove.py` and drill
  depth vs flute reach.
* **TE-4.** `tools/kinds.py` `APPLICABLE` + `effective(tool)`, used by the job
  planner, `tool_for`, `cutter_for`, post, check cache key, native replay and
  the preview. The editable record keeps everything; the editor lists stale
  fields.
* **TE-5.** `tools/library.py`: `CONVLATHE_TOOL_TABLE` > controller tool.tbl
  > selected snapshot > `%LOCALAPPDATA%\ConversationalLathe\machines\Industry-ZX\tool-library.json`
  > dated cache > templates. Snapshot = tool catalog format + profile, source,
  export date; offsets refused. Writes only from "Save snapshot from controller
  table". "Connected controller" here is the local tool.tbl file, not a live
  LinuxCNC session; T conflicts get a free number and say so.
* **TE-6.** 33 templates: 60° partial and full profile (metric/UN) OD/ID, ACME
  OD/ID, 30° trapezoidal OD/ID, NPT OD/ID, 55° geometry-only; groove 1/16,
  3/32, 1/8 in, 2/3/4 mm square, full radius, custom; part-off 1/16, 3/32,
  1/8 in, 2.2/3.1 mm. `blade_shape` is metadata only (the cutter still uses
  width + corner radii).

## End-edge reach limit in the planners (Claude, 2026-12-18)

Follow-up to the bead-contour finding above (requested by Jacob via the
coordinator). Finish, contour roughing and layer roughing no longer drag the
trailing end edge through the part behind a back-facing wall.

* `planners/reach.py`: `edge_floor()` = lowest nose-centre height at which
  the material model's own `end_edge` component (`cutter_for`, so the
  `tools.edges.end_edge` priority and any UX-B3 ruling apply automatically)
  stays out of the protected surface. `END_EDGE_LIMITED` (warning) reports the
  lifted Z spans, the largest lift and whether the edge is estimated, and
  asks for a left-hand or neutral tool for that stock.
* `rough_contour` and `rough_turn`: every pass envelope is raised to that
  floor over the part (+ allowance). In `rough_turn` the stock left is
  already reported by `INACCESSIBLE_STOCK`, so the lift goes to stats only.
* `finish`: the pass's reference profile is lifted, not the nose path: on
  the height field, E' = max(nose envelope, floor + pad) in the lifted zones,
  and the lifted reference is the disk erosion of E'. Its offset (what the
  planner and a G41/G42 controller produce) is the opening of E', at or above
  the floor; the pad (0.31 x nose radius + 0.003 mm) covers the corner
  rounding. Short polyline segments are dropped conservatively so the
  controller does not round tiny corners differently. Compensation Off uses
  the tip translation instead of the disk. Bead-contour replays with zero
  mismatches under Control, Computer and Off, and no PART_OVERCUT remains.
* The floor's vertical drop where the modelled usable edge ends is limited
  to 80 deg in the cutting direction (upward, conservative).
* Lifting only applies over the profile itself (not where the nose rolls off
  a chain end), so plain profiles are unchanged.

Behaviour change to note: bead-contour / bead-recess now leave the pocket
behind the Z-34 wall (and the back of the R5 bead) for another tool, with an
END_EDGE_LIMITED warning, instead of gouging the Ø40 shoulder. If UX-B3
makes valid I/J count as tool facts, the floor follows automatically.

## UX-B3 applied: one physical end edge (Claude, 2026-12-18)

Applies Codex's UX-B3 response (67b8a02).

* `tools/edges.end_edge` now returns one physical segment: `tangent` (where
  the edge leaves the nose arc), `direction`, `end` (tangent + usable length
  along the edge), `reach` (projected Z from the nose centre), with angle and
  length resolved independently (`angle_source`/`angle_assumed`,
  `source`/`length_assumed`; `assumed` = either). Order per property:
  operator, manufacturer (`mfr_end_angle` added), then for the direction
  validated mounted I/J, insert+kappa, 3 deg default; for the length the
  half-edge estimate, 3 mm default.
* Mounted I/J validation: both given, `mounting.check` agrees with Q,
  unmounted to RH OD 0 < I < J < 180, J - I within 2 deg of the shape's
  included angle when known, and the derived edge trails away from the cut
  and rises away from the work. Direction comes from
  `mounting.edge_direction(J)` (no global 180 - J). It stays provisional:
  `mounting.CONVENTION_VERIFIED = False` until the TE-1 controller check,
  and confirming also needs `mount_confirmed`.
* Consumers: `material/cutter.py` sweeps exactly tangent -> end (polygon from
  the nose centre, insert body above the edge); `gui/tool_preview.py` draws
  the usable edge between the same endpoints; `planners/reach.py` follows
  automatically; radial `rough_turn` steps by `reach`, not by length along
  the edge (STEPOVER_LIMITED now says both).
* Behaviour changes: a half-edge length is always an estimate, so
  "insert+mounting" no longer makes the whole edge known; an operator length
  with no angle (or a manufacturer length) keeps an estimated angle. Such
  edges give `PART_OVERCUT_SUSPECTED`, not refusals, and do not prove ribs
  cleared for rapids.
* Tests (`tests/core/test_end_edge.py`): endpoints for RH/LH x OD/ID, the
  steep 52 deg bead T2 edge (length along the edge vs Z reach), length-only
  override, invalid and wrong-pose I/J, bead T2 suspected (I/J, no size) vs
  confirmed (operator length and angle) with the finish limit off, and the
  END_EDGE_LIMITED warning with it on.

Open for the TE-1 machine check: compare the LinuxCNC 2.9 angle convention
with the AXIS 2.9.10 renderer (the apparent Z sign difference) in a common
frame, then set `CONVENTION_VERIFIED`.

## Thread program templates (2026-12-18, branch `claude/project-thread-w7mrzu`)

Data phase only; templates are built after the UX rework round. Details and
tables: `docs/build/thread-templates/`.

* **T1 Metric 4h source.** The 4h table is generated from the ISO 965-1
  formulas in the vendored `thread_data.py` and is not yet checked against a
  published ISO 965-2 / ASME B1.13M table. Templates stay provisional until it is.
* **T2 Trapezoidal 7e source.** No public ISO 2903 / DIN 103-4 limits found.
* **T3 Thread relief.** ASME gives no relief dimensions for inch threads.
  Proposal: relief d = minor max - 0.1 mm, width 3P rounded up to the blade
  width; DIN 76-1 form A for metric if a source is supplied.
* **T4 Insert form.** Partial profile 16ER A60/G60 by default; full profile
  per pitch is needed for the 3A UNR root radius.
* **T5 Planner contract.** Thread feature gains `pd_target` and the tool
  gains `tip_radius` / `tip_flat`, so cut depth comes from the PD target
  (mid-zone) instead of the class minor max. Template also stores the
  resolved `d_root` for review.
* **T6 Vendored Acme allowance.** `_acme_limits` applies `0.006*sqrt(D)`
  at the nominal D; B1.5 (H28 Part III Table XII.5) applies it by size range
  at the mean of the range. The code's 5/16-14 and 7/16-12 PDs are 0.0004
  and 0.0003 in BELOW the H28 values (direction corrected after Codex's review). Owner of the fix: Industry-CAM-Engine (`models/thread_data.py`).

### Thread templates built (2026-12-18)

Built per T1-T6 (`docs/build/thread-templates/README.md` section 8). Two core
changes for Codex to review: (1) `material/cutter.py` models a threading tool's
nose centre one nose radius behind the planned tip point (thread moves are
`ref="tip"`); before this the section cut one nose radius deep and flagged
overcut. (2) `geometry/part.py` takes a thread's target at `d_root` when the
feature carries one. **T7 question:** should `d_root` stay a stored derived value
on the feature (it goes stale if the tool changes until replanned), or should
the target read the planner's resolved root?

## Claude · 2026-12-18 · G05-Q1 default changed by Jacob

Jacob ruled "warn" for an unreachable profile groove. The default `intent` is
now `partial`: the reachable work is planned and `PROFILE_PARTIAL` (warning)
shows where and how much remains. `intent: complete` still refuses with the
partial work offered; rough / cleanup / rough_finish are unchanged. This
replaces "complete (default)" in the 24ecf19 table above. M10-Q1 and M12-Q1
stand as Codex answered and as applied.

## 2026-12-18 Visual debug tool now matches the mill (Jacob request)
- F12 = element codes overlay (convlathe/gui/inspect.py, ported from Conversational-Mill
  convmill/gui/inspect.py): dashed blue containers, solid orange controls, short codes
  (S steps, T tree, V view, P playback, Q quick entry, I form, F findings/NGC, R review,
  E start card, W window). Shift+F12 = legend window (Code/Element/Text).
- Codes are append-only in convlathe/gui/inspect_codes.json; register new widgets with
  `python -m convlathe.gui.inspect --update-codes`; `--sheet DIR [job.json]` captures screenshots + names.txt.
- The old in-viewer toolpath/material debug layers moved to Ctrl+F12 (View > Toolpath debug layers).

## Claude · 2026-12-18 · TE-1 angle conventions applied (Codex offline AXIS results)

Per Codex "TE-1 · Offline verification" (0c8dc22). `tools/mounting.py` now
stores and reads angles **with their convention** in
`extra["angle_convention"]`:

* `axis` = LinuxCNC/AXIS values; edge outward along `(cos a, sin a)` in
  (Z, radial X). Catalog/editor/templates write these (MCLNR RH OD = I85 J5,
  RH ID = I275 J355). The earlier CAM-intermediate values are gone.
* `industry-local` = Industry `ice` table lines; converted to AXIS only for
  diagonal Q (Q1 a, Q2 180−a, Q3 180+a, Q4 −a) and written back raw.
* missing = unknown (older saved jobs, plain tables, `thread_templates`
  tools): never converted, drawn provisionally, ignored by the end-edge
  direction (falls back to insert + kappa).

Raw table I/J are kept on import (`tooltable.to_project_tool`, caller may
pass `angle_convention="axis"` for a stock LinuxCNC table);
`entry_from_project_tool` converts AXIS → Industry local for `ice` lines.
Regression fixtures: LinuxCNC sim `lathe.tbl` Q1–4 (I95/155, 85/25,
275/335, 265/205 → one 60° wedge) and Industry T1 Q3 / T4 Q2 I95 J175.
`CONVENTION_VERIFIED` stays False: the installed-controller check is still
open. `tests/core/test_end_edge.py` helper now tags its tools `axis`.
**Note for the core thread:** `thread_templates` builds tools with
I93/J148 untagged; tag them with a convention if they should drive edges.

## 2026-12-18 Single-step preview playback (Jacob request)
- Readout row: ⏮ / ⏭ buttons either side of Play step one motion move and pause playback;
  the first step forward from the full-path view shows move 1. No bare-key shortcuts (they
  would steal typing in number fields). F12 codes appended (P9 step_back, P10 step_fwd); existing codes unchanged.
- Read Codex notes 0c8dc22 / 3b0c38e: PR 29/31 accepted; feed-proportional playback noted as a future option.

## 2026-12-18 Playback rescale + NGC highlighting (Jacob request)
- Jacob clarified the 25 % request: the new 100 % is a quarter of the old 100 %. PLAY_BASE_MS 60 -> 240,
  default 100 %, slider 1–200 %. QSettings key renamed playback_speed -> playback_pct so old-scale values are ignored.
- NGC viewer (convlathe/gui/gcode_view.py) uses the Industry GUI Edit tab highlighter colours
  (Industry gui/edit_tab.py GCodeHighlighter), a line-number gutter and the Edit tab's playback line
  highlight (#4a90d9, alpha 100). Lathe additions: G33/G76 and G7/G8 colours, J/P/Q/L/E/H/D words amber.
  Light theme darkens the colours. F12 code appended: F9 ngc.text.gutter.

## 2026-12-18 T7 follow-up (Codex review 7832366678)
- Multiple thread ops on one feature: each op resolves its root with its own tool; the last
  enabled op sets the finished root/target (`pd_target.thread_roots` / `resolved_root`).
  THREAD_FINAL_OP (info) names it; THREAD_ROOT_BELOW_FINAL (warning) when an earlier op cuts deeper.
- Flank angle without metadata: `pd_target.tool_flank_angle` (extra.flank_angle, else insert code
  ACME 29 / TR 30 / A60,G60,ISO,UN 60) feeds both the cutter and the planner. THREAD_TOOL_ANGLE
  (warning) when the tool angle is unknown or off the form by >0.5°. Tested for 29° Acme and 30° Tr
  flat tips with no flank_angle. Details: docs/build/thread-templates/README.md section 9a.

## 2026-12-18 Preview D · thread sections (Codex preview-architecture.md, Preview B/D thread items)
- `convlathe/threads/section.py` (no Qt): `resolve(job, feature)` once per thread from `planners.thread._resolve`
  (side: explicit `internal` flag, else feature side), the T7 root of the LAST enabled thread op
  (`pd_target.resolved_root`) and that op's tool tip. `profile(theta)` = finished axial boundary: design-form
  flanks, tip flat / tangent radius / sharp V at the root (nominal, flagged, when no tool), crest clipped on
  the (tapered) crest envelope, sharp crest where flanks meet first. Tool form is never sheared by the taper.
  Phase: combined grooves every P, shifted hand x L x theta / 2pi from a groove centred on z_front at theta 0;
  opposite half = theta pi (single start half-pitch stagger, two starts align). Absolute clocking always
  "Phase illustrative". `regions(theta, caps)` clips against the other same-side feature bounds (chamfer,
  shoulder, relief) by an exact piecewise-linear envelope.
- `working_end(tool)`: thread-point anchor (0, 0), flat endpoints (+-F/2, 0) or round centre (0, R) with
  tangencies (+-R cos a/2, R(1 - sin a/2)), from `effective_tip`. `tool_preview._thread` draws it for
  thread_od/thread_id and emits Marker("thread_point"); the generic Q tip marker stays (diagnostic, dotted).
- `gui/thread_layer.py`: layer "Thread sections" replaces the approximate hatch over a resolved thread
  (mask = thread band, plus the core unless another nominal feature is there). Teeth in part fill, grooves as
  stock while the shown stage's incoming material fills them (sampled from the stage section), else empty.
  Overcut stays on top. LOD: < 3 px per pitch -> band + crest/root outlines, back to teeth above 5 px; cue
  text above 12 px.
- geometry/part.py thread side now uses the planner's rule (Codex Preview D internal case). Same Ø40 bound
  either way; validation otherwise unchanged.
- Evidence: tests/core/test_thread_section.py (Codex fixtures: three crest widths, all 70 templates P/4 at PD,
  M3x0.35 crest, NPT envelopes + axial pitch 1.814286, 1:16 taper, two-start alignment, quarter-turn hand,
  ID by side or flag, chamfer/relief clipping, Acme +-0.71886233, Tr +-0.665, R0.2 tangencies OD/ID editor =
  cutter, tip_radius 0.05 -> 0.17 moves the nose 0.12 with the thread point fixed, posted text unchanged);
  tests/gui/test_thread_layer.py (LOD hysteresis, mask, layer toggle).
- Not done here (Preview E): pass-by-pass groove removal, G33 vs expanded G76 section comparison.

## 2026-12-18 Preview PR A · one execution sequence (Codex preview handoff)
- convlathe/preview/sequence.py (Qt-free, read-only): Span per predicted motion seeded from the job
  planner's start pose; native G76/G83 children expanded once from Move.expand, addressed by parent
  move id + child ordinal (`<parent>#k`), G76 thread_start kept apart from stroke/pass, G83 feed pecks
  counted; zero-length spans kept; events (first_tool/tool_change/stop/dwell/spindle) at their execution
  position; tool tracked from events (park = outgoing tool, approach = incoming, park keeps last tool);
  custom blocks, unexpanded cycles and unknown start = explicit gap, never connected.
  controlled_point() normalizes centre vs tip references before any duplicate test.
  Cursor + step/seek/locate (binary search on cumulative times, for PR C).
- GUI: slider positions = spans; the viewer draws paths from spans (all 30 two-start strokes, no false
  diagonal); explicit seeks work at span 0; Play from overview starts at the first approach; replan
  stops the clock; NGC highlights only the G76/G83 line for cycle children; readout shows T, start,
  pass/peck and "(predicted)".
- Measured: two-start fixture 128 spans / 30 strokes; G83 fixture 14 children (9 rapids, 5 pecks, bottom
  Z-20); sleeve-solid 124 spans, tools 1→4→1→2→3→5, last two park spans keep T5. Plan/NGC unchanged.
- Next: PR C (distance-based continuous timing), then PR B (mounted tool). Preview D runs in its own thread.

## 2026-12-18 Preview PR C · continuous distance-based playback
- convlathe/preview/timing.py Player (Qt-free, injectable clock): at 100 % a feed moves 20.83 mm/s
  (5 mm in 240 ms, the PR 37 pace), rapids 2x; slider 1–200 % scales preview time and rebases without
  moving the tool; zero-length spans take no time; exact Line/Arc point_at (both senses, full circle);
  stall capped at 0.1 s; binary-search seek; stops exactly at tool change / first tool / programmed
  stop (paused at the end of the outgoing tool's park), then Play resumes. GUI timer = 16 ms frames.
- Zone loops cached per zones object + radial cap (operation-boundary stall).
- Offscreen desktop numbers (not the lathe PC): sleeve-solid frame median 2.2 ms, p95 7.5 ms, first
  op-boundary max ~52 ms (24 ms once cached); synthetic 10,000-span path median 9.7 ms, p95 11.7–16.4 ms.
- Not done (optional per doc): equal-time-per-move mode, feed-proportional mode, path chunking.

## 2026-12-18 Preview PR B · mounted tool in the playback view
- convlathe/preview/tool_shape.py (Qt-free): physical contours only (insert, cutting/usable edges,
  estimated holder) taken from the editor's tool_geometry, cached by the full tool record. Anchor by
  move meaning: centre refs → planner nose centre; drill → drill point (hidden turning radius ignored);
  threading → "thread_point" marker (built by the thread-section thread in tool_preview) else tip;
  other tip refs (Quick Moves) → controlled point. Placement = sampled reference + (p − anchor), no
  rotation, active side only.
- SectionView: persistent QGraphicsItemGroup moved with setPos per frame (filled insert, yellow cutting
  edge, translucent dashed holder), non-pickable; View layers "Tool at the playback position" and
  "Tool holder (estimated)"; selecting an operation shows its tool at its first approach; the old
  nose circle/crosshair is now Ctrl+F12 only (or the fallback with "Tool outline unavailable").
- Tests: face blade inner Q2 / center Q7 / outer Q3 with 0.2/0.4 radii all give the edge
  (−3, 20.2)–(−3, 22.6); turning nose/tip anchors; converted drill with r 0.7937 Q2 still anchors at
  the point; cache invalidates on record changes; GUI anchor = span point.
- Remaining from the plan: PR E (progressive stock), optional feed-proportional timing, path chunking.
- Preview E cached-inspection defect fixed: MainWindow publishes the expected refine key before
  Refiner.request (hits are delivered synchronously), and a hit supersedes outstanding work so a late
  result for an older window cannot replace it. Test reproduces Codex's A → B → cached A sequence
  (fails before, passes after).

## Claude · 2026-12-18 · Codex findings applied (Quick Moves entry, drill reference, thread starts)

* **Quick Moves entry** (Codex 9157261). `res.start` is now the incoming pose,
  or the typed `from`, which the job planner positions to and checks. It is
  never the first destination, so no synthetic rapid to a cut endpoint, with
  or without stock. Typed tip coordinates convert once to the nose-centre
  frame through `tools.orientation.tip_offset`, which the post and both
  replays share, so the post writes the typed values. After a tool change the
  incoming pose is park; an inherited tool continues from the previous end.
  An unknown start refuses `QM_START_UNKNOWN`. Tests:
  `tests/planners/test_quick_moves_entry.py`, covering first feed,
  incremental feed, arc, rapid, dwell then feed, tool change, From, inherited
  and reselected tool, removal, and nr 0.8 / 0.
* **Drill reference** (Codex ea83a25). `tools.kinds.effective()` sets a
  drill's nose radius to 0, so a hidden turning radius and any Q never
  translate the drill point. The editable record keeps both. Post, interp
  replay and native replay all use `tip_offset`. Test:
  `tests/post/test_drill_reference.py`. Fresh, converted Q7 and converted Q2
  drills, plus the 0.4 default, post identical raw X/Z (on axis, bottom
  Z−20), explicit and native, mm and inch, and the replay compares clean.
* **Thread starts** (Codex 605b597). Strokes carry explicit identity in
  `cycle["thread"]` (start, pass, spring, full, parent) for both G33 passes
  and G76 children. `check_starts` groups by that identity and never decodes
  `pass_id`. It checks late entry for every stroke against the common datum,
  with or without stock, and reports start and pass. Phase is checked on
  actual corresponding entries modulo the lead, and end coverage on
  full-depth strokes only. Missing, unexpected and unidentified starts
  refuse. Posted text and finding codes for every example are unchanged.
  Test: `tests/planners/test_thread_starts.py`. It covers the late-entry
  reproduction without stock (explicit and native), per-start pass grouping,
  missing start, duplicated phase and stripped identity.
* Forwarded: T7 relief resolution goes to the thread-templates thread, and
  the preview architecture plus the intermittent F12-inspector segfault go
  to the UX thread.

## 2026-12-18 Preview E · progressive stock and inspection replay (Codex preview handoff)
- convlathe/preview/stock.py (Qt-free) StockReplay: stock at a cursor (span, fraction) = checkpoint
  before the span + spans applied one by one from their own start pose (the pose before the swept
  motion), each with its operation's effective tool and the parent's `removes`; the partial span is a
  copy of its Move ending at Span.point_at(fraction) (exact line/arc). Seeds: Plan.incoming per
  operation block at base resolution, declared setup for an inspection window. Checkpoints every 32
  spans plus a rolling one at the last cursor, LRU-bounded at 200 000 columns. Rewind uses the nearest
  earlier checkpoint, never a backwards sweep. All work on private copies with check_holder off;
  Plan.incoming/section and findings are never written (tests assert it).
- Baseline: replaying all spans from setup reproduces every Plan.incoming and Plan.section exactly on
  all 8 examples; window replays equal a whole-part replay column for column at aligned origins.
- high_res_section now uses the same replay: fixes the feed-first seed (test reproduces the Quick
  Moves case: old op-local replay left the first cut as MATERIAL), skips spans by travel extent
  including start pose and arc extrema, polls cancel between spans (incl. G76/G83 children; a cancel
  on the 2nd poll stops at the 2nd poll), holder checks off on the display section only. Two-start
  final over Z−12..−2 at 0.01 mm: 3.22 s → 0.19 s on this container.
- GUI: View › "Stock removal during playback" (QSettings progressive_stock, default on). The stock
  label sits in the view header: "Stock: as declared" (whole job), "before operation", "during
  operation, move k/n", "after operation", "previous operation · updating…" while a new operation's
  stock is pending. Label and image change together. Base updates come from a coalescing worker
  (newest request replaces the pending one, a running job is not starved), spaced ≥150 ms; zones and
  loops are traced in the worker, the GUI only swaps stock layers (paths, tool, cursor stay alive).
  The 0.001 mm inspection layer follows the cursor once paused (debounced), keyed by stage + span +
  fraction; moving the cursor drops it at once. Stage refinement never paints over progressive stock.
  App sets sys.setswitchinterval(0.001) so pure-Python workers do not starve painting.
- Offscreen desktop probe (container CPU, 200 %, 12 s of play): sleeve-solid 55 fps with stock on vs
  60 off; bead-contour 49 fps; worker job median 60–70 ms (zone tracing ≈ 56 ms of it, replay ≈ 2 ms);
  max _play_step 3–7 ms (operation boundaries no longer rebuild synchronously while stock is on).
  Not measured on the lathe PC.
- Not in this PR: pass-aware thread removal (Preview D/thread-section thread owns phase), optional
  feed-proportional timing. Thread passes sweep like any other cut in the 2D section today.
## 2026-12-18 T7 follow-up (Codex review 7832366678)
- Multiple thread ops on one feature: each op resolves its root with its own tool; the last
  enabled op sets the finished root/target (`pd_target.thread_roots` / `resolved_root`).
  THREAD_FINAL_OP (info) names it; THREAD_ROOT_BELOW_FINAL (warning) when an earlier op cuts deeper.
- Flank angle without metadata: `pd_target.tool_flank_angle` (extra.flank_angle, else insert code
  ACME 29 / TR 30 / A60,G60,ISO,UN 60) feeds both the cutter and the planner. THREAD_TOOL_ANGLE
  (warning) when the tool angle is unknown or off the form by >0.5°. Tested for 29° Acme and 30° Tr
  flat tips with no flank_angle. Details: docs/build/thread-templates/README.md section 9a.

## 2026-12-18 Thread dimensions resolved once (Codex "T7 follow-up · Resolve thread dimensions once")
- `convlathe/threads/resolve.py` `resolve_thread` = the one resolution (designation, form, pitch,
  diameters, each enabled op's effective tool, final root). Planner, relief, target, setup sheet, post use it.
- Conflicting stored pitch/form vs designation: THREAD_INPUT_CONFLICT + THREAD_RELIEF_UNRESOLVED
  (refuse, output blocked); GUI bar "Use custom thread" / "Restore standard".
- Missing final tool: root/relief unresolved, no stand-in; disabled final op skipped; ROOT_STALE
  only vs the final root; per-op roots keyed by op id. Your repro (pitch 3.5) now refuses.
- Fixtures in tests/core/test_thread_templates.py incl. independent post diameters.
  Preview section tests (docs/build/preview-architecture.md) are the preview thread's; the no-conflict
  relief = root - 0.10 case is covered at target_columns level here.
  Details: docs/build/thread-templates/README.md section 9b.

## Rev 5 · R2 profile stages (2026-12-18)

Built on branch `claude/project-thread-42cdax` (PR into nzq8j0). Readings
taken while building; say if any is wrong:

- R2-Q1 · Stage identity. Stage units use `parent#stage` ids on moves,
  incoming stock and NGC; findings keep the parent id plus `stage`. GUI hooks
  map stage ids to the parent for selection.
- R2-Q2 · Intermediate finish cuts are planned on a 0.005 mm height field
  (box-dilated stock envelope, then the nose disk), posted as short lines
  under Computer compensation even when the final cut uses Control. Only the
  final sizing cut is an exact analytic offset. Undercut (overhanging)
  geometry cannot be represented by the height field.
- R2-Q3 · Finish-only with several cuts takes the profile's X/Z allowances
  as the explicit incoming finish stock; it does not yet derive the starting
  envelope from incoming material.
- R2-Q4 · Auto face front treats any unknown space in the band in front of
  known material as Unknown (single pass). A `stock` declaration (not a
  blank) leaves the space in front of it unknown, so Auto is Unknown there
  until a blank or measured front is given.
- R2-Q5 · Integrated-face rough profile opens its front end to face Z + Z
  leave + 0.5 mm so the face-leave ring outside the rim is removed before
  the joined finish.
- Not in R2: entry cushion (R3; feed approach stays `lead_in`), inspector
  (R6), extent editing (R7). The finish lead-out still runs 1 mm past the
  profile end along its tangent (existing behaviour; R3 owns leads).

## Rev 5 · R3 shared entry approach (2026-12-18)

Applied per docs/build/decisions-applied.md "Rev 5 · R3". Readings taken while
building, for Codex to confirm or correct:

- **R3-Q1 transition placement.** The feed approach is placed at the requested
  distance before predicted contact in both directions: a short entry extends
  G1 back along the rapid route, a long straight entry lets the rapid continue
  through known air. Positioning clearance stays the planners' rapid
  positioning distance and never shortens the approach. Alternative reading:
  never tighten (feed from the positioning point whenever that is longer).
- **R3-Q2 conservative bound.** Available air = measured − (½ section column +
  chord tolerance); placement adds a .003 mm rounding pad and checks four
  ±.003 mm shifted paths. A grazing surface moved posted contact by about
  .003 mm for a .0012 mm Z rounding, which is why the shifted check exists.
- **R3-Q3 peck returns.** A groove chip-break rapid straight back along the cut
  just made, followed by feed continuing that cut, is not a new entry (its own
  rule, like drill pecks). It stops .2 mm short of the previous bottom today.
- **R3-Q4 Control compensation.** Placement does not move controller-
  compensated entries; the posted check reports `ENTRY_COMP_UNVERIFIED` when
  the replay cannot reconstruct the nose, offering Computer compensation.
- **R3-Q5 a short entry with no room behind it** keeps the plan as generated
  and refuses with requested, available and the rapid route length behind it
  (`extendable`); it does not choose a different entry by itself.

## Rev 5 · R9 thread form and Target/Stock display (2026-12-18)

Applied per docs/build/decisions-applied.md "Rev 5 · R9". Readings taken while
building, for Codex to confirm or correct:

- **R9-Q1 provenance of search results.** Verified only where an OD template
  row exists and is verified (UN 3A, Acme 3G). Every internal class, metric
  4h, Tr 7e, NPT and UN/Acme sizes without a template row are labelled
  provisional with the thread_data source.
- **R9-Q2 what a selection sets.** Designation, form, pitch, class, major and
  PD midpoints and minor limits of an external size; nothing else. An
  internal size gets the nominal definition and the default internal class.
- **R9-Q3 last full-depth Z** is where the shallowest full-depth stroke of any
  start ends in the current plan (End Z before a plan exists). There is no
  pullout taper in either strategy today, so it equals End Z.
- **R9-Q4 suggested approach** = current approach + the shortfall of the worst
  stroke entry against the Z acceleration distance (or 1 µm past the work when
  the entry is inside it), rounded up to .020 in / 0.5 mm. The compound shift
  cancels because it does not depend on the approach.
- **R9-Q5 Stock at cursor** keeps the approximate-target hatch over the
  thread band, so the planar sweep is not mistaken for cut flanks.

## Rev 5 · R1 trust in dimensions and output

Built on `claude/project-thread-6fcr7h` (see docs/build/decisions-applied.md "Rev 5.2 · R1"). Readings taken where the review left room, for Codex to confirm:

* **R1-Q1 · Draft files.** Blocked output is never written as `<name>.ngc`. The GUI writes nothing; the CLI's `--draft` writes `<name>.draft.ngc` with a DRAFT banner. Is a draft file from the GUI wanted too, or is the NGC tab's labelled text enough?
* **R1-Q2 · Generated names carry units.** Quick journal names are written once, in the units typed, with the unit word ("Ø1.25 in"). They are not renamed when the view changes; user-edited names are never touched.
* **R1-Q3 · Pending entries on Generate.** Generate commits debounced fields, then offers *Correct it* (focus, no generation) or *Revert and generate*. No "generate with last valid values" option.
* **R1-Q4 · Cycle result timing.** The "Auto → G33 · reason" line is shown only for the current revision; after any edit it reads "Generate to see which cycle is used".
* Not done in R1: moving undo merge keys / clean state into `model/service.py` (engineering row 3). Left for whichever stream next touches undo.

## Rev 5 · R6 quick turning and profile inspector (2026-12-18)

Branch `claude/project-thread-q5ykjo` (PR into nzq8j0). Readings taken while
building; say if any is wrong:

- R6-Q1 · Quick Turning now creates one `profile` operation on a new span
  (api.quick_profile). The desktop no longer creates separate rough_turn +
  finish records; `cli.py` still does (api.quick_journal) until someone
  moves it.
- R6-Q2 · A tool number typed in Quick Turning that does not exist is added
  as an assumed template tool (`extra["template"] = True`) and flagged before
  commit; nothing is selected or qualified from it.
- R6-Q3 · A second Return on unchanged values does not add a duplicate; the
  Add button pressed twice does (explicit).
- R6-Q4 · The separate Rough/Finish/Contour presets are hidden from the Add
  menu but stay for labels of saved jobs; nothing converts saved records.
- R6-Q5 · Material to remove is shown in the inspector only for a measured
  stock front; Auto is resolved by the face planner at generation (R2).

## Rev 5 · R8 tool workflow, findings fixes, setup sheet, Help (2026-12-18)

Branch `claude/project-thread-ywj0hv`. Readings taken while building; say if any is wrong:

- R8-Q1 · Help example values are placeholders resolved from the example job at display time (`convlathe/help/topics.json`), so Help and Templates share one versioned job. Topic prose is hand-written.
- R8-Q2 · "Compare T numbers" compares job tools with the machine library (snapshot / tool table on disk) by direct T: kind, insert family, nose radius, Q. Advisory only; printed on the setup sheet.
- R8-Q3 · NGC overwrite asks only when the file changed on disk since this window wrote it, or when its name differs from the job file's (likely another job's program).
- R8-Q4 · Help unpinned follows the focused inspector field while the Help tab is visible; pinned keeps the topic.
- R8-Q5 · Face, drill and part link no feature (they plan from their own values), so their header says so instead of asking for a link.
- R8 finding for Codex · Inch posting of a metric G83 peck rounds Q to 4 decimals (5 mm → Q0.1969 = 5.0013 mm), and the controller's accumulated pecks drift from the plan (0.0053 mm at Z-17 over 30 mm), tripping CYCLE_EQUIVALENCE. The drilling example uses a 6 mm peck (as sleeve-solid does), which stays inside tolerance; the post rounding itself is unchanged.
## Rev 5 · R7 vertex editing and profile extents (2026-12-18)

Built on branch `claude/project-thread-xyqgt2` (PR into nzq8j0). Applied list
in `docs/build/decisions-applied.md` "Rev 5 · R7". Readings taken while
building; say if any is wrong:

- R7-Q1 · Break owner lives on the vertex (`break_owner: "previous"`, the
  hook R2's `slice_extent` already reads), so two ranges sharing a vertex
  always agree. A break is reported as cut twice or by nobody only when
  finish ranges overlap, or when the owner points at a range that does not
  exist (`BREAK_DOUBLE`, `BREAK_UNCLAIMED`, warnings).
- R7-Q2 · Display labels stay positional (A, B, …, as R2 resolves them);
  the stored identity is a persistent `v<n>` id. Inserting a row relabels
  the letters after it, but every saved range follows its ids.
- R7-Q3 · The Corner choice is edited in a row editor under the table (not
  a popup on the cell): Sharp / Chamfer / Radius with icons, size, ✕, the
  magnified sketch and Accept / Discard. The cell keeps a ▾ indicator and
  the typed C/R shortcuts.
- R7-Q4 · An arc span with a chamfer or radius at either end is refused
  (clear the corner first): `_break` handles two straight spans only.
- R7-Q5 · Finish refuses linked features whose ends do not meet within
  1e-6 mm (`CHAIN_GAP`) instead of concatenating them.
- R7-Q6 · A partial extent with contour roughing is refused
  (`CONTOUR_EXTENT`), and a one-Z range with layer roughing is refused
  (`ROUGH_EXTENT_SHOULDER`); both name finish only as the way forward.
- Not in R7: groove profiles in the vertex editor; general tangency solving
  and line-to-arc blends (later geometry work per §3 B step 6).

## Rev 5 follow-up · N1 G83 precision and R9 answers (2026-12-18)

Branch `claude/project-thread-9r4sei` (PR into nzq8j0). Applied list in
`docs/build/decisions-applied.md` "Rev 5 follow-up · N1".

**G83/G73/G81 precision.** The post now runs LinuxCNC 2.9.10's own cycle
loop (`replay.cycles.posted_drill_points`: posted units, float for float,
`cur = r - q; while cur > z: ...; cur -= q`, rapid delta .010 in or ×25.4 in
G21) on candidate R/Z/Q texts and emits the first one whose every peck,
return and final depth is within one output digit of the plan (half the
CYCLE_EQUIVALENCE tolerance, which is unchanged at two digits). Candidates,
cheapest first: Q at output decimals +0..+5 with R/Z at output precision, then
R/Z at the same decimals; at each, Q nearest then one last-digit unit deeper
(breaks a float tie at the bottom peck the way the plan resolved it). No
candidate → `POST_DRILL_NOT_EQUIVALENT` (refuse, explicit moves offered),
never a silent post. `PostResult.cycle_residuals` = worst |dz| per cycle.
`replay.cycles` and `qualify.compare` now expand in posted units too.

- **Regression kept** (`tests/post/test_g83_precision.py`): 5 mm pecks to 30 mm
  in inch now posts `G83 Z-1.1811 R0.0394 Q0.19685`; worst residual
  0.00082 mm (it is R's rounding, 1.00076 mm, carried through). The old
  Q0.1969 text still trips CYCLE_EQUIVALENCE (worst 0.0068 mm at the
  Z-28.75 return; first over tolerance near Z-17 as you found).
- A second defect of the same kind: 3 mm pecks R1→Z-35 (exact multiple) in
  inch, Q0.1181, gave 3 extra controller moves (a bottom-peck tie). Now
  Q0.11812, count equal, worst 0.00197 mm.
- Sweep of 8 320 synthetic cycles (G83/G73, pecks 0.1–12.7 mm, depths 3–300 mm,
  R 0.5–3 mm, up to 1 500 pecks, both units): no failures. Worst residual
  inch 0.00253 mm (`R0.0787 Z-0.1969 Q0.03938`, a tie-broken Q), mm
  0.00099 mm. Q decimals emitted: inch 1–8 (mostly 5–6), mm 0–7 (7 only for
  long or tie cases such as `Q0.20001` for 0.2 mm pecks over an exact 20 mm).
- **Independent check against source-built LinuxCNC 2.9.10 rs274** (simulator,
  not qualification evidence): 20 posted programs (G83/G73/G81, 0.5–6 mm
  pecks, up to 300 pecks, both units) match the plan move for move with
  `native.compare_plan`. Substituting the old 4-decimal Q gave 1–572
  mismatches in every inch case except the 6 mm peck (0 — why the Help
  example passed).
- G76: unchanged; its I/J/K/P already post at 6 decimals with the TC-6 tie
  guard and the existing equivalence tests pass.
- Pre-existing, not N1: with CONVLATHE_RS274 set, `test_native_replay.py`
  fails for bead-contour and bead-recess (explicit and native-cycle variants,
  ~0.005–0.010 mm near Z-36.2, line 423) on the integration branch before
  this change. It is skipped without rs274, so it has been hidden. Flagged
  for N2/N6 (compensated contour), not touched here.

**R9 answers applied.**
- R9-Q1, Q2: already as approved (provenance per size/side/class; selection
  sets definition and class only). No change.
- R9-Q3: last full-depth Z = per start the furthest full-depth stroke, across
  starts the earliest of those in the cutting direction (test for RH and LH,
  partial strokes ignored). The form now reads "Z… planned · End Z …
  requested" when they differ, "planned = End Z" when equal, "(End Z)" before
  planning.
- R9-Q4: unchanged, already rounded up to .020 in / 0.5 mm and independent of
  the R3 feed approach (it only reads the thread's own sync approach).
- R9-Q5: Stock and Overlay no longer leave the approximate-target hatch over
  the thread band (mask applies in every mode); the planar-model label is
  muted in every mode; Overlay's target outline is a thin (1 px) accent line.

## Rev 5 follow-up · N5 CLI/desktop creation and undo (2026-12-18)

Branch `claude/project-thread-2cxo9q` (PR into nzq8j0). Readings taken while
building; say if any is wrong:

- N5-Q1 · `api.quick_turning` is the one Quick Turning creator: it checks the
  entry, picks the default tool and maps stages, then calls `quick_profile`.
  The desktop bar and `convlathe journal` both call it, so the CLI now makes
  one OD/ID Profile (R6-Q1) with assumed template tools flagged (R6-Q2) and
  prints a line for each. The CLI gained `--side`, `--stages`, `--rough-tool`
  and `--direction`; a bad entry exits 2 with the same message as the
  desktop and writes nothing. `api.quick_journal` stays only as a legacy
  builder of the old rough_turn + finish shape (examples, old-record tests).
- N5-Q2 · Undo merge keys live in `DocumentService.transaction(label,
  merge=token)` / `svc.edit`: same token and label as the immediately
  preceding transaction, with nothing in between (no other edit, undo or
  redo), joins that step. Typing back to the starting value still leaves one
  step (unchanged from before). Labels: `undo_label`/`redo_label`; depth:
  `undo_depth`/`redo_depth`. Forms, the Document wrapper, `inspect` and the
  tests no longer touch `_undo`/`_redo`/`_saved_digest`.
- N5-Q3 · Clean state: `DocumentService.new()` and `mark_clean()`. The dirty
  digest now ignores the revision counter (it only moves forward for
  caches), so undoing back to the saved content reads clean again; before,
  any undo left the title marked `*`.

## Rev 5 follow-up · N3 entry tightening (2026-12-18)

Branch `claude/project-thread-7nv52l` (PR into nzq8j0). Applied list in
`docs/build/decisions-applied.md` "Rev 5 follow-up · N3". Readings for Codex
to confirm or correct:

- **R3-Q3.** Intent is a `Move.tag` (`chip_break`), set only by the groove,
  part and face-groove chip-break rapids; the `retract: full` mode never sets
  it. Geometry: previous motion a straight feed of the same op, the return
  within .003 mm of that line and not past its start, the next motion a
  straight feed of the same op going past where the cut stopped, no Control
  compensation. Drill pecks keep their own (unchanged) rule. Rapid
  interference checks still judge the chip-break rapid.
- **R3-Q1.** Reading of "intentional leads": the finish lead-in (`lead_in`,
  now tagged `lead`) keeps its length; it may still be extended if short.
  This changes one entry in `sleeve-solid` (ID finish was tightened before).
  Rough/face/groove entry feeds are generated, not operator leads, and are
  still tightened. Tightening already stopped at the first touch of unknown
  space; test added.
- **R3-Q2.** Posted check: an entry that fails only by the coarse bound is
  re-measured on a fresh 0.001 mm section (declared stock + the posted
  motion before it, inside the Z window the cutting components sweep around
  the coarse contact, arcs at .0005 mm chords). The refined answer replaces
  the coarse one for that entry in either direction. Cost 1–7 s per refined
  entry (full posted replay into the window), so it runs only on failures.
  Probe on sleeve-tube / sleeve-solid / groove-od, both units, requesting
  coarse available + ½ band on every material entry: 48 of 52 became ok.
  Refined contact within .0006 mm of the coarse one except the ID rough's
  third entry (.049 mm later: coarse conservative) and the 4 that stayed
  short, all the same entry:
  **One case for N6:** the OD finish face-climb entry (Z0.4 nose centre on
  the Z0 face, a grazing contact) refined to 3.464 mm against a coarse
  3.500 mm, i.e. the coarse bound (available 3.470, band .030) was
  **.0065 mm optimistic**. Coarse checks pass it with the default .635 mm
  request, so no motion decision changed, but it is the grazing case Codex
  named. Unresolved here; N6 owns the bound.
- **R3-Q4.** One `ENTRY_COMP_UNVERIFIED` per operation, naming it and the
  entries (move ids) whose nose could not be reconstructed; those entries
  are recorded as `comp_unverified`, never measured from the planned nose,
  `verified` false. If an op has unreconstructable motion but no entry among
  it, the finding names the first such move instead.
- **R3-Q5.** Order: extend feed back along the rapid route; if that route is
  too short and the rapids only link a cut of the same op to the next feed
  (no event, tool change or Control comp between), the links become feed
  (`adjusted: continuous`, same path); else refuse. The refusal states
  requested, available and the clear route behind; when the measured air is
  at least .010" it offers *Set feed approach to <available rounded down to
  .0001">* as a one-undo fix. Below the minimum no override is offered.

## Rev 5 follow-up · N2 profile finishing and face stock (2026-12-18)

Branch `claude/project-thread-xv6jou` (PR into nzq8j0). Priorities 2, 3, 5;
R2-Q2..Q5, R6-Q5. Applied list in `docs/build/decisions-applied.md`
"Rev 5 follow-up · N2". Planned motion and simulator runs only.

**Priority 2 · intermediate finish cuts (R2-Q2).**
- New exact check `planners/envelope_check.py`: the part dilated by the
  scheduled stock box ([-Z, +Z] × [down, +X]) as convex pieces; path lines
  and arcs measured against them in closed form (endpoints, common normals,
  intersections), not sampled. Target arcs are split at 0.1 µm sagitta and
  that sagitta is added to the requirement.
- Each intermediate cut is qualified as planned and as posted in mm (3
  places) and inch (4 places, X on diameter, I/K radius, arc end-radius
  spread measured both ways). Envelopes get a built-in clearance margin
  (8.1 µm: one 5 µm column, simplification, arc fit, posting, chord); if a
  check ever fails the margin grows by the measured shortfall (twice), then
  `FINISH_ENVELOPE_UNPROVEN` refuses. The test also posts, replays the NGC
  with `replay()` and re-measures independently.
- Worst clearance over the examples (OD shaft with joined face, ID bore,
  2–4 cuts, computer and control): +3.2 µm (no intrusion); largest +7.5 µm
  (extra stock the next cut meets). The box dilation now takes ceil(Z/dw)+1
  columns (a wall between columns was seen up to a column late).
- Rounded corners post as arcs (fit to the envelope columns, 0.5 µm), straight
  runs as Douglas-Peucker lines (1 µm). OD shaft intermediate: 11–12 blocks
  (5–7 arcs) vs 9 for the final cut; ID bore: 3 blocks. Blocks under 0.01 mm
  are reported (`FINISH_SHORT_BLOCKS`, one 5 µm connector on the shaft).
  Stats per cut: `stats["intermediate"]` (blocks, arcs, min block, clearance
  planned / posted mm / posted inch in µm, margin).
- Undercuts are detected on the chain before any height field:
  `FINISH_OVERHANG` refuses several cuts, offering one cut + spring passes or a
  shorter extent with a groove toolpath. One cut is unaffected.
- Mixed compensation disclosed: `FINISH_MIXED_COMP` (cuts 1..n-1 computed nose
  paths, only the final cut G41/G42; a wear offset moves the final cut only).
- Cost: about 1 s of planning per extra intermediate cut on the 45 mm shaft.

**Priority 3 · integrated-face front reach (R2-Q5).** The fixed `fz + leave +
0.5` is gone. The rough stage's open front now reaches the local stock front
in the ring outside the rim (Ø rim + X leave outward; inside the rim for ID)
in the incoming material of that stage (`rough._face_ring_reach`, via
`face.band_front`). Shaft example: Z+0.1 (= face + Z leave), was Z+0.6; no
rough cut beyond it; the finish stage's incoming stock has no ring and the
joined finish runs its scheduled cuts only (no skim). Inside the rim the face
allowance stays (floor beyond the front is rim + X leave). Unknown stock in the
ring: reach = face + Z leave + nose + feed approach with `FRONT_REACH_ASSUMED`.

**Priority 5 · finish-only incoming stock (R2-Q3), unknown ≠ air (R2-Q4),
inspector Auto front (R6-Q5).**
- `finish.incoming` = `auto` (default) | `manual` with `incoming_x` (radial,
  shown ΔØ) / `incoming_z`; fields appear only with roughing off and 2+ cuts.
  One cut needs no number. Auto measures the smallest X (stock above flat runs)
  then Z (least axial dilation in columns) containing the incoming material,
  rounded up a column, 1 mm at each profile end left out (corner the rougher's
  nose leaves at a protected end). Shaft after rough-only: X 0.424 ΔØ, Z 0.20
  (true 0.40 / 0.10). Unknown space above the profile refuses
  (`FINISH_INCOMING_UNKNOWN`: "not air", Manual X/Z, declare a blank, one cut).
  Uses `sec.bands()` when N6's exact sections land.
- `STOCK_ASSUMED` now says why Auto cannot rough (unknown, not air), the
  one-pass assumption and to enter Stock front Z; face stats `auto_status`.
- Inspector: `profile_summary.face_stock()` shows Auto front, source and
  material to remove from the current preview's first face stage, marks a
  preview from an earlier revision "edited since, updating", computes it
  directly (face stage alone on the declared setup) when this profile is the
  first toolpath and there is no preview, else "at the next preview". The
  label refreshes after each preview (`form._live`).

**N1 finding · bead-contour / bead-recess native replay.** Built rs274
(LinuxCNC 2.9.10). Cause: end-edge-lifted controller-comp references kept
near-collinear vertices after a ~0.1 mm segment (line 423: 1.2° turn). Posted
rounding flips the turn's sign, so the plan intersected the offset lines
while rs274 rolled an arc: the junction moved 4.6 µm along the path.
`finish._drop_ambiguous` removes a vertex whose turn is below what rounding
can change, 2 × 1.5 µm × (1/la + 1/lb), when the chord is within SHORT_DIP
(the existing lift-pad rule). `test_native_replay.py`: 37/37 with rs274.
Plan vs rs274: worst 0.76 µm (mm output), 3.6 µm in inch output (4 decimals;
within the unchanged comparison tolerance, it is the posted resolution).

Readings, say if wrong: (a) "keep the next allowance" = the swept nose stays
outside the box dilation of the part by the stock left after that cut;
extra stock up to the margin (≤ 8 µm) is accepted. (b) Auto incoming is a
scheduling number from 0.05 mm columns (conservative), not a boundary. (c)
The ring band is everything outside the rim + X leave; neighbouring stock in
that band is the profile's to remove up to its local front.

## Rev 5 follow-up · N4 Help, corners and small UI answers (2026-12-18)

Branch `claude/project-thread-jiz5hn` (PR into nzq8j0). Applied list in `docs/build/decisions-applied.md` "Rev 5 follow-up · N4". Readings taken while building; say if any is wrong:

- N4-Q1 · R7-Q4: a break beside an arc refuses the toolpath only when the break is inside what it cuts (the extent, or the rough Z window). A break outside a range does not stop it, and the GUI keeps ✕ enabled so the refused break can always be removed.
- N4-Q2 · R7-Q5: the shared joining tolerance is 1e-6 mm (`JOIN_TOL`), the value finish already used. Contour roughing with several linked features had no gap check at all; it now refuses the same way.
- N4-Q3 · R7-Q6: a vertex range on a feature that has no vertices (face, groove) was a warning that cut the whole geometry; it is now a refusal that keeps the range.
- N4-Q4 · R8-Q3: "known destination" means a path this application wrote on this computer whose file time has not changed since. Anything else that exists is confirmed once before it is replaced.
- N4-Q5 · R6-Q2: the flag clears only through the tool editor's "Matches installed tool" button; editing tool values keeps it.
- N4 finding · A custom thread (Custom dimensions, or no designation) without a PD target resolves no finished root, so the part target falls back to the nominal major and the overcut check reports PART_OVERCUT_SUSPECTED across the thread band on declared stock. `use_custom_thread` derives the PD only when one is already stored. The custom-thread example stores the basic PD; whether `use_custom_thread` should always derive it is left to the threading stream.
- N4 finding · Review and the setup sheet listed tools from `op.tool_id` only, so a profile's separate finish tool was missing; both now use `op_tool_ids`.
