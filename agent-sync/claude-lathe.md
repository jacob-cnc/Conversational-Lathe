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
