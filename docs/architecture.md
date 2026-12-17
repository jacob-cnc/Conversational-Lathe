# Conversational Lathe | Architecture specification 0.1

**Design review · 17 December 2026 · Jacob and Claude**

[Owner decisions](decisions.md) · [Operation matrix](operation-capability-matrix.md) · [Delivery plan](implementation-plan.md) · [Review brief](claude-review.md)

This specification consolidates Q1–Q24. The numbered decisions govern scope. The revised Q16 and Q21 exclusions supersede earlier studies. Module boundaries, record layouts, engine candidates, qualification cases and phase assignments are design proposals. The review neither authorizes implementation nor certifies a machine.

## A1 · Product and operator contract

**Q1–Q5, Q23.** Build a standalone, comprehensive two-axis turning application. The first target is the Industry ZX LinuxCNC lathe. Windows and Linux support offline programming. A desktop launch never requires the controller to be running. Conversational in the lathe GUI opens or focuses the same workspace. Return to Lathe is available when connected.

Start on a longitudinal section. For a Ø28 journal, enter its diameter and two absolute Z limits, select Turn OD on the span and supply starting Ø32 only if unknown. Show tool, direction, effective feed, spindle setting, depth and stock to leave beside the preview. A complete sketch, full blank and holder assembly are unnecessary for this interaction. Ask for missing dimensions where the selected strategy or check consumes them.

Keep the operation tree, working section, contextual fields and primary actions visible on a 15.6-inch 1920 × 1080 shop display within the available desktop. Restore layouts per display configuration, handle scaling and monitor loss, and preserve keyboard entry and selection when switching views. Align the mill and lathe controls where the task is the same.

## A2 · Runtime and ownership

**Q11, Q14, Q19, Q23–24.** Python services form a headless core. PyQt5 is a client. A saved job must be inspectable and plannable without Qt, HAL, a display server or a live LinuxCNC connection. Native replay is an optional, explicitly identified capability. Keep the controller environment and CAM packaging independent.

| Proposed owner | Responsibility | Boundary |
|---|---|---|
| Document service | IDs, versions, units, edit transactions, linked geometry, templates, recovery | No generated motion as editable design truth |
| Turning geometry | Analytic XZ entities, corners, tool frames, section queries | Expose physical quantities independently of kernel types |
| Operation planners | Strategy, cutting passes, local entry, links, exit and their required state | Propose complete results before posting |
| Job planner | Effective order, barriers, between-operation transfers, tool changes, start and end | Cannot insert an unreviewed tool change or bypass an event |
| Material and validation services | Ordered stock updates, coverage, findings, acknowledgments | One shared meaning across lathe planners |
| Target adapter | Profile resolution, post, line mapping, controller capability checks | Encode the approved plan without inventing motion |
| Replay and review | Interpret the emitted file, measure deviations, display evidence | Independent check of the post, including controller effects |
| Integration | Versioned snapshots, library requests, Edit handoff | No general machine command channel |
| Desktop | Forms, section, tree, playback, review and navigation | Uses the same rules as headless clients |

Select the planner by operation family. Keep Industry CAM when candidates perform comparably. Evaluate complete alternatives against identical cases. Write custom logic for unmet needs or disproportionate integration costs. See the [candidate evidence](source-review.md). Operators select machining strategies without needing to choose a software library.

## A3 · Records, geometry and units

**Q2–Q4, Q8, Q11–Q14, Q21–Q22.** These records define required meaning. Their serialization remains open for review.

| Record | Essential information |
|---|---|
| Envelope | Project identity, schema and application versions, product and machine type, units, target reference, user metadata |
| Setup | Datum, work frame, local stock facts, optional blank, grip and keep-outs, starting and ending positions |
| Feature | Stable identity, driving dimensions, analytic entities and selected branches, editable breaks, provenance |
| Tool binding | Stable identity distinct from current T number, target revision, confirmed dimensions, overrides, missing evidence |
| Operation | Enabled state, order, region references, tool, strategy, effective parameters, inherited sources, events and dependencies |
| Plan item | Operation, pass, occurrence and move IDs, purpose, geometry, tool pose, incoming and outgoing state, material effect |
| Material observation | Before/after section, source, extent, uncertainty, residuals and coverage |
| Finding | Cause, severity, affected inputs and locations, available actions, acknowledgment scope |
| Generation | Job revision, resolved target, post and tool revisions, output units, file digest, move-to-line mapping and replay outcome |

