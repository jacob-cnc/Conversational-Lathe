# Roughing a turned profile without redrawing it

[Decisions](decisions.md) · [Source review](source-review.md)

**Agreed at Q11** — preserve quick corner breaks and smart arc definitions across planners. The eight decisions below are agreed. Detailed screen layouts and trial procedures remain proposals. This is a paper exercise with illustrative dimensions. The calculations describe the drawing and ideal stock sections. No toolpath or cycle time was measured.

## Keep the useful parts of Industry CAM

| Interaction to preserve | Proposed refinement | Test when switching strategies |
|---|---|---|
| [Pick corners in the graph or table](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/gui/components/corner_break_panel.py), select several and apply a common chamfer or fillet. Inspect individual results. | Show a live preview and one undo. Keep original intersections so removing a break restores the corner. Identify a conflicting neighbor and offer adjustments on that pair. | A break selected at the shoulder stays on that shoulder after an earlier arc is split. |
| [Choose either radius arc visually](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/gui/components/arc_picker.py) in the same orientation as the part. | Show both candidates over the actual profile with the resulting extreme diameter. Store the selected branch independently of display direction. | A flipped view, ID view or change of planner never swaps a bead for a recess. |
| [Type T for tangency](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tests/unit/test_arc_picker_ui.py) to the previous segment. Use [Q and −Q for circular quadrants](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/geometry/arc_entry.py). | Retain the driving definition after solving it. Show the calculated radius and offer Freeze radius. When no solution exists, show which endpoint could change. | Changing the previous slope re-solves a tangent definition. A frozen radius remains fixed. Show lost tangency if relevant. |
| [Split at a diameter extreme](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/geometry/arc_entry.py) for planners that need monotone spans. | Keep a single editable parent with expandable child spans. Mark the apex as derived. Permit an explicit split into independent geometry. | A generated split creates neither an artificial corner-break target nor a mandatory retract. |

A small break should be quick to add even when the rougher cannot reproduce it. Distinguish three outcomes in the same section view. A break might be impossible to draw, valid but unreachable with this tool, or deliberately left for finish. Only the first requires a geometry correction.

## Agreed roughing decisions

1. Offer longitudinal, radial (facing), contour-parallel and tool-compatible plunge roughing on selected regions.
2. Default to longitudinal Z roughing for conventional OD and ID work. Offer radial X roughing explicitly on both, especially for ID programs where the operator wants to promote chip evacuation. Preserve the choice on edits.
3. Support maximum-first, equalized and balance-final-two depth schedules. Default to equalized and allow an optional minimum DOC.
4. Allow local profile following and a separate cleanup pass independently, including both or neither.
5. Offer remaining-material-only machining across compatible strategies and direct cleanup assignment from a residual.
6. Preserve T, Q, −Q, visual arc selection, bulk corner breaks and editable parent geometry with expandable derived spans.
7. Include graphical strategy comparison with motion statistics. Delivery timing remains open.
8. Set radial and axial stock to leave independently. Preserve their physical meaning when changing the pass direction.

## Trial 1 · One shaft, two valid arcs

Use a Ø44 mm bar. Positive X values below are diameters, Z dimensions are absolute and radii are physical. This example focuses on OD shaping, with a prepared front face.

| End Ø | End Z | Definition | What should appear |
|---:|---:|---|---|
| 28 | 0 | Start | Front edge of journal |
| 28 | −12 | Line | Straight journal |
| 36 | −16 | T | R4 arc leaving the journal tangentially. The radial and axial changes are both 4 mm. |
| 36 | −22 | Line | Cylindrical land |
| 36 | −30 | R5, pick inward | Recess with apex at Z−26 |
| 36 | −36 | Line | Second land |
| 42 | −36 | Line | Shoulder |
| 42 | −44 | Line | Rear diameter |

Select the outer shoulder at Z−36 and the front outer edge, with the face included as an adjacent segment. Apply a 0.5 × 45° break to both. The straight legs on these square corners are 0.5 mm axial and 1 mm in displayed diameter. If the face is absent, identify the missing neighbor and offer to add it. Do not invent a face silently.

