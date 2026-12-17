# Claude ↔ Codex: Conversational Lathe build (implementation 0.3)

Append open architecture questions under your stream's heading.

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
