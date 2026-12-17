# Conversational Lathe | Architecture specification 0.2

**Design review · 17 December 2026 · Jacob and Claude**

[Owner decisions](decisions.md) · [Operation matrix](operation-capability-matrix.md) · [Delivery plan](implementation-plan.md) · [Review brief](claude-review.md)

This specification consolidates Q1–Q24. The numbered decisions govern scope. The revised Q16 and Q21 exclusions supersede earlier studies. Module boundaries, record layouts, engine candidates, qualification cases and phase assignments are design proposals. The review neither authorizes implementation nor certifies a machine.

## A1 · Product and operator contract

**Q1–Q5, Q23.** Build a standalone, comprehensive two-axis turning application. The first target is the Industry ZX LinuxCNC lathe. Windows and Linux support offline programming. A desktop launch never requires the controller to be running. Conversational in the lathe GUI opens or focuses the same workspace. Return to Lathe is available when connected.

Start on a longitudinal section. For a Ø28 journal, enter its diameter and two absolute Z limits, select Turn OD on the span and supply starting Ø32 only if unknown. Show tool, direction, effective feed, spindle setting, depth and stock to leave beside the preview. A complete sketch, full blank and holder assembly are unnecessary for this interaction. Ask for missing dimensions where the selected strategy or check consumes them.

Keep the operation tree, working section, contextual fields and primary actions visible on a 15.6-inch 1920 × 1080 shop display within the available desktop. Restore layouts per display configuration, handle scaling and monitor loss, and preserve keyboard entry and selection when switching views. Align the mill and lathe controls where the task is the same.

## A2 · Runtime and ownership

**Q11, Q14, Q19, Q23–24.** Python services form a headless core. PyQt5 is a client. A saved job must be inspectable and plannable without Qt, HAL, a display server or a live LinuxCNC connection. Native replay is an optional, explicitly identified capability. Keep the controller environment and CAM packaging independent.

**Runtime baseline.** Target Debian 13, system Python 3.13 and LinuxCNC 2.9.10. Migration is planned, unverified. Retain Debian 12 / Python 3.11 / LinuxCNC 2.9.6 as a separately tested fallback. Pin native bindings to the matching system interpreter. Keep Windows offline CAM and Debian packages independently reproducible. P1d records build, INI, HAL, remaps and table conventions per target. A package change invalidates dependent evidence.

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
| Setup | Datum, work frame, local stock facts, optional blank, held side, starting and ending positions. Chuck, jaw and fixture checks are deferred |
| Feature | Stable identity, driving dimensions, analytic entities and selected branches, editable breaks, provenance |
| Project tool | Direct T number, project-local identity for edits, intended cutting geometry, source and overrides. No runtime mapping, measured offsets or wear |
| Operation | Enabled state, order, region references, tool, strategy, effective parameters, inherited sources, events and dependencies |
| Plan item | Operation, pass, occurrence and move IDs, purpose, geometry, tool pose, incoming and outgoing state, material effect |
| Material observation | Before/after section, source, extent, uncertainty, residuals and coverage |
| Finding | Cause, severity, affected inputs and locations, available actions, acknowledgment scope |
| Generation | Job revision, resolved target, post and tool revisions, output units, file digest, move-to-line mapping and replay outcome |

**Geometry.** Allow fully shared, partially shared and independent profiles. Equal coordinates do not create a link. Retain original vertices when adding a break. Support graphical and tabular multi-corner chamfers and fillets, branch picking for radius arcs, T tangency, Q and −Q circular quadrants, and expansion of derived spans at extrema. A generated split retains one editable parent and does not create an artificial break or retract. Follow the [roughing fixtures](roughing.md) through edits and strategy changes.

**Coordinate policy.** Use physical radius and Z for section geometry, retain signed tool orientation and center crossings, and expose X as diameter in the primary drawing view. Distinguish diameter, radius, axial distance, angles, feed mode, pitch, lead and surface speed at conversion boundaries. A 1 mm radial change is 2 mm on a diameter display. Screen reflection must not alter cutting side or arc sense. Keep original precision. Recheck dimensional semantics after output rounding.