**Geometry.** Allow fully shared, partially shared and independent profiles. Equal coordinates do not create a link. Retain original vertices when adding a break. Support graphical and tabular multi-corner chamfers and fillets, branch picking for radius arcs, T tangency, Q and −Q circular quadrants, and expansion of derived spans at extrema. A generated split retains one editable parent and does not create an artificial break or retract. Follow the [roughing fixtures](roughing.md) through edits and strategy changes.

**Coordinate policy.** Use physical radius and Z for section geometry, retain signed tool orientation and center crossings, and expose X as diameter in the primary drawing view. Distinguish diameter, radius, axial distance, angles, feed mode, pitch, lead and surface speed at conversion boundaries. A 1 mm radial change is 2 mm on a diameter display. Screen reflection must not alter cutting side or arc sense. Keep original precision. Recheck dimensional semantics after output rounding.

**Two unit workflows.** Within CAM, convert dimensional values in Quick Moves and handwritten blocks when units change. Resolve command context, including feed and speed modes. Keep counts, RPM, angles and dwell durations physically unchanged. Preserve source for undo. Identify ambiguous expressions for resolution before dependent generation. At controller import, inspect the external file and prompt to change controller mode to match the program in either direction. Preserve the external bytes. A display toggle alone is insufficient. See [unit handling](decisions.md#unit-handling).

## A4 · Material and tools

**Q5–Q10.** Obtain conditions from operator declarations, upstream operations or simulated remaining material. Show the source, permit explicit overrides and flag contradictions. A measured pilot does not silently change after a drill edit. A linked pilot must. A tip depth cannot substitute for full-diameter depth.

Keep the editable design separate from predicted material in a 2D radius/Z section and any accelerated display. Model multiple material bands, thin lands, disconnected pieces and unknown regions. Apply cutting sweeps in order. Rapids remove nothing. A missing outline cannot prove removal. Maintain before/after results at useful playback boundaries.

| Requested use | Evidence required |
|---|---|
| Visualization | Identify estimated and unknown regions. Allow paths alone without stock. |
| Validation | Name the checked insert, bar, holder and fixture extents. Show uncovered components. |
| Motion planning | Only omit a cut or shorten a transfer when the affected region is sufficiently bounded. Retain valid explicit work or identify the missing fact. |

**Proposed error policy.** Keep raw intersections separate from display filtering. Budget geometry approximation, section sampling, rounded output and replay precision separately. Treat ambiguous contact as unresolved evidence. Never extrapolate a local stock declaration through a neighboring shoulder. A revolved section cannot verify helical phase, chip evacuation or actual removal of a detached part.

The controller maintains one authoritative tool table. Use native values, confirmed cutting geometry and optional assembly geometry according to need. Insert designations populate editable fields. Support temporary offline tools and arbitrary form profiles. Preserve an edited nose radius across save and reopen. Drawing defaults never become confirmed measurements. Reconcile actual assignments before depending on them. A12 limits connected writes.

## A5 · Planning and transitions

**Q9, Q11–Q15.** Resolve a revision of the job in execution order. Evaluate incoming material and tool access, propose passes and connections, validate swept geometry and outgoing state, update material and continue. Generate only from a consistent full revision. Replay the emitted file independently.

Each operation must expose entry, cuts, local links, exit and predicted residuals. The job planner supplies transfers between operations and park. Insert a manual change only between adjacent enabled toolpaths with different tool numbers. No forced same-tool changes. Use work coordinates, a machine-profile default and individual overrides. Keep program start and end independent. Proposed first-tool treatment is a setup requirement. Confirm it in R4.

| Control | Required behavior |
|---|---|
| Entry and exit | Independently select automatic, linear, angular, tangential, arc or custom |
| Pass links | Default to minimum retract where supported. Offer full retract and compatible stay-engaged feed links |
| Transfers | Automatic, X first, Z first, diagonal or waypoints. Validate the entire route including the bore mouth |
| Settings | Separate radial and axial clearance. Approach, disengagement and transfer feeds accept absolute or percentage overrides with effective values visible |
| Editing | Graphically inspect and edit waypoints, route and feed/rapid intent. Preserve valid overrides. Require resolution of invalid bindings |

**Compensation.** Computer calculates the reference path with controller radius compensation off. Control chooses the correct side from contour, orientation and travel and accounts for engagement and cancellation. Off follows the entered reference path while still modeling the physical edge. Apply compensation once. Preserve independent geometry and wear offsets. Show the effective source and stale-output warnings. The [matrix](operation-capability-matrix.md) gives profile-configurable defaults.

## A6 · Operation scope

**Q11A, Q15–Q17.** The [operation capability matrix](operation-capability-matrix.md) defines the family boundaries and proposed evidence. The named manufacturing behaviors below remain available independent of engine choice.

* **Roughing.** Default to longitudinal Z on ordinary OD and ID. Offer radial X directly on both, including bores where the operator prioritizes chip evacuation. Support contour-parallel and compatible plunge strategies by region. Offer equalized depth by default, maximum-first or balance-final-two, optional minimum depth and independent radial and axial leave. Separate profile following, cleanup and remaining-only scope. Compare strategy overlays and statistics.
* **Threading.** Limit initial delivery to inch and metric, ACME, metric trapezoidal, tapered NPT, multiple starts and simple user-defined threads. Show pitch and derived lead. Keep the revised [short form](decisions.md#thread-definition). Verify target synchronization and pullout. Exact default schedules and remaining entry/exit policy are open. Expanded libraries, custom flank editors, advanced pass tables and recovery are deferred.
* **Grooves.** OD, ID, face, undercut and relief forms accept dimensions or selected profiles. Permit rectangular and trapezoidal forms with corner breaks. Use all [Q17B strategies](decisions.md#grooving-and-parting). Lateral cutting requires explicit tool capability. Face tools require compatible first-cut diameter and holder geometry.
* **Parting.** Default to finished face with blade-width and datum correction. Also accept either edge or center. Preserve the retained side. Support full cutoff, specified diameter or remaining web, optional edge preparation, feed reduction and CSS-to-fixed-RPM transition. Evaluate the bore at the actual plane. Default to a mandatory stop on complete separation. Keep the held remainder and detached piece distinct. Continuation policy needs review.

## A7 · Manual programming and output

**Q14–Q15, Q22.** Use a controller-independent ordered plan with ordinary lines and arcs plus typed synchronization, interventions, modal changes, cycles and separation events. Retain both cycle intent and expected detailed motion. Trace a generated line to all affected moves and back to the originating operation, pass and geometry.

Quick Moves support standalone entry and connected table editing, graphical endpoints, rapid, feed, arcs, dwell and automatic retract. Show effective omitted coordinates and inherited feeds. Support absolute entry, increments resolved once and linked increments. Allow independent entry and exit. Generated cut coordinates are read-only until explicitly converted to an independent sequence. Replace the source span once and recheck surrounding state. Flag ambiguous remapping on regeneration.

Provide named syntax-highlighted custom blocks and structured stops, inspection, dwell, spindle, coolant, comment, retract and work-offset events. Default to sequence barriers and visible restoration of supported modal settings. Carry-forward and explicit state contracts are alternatives. Never infer a physical restart, tool change or reposition from modal restoration. Preview every scheduled occurrence at a tree position, group boundary, tool change or program boundary. JSON routine copies execute nothing on import. Defer parameterized routines.

Automatic output favors explicit turning and qualified native conventional drilling, threading and tapping. Also offer Explicit and Prefer Native by profile and operation. Explain incompatible settings and offer an equivalent alternative. Protect requested motion, timing, phase, compensation, feed, speed, material and final state. Defer G70/G71/G72 qualification. A custom command with unknown effects invalidates dependent claims. Keep unaffected work available.

## A8 · Preview and review

**Q7, Q10, Q18, Q20.** One viewport supports design, toolpath, removal and verification. Preview a single operation, a selection with incoming state or the whole job. Isolate layers, customize colors and show true-scale tooling, reference and nose-center paths and swept envelopes. Support forward and reverse material playback, speed, looping, movement/pass/operation stepping, event and finding navigation. Synchronize tree, section and program lines. Measure diameters, wall thickness, distances, residuals and clearance with uncertainty visible. Separate calculated cutting, positioning and dwell time from editable intervention estimates.

Compare the planned cutting edge and outgoing state with replay of the exact output. Identify local interpretation separately from native LinuxCNC replay with the intended configuration. Report missing coverage for each check. Flag differences before claiming verification. Neither mode certifies physical setup. Phase in deviation-to-cleanup actions after basic playback. A later optional revolved viewer derives from the same section.

| Finding | Result |
|---|---|
| Information | Continue without interruption |
| Warning | Keep the limitation visible and permit generation |
| Acknowledgment | Permit a feasible deviation or accepted coverage limitation for the reviewed inputs. Preserve actual residual stock |
| Hard refusal | Block affected generation for impossible geometry, confirmed interference or insufficient information to generate reliable motion |

Validate inline and group consequences under their cause in a collapsible panel. Navigate to relevant geometry, pose, fields and posted lines. Offer contextual repair, cleanup assignment and scoped acknowledgments by finding, operation or explicit selection. Retain the decision, inputs, timestamp and optional note. Reassess changed conditions. No blanket acceptance. Advisory preferences cannot turn an unchecked region into verified clearance. Save unresolved drafts. Avoid mandatory dialogs when no decision is outstanding.

## A9 · Regeneration and persistence

**Q19–Q21.** Track stable identities and consumed inputs. Hybrid regeneration updates geometry immediately and recalculates paths in the background. Also support automatic and manual modes. Keep calculation, simulation, output freshness and verification separate. Cancel stale work and discard late completions. Reuse downstream results only when the relevant geometry, material, pose, modes and dependencies converge. A comment edit changes file identity. A holder edit may change clearance without changing coordinates.

Preserve manual overrides. Repair, reassign, reset or retain unresolved edits. Group undo and redo by transaction within the session. Preview bulk edits, incompatible fields and final values. Compare revised paths, counts, distances, time and findings.

Save a self-contained versioned JSON job. Generate a separate readable NGC. Support Save, Save As, Generate and Save & Generate. Detect modified files, unsaved editor buffers and interrupted writes. Offer Save As, Overwrite or Cancel. Never reconstruct editable intent from NGC. Keep local recovery separate from ten configurable explicit revisions. Restore to a draft, including untitled work. Recovery never posts or loads a file.

Append native geometry, operations or both selectively with tool reconciliation, remapped references and one undo. Retain cutting data and assignments by default with removal options. Copy templates for geometry, operations, groups, parameters, tools, custom blocks and full jobs. Preserve unsupported data and report compatibility. Imported approvals do not transfer. Use ordinary Save As for a second setup. No dedicated OP2 workflow or legacy Industry CAM importer.

## A10 · Machine profiles and exchange

**Q3, Q22–Q24.** Protect the first factory profile. Allow duplication, editing, import and export of user profiles. Separate operator preferences from verified target capabilities. A copied configuration cannot confer earned verification. Resolve only facts needed for the work. Store consumed offline values as historical evidence. An unavailable target preserves edits.

The proposed local exchange uses authenticated, bounded, versioned data messages. Read target identity, units, machine limits, tool and setup snapshots, capabilities and revision. Negotiate compatible features. Preserve drafts on disconnect or version mismatch. Never replay stale writes or review requests. Use the same path for desktop and controller launch.

## A11 · Program handoff

**Q15, Q18, Q22–Q23.** Send to Edit offers the program identity, digest, job revision, units, target and review evidence. The receiving GUI protects unsaved edits and checks file and target freshness. The controller owns unit-mode changes, program loading and execution. Keep Edit, Load and Start separate. The Q22 unit prompt applies to every import, including external files. Proposed unresolved-unit behavior is review-only until resolved. Do not rewrite external programs.

## A12 · Tool-library writes and mill reuse

**Q8, Q23–Q24.** CAM may add library tools and renumber existing tools. Machine commands, geometry offsets, wear and work offsets remain controller-owned. Proposed transactions use stable identity and expected revision. Reject stale requests, occupied destinations and offset fields. Reconcile dependent operations, flag old files and inspect literal tool calls. An offline draft never becomes a queued write.

Keep two independently installable applications and independent posts. Align the project envelope, user interactions, recovery, widgets, message transport, formatting and tests where meanings coincide. The mill's read-only exchange does not acquire lathe writes. Keep turning geometry, tool access, planners, stock and machine-specific validation local. Pin shared components to reviewed versions with one upstream owner. Use mill infrastructure when suitable. Establish a shared repository only after two real consumers justify it. Neither product waits for the other to ship.

### Proposed shared component boundaries

| Candidate | Initial owner and consumer rule | Compatibility check |
|---|---|---|
| Envelope and templates | Each product owns its payload. Agree on a common header before extracting a reader | Recognize the other product’s file without instantiating unsupported operations or altering the source |
| Communication | Follow the reviewed mill transport where compatible. Lathe GUI owns the add and renumber handlers | Older and mill-only peers fail closed on unsupported requests. Offline drafting still works |
| UI and recovery | Reuse pinned mill input controls, review widgets and transaction utilities where available | Losing a screen restores a usable layout. Undo cannot roll back an external controller action |
| Numeric and post utilities | Share typed quantities, formatting and digest helpers. Each product owns command semantics and its post | A lathe arc I and a thread cycle I with different dimensional meaning survive unit changes. Mill block policy remains unchanged |

For each copy record owner, repository, revision, files, license, local changes and shared regression cases. Update upstream first, review the diff, pin each consumer independently and reject unnoticed drift. A second controller that only changes limits should need a profile. A dialect change requires post and replay work. Different kinematics require a separate planning review.

**Scope to confirm.** DXF profile selection appears in the shop studies. The approved portable interchange is native JSON. Treat DXF, CSV points and a FreeCAD exporter as candidates until their priority and scope are confirmed. Their absence must not block the dimensional workflow.
