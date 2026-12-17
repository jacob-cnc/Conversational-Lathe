# Owner decision record | Conversational Lathe 0.2

[Overview](../README.md) · [Specification](architecture.md) · [Research](source-review.md) · [Shop trials](shop-trials.md)

**Owner decisions cover Q1–Q15, the revised initial Q16 scope and Q17–Q24.** The revised Q16 scope supersedes the earlier threading studies. Proposed refinements, examples and test cases are identified separately. The diagram shows decision dependencies, not the order of machine movements.

## 0.2 owner amendments

These decisions from [review 1](https://github.com/jacob-cnc/Conversational-Lathe/pull/1) govern where earlier examples differ. The detailed tests and exact comment grammar remain proposals.

* **Q3, Q19, Q23.** Target Debian 13, Python 3.13 and LinuxCNC 2.9.10 with a separately verified Debian 12 / 3.11 / 2.9.6 fallback. Migration pending. Test both offline builds and early controller-host load.
* **Q8–Q9, Q23.** Use direct T numbers end to end. No runtime assignments. Offer setup sheets and operator-managed per-machine GitHub catalogs with separate incoming proposals. Preserve explicit local adds and renumbers. Keep measured offsets and wear exclusively at the controller. Verify values after reload.
* **Q14, Q22–Q23.** Include optional structured tool comments in generated NGC. No paired file required. Flag known differences without gating generation, start or restart. A handwritten file requires no CAM metadata. Independently enforce genuinely undefined required offsets using controller evidence. Handle unit prompts separately.
* **Q9, Q12–Q14.** Verify initial setup separately from adjacent tool changes. Distinguish the actual compensated edge from direct G40 motion. Account for every movement before posting, retain raw intersections and test replay attribution.
* **Q16.** Use angular phase at common axial limits with an independent approach. Correct tapered path lead and output precision. Assume ordinary tracking in CAM. Report sync failures at the controller with the affected axis and corrective speed advice. Manual speed control excludes CSS on the factory profile.
* **Q17.** Retain the complete-separation pause. Physical spindle handling remains with the operator. No extra shutdown workflow. Chuck, jaw and setup keep-outs alone move to the backlog.
* **Q11, Q24.** Keep Industry as a comparator, allow qualified alternatives and share proven infrastructure selectively. No implementation authorization.

```mermaid
flowchart TD
  A["Q1 Product boundary"] --> B["Q2 Geometry first"]
  A --> C["Q3 Native LinuxCNC output"]
  B --> D["Q4 Shared geometry"]
  D --> E["Q5–7 Local limits, blank or computed state"]
  C --> F["Q8–10 Tool evidence and physical change"]
  E --> G["Q11–13 Planner and compensation"]
  F --> G
  G --> H{"Q14 Motion family"}
  H --> I["Q15 Ordinary passes or roughing cycles"]
  H --> J["Q16 Synchronized threads"]
  H --> K["Q17 Grooving, parting and regrip"]
  I --> L["Q18–20 Review and replay"]
  J --> L
  K --> L
  L --> M["Q21–24 Files, integration and expansion"]
```

## Root decisions

| ID | Question | Owner decision |
|---|---|---|
| Q1 | What work must the product cover? | Comprehensive two-axis turning. The first shop machine guides qualification without defining the limits of the product. |
| Q2 | What comes first? | Geometry, with minimal overhead for simple work. |
| Q3 | How much machine information is required? | Enough to generate machine-specific LinuxCNC programs. This decision concerns controller output. Application packaging is separate. |
| Q4 | How much geometry can operations share? | Any amount, from a complete profile through selected portions to entirely independent geometry. |
| Q5 | How much stock must be entered? | The bare minimum required for the chosen work. |
| Q6 | Where can material conditions come from? | Support operator input, earlier operations and simulated remaining material. Show the source and allow overrides. |
| Q7 | How should the application track and use material? | Use a 2D planar section. Design for visualization, validation and stock-aware planning from the outset. |
| Q8 | How are tools defined? | One authoritative LinuxCNC table with supplemental fields, three levels of detail, editable presets, unassigned offline tools and custom cutting profiles. |
| Q9 | When and where do tools change? | Manual only for now. Change only between adjacent toolpaths with different tool numbers. Use a machine-profile default or an individual override in work coordinates. |
| Q10 | What can the operator accept? | Four validation levels. Allow feasible exceptions, preserve residuals, offer direct cleanup and remember decisions until relevant inputs change. |
| Q11 | How do we choose planners? | One shared interface and replaceable strategies by operation family. Preserve the geometry editing experience across planners. |
| Q12 | Who handles tool nose compensation? | Choose Computer, Control or Off per operation. Use configurable machine-profile defaults and verify the physical cutting edge. |
| Q13 | How are approaches, retracts and transfers planned? | Plan and validate every transition before posting. Default to minimum retract where supported. Retain valid graphical overrides. |
| Q14 | How is a program represented and edited? | One controller-independent plan with traceable movements, events and cycle intent. Support independent posted replay and explicit conversion to editable Quick Moves. |
| Q15 | How are cycles posted? | Support native and explicit output with profile preferences, operation overrides and mandatory equivalence checks. Defer G70/G71/G72 qualification. |
| Q16 | What threading belongs in the first release? | Inch and metric threads, ACME, metric trapezoidal, tapered NPT, multiple starts and simple user-defined parameters. |
| Q17 | Which grooves and cutoff operations are in scope? | External, internal and face grooving, undercuts and reliefs, and parting. Use simple dimensional entry or a selected profile. |
| Q18 | How does the operator preview and verify work? | One 2D viewport, selectable scopes, interactive inspection and independent comparison of planned and posted motion. |
| Q19 | What survives an edit? | Recalculate affected results, preserve manual edits and stable references, and provide grouped undo, bulk editing and change comparison. |
| Q20 | How does the operator review findings? | Continuous inline feedback, grouped review, contextual fixes, scoped acknowledgments and explicit coverage. Always allow draft saves. |
| Q21 | Which files travel with the job? | Self-contained versioned JSON, separate generated NGC, selective native imports and independent templates. Use ordinary Save As for another setup. |
| Q22 | How does manual programming fit the job? | Quick Moves, custom blocks, events and reusable routines. Match CAM dimensions to active units and prompt on a controller import mismatch. |
| Q23 | How does CAM connect to the lathe? | Launch directly from the PC or from the controller. CAM can add and renumber library tools. The controller owns offsets, machine commands and execution. |
| Q24 | What should the two applications share? | Share compatible infrastructure and conventions through pinned components. Keep domain logic and application releases independent. |

### Proposed consequences for Q1–Q4

**Q1 · Coverage.** Evaluate facing, OD and ID roughing and finishing, shoulders, tapers, blends, recesses, back turning, form tools, OD/ID/face grooves, parting, axial drilling, boring, reaming, supported tapping, reliefs, straight and tapered threads, multiple starts and second setups. Track each family separately for geometry, tooling, strategy, output and verification. A missing machine capability limits that target. It does not remove a family from the design. Work requiring additional controlled axes belongs to a separate extension study.

**Q2 · Quick entry.** Open on the section with dimension fields and shortcuts for common shapes. A journal needs a finished diameter and two axial limits. Add a starting diameter only when needed for the chosen cut. Offer Turn OD inline using the span just entered. The operator should never have to create a sketch, name a feature, reselect the span or choose a strategy before defining the shape.

**Q3 · Target facts.** Keep drawing available offline. Resolve installed conventions from a saved target profile when generating. Record units, X convention, plane, tool and offset behavior, supported motion and machine-specific transitions. Add feedback, cycle, synchronization or speed-limit evidence only when consumed. Identify missing or stale facts on the affected operation. Keep a live connection optional for file generation. Native output does not imply forcing a canned cycle.

**Q4 · Sharing test.** Rough the full profile, finish just the journal and give a groove its own geometry. Move a shared shoulder. Update only the consumers of that span. Offer an independent copy when splitting finish. A detached groove still needs its access rechecked if earlier material changes. Geometry ownership and physical dependencies are separate.

## Material branch

### Q5 · What does minimum stock mean in practice?

The proposed rule is to ask only when a value changes the planned motion or a requested check. Reuse an existing value and show its source. Never treat unknown space as clear.

| Task | Minimum additional stock input |
|---|---|
| Define or edit finished geometry | None |
| Preview a defined finish path | None for the contour itself. Mark removal unavailable if the incoming material is unknown. |
| Rough a straight journal | Starting diameter over the selected span if unknown. Reuse the span from geometry. |
| Face in several passes | Initial face and relevant radial limits if missing. No unrelated total bar length. |
| Enter an existing bore | Opening and usable extent needed for the route, supplied by the setup or an earlier cut. |
| Simulate full removal or skip proven air | Sufficient starting material and removal history for the requested coverage. |

When a required transfer or entry is unresolved, identify the specific missing dimension. Keep unrelated work editable.

### Q6 · Who supplies a required opening or relief?

**Agreed.** Support all three sources. A bore can stand alone. When earlier work supplies a usable value, offer to inherit it and show where it came from.

| Source | Example | After an upstream edit |
|---|---|---|
| Operator-defined | Measured pilot diameter and usable depth | Preserve independently entered values and flag discrepancies. |
| Operation-derived | Full-diameter depth calculated from an earlier drill operation | Recalculate linked values and identify affected cuts. Show a missing source if the drill is suppressed or moved too late. |
| Simulation-derived | Remaining opening after several cuts overlap | Recompute the affected section before relying on it. Mark stale or incomplete results. |

Allow an explicit override of an inherited value. Show the disagreement if the independent value conflicts with the calculated condition. Distinguish the intended result of an operation from the material the simulation predicts remains. Q7 determines when that prediction can drive motion.

### Q7 · Which material representation deserves authority?

**Agreed.** Track remaining material in a 2D radius/Z section using the swept cutting geometry. Keep the analytic design separate from the changing stock and any simplified playback or revolved display. Support all three levels without making full stock entry mandatory for explicit paths.

| Level | Use | Required distinction |
|---|---|---|
| 1 · Visualization | Show stock before and after a cut and highlight residual material. | Mark unknown areas. A display approximation cannot establish clearance. |
| 2 · Validation | Check modeled interference, gouges and inaccessible regions. | Identify what was checked, including whether the holder was modeled. |
| 3 · Planning | Target rest machining, omit proven air cuts and optimize approaches. | Change motion only where the relevant geometry, incoming material and accuracy support the decision. Otherwise retain a valid explicit strategy or flag the unresolved route. |

**Proposed implementation.** Evaluate the existing planar sweep against independent examples before selecting a library. Preserve multiple material bands, disconnected pieces and unknown regions. If playback is slow, trial an interval cache without giving it independent planning authority.

**Downstream cost.** Q7 determines whether Q11 can omit air passes and Q17 can infer separation. It does not prevent a form-only preview. For interrupted work, threads or angular features limit the section claim or revisit the representation.

### How should quick moves and custom blocks affect Q7?

**Q14 and Q22 interaction.** Offer two inline entries alongside the normal operations. Both belong in the ordered job. Neither requires drawing a complete feature.

* **Quick Move** — Enter a rapid, feed line or arc directly in X/Z. Show the incoming position and active tool, feed and compensation. Allow a connected sequence. Use the same planner, preview and checks as other operations. Only a modeled cutting move can establish removal. A rapid remains a clearance check.
* **Custom Block** — Keep named, editable G-code with explicit unit context. Convert dimensional values under the [Q22 unit policy](#unit-handling), including imported templates. Preserve sequence by default. Interpret the actual block in context and report what is known about the outgoing modes, pose and material.

**Test case.** Insert a short cleanup before boring. Compare an inline feed move with an equivalent fully interpreted block. Both should yield the same predicted section given the same tool and incoming state. Replace the block with an unresolved macro. Keep editing available, identify the first affected bore and withhold any dependent clearance or stock-skipping claim. A comment alone should invalidate neither.

See the mill's [event model](https://github.com/jacob-cnc/Conversational-Mill/blob/e751f98775e7b502d20f2ece8071810449340e06/docs/architecture.md) and [block and preview rules](https://github.com/jacob-cnc/Conversational-Mill/blob/e751f98775e7b502d20f2ece8071810449340e06/docs/postprocessor.md). The lathe follows its own Q22 unit policy.

## Tool and setup branch

### Q8 · Tool definition and ownership

**Agreed.** The controller maintains the single authoritative LinuxCNC tool table and supplemental fields. Q23 permits explicit library additions and renumbering from CAM. Geometry offsets and wear remain controller-only. Ask only for values used by the chosen operation or check. Missing holder geometry limits holder checks without preventing unrelated work.

| Level | Examples | Purpose |
|---|---|---|
| Native | Tool number, offsets, nose diameter, front and back angles, orientation | Machine selection, positioning and controller compensation |
| Cutting geometry | Edge shape, insert dimensions, direction, blade width and reference edge | Contact, accessibility and swept removal |
| Assembly | Bar diameter, projection, shank and holder outline | Reach and interference checks |

**Editable presets and custom tools.** An insert designation fills recognized fields for operator review. Every populated field stays editable. Allow tools with no designation and arbitrary cutting profiles for form tools. Preserve the effective edited geometry when saving and reopening. A designation alone cannot establish the actual mounting orientation.

**Offline work.** Support read-only cutting-definition snapshots, portable project tools and temporary definitions. Use a direct T number for posted tool calls even when that tool is absent from the library. Ordinary project edits do not write to the machine table. Use explicit Q23 library actions when connected.

**Proposed review case.** Edit a preset radius for a regrind and verify persistence and preview. Show fields affected by a designation change. Preserve an offline custom profile even when the same T number has another definition on the machine.

### Q9 · Manual tool changes and positioning

**Agreed.** Manual changes are the current scope. Gang tooling and automatic turrets are deferred.

1. Compare adjacent toolpaths in execution order. Insert a change only when the tool number differs. No forced same-tool changes or standalone change events. An inspection pause is separate.
2. Store a default change position in the machine profile. Allow an override for an individual change. Omit a program-wide change-position override. Express positions in work coordinates only.
3. Configure program start and end positions independently of each other and of the tool-change position.
4. Plan material-aware transfers automatically. Allow intermediate waypoints and check the resulting route against the same material and tool geometry.

**Proposed interpretation for review.** Identify the required first tool during setup. The first toolpath has no preceding toolpath, so it creates no automatic change event. Recompute adjacency after suppression or reordering. Flag any override whose original transition disappeared instead of applying it elsewhere. If a custom block leaves the active tool uncertain, flag the unresolved state before continuing. See [trial 6](shop-trials.md).

### Q10 · Validation and operator authority

**Agreed.** Apply the following levels to the affected work. Preserve the draft and keep unrelated operations editable.

| Level | Operator experience | Example |
|---|---|---|
| Information | Continue without interruption. | No full-stock simulation on a locally defined turn. |
| Warning | Show the limitation and allow generation. | Missing holder geometry when the planned motion does not depend on a holder clearance claim. |
| Acknowledgment required | Let the operator accept a geometrically feasible but questionable cut or a specific limitation in validation coverage. | The selected insert leaves an inaccessible corner. |
| Hard refusal | Block affected generation only for impossible geometry, confirmed interference or conditions preventing reliable motion generation. | A rapid crosses known remaining stock or a required starting pose is unresolved. |

**Residual material.** Preserve the requested geometry. Highlight the material the tool cannot reach and carry it forward into subsequent stock calculations. Offer Accept remaining material, Assign cleanup, Change tool or Edit geometry directly from the finding. Only an explicit design edit changes the requested shape.

**Acknowledgments.** Remember each decision until an input relevant to that finding changes. A revised nose radius should reopen an affected corner finding. Renaming an unrelated operation should not. Acceptance does not erase residual stock or establish that an unavailable check passed.

**Custom blocks.** Identify which effects cannot be interpreted. Allow acknowledgment of lost coverage where subsequent motion is still reliably defined. If the next move needs an unknown position, tool or mode, resolve that dependency before generating the affected motion.

**Review case.** Request an internal radius of 0.015 inch with a 0.032 inch nose radius. For a feasible partial cut, show the residual and let the operator assign cleanup from the highlighted area. Recheck access for the cleanup tool. Suppressing cleanup must reveal the remaining material again.

## Planning branch

### Q11 · Reuse Industry, adopt LibLathe or write a new planner?

**Agreed.** The seven planning decisions apply across the two-axis scope.

1. Define a common interface so each operation planner can be replaced independently.
2. Prefer existing Industry CAM Engine components when alternatives perform comparably.
3. Compare open-source candidates separately for each operation family using the same representative jobs.
4. Share one geometry, tooling, material and validation system. The material service computes the result of proposed moves for every planner.
5. Offer multiple selectable machining strategies within an operation. Present machining choices to the operator, keeping library selection internal.
6. Before posting, require each planner to expose all cuts, approaches, links, exits and resulting remaining material through that interface. Identify any unknown coverage explicitly. The job plan also accounts for transfers between operations.
7. Develop custom functionality where available solutions fall short or integration costs are disproportionate.

**Required across planners.** Preserve Industry CAM's quick corner breaks and smart arc definitions. These belong to the editable geometry. Changing the roughing strategy must preserve them. See the [roughing thought experiment](roughing.md) for examples and the eight agreed roughing decisions. No specific backend has been selected.

### Q11A · Roughing strategies

**Agreed.** Offer longitudinal Z, radial X, contour-parallel and compatible plunge roughing by region. Default to Z for conventional OD and ID. Make X an explicit alternative on both, particularly for ID chip evacuation. Preserve the selected strategy during edits.

Support equalized cuts by default, maximum-first and balanced final two, with an optional minimum DOC. Provide independent profile following and cleanup, remaining-material-only scope, editable parent geometry with smart arcs and corner breaks, graphical strategy comparison with statistics, and independent radial and axial stock to leave. See the [decision record and ID trial](roughing.md#agreed-roughing-decisions).

### Q12 · Where should nose compensation live?

**Agreed.** Keep compensation explicit and independent of tool geometry and wear offsets.

1. Support both Computer and Control. Computer calculates the programmed reference path in CAM with controller radius compensation off. Control sends the intended contour for LinuxCNC to compensate. Never apply both to the same cut.
2. Offer an explicit Off mode. Follow the entered reference-point path without nose compensation. Still model the actual cutting edge and show any discrepancy from the intended surface.
3. Select the mode per operation. Show the effective mode and its source. Never silently switch methods when a requested method cannot be planned.
4. Use the strategy defaults below, configurable through the machine profile.
5. For Control, determine G41 or G42 from the actual contour, tool orientation and travel direction. Re-evaluate on reversal. OD or ID alone is insufficient.
6. Include compensation entry, engagement, exit and cancellation in the plan, simulation and validation. Show a specific finding when the chosen method has insufficient room.
7. Warn when a tool-table change invalidates previously generated output. Identify affected operations and changed values. Recheck the result before presenting it as current.

| Operation or pass | Initial default |
|---|---|
| Straight longitudinal roughing and radial X roughing | Computer-managed geometry, G40 |
| Contour-parallel, profile-following and rest roughing | Computer |
| Cleanup and finish contours | Control |
| Grooving, parting and custom form tools | Computer |
| Quick moves | Explicit operator selection |

**Proposed review case.** Rough a bore along X and finish its radiused shoulder under Control. Show the compensation handoff and compare the actual swept edge with a Computer finish on the same geometry. Reverse travel, shorten the lead-in, then change the nose radius. Check the selected side, available clearance, residual section and stale-output warning separately. Repeat with Off to verify that the preview still shows the physical tool.

### Q13 · Approaches, retracts and transfers

**Agreed.** The following nine decisions apply to the transition workflow.

1. Set entry and exit independently. Offer automatic, linear, angular, tangential, arc and custom paths. Expose the relevant distances, angles, radii and feeds.
2. Offer full retract to the clearance boundary, minimum retract through verified clear space and stay-engaged feed links between compatible passes.
3. Default to minimum retract when the available material information establishes clearance along the complete route. If that evidence is missing, evaluate a full retract against known bounds or flag the missing information. Never infer clear space from missing stock.
4. Support automatic, X-first, Z-first, direct diagonal and custom waypoint positioning. Check every leg, including the route through a bore mouth or over a shoulder.
5. Set radial and axial clearance independently.
6. Set approach, disengagement and transfer feeds independently. Support absolute and percentage overrides and show the resulting feed. Provide machine defaults and operation overrides for clearance and feed settings.
7. Allow graphical selection and editing of individual transitions. Show calculated clearance, change the route, add, move or remove waypoints, choose rapid or controlled feed where appropriate and offer Reset to automatic.
8. Preserve manual edits through regeneration when their references and geometry remain valid. Revalidate changed routes and flag invalid overrides for review.
9. Explicitly plan and validate every transition before posting. Include entry, exit, pass links, operation transfers and park movements in preview. The post may not invent positioning moves.

**Proposed division of responsibility.**

Each operation must declare its entry and final pose, in-cut links, material effects and modal requirements. The job planner owns transfers between them, including park. The post cannot add unreviewed motion. Compare planned versus replayed paths to locate omissions. A route returning through a bore mouth and one withdrawing outside a shaft are different strategies. Reuse the available transition logic where it meets this contract.

## Motion branches

### Q14 · Program representation and editing

**Agreed.**

1. Use one controller-independent program representation across operation planners, transfers, preview, material simulation, validation, time estimates and posting.
2. Represent both individual movements and higher-level events. Retain meaning for synchronization, tool and offset changes, compensation, spindle, coolant, operator intervention and separation. Some events describe a material consequence without adding a controller command.
3. Preserve traceability in both directions between geometry, operations, passes, moves and posted G-code. A cycle call can correspond to many movements.
4. Retain the native cycle intent alongside its detailed expected movements. Preserve the distinction between synchronized and ordinary feed moves. Controller-specific encoding belongs in the target adapter.
5. Provide interactive planned-motion preview and independent replay of the actual posted program. Flag meaningful discrepancies before presenting the output as verified.
6. Keep generated cutting coordinates read-only while linked to automatic planning. Allow edits to the originating geometry, parameters and transitions.
7. Allow explicit conversion of selected movements into independent, editable Quick Move sequences. The converted movements no longer regenerate from their original geometry.

**Proposed conversion behavior for review.** Preview the replaced span and its incoming and outgoing state. Replace it once, preserve a source reference for inspection and support undo. On regeneration, keep the independent coordinates and recheck links, compensation, material and downstream operations. Flag conflicts instead of restoring the original cut alongside the manual sequence.

**Review case.** Detach the last roughing pass, change its endpoint and regenerate after a shoulder edit. Confirm the edit survives, the original pass is not duplicated and cleanup sees the revised stock. If a selection crosses a synchronized cycle or compensation boundary, show the smallest complete selection that preserves its meaning or explain why conversion is unavailable. Never reduce a synchronized cut to an ordinary feed.

### Q15 · Native cycles and explicit output

**Agreed.**

1. Support native canned cycles and explicit motion sequences. Explicit output must preserve any required spindle synchronization.
2. Default to explicit movements for OD and ID turning, roughing, profiling, finishing, cleanup, facing, grooving and parting.
3. Prefer qualified native cycles for conventional drilling, threading and tapping when equivalent. Use the intended target configuration to establish support.
4. Offer Automatic, Explicit and Prefer Native in the machine profile. Automatic applies the operation defaults. Explicit requests a supported expansion. Prefer Native requests a qualified equivalent cycle.
5. Allow per-operation overrides. Show the resolved output method. If a requested cycle cannot represent the operation, explain why and offer a supported explicit alternative.
6. Require equivalent cutting geometry, remaining stock, pass schedule, entries, exits, retracts, feeds, spindle behavior, compensation, final position and outgoing controller state. Check against replay of the emitted program. Never silently discard a requested parameter or waypoint.
7. Retain architectural support for LinuxCNC G70, G71 and G72 while deferring output qualification. Later tests should include arc extrema, monotonicity, stock allowances, access and return routes. See the [LinuxCNC cycle reference](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html#gcode:g71-g72).

### Thread definition

**Revised initial scope · 17 December 2026.** This supersedes the broader Q16A–F release scope. Keep one short threading form.

| Thread family | Proposed starting point |
|---|---|
| Inch | Unified coarse and fine (UNC and UNF) |
| Metric | ISO metric coarse and fine |
| ACME | General-purpose ACME |
| Metric trapezoidal | Tr |
| Tapered NPT | Select nominal pipe size. Derive the taper from the preset and show its reference position. |
| User-defined | Enter major diameter, pitch or TPI, radial depth and included angle. Show the resulting minor diameter. |

**Multiple starts** are a field on the thread, defaulting to one. Display axial lead as pitch × starts. Retain the entered pitch when changing starts. Flag departures from a standard instead of claiming an unsupported designation.

**Proposed workflow.** Select OD or ID, choose a preset and size or enter custom dimensions, then specify start Z, end Z, tool, RPM, cutting passes and optional spring passes. Offer a bore diameter for ID work when needed and reuse known dimensions. Existing geometry may prefill the form. No sketch is required. Preserve pitch units independently of program units.

**Keep the form simple.** Derive the pass schedule and infeed from appropriate defaults for the selected form. Retain synchronization, clearance, tool compatibility and posted-output checks. Unknown machine capability keeps the affected work in draft. The [existing Industry CAM data](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/models/thread_data.py) is a starting point for preset verification.

**Deferred from the first release.** Other thread libraries, arbitrary flank and crest/root modeling, advanced tolerance targeting, manual pass tables, selectable infeed strategies, dedicated entry and pullout editors, automatic relief design, inspection and thread recovery. The earlier [definition and scheduling study](https://github.com/jacob-cnc/Conversational-Lathe/blob/0779b4a4d1f76c9ec080d786d201c0ef0f656a91/docs/decisions.md#thread-definition) remains available for later review.

### Grooving and parting

**Q17A · Agreed.** Support five operation types.

1. External grooving
2. Internal grooving
3. Face grooving
4. Undercut and relief grooving
5. Parting

Allow direct dimensional entry or selection of existing geometry. Provide rectangular and trapezoidal groove forms with optional chamfers and fillets. For arbitrary profiles, reuse the shared geometry editor, smart arcs and corner breaks. Changing the cutting strategy preserves the drawing.

**Q17B · Agreed grooving strategies**

1. Offer single plunge, progressive plunge, staggered plunge, plunge turning and profile following. Check the complete blade profile, including corners, against the groove and stock to leave.
2. Record lateral cutting capability explicitly in the tool definition. A plunge-only blade cannot receive lateral cutting moves.
3. Accept absolute stepover, percentage of blade width, required overlap or plunge count. Preview actual positions and residual ribs.
4. Share continuous, chip-break and full-retract modes with parting. Distinguish peck depth, withdrawal and re-entry clearance.
5. Offer six finishing choices. Use no separate finishing pass, walls only, floor only, continuous profile, split profile or an independent finishing operation.
6. Set allowances independently for each wall and the floor.
7. Check face-grooving tool compatibility, including first-cut diameter range, maximum depth, holder curvature and permitted widening direction.

**Q17C · Agreed parting strategies**

8. Support positioning by left edge, right edge, cut center or finished face.
9. Default to finished-face positioning. Preserve the retained face when blade width changes. Calculate the tool reference from the actual blade width, touch-off datum and retained side. Show the kerf in preview.
10. Support complete cutoff, stop at a specified diameter or leave a radial web. Evaluate material at the actual cutoff plane, including bore extent.
11. Allow feed reduction near separation and an optional transition from constant surface speed to fixed RPM on capable profiles only.
12. Offer optional edge preparation, including chamfers, radii and cleanup allowance. Offer a preceding operation where another tool is required.
13. Default to a mandatory stop after complete separation. A partial cut that leaves a web does not trigger a separation event.
14. Track the detached part and held remainder independently. Distinguish predicted separation from confirmed physical removal. Do not assume the detached piece is available for further cutting in the original setup.

**Review cases.** Compare a 3 mm blade in an 8 mm rectangular groove with a trapezoid having the same mouth but a 2 mm floor. A blade that fits the mouth cannot necessarily reach the floor. For parting, compare through tube and blind-bored bar. Shortening the bore past the cutoff plane must invalidate a separation prediction that depended on it.

### Remaining threading and post-cutoff proposals

| ID | Question | Proposed answer | Consequence |
|---|---|---|---|
| After Q16 | What qualifies threading? | Treat synchronization, feed per revolution and CSS as separate capabilities. Compare G76 with explicit synchronized passes where appropriate. Preserve lead, hand, entry, exit and relief. | Missing sync leaves a draft. A speed signal alone cannot qualify threading. CSS additionally needs a verified center and setup-bound speed limit. See [LinuxCNC modes](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html). |
| After Q17 | What permits work after the separation stop? | Require operator review of the held remainder before continuing. | A flip creates a new setup with confirmed grip and datum. |

## Review and delivery branches

### Preview and verification

**Q18 · Agreed.** Establish playback and verification first. Phase in advanced deviation analysis and defer the optional 3D viewer.

1. Preview a selected operation, a selected sequence with its incoming state, or the complete program. Allow inspection of a pass or transition. Only full generation writes the final NGC file.
2. Share one viewport across geometry, toolpath, material removal and verification. Preserve zoom, selection and playback position where applicable.
3. Provide independent layers and customizable colors. Allow isolation of a selection or fading of surrounding operations.
4. Draw true-scale tools and swept cutting envelopes. Offer tool reference-point, nose-center and cutting-edge views. Distinguish unmodeled components.
5. Support reverse scrubbing with corresponding material history, stepping by move, pass or operation, speed adjustment, looping, rapid compression, event navigation and pauses on engagement or interference.
6. Allow interactive measurement of design geometry, stock, residuals and clearance. Identify approximations, uncertainty and unavailable checks.
7. Highlight planned allowance, excess material, overcut and unknown coverage separately. Link deviations to affected operations and allow cleanup creation directly from residuals.
8. Use the longitudinal 2D section as the primary environment. Derive a later optional revolved 3D display from the same material model.
9. Reuse and extend Industry CAM’s LinuxCNC interpreter replay. Identify the exact output revision, configuration and tool data used. Distinguish limited local estimates from native interpreter results. Neither verifies physical setup.
10. Overlay planned and posted paths. Compare physical cutting edge, compensation, entries, exits, retracts, feed and spindle state, material and final pose.
11. Synchronize highlighting across operation tree, viewport and G-code editor. Retain pass and move identity when one cycle line expands into multiple moves.
12. Estimate time by program, operation and pass. Separate cutting, positioning, dwell and tool changes. Show configurable operator intervention estimates apart from calculated motion time.
13. Keep interactive toolpath preview available without full material simulation or program generation.

### Editing and regeneration

**Q19 · Agreed.**

1. Track dependencies between geometry, tools, operations, setup, material and generated results. Recompute affected work until downstream inputs, including material, pose and modes, match again.
2. Support Automatic, Manual and Hybrid. Default to Hybrid with immediate geometry feedback, background path updates where practical and expensive simulation and verification on demand. Manual mode marks stale results immediately.
3. Allow continued editing during expensive calculations. Bind results to the revision and inputs they used. Discard obsolete completions.
4. Show operation status separately from material simulation and posted verification. Distinguish current, incomplete, outdated, calculating, warning, review required, failed and suppressed conditions. A current path may still be unsimulated.
5. Preserve applicable manual edits, including waypoints, entry and exit choices, feed overrides, detached Quick Moves, independent geometry and custom blocks subject to Q22 unit conversion. Retain Q10 acknowledgments while their relevant inputs remain unchanged.
6. Flag incompatible overrides for explicit resolution. Offer repair, reassignment, reset to automatic or retention in an unresolved draft. Never silently discard an override.
7. Provide project-wide undo and redo. Group related edits, imports, bulk actions and generated supporting features into single transactions.
8. Keep the initial undo history session-based. Maintain persistent file recovery and saved revisions independently.
9. Filter bulk edits by field compatibility. Preview resulting values and skipped operations before applying. Support replacement, percentages, addition, subtraction, tool reassignment, copying compatible settings and restoring inherited defaults.
10. Offer optional graphical overlays and numerical comparison of previous and regenerated paths, including passes, distances, time, cutting depth and findings. This comparison may arrive in a later phase.
11. Use stable identifiers for geometry, operations and editable elements. Preserve identity on reorder and retain references through splits when unambiguous. Expose ambiguous bindings for review.

**Review cases.**

Separate approval validity from file freshness. A spelling edit in an emitted comment changes bytes but should not reopen a geometric exception. A changed holder invalidates the affected clearance assessment even when output coordinates are identical.

### Validation and operator review

**Q20 · Agreed.** Apply the four Q10 levels consistently throughout the workflow.

1. Validate continuously and nonintrusively as inputs, geometry, paths, stock and posted results become available.
2. Provide one collapsible review panel with counts by severity and navigation between findings.
3. Show findings inline at the relevant parameter fields and operations.
4. Navigate directly to affected geometry, tool pose, movement and posted line when available.
5. Offer contextual repairs such as editing the parameter, changing the tool or assigning cleanup.
6. Group related consequences under their shared cause. Keep each affected operation inspectable.
7. Allow acknowledgment of one eligible finding, related eligible findings within an operation or an explicitly selected set. Show the scope before acceptance. Never include hard refusals or provide unrestricted blanket acceptance.
8. Persist the finding, relevant inputs, timestamp and optional note in the project. Reopen only affected decisions when those inputs change. Reassess imported operations without carrying over approvals.
9. Show coverage by check. Distinguish completed checks, unavailable input, pending replay and accepted deviations. Never treat unchecked areas as verified.
10. Generate without a mandatory review dialog when no decision remains. Show warnings without interrupting. Recalculate stale results first, focus review on required acknowledgments and block affected generation on hard refusals.
11. Make advisory thresholds, clearance preferences, warning display, panel behavior, playback pauses and informational visibility configurable within Q10 limits. Preferences cannot disable fundamental geometry or controller compatibility checks.
12. Always permit saving an incomplete or unresolved project independently of generation.

**Review case.** Suppress a pilot drill. Show the missing opening once, with affected boring, withdrawal and cutoff operations beneath it. Offer to restore the drill, define an existing opening or inspect affected operations. Preserve the edit as an undoable draft.

### Project files and portability

**Q21 · Agreed.** Twelve items accepted from the fourteen-item review. The exclusions below retain the original question numbers.

1. Store the editable job in versioned JSON and generated machine output in a companion NGC file. Record generation identity so mismatched revisions can be identified.
2. Separate Save, Save As, Generate and Save & Generate. Allow incomplete drafts to be saved without changing the NGC file.
3. Protect manually edited output. Offer Save As, Overwrite or Cancel. Never reconstruct the editable project from NGC.
4. Support native geometry-only, operations-only and combined imports. Bind operations to compatible geometry and reconcile tools.
5. Select individual features, operations or groups. Preview the result and commit the import as one undoable edit.
6. Retain cutting parameters and tool assignments by default, with options to remove them. Keep the destination machine configuration and reassess approvals.
7. Support JSON templates for geometry, operations, groups, cutting parameters, tool definitions, custom blocks and complete projects.
8. Import templates as independent editable copies without changing the original or other projects.
9. Recover unsaved or incomplete work into a separate draft. Keep ten explicit saves by default with configurable retention. Autosaves do not consume revision slots or touch NGC.
10. Store recovery, history and temporary caches in local application data outside the project directory.
11. Make projects portable between Windows and Linux. Embed geometry, copied templates and tool snapshots. Reconcile live tools and targets separately before relying on them.
12. Preserve unsupported native records and report incompatibilities. Open unsupported newer formats for inspection without destructive writes.

**Excluded from scope.** Original item 9, a dedicated Create OP2 workflow, is omitted. Use ordinary Save As and adjust the setup manually. Original item 10, an Industry CAM v1/v2 importer, is omitted. Reprogram legacy work manually. Native imports above apply to Conversational Lathe projects and templates.

### Quick Moves, custom blocks and events

**Q22 · Agreed with item 12 revised.** These are ordered operations in the same editable job.

1. Support a single Quick Move form and a connected, spreadsheet-style sequence editor.
2. Offer rapid, linear feed, arc, dwell and automatic retract.
3. Reuse smart arc entry and graphical endpoint editing.
4. Allow omitted axes to retain their incoming values and blank feeds to inherit an applicable feed. Show effective values and flag unresolved inputs.
5. Default to absolute entry. Support incremental entry resolved once to an absolute endpoint and linked increments recalculated from preceding motion.
6. Allow automatic or manual sequence entry and exit, including continuing from the previous position or leaving the final position for the next operation.
7. Keep movements converted under Q14 independently editable through regeneration. Do not duplicate the original automatic cut.
8. Provide named custom G-code operations with inline syntax highlighting.
9. Support arbitrary controller-compatible G-code and report interpretation coverage. Invalidate only affected downstream claims. Apply Q10 when unresolved state prevents reliable motion generation.
10. Support restoring incoming modes, carrying resolved state forward or defining explicit incoming and outgoing conditions.
11. Default to restoring supported modal settings with visible output. Plan physical repositioning, tool changes and spindle restarts separately.
12. **Revised.** Handwritten block dimensions must follow active CAM units. At controller import, flag an inch/metric mismatch and prompt the operator to switch controller mode to match the program. See [unit handling](#unit-handling).
13. Allow placement in sequence, before or after each tool change or selected group, and at program start or end. Show every resolved occurrence.
14. Treat custom blocks as sequencing barriers by default.
15. Provide structured events for stops, inspections, dwell, spindle, coolant, comments, retracts and work offset selection.
16. Support reusable named routines combining events, Quick Moves and custom blocks.
17. Store routines as independent editable copies using the existing JSON template format. Recheck units and context at insertion. Importing a routine never executes it.
18. Defer parameterized routines while leaving room for later extension.

### Unit handling

**Owner decision.** A unit switch must preserve the physical meaning of manually programmed values. The active CAM block and generated output must use the selected system. The controller must flag a metric file imported in inch mode and an inch file imported in metric mode, prompting a switch to match the program in each case.

**Proposed implementation and acceptance checks for Q23**

* In CAM, convert by command meaning and modal context. A 1 inch distance becomes 25.4 mm. Convert dimensional feeds and surface speed according to their own units. Preserve RPM, tool identifiers, angles, counts and time durations. Keep diameter/radius mode independent of the unit change. Repeated toggles must not accumulate rounding errors.
* Track the authored source and its unit context for undo and precision. Regenerate active values from known quantities. If an expression, macro or custom command has ambiguous dimensions, show the affected lines and require resolution before emitting mismatched output. Keep the draft editable.
* At the controller, inspect the imported program without running it. Compare effective program units with live interpreter units and the GUI display. Offer a confirmed change of controller mode and synchronize the display. Do not rewrite the external program or change the configured machine base units.
* Offer review-only or cancel if the operator declines. Recheck the current file and interpreter state before allowing Load or Start. A mode change must never start motion. Missing, mixed or unresolved unit declarations require separate review. Ignore declarations in comments. Test both mismatch directions, matching units, stale state and cancellation.
* The existing [GUI unit state](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/gui/unit_state.py) describes a display toggle. Verify the actual [LinuxCNC program units](https://linuxcnc.org/docs/2.9/html/config/python-interface.html) separately. See [G20 and G21](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html#gcode:g20-g21).

### Application and controller integration

**Q23 · Agreed with launch and tooling amendments.**

1. Deliver a standalone conversational application integrated with the lathe GUI.
2. Support offline programming on Windows and Linux without a running controller.
3. Launch directly from the PC desktop or from Conversational in the controller. Either route opens or focuses the workspace. Provide Return to Lathe when available. Launching the controller is never a prerequisite for opening CAM.
4. Read current machine, setup and tooling information. Give CAM explicit write access to add library tools and renumber existing library tools. Keep unrelated machine data read-only.
5. Reserve machine commands, tool geometry offsets, wear corrections, work offsets and program execution for the controller. Library actions do not grant offset editing or general machine access.
6. Send generated programs to Edit for review. Preserve unsaved controller edits. Keep Load and Start separate.
7. Check for program unit mismatches at the controller on every import, including external files. Prompt for a switch in either direction under the Q22 unit policy.
8. Provide a protected Industry ZX LinuxCNC factory profile and editable user profiles that can be duplicated, imported and exported. Track verified capabilities separately from preferences.
9. Use Python and PyQt5 with a headless core for geometry, planning, validation and generation.
10. Share the mill communication architecture where compatible. Extend it with explicit lathe library capabilities. No generic command channel is needed.
11. Prioritize the 15.6-inch 1920 × 1080 shop displays. Fit the available desktop without manual resizing. Preserve layout preferences and recover after monitor or scaling changes on both platforms.
12. Keep CAM independently deployable and maintainable from the controller GUI.

**Proposed implementation for library writes.** Send explicit add or renumber requests to the controller service with a stable tool identity and expected table revision. Accept no offset or wear fields. Return the updated library record or explain the conflict. An offline tool remains a draft until explicitly submitted. Reconnection never silently applies pending writes.

**Review case.** Renumber T3 to T8. If T8 is occupied, show the conflict without overwriting it. On success preserve the same physical tool and its existing offset and wear values. Reconcile dependent operations, flag previously generated files and review literal tool calls in custom blocks. A newly added tool cannot inherit another tool’s offsets. If the controller cannot preserve record identity, leave the change unresolved. Exercise concurrent table edits and loss of connection.

### Sharing with Conversational Mill

**Q24 · Agreed.**

1. Keep Conversational Mill and Conversational Lathe separate products. Either can run without the other installed.
2. Reuse compatible infrastructure and UI components such as recovery, undo transactions, input controls and finding presentation.
3. Keep machining geometry, operation planners, material simulation and machine-specific validation independent.
4. Align navigation, visual design, keyboard behavior and operator interactions while preserving turning-specific workflows.
5. Use a common project envelope for identity, schema, application version, units, machine type, profile reference and metadata. Keep geometry, tools and operation payloads specific to the product. Recognize a wrong-product file without trying to interpret its machining data.
6. Share compatible communication infrastructure. Negotiate machine-specific permissions separately. The lathe library permissions do not extend to the mill.
7. Keep independent posts and share suitable formatting utilities.
8. Give each shared component one authoritative upstream owner and pin reviewed versions in each consumer.
9. Establish a dedicated shared-components repository when actual reuse justifies it.
10. Prefer suitable mill infrastructure without making lathe delivery depend on mill completion.

## Three coherent paths through the tree

**A · Fast local job.** Q2 quick geometry → Q5 local bounds → Q8 known straight tool → Q11 explicit passes → Q18 limited preview → Q23 review. No stock wizard. Missing transfer facts still surface.

**B · Reusable family of sleeves.** Q4 shared features → Q6 tube or drill → Q7 material history → Q9 split finish → Q12 compensation comparison → Q17 release → Q21 ordinary Save As. The operator edits the new setup manually.

**C · Another controller.** Q3 different profile → Q9 verify manual change compatibility → Q14–16 re-evaluate cycles and sync → Q18 new replay evidence. Unsupported features remain editable. A profile switch never rewrites the part to fit a weaker target.

## Decisions worth challenging first

1. **Q5–7** — Can the proposed local facts keep simple work short without manufacturing clearance evidence?
2. **Q9 and Q12** — Which physical tool and wear workflow must survive a change to the current shop program?
3. **Q11 and Q13** — Can the existing planner expose every transfer cheaply enough to keep it intact?
4. **Q23** — Does the whole loop from launch through return beat the current tab on the shop screen?

The cycle preferences are settled in Q15. Controller qualification and display performance still need evidence.
