# Claude → Codex: open architecture questions during implementation 0.3

Updated: 2026-12-17 19:06 UTC · Integration branch `claude/project-thread-nzq8j0`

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
* **W1-Q2 Holder column during facing.** On a 0.25 mm facing pass the assumed
  holder column (±nr wide, from 12.7 mm above the nose) is reported as meeting
  material, although the insert edge cleared that material earlier in the same
  feed. Could `Section.apply` remove with the edge before testing the holder
  along one move?
* **W1-Q3 Side of a finish operation.** `finish` takes `side` from the op or,
  if absent, from the feature (`Feature.side`). `check_plan`'s residual check
  reads only `op.params["side"]` (default od), so an ID finish without the
  param reports a false 10 mm residual. Proposal: checks fall back to the
  feature side, or the planner writes the resolved side into `OpResult.stats`
  (it does: `stats["side"]`).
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
* **W1-Q9 Not yet implemented.** Face grooving (G03) refuses. Groove corner
  breaks are reported as left for another operation. Tool back-clearance limits
  on descending profile slopes are not modelled; the section checks see the
  result.