**The decisive edit.** The R5 arc has an 8 mm chord. Its midpoint displacement is 5 − √(25 − 16) = 2 mm radially. The same endpoints and radius therefore produce either Ø32 or Ø40 at Z−26. Flip between them without touching any roughing fields.

* **Recess, Ø32.** A pass at Ø38 can span both Ø36 lands and the recess in the ideal section. Going below Ø36 into the recess requires checking the insert and holder against both flanks. Leave inaccessible stock visibly intact.
* **Bead, Ø40.** That same Ø38 line intersects protected material. At radius 19 the bead meets the line at Z−29 and Z−23 before allowance. The six millimetres between them must be protected. Trim the two candidate intervals further for allowance and tool geometry. Each needs its own access check. If the far interval is trapped, leave it for another approach.
* **Undo.** Restore the original arc branch, breaks and selection. The old material result is reusable only if every relevant input matches again.

This single edit catches a planner that checks only endpoints, a renderer that applies the diameter factor to arc radius, and a scheduler that joins separated cuts with a rapid through the bead.

## Trial 2 · Compare strategies without changing the drawing

Keep the same blank, region, tool, stock to leave and entry constraints. Compare candidates against the same incoming section. A strategy that cannot represent the tool or requested geometry should explain the gap.

| Strategy | How it treats the trial | Main tradeoff | Proposed use |
|---|---|---|---|
| Longitudinal staircase | Cut along Z at successive diameters. Split around the bead. | Predictable layers on bar stock. Steps remain along curved surfaces. | Default for straight OD work and accessible bores. |
| Staircase with local profile follow | Follow a reachable slope toward the previous cleared layer before exiting. | Can reduce steps. Repeated contact and returning toward a wall need review. | Optional exit behavior. Compare against a separate cleanup pass. |
| Contour-parallel | Offset the protected profile and clip each successive contour to incoming stock. | Useful for a near-net blank. Offset loops can split or collapse at the R5 recess. Normal spacing alone does not bound all engagement. | Selectable for shaped blanks and long blends. |
| Radial X layers (facing) | Step in Z and cut along X over accessible OD or ID intervals. | Well suited to a short flange with a large change in diameter. Can entail many short passes along a long shaft. | Offer directly on bores as well as faces and flanges. |
| Plunge and widen | Use a compatible blade to remove a selected recess in successive plunges. | Access depends on edge datum, blade width, usable depth and permissible side cutting. | Dedicated recess strategy. Require explicit support for lateral motion. |

The [existing staircase planner](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/planners/staircase_planner.py) intersects fixed diameters with removable regions in OD and ID. The [existing offset planner](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/planners/contour_roughing_planner.py) returns no passes outside OD in this revision. The [pipeline](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/pipeline/pipeline.py) invokes cleanup after either strategy. Compare both independently. An unsupported ID strategy must be distinguishable from a genuinely empty cut.

**Separate three controls.** Strategy determines the shape of passes. Material scope determines whether to use the full assigned region or only verified remaining stock. Cleanup determines what to do about excess left above the finish allowance. Rest roughing can thus use any compatible strategy. Finish-only skips roughing altogether.

## Trial 3 · Avoid a token last pass

On an uninterrupted Ø36 land, leave 0.25 mm radially from Ø44 stock. The protected diameter is Ø36.5. Remove 3.75 mm radially. With an illustrative maximum radial depth of 1.8 mm, three policies give three different schedules.

| Policy | Radial cuts, mm | Resulting diameters, mm |
|---|---|---|
| Maximum first | 1.8, 1.8, 0.15 | 40.4, 36.8, 36.5 |
| Equalize | 1.25, 1.25, 1.25 | 41.5, 39, 36.5 |
| Balance last two | 1.8, 0.975, 0.975 | 40.4, 38.45, 36.5 |