**Two unit workflows.** Within CAM, convert dimensional values in Quick Moves and handwritten blocks when units change. Resolve command context, including feed and speed modes. Keep counts, RPM, angles and dwell durations physically unchanged. Preserve source for undo. Identify ambiguous expressions for resolution before dependent generation. At controller import, inspect the external file and prompt to change controller mode to match the program in either direction. Preserve the external bytes. A display toggle alone is insufficient. See [unit handling](decisions.md#unit-handling).

Machine base units remain fixed. Compare the effective program units with display and interpreter state. For a declared mismatch offer to align display and MDI mode, explain the effect on subsequent manual commands and verify readback. For missing units require a starting interpretation. For mixed units inspect transitions individually. Leave unresolved units in review. This policy is independent of optional tool comments.

## A4 · Material and tools

**Q5–Q10.** Obtain conditions from operator declarations, upstream operations or simulated remaining material. Show the source, permit explicit overrides and flag contradictions. A measured pilot does not silently change after a drill edit. A linked pilot must. A tip depth cannot substitute for full-diameter depth.

Keep the editable design separate from predicted material in a 2D radius/Z section and any accelerated display. Model multiple material bands, thin lands, disconnected pieces and unknown regions. Apply cutting sweeps in order. Rapids remove nothing. A missing outline cannot prove removal. Maintain before/after results at useful playback boundaries.

| Requested use | Evidence required |
|---|---|
| Visualization | Identify estimated and unknown regions. Allow paths alone without stock. |
| Validation | Name the checked insert, bar, holder and fixture extents. Show uncovered components. |
| Motion planning | Only omit a cut or shorten a transfer when the affected region is sufficiently bounded. Retain valid explicit work or identify the missing fact. |

**Proposed error policy.** Keep raw intersections separate from display filtering. Budget geometry approximation, section sampling, rounded output and replay precision separately. Treat ambiguous contact as unresolved evidence. Never extrapolate a local stock declaration through a neighboring shoulder. A revolved section cannot verify helical phase, chip evacuation or actual removal of a detached part.

Classify each connected raw contact independently before applying reporting thresholds. A long narrow contact must remain detectable whether alone or next to a thick hit. A missing outline leaves the affected rapid unchecked. Report insert, holder and stock coverage separately. Chuck, jaw and setup keep-outs remain a backlog item. Never imply fixture clearance.

The controller owns its live library. CAM plans from the project's intended cutting geometry. Insert designations populate editable fields. Preserve an edited nose radius, temporary offline tools and arbitrary form profiles. A drawing default is no measurement. Generate with sufficient project geometry even when the library is unavailable or differs. Show differences when a snapshot exists. T1 means T1 in the document, NGC, setup sheet, controller and restart. No alternate number range, assignment dialog or execution copy. See A11–A12.

## A5 · Planning and transitions

**Q9, Q11–Q15.** Resolve a revision of the job in execution order. Evaluate incoming material and tool access, propose passes and connections, validate swept geometry and outgoing state, update material and continue. Generate only from a consistent full revision. Replay the emitted file independently.

Each operation exposes entry, cuts, local links, exit and predicted residuals. The job planner supplies transfers and park. Establish initial pose, work frame, physical first-tool confirmation and target-specific offset activation before dependent movement. A reported tool number alone cannot verify installation. A cancellation such as G49 cannot establish the next offset. No post-generated retract, startup rapid or fallback Z traverse through unknown space.

Only adjacent enabled toolpaths with different T numbers cause a manual change. First-tool setup is separate. Use work coordinates, a machine-profile default and individual overrides. Keep program start and end independent.

| Control | Required behavior |
|---|---|
| Entry and exit | Independently select automatic, linear, angular, tangential, arc or custom |
| Pass links | Default to minimum retract where supported. Offer full retract and compatible stay-engaged feed links |
| Transfers | Automatic, X first, Z first, diagonal or waypoints. Validate the entire route including the bore mouth |
| Settings | Separate radial and axial clearance. Approach, disengagement and transfer feeds accept absolute or percentage overrides with effective values visible |
| Editing | Graphically inspect and edit waypoints, route and feed/rapid intent. Preserve valid overrides. Require resolution of invalid bindings |

**Compensation.** Computer calculates the reference path with controller radius compensation off. Control chooses the correct side from contour, orientation and travel and accounts for engagement and cancellation. Off follows the entered reference path while still modeling the physical edge. Apply compensation once. Preserve independent geometry and wear offsets. Show the effective source and stale-output warnings. The [matrix](operation-capability-matrix.md) gives profile-configurable defaults. G40 alone cannot distinguish Computer from Off. Demonstrate the physical edge on a slope and an arc before qualifying Computer. Classify an uncorrected imaginary-tip path as Off and expose residual material.

## A6 · Operation scope

**Q11A, Q15–Q17.** The [operation capability matrix](operation-capability-matrix.md) defines the family boundaries and proposed evidence. The named manufacturing behaviors below remain available independent of engine choice.

* **Roughing.** Default to longitudinal Z on ordinary OD and ID. Offer radial X directly on both, including bores where the operator prioritizes chip evacuation. Support contour-parallel and compatible plunge strategies by region. Offer equalized depth by default, maximum-first or balance-final-two, optional minimum depth and independent radial and axial leave. Separate profile following, cleanup and remaining-only scope. Compare strategy overlays and statistics.
* **Threading.** Retain the [short form](decisions.md#thread-definition) for inch, metric, ACME, metric trapezoidal, tapered NPT, multiple starts and simple user-defined threads. Show pitch and lead. Keep advanced pass controls and expanded catalogs deferred. Qualify entry, exit and pullout per target.
* **Grooves.** OD, ID, face, undercut and relief forms accept dimensions or selected profiles. Permit rectangular and trapezoidal forms with corner breaks. Use all [Q17B strategies](decisions.md#grooving-and-parting). Lateral cutting requires explicit tool capability. Face tools require compatible first-cut diameter and holder geometry.
* **Parting.** Default to finished face with blade-width and datum correction. Also accept either edge or center. Preserve the retained side. Support full cutoff, specified diameter or remaining web, optional edge preparation and feed reduction. Only capable profiles may transition from CSS to fixed RPM. Check the bore at the actual plane. Retain the default mandatory program pause on complete separation. Track detached and held bodies separately. The operator handles physical spindle control. Add no shutdown command or acknowledgment for separation.

### Synchronized motion

Define starts by angular phase at a common Z datum. Lead = pitch × start count. At Z0 two starts are 180° apart. Both cover Z0 to Z−1 in, with a common approach such as Z+0.25 or Z+0.50 in selected separately. Validate acceleration room for each pass, including compound entry. Standard [G33](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html#gcode:g33) waits for index and has no documented arbitrary phase word. Compare target phase support with equivalent synchronization displacements entirely ahead of the work. Require equal usable extent and measured phase at the datum. Never shift the designed thread boundaries.

For the tapered body use G33. Keep axial lead in the model. For a straight synchronized segment with nonzero axial travel, K = axial lead × √(1 + (Δradius / ΔZ)²). Use physical radius even under diameter programming. Derive precision from the axial error budget after formatting. [G76](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html#gcode:g76) E/L entry and exit tapers do not define the body taper. Validate phase and lead against spindle-correlated motion evidence beyond interpreter replay.

## A7 · Manual programming and output

**Q14–Q15, Q22.** Use a controller-independent ordered plan with ordinary lines and arcs plus typed synchronization, interventions, modal changes, cycles and separation events. Retain both cycle intent and expected detailed motion. Trace a generated line to all affected moves and back to the originating operation, pass and geometry.

Quick Moves support standalone entry and connected table editing, graphical endpoints, rapid, feed, arcs, dwell and automatic retract. Show effective omitted coordinates and inherited feeds. Support absolute entry, increments resolved once and linked increments. Allow independent entry and exit. Generated cut coordinates are read-only until explicitly converted to an independent sequence. Replace the source span once and recheck surrounding state. Flag ambiguous remapping on regeneration.

Provide named syntax-highlighted custom blocks and structured stops, inspection, dwell, spindle, coolant, comment, retract and work-offset events. Default to sequence barriers and visible restoration of supported modal settings. Carry-forward and explicit state contracts are alternatives. Never infer a physical restart, tool change or reposition from modal restoration. Preview every scheduled occurrence at a tree position, group boundary, tool change or program boundary. JSON routine copies execute nothing on import. Defer parameterized routines.

Automatic output favors explicit turning and qualified native conventional drilling, threading and tapping. Also offer Explicit and Prefer Native by profile and operation. Explain incompatible settings and offer an equivalent alternative. Protect requested motion, timing, phase, compensation, feed, speed, material and final state. Defer G70/G71/G72 qualification. A custom command with unknown effects invalidates dependent claims. Keep unaffected work available.

## A8 · Preview and review

**Q7, Q10, Q18, Q20.** One viewport supports design, toolpath, removal and verification. Preview a single operation, a selection with incoming state or the whole job. Isolate layers, customize colors and show true-scale tooling, reference and nose-center paths and swept envelopes. Support forward and reverse material playback, speed, looping, movement/pass/operation stepping, event and finding navigation. Synchronize tree, section and program lines. Measure diameters, wall thickness, distances, residuals and clearance with uncertainty visible. Separate calculated cutting, positioning and dwell time from editable intervention estimates.

Compare the planned cutting edge and outgoing state with replay of the exact output. Identify local interpretation separately from native LinuxCNC replay with the intended configuration. Report missing coverage for each check. Flag differences before claiming verification. Neither mode certifies physical setup. Phase in deviation-to-cleanup actions after basic playback. A later optional revolved viewer derives from the same section. Trace delayed compensated moves through intervening comments, dwell and stop blocks to their originating operations. Retain output precision and source spans in inch and metric. Mark uncertain attribution explicitly.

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

**Industry ZX.** Model manual spindle setting, encoder feedback, synchronized motion, commanded RPM and CSS as separate capabilities. The [factory configuration](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/industry-cam.ini#L255) has manual speed control. S does not set actual speed. Disable CSS and automatic CSS transitions here. Assume normal axis tracking for programming. Do not require a live RPM reading to generate.

At the controller compare measured speed and required axis rates with applicable limits before synchronization. Preserve native protection and fault codes during execution. Distinguish excessive demand, actual tracking loss, inadequate entry and missing index. Show operation, measured speed and limiting axis when available. Example for a confirmed Z tracking fault:

> Z axis cannot keep up with spindle synchronization. Reduce programmed spindle speed and lower the actual spindle speed manually before retrying.

A display message alone cannot detect tracking loss. Document the target signals, detection gaps and controller response before qualifying each synchronized strategy.

The proposed local exchange uses authenticated, bounded, versioned messages. Read target identity, units, limits, setup, cutting definitions, capabilities and revisions. Exclude measured tool offsets and wear. Negotiate features. Preserve drafts on disconnect or version mismatch. Never replay stale writes or review requests. Both launch paths use this interface.

## A11 · Program handoff

**Q15, Q18, Q22–Q23.** Send to Edit offers the program identity, digest, job revision, units, target and review evidence. The receiving GUI protects unsaved edits and checks file and target freshness. The controller owns unit-mode changes, program loading and execution. Keep Edit, Load and Start separate. The Q22 unit prompt applies to every import, including external files. Proposed unresolved-unit behavior is review-only until resolved. Do not rewrite external programs.

### Optional tool information in ordinary NGC

Write a compact ASCII comment per intended tool. The structured comment approach is agreed. Example spelling for review:

```text
; CAM_TOOL_V1 T1 UNIT=in INSERT=CNMG NR=0.008 Q=3
```

NR is physical nose radius. The [Industry writer](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/outputs/gcode_writer.py#L413) records diameter D. Normalize known units and dimensions before comparing orientation, form, radius and relevant widths at supported precision. Recognize only designated records. Never infer units from a numbered G21 search. Never infer complete custom-profile agreement from partial fields.

Show a nonmodal summary on import with expandable differences. Refresh after editing, library changes and before start or restart. Missing, stale, conflicting, malformed or unsupported metadata can leave comparison unavailable. Never require a companion file, acknowledgment or override. A geometry mismatch never gates generation, Cycle Start or restart. Handwritten files require no CAM annotations. Never treat comments as executable tool calls.

Separately, the controller checks genuinely required offsets using executable state and machine setup records. Block a required offset known to be undefined. Zero can be valid. A missing comment, unused T number in a header or unresolved expression cannot establish that fault. Preserve normal interpreter checks.

**Setup sheet.** Generate a printable sheet from the job revision with units, datum, stock and stickout where known, operation order, direct T numbers, tool sketches and critical dimensions, spindle settings and manual notes. Label offline requirements as planned. A controller copy can show current exceptions. Neither sheet is required for execution.

## A12 · Tool-library writes and mill reuse

**Q8, Q23–Q24.** Allow explicit local add and renumber through the controller service from either launch path. Use expected revision and durable record identity to protect edits. Never use identity to translate T calls. Reject busy, active-tool, occupied, stale and offset-bearing writes. Reconcile affected loaded references before renumbering and show the impact on old files. Never rewrite programs implicitly. No second screen confirmation for routine additions.

After reload verify identity, geometry offset values and wear split, including after external editor round trips. Hold an unverifiable transaction for recovery. Choose comment storage or a controller registry only after testing persistence limits. New tools start without verified offsets.

**Operator-managed exchange.** Use a private repository per machine PC with a published library and separate incoming proposals. Include units, machine, revision, export date, definitions and custom profiles. Exclude live tool.tbl, measured offsets and wear. A pull updates an offline snapshot only. On explicit import reuse identical entries or flag occupied numbers without overwrite. Choosing a free number requires deliberate program editing or regeneration. Reconcile stale publishes. No automatic controller writes on reconnect.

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