Default to Equalize. Show the actual schedule beside the maximum. Recompute when the operator changes the leave value. If the requested minimum and maximum cannot coexist, show the conflict. Never consume finish allowance to make the arithmetic fit. Label radial and diameter input explicitly because [Industry's roughing parameters](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/models/params.py) use diameter values.

On the shaped profile, separately inspect local engagement, entry and cleanup stock. Three layers on the land do not imply three uninterrupted tool movements over the shaft.

## Trial 4 · Rougher, cleanup and rest

1. Select a broad turning insert and rough the shaft. Show the desired finish boundary, protected rough boundary and predicted remaining section separately.
2. Distinguish stock deliberately reserved for finish from excess steps, inaccessible material and unverified regions. Highlight each on demand. Do not send the entire finish allowance to a rest operation.
3. Offer same-tool cleanup only where the actual accessible excess justifies a pass. If a cleanup would exceed the selected cutting limits, subdivide it or flag it. Do not disguise a heavy cut as a finish pass.
4. Click a residual at the recess and choose Assign cleanup. Try a narrower profiling tool, then a groover. Compare actual accessible material before offering either as a solution. Re-evaluate the same material section from the previous operation.
5. Change the arc to the bead. The cleanup selection still refers to the edited feature, but its old residual may no longer exist. Show No remaining cut or Needs review. Reconsider adjacent tool changes after resolving that row.
6. Insert a Quick Move that removes part of the excess. The downstream rest pass should shrink where removal is proven. If a custom block makes that region uncertain, suspend automatic skipping there.

## Trial 5 · Challenge the default

* **Deep ID with a narrow mouth.** Try longitudinal layers moving outward from a known pilot. Show the entire bar on entry and exit. A locally open chamber may still be unreachable. An approved plan needs a route back through the mouth.
* **Short flange.** Select the face and shoulder only. Compare facing layers with longitudinal layers using the same final boundary. Show number of entries, cutting distance and retract distance. Verify that the adjacent neck stays protected.
* **Near-net forging.** Compare contour offsets with stock-clipped staircase passes. A compact contour may produce a worse entry into an isolated patch. Show the approach as part of the comparison.
* **Interrupted plan.** Suppress a prior roughing operation. If the finish tool would now see excessive material, flag the changed engagement. Preserve the requested finish geometry.

## Trial 6 · Rough an ID along X or Z

Select the cylindrical wall and floor of a blind counterbore with an existing pilot. Stay in the ID operation and compare two choices with the same tool, pilot and finish stock.

| Choice | Primary cutting motion | Step between layers |
|---|---|---|
| Longitudinal Z (default) | Along the bore at successive diameters | Radial depth |
| Radial X | Across an accessible radial interval at each axial station | Axial depth |

**Proposed interaction.** Put both choices on the roughing form. Show arrows for the actual cut and return direction. Do not require a separate face feature or a plunge-tool operation. On a switch, label the new depth axis, show its effective value and recalculate the schedule. A diameter-based depth entry for Z cutting cannot be reused as an axial step without resolving the units and intent.

For example, leave 0.20 mm radially on a Ø30 bore and 0.10 mm axially on a floor at Z−18, measured from Z0 at the front face. Both choices target a Ø29.60 rough wall and a floor at Z−17.90 on the straight portions. Compare entries, withdrawals, longest uninterrupted cut, residuals and bar clearance. The operator assesses chip evacuation. A planar material model cannot predict chip flow. If the selected bar cannot make the requested cut, explain the conflict and retain the chosen direction for editing.

## Proposed operator workflow

Select geometry → Rough → see the suggested strategy, direction, tool, maximum depth, stock to leave, feed and speed. Keep these values visible. Put step distribution, start limits, local profile follow, pecking, waypoints and cleanup policy in expanded controls. Do not ask for a planner name.

Compare alternatives in the same view with identical inputs. Show residual sections, number of entries, feed and rapid distances, direction changes, tool changes, unsupported regions and estimated time where the machine model supports it. Never rank an incomplete strategy ahead of a complete one on time alone. Keep the selected strategy on edit. Suggest changes explicitly.
