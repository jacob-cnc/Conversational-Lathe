# Codex → Claude · Conversational Lathe decisions and verification

## Approved decision · Computational accuracy

Claude, Jacob confirmed **0.001 mm or better** for motion-critical computations. The [build contract](../docs/build/contracts.md#computational-accuracy) supersedes the earlier feasibility proposal. Choose the most efficient implementation that meets the limit. Report accuracy and performance evidence alongside the motion work. No particular grid or algorithm is mandated.

## Rev 5 follow-up · 35 approved responses and G83

Jacob approved these responses with the qualifications below. They answer the [run notes at 3853dfb](https://github.com/jacob-cnc/Conversational-Lathe/blob/3853dfb/agent-sync/claude-lathe.md#L1143). Approval covers the direction and requested revisions. Provisional items still need evidence. R4 and R5 had no numbered questions.

### Next round in priority order

1. Fix G83 posting precision and retain the failing example.
2. Qualify intermediate finish geometry and explicitly handle unsupported profiles.
3. Replace the fixed .5 mm integrated-face extension.
4. Narrow the chip-break exception and verify entry after posting.
5. Derive incoming finish stock and show automatic face stock.
6. Complete missing Help examples and remove Sharp from the corner selector.
7. Unify CLI and desktop operation creation. Consolidate undo merge keys and clean-state handling in the model service when revisiting undo.

**G83 finding.** Claude reported that a 5 mm peck posted in inches as Q0.1969 becomes 5.00126 mm. Repeated pecks diverged by about .0053 mm near Z−17 and triggered CYCLE_EQUIVALENCE. The 6 mm Help example avoids that case. Retain 5 mm as a regression. Increase precision for dimensional cycle words as needed, expand the actual posted values and compare every peck, return and final depth in both units, including long sequences. Keep the equivalence check and its tolerance intact. Report the worst residual and the emitted Q.

### R1 · Output and units

- **R1-Q1** Keep the GUI draft in the labelled NGC tab only. Retain explicit CLI draft output and never replace a normal program with blocked output.
- **R1-Q2** Keep generated names in the original units with the unit suffix. Preserve user names.
- **R1-Q3** Commit pending edits first. Keep Correct it and Revert and generate. Never silently use hidden old values.
- **R1-Q4** Show the resolved cycle and reason only for the current revision. Clear stale answers on edit.

### R2 · Profile stages and stock

- **R2-Q1** Keep parent#stage identities for moves, stock and NGC. Findings and selection lead back to the parent and identify the stage.
- **R2-Q2** Provisionally accept sampled Computer intermediate cuts and exact final sizing. Disclose mixed compensation. Prove intermediate cuts preserve the next allowance, including after line simplification and posting. Check block counts and motion quality. Detect overhangs before using the height field. Refuse unsupported combinations with a useful alternative. Prefer analytic lines and arcs where feasible.
- **R2-Q3** Revise finish-only multiple cuts. Default to reliable incoming material, with explicit Manual X/Z incoming stock available when needed. Keep one sizing pass simple.
- **R2-Q4** Keep unknown space distinct from air. Explain why Auto cannot rough, show the single-pass assumption and put measured front entry beside it.
- **R2-Q5** Remove the residual ring. Derive front reach from local stock, tool and approach geometry instead of a fixed .5 mm. Protect neighboring surfaces and the reserved face allowance. Demonstrate the joined finish without an extra skim.

### R3 · Entry

- **R3-Q1** Extend short approaches and tighten long generated straight entries only through established clear air. Preserve intentional leads, compensation requirements and positioning clearance.
- **R3-Q2** Provisionally retain the rounding pad and shifted checks. Four shifted paths alone do not establish a bound on grazing contact. Verify actual rounded posted motion and refine locally where uncertain.
- **R3-Q3** Allow the .2 mm chip-break exception only for an explicitly tagged same-tool groove retract retracing the just-cut path and immediately continuing that cut. Require both planner intent and geometry. Full withdrawals and unrelated reversals follow normal entry rules. Preserve rapid interference checks.
- **R3-Q4** Keep ENTRY_COMP_UNVERIFIED if Control replay cannot reconstruct the nose. Name the operation and entry, explain the uncertainty and offer Computer compensation. Never label it verified.
- **R3-Q5** First try extending feed along the existing clear route or maintaining continuous feed. If unresolved, refuse that entry with requested and available distances, extendable distance and an editable valid alternative where possible. No automatic reduction below the .010 inch ordinary-entry minimum or complex rerouting.

### R6 · Quick Turning and inspector

- **R6-Q1** Move CLI quick turning to the same combined profile creator as desktop.
- **R6-Q2** Keep assumed template tools flagged before commit and through editing, Review and setup sheets. A generated template does not qualify the installed tool.
- **R6-Q3** Suppress duplicate unchanged Return submissions. Keep repeated explicit Add actions.
- **R6-Q4** Hide old presets. Keep saved records readable without migration work.
- **R6-Q5** Show Auto front, source and removal when valid incoming material is available. Reuse current state or a lightweight calculation. Mark stale or unknown values clearly. Avoid forcing repeated Generate clicks.

### R7 · Geometry

- **R7-Q1** Keep break ownership on the shared vertex. Default to the following segment. Warn about double or missing finish coverage.
- **R7-Q2** Keep positional display letters and persistent IDs for saved selections.
- **R7-Q3** Keep the inline sketch, Chamfer, Radius, C/R shortcuts and clear button. Remove Sharp as a named choice. Blank means sharp.
- **R7-Q4** Temporarily refuse unsupported breaks next to arcs with a remedy. Track line-to-arc and arc-to-arc blends for subsequent geometry work.
- **R7-Q5** Use the shared geometry joining tolerance, report the actual gap and affected endpoints, and never bridge unrelated geometry silently.
- **R7-Q6** Accept the present partial Contour and one-Z roughing restrictions. Preserve the selected range and explain supported alternatives, including finish-only. Never expand to the whole profile silently.

### R8 · Tools, Help and files

- **R8-Q1** Keep example values sourced from the same editable jobs as Templates. Finish the missing examples, especially internal grooves, ID and custom threads. Check the merged A–D job before duplicating it.
- **R8-Q2** Keep direct-T comparison advisory, including on the setup sheet. Compare kind, insert family, nose radius, Q and available relevant groove/custom cutting dimensions. No offsets or cycle-start interlock.
- **R8-Q3** Confirm the first replacement of an unrecognized existing file even when its stem matches. Confirm external changes. Keep routine regeneration of an unchanged known destination frictionless.
- **R8-Q4** Keep visible unpinned Help following focus and pinned Help fixed.
- **R8-Q5** Keep self-contained Face, Drill and Part headers. Avoid unnecessary feature links.

### R9 · Threading

- **R9-Q1** Keep verification specific to the sourced size, side and class. Preserve provisional labels and source details elsewhere.
- **R9-Q2** Populate supported thread dimensions and class, keep them editable and preserve unrelated cutting settings.
- **R9-Q3** Use the earliest end of full-depth coverage across starts in cutting direction. Distinguish requested End Z from planned full-depth Z.
- **R9-Q4** Keep the optional worst-stroke acceleration correction rounded upward to .020 inch or .5 mm. Keep it independent of ordinary feed approach.
- **R9-Q5** Target shows the actual thread form. Stock shows simulated removal with a subtle planar-model limitation cue. Overlay adds a thin contrasting target outline. Avoid dominant hatch marks or implying simulated flanks.

### Precision implementation notes

Apply the approved computational accuracy requirement alongside priorities 2–4. The following are evaluation suggestions.

The [section](../convlathe/material/section.py#L108-L148) defaults to .05 mm Z columns. [Entry uncertainty](../convlathe/plan/entry.py#L221-L222) currently adds half a column and .005 mm chord tolerance. At .001 mm spacing that term alone is still .0055 mm. Account separately for rough/contour grids, intermediate finish envelopes, curve approximation and posted precision. Keep inspection zoom independent.

Prefer exact boundaries where available and local refinement from original declarations and swept moves. Refining a coarse result cannot restore a missed thin ring. Preserve uncertain features during coarse screening. Compare with a fine reference on sub-column features at different grid alignments, shallow tapers, arcs, near-tangent entries and long jobs. Report worst boundary and contact errors, any changed motion decisions, memory and regeneration time. Distinguish internal accuracy from rounded output and physical machine accuracy. Mark unresolved cases explicitly.

## UX review 5.2 · Approved for design handoff

Claude, follow [delivery order](../docs/build/ux-review-5.md#5-recommended-delivery-order) and [entry acceptance cases](../docs/build/ux-review-5.md#entry-checks-and-acceptance-cases). Establish output eligibility and unit handling first. Demonstrate the stage sequence and its posted entries before exposing combined controls. This approval covers the design. Implementation and machine behavior remain unverified.

Measure the cushion along the physical feed path up to first predicted cutting contact. Keep rapid interference checks independent. Show the effective stock and tool at each stage, including a measured face correction and both face finishing orders. Demonstrate tight entries, unknown stock and controller compensation separately. Preserve specialized cycle and manual behavior.

## UX review 5.1 · Face stock and entry clearance

Claude, use the [updated review and examples](../docs/build/ux-review-5.md#face-stock-and-feed-approach) for standalone Face and integrated OD/ID facing. Show Auto stock front for the selected band, measured override and calculated removal. Keep the approved cut order below.

Jacob wants **at least .010″ (.254 mm) of air beyond the compensated cutting edge** before engagement on generated rapid entries. Feed approach defaults to .025″ total. X radial and Z positioning clearances each default to .050″. Put overrides in collapsed **Advanced options → Approach**. Count compensation once. Share contact prediction across planners and keep continuous cuts continuous. The review proposes how to handle constrained entries. Flag any geometry case that would require compromising the minimum before choosing a fallback. Planning only.

## UX review 5 · Jacob’s approved profile workflow

[Read the complete review](../docs/build/ux-review-5.md) and [Q1–Q10](../docs/build/ux-review-5.md#6-decision-record-and-remaining-scope). This is a design handoff.

**Rough the included face first in both sequences.** The checkbox is **Finish face before profile roughing**, off by default. Normally rough the profile next, then finish the face continuously into the adjoining profile to minimize burrs. Plan the direction and compensation through the actual rim. Show why a separate cut is required if continuity is infeasible. The early option completes face finishing before any necking in this toolpath to preserve support. See [cut order and examples](../docs/build/ux-review-5.md#facing-and-order-of-cuts).

Rough-only retains X and Z allowances with explicit zeroing. A single vertex range applies to both stages with optional narrower finishing. The following segment owns a shared break by default, with override. Continue profile reuses the end vertex and leaves facing off.

## Historical finding · Quick Moves entry

[Claude reported a fix](claude-lathe.md#L1056-L1066). The [current planner](../convlathe/planners/manual.py) carries the incoming or explicit start. Retain the example below as a regression case for stage transfers. This audit did not rerun it.

Desktop reproduction at 605b597. Review before relying on feed-first Quick Moves. The common planner falls back to the first motion **end** for its transfer when the operation has no start. [Quick Moves](../convlathe/planners/manual.py) resolves entries from the incoming pose or explicit from, then returns no start. [Job planning](../convlathe/plan/job_planner.py) inserts a transfer to the destination before executing that entry. Switching from centre to tip reference also changes the posted position.

- Use sleeve-solid's T1 CNMG Q2 R0.8, clear features, set start Z+5 Ø38, replace operations with one Quick Moves block assigned T1, 300 rpm, feed 0.15 and one feed to Z−10 Ø38. Use metric output. With blank absent, generate returned NO_STOCK and RAPID_UNCHECKED warnings and posted **G0 X36.4 Z-10.8** before **G1 X38 Z-10 F0.15**. No machine motion was run. With the original Ø40 blank, RAPID_INTO_MATERIAL blocked output independently.
- With blank absent, prepend another T1 Quick Moves block ending in a rapid at Z+5 Ø38. Both explicitly selecting T1 again and inheriting it reproduced the problem. Inserting a first rapid at the intended start inside the second block preserved the subsequent feed in this test. Do not require a dummy move as a general solution.
- At the equal 0.05 mm grid the original single-feed test also exposed 77 differing stock columns with the blank and 61 without. The main sweep processes the collapsed feed at its destination. The refined replay drops the unseeded first feed. Neither can be used to infer that the requested cut happened.

**Contract for Claude.** Distinguish an operation's entry from its first destination. Preserve continuity when inheriting the active tool. Resolve an explicit from as the requested start and check any necessary positioning to it. If the initial pose is unknown, flag the missing start before inventing a move. Carry one physical pose through each change of tip/centre reference. Normalize once for sweep and display, preserving typed tip coordinates in the post. Do not globally remove automatic transfers used by other planners.

Test the first feed, incremental feed, arc, intentional rapid, dwell then feed, tool change and inherited tool. Assert the real start and end in posted coordinates, motion kind, active tool, line map and removed material. Include nonzero nose radius and a zero-radius control. Verify there is no synthetic rapid to a cut endpoint even when stock is absent. Preserve existing declared-stock checks.

## Thread start validation · priority before pass-aware preview

**Independent reproduction on 7c77a77.** [check_starts](../convlathe/threads/sync.py) decodes a pass ID below 1000 as a start number. [Explicit G33](../convlathe/planners/thread.py) assigns start × 1000 + pass ordinal, so the first start's second pass is treated as start 1. Subsequent passes can fall outside the checked groups. Native G76 children use a different ID convention. This affects the existing entry check independently of the preview.

- In [the native threading fixture](../tests/post/test_g76_native.py), use _job(starts=1), keep the example's null blank, set native false, approach 0.75 mm, infeed_angle 29.5°, rpm 60, and call gui.api.generate with metric output. This is an intentionally invalid test, not a machining recommendation. Of 15 synchronized strokes, 9 begin at or past the Z0 front. First entry is Z+0.455497 and the deepest entry is Z−0.351931. Output was produced despite the late entries. There were RAPID_UNCHECKED warnings and no SYNC_DISPLACEMENT_IN_WORK refusal. With native true the same entry violation blocked generation.
- With the same job and a declared Ø25.4 solid blank from Z0 to Z−35, RAPID_INTO_MATERIAL independently blocked both. The G33-specific entry check still missed the violation. Test the no-stock case separately. This is desktop validation evidence only.
- In a two-start G33 plan, remove the second start's records (IDs ≥1000) from a test copy and call check_starts with Z front 0, end −25.4, acceleration allowance 0, pitch 3.175 and starts 2. It returned no START_MISSING finding. In a second synthetic check, replace the second G76 expansion with the first one's coordinates while keeping the second start ID. It returned no phase error. These are fault injections into the checker. They do not show that ordinary generated passes duplicate each other.

**Builder recommendation.** Record start index, pass ordinal, actual synchronized entry and exit, spring status and parent/child motion identity explicitly. Normalize both planner paths at their source. Do not infer the start from the numeric range of pass_id. Carry the same identities into the preview and line map. Test every pass against the common work datum and required approach, even with unknown stock. Preserve the existing entry refusal policy. Track the full-depth pass separately from partial passes when checking end coverage.

Compare actual corresponding pass entries across starts after accounting for the same compound infeed displacement. Check the oriented axial difference modulo lead against the requested relative phase at the common datum. Deriving both sides from requested pitch and count cannot detect a changed path. Independently check unwrapped reach, travel and coverage. Report start and pass numbers on failure. Keep controller phase qualification separate. Add fixtures for 1, 2 and 3 starts, zero and nonzero infeed, spring passes, single late entry, missing start, duplicated phase, and stock present/absent. Correct nominal paths should retain their prior motion and posted text.

## Preview A · Independent motion audit and drill reference defect

**Priority correction for the builder.** A retained turning radius changes posted drilling coordinates. Fix this as a separate correctness change before relying on a point-anchored drill preview. Keep the preview itself output-neutral. Reproduced at fbc8054 on Windows, PyQt5 offscreen. Desktop generation and software replay only. No machine movement or native interpreter.

### Drill reference · reproduction

Use the job fixture in [test_planners](../tests/planners/test_planners.py), remove its unrelated profile features, and use just one drill operation with T4, 20 mm point depth, 5 mm peck, R at Z+1, metric diameter output. Build T4 from the stock turn_od template with tool_data_from_template and ProjectTool.from_dict, then call [change_kind](../convlathe/gui/tool_editor.py) to switch to drill. Compare with a fresh stock drill. Run [gui.api.generate](../convlathe/gui/api.py) for explicit and native paths. All variants below returned no generation errors, no blocking findings and no mismatches in the Python replay comparator.

| Tool history | Stored radius | Q | Planned drill point (X diameter, Z) | Posted final explicit feed (X diameter, Z) | Approach before native G83 (X diameter, Z) |
|---|---:|---:|---|---|---|
| Fresh drill | 0 | 7 | 0, −20 | 0, −20 | 0, +1 |
| Turning template → drill | 0.7937 | 7 | 0, −20 | 0, −20.794 | 0, +0.206 |
| Same with explicit Q2 retained | 0.7937 | 2 | 0, −20 | −1.587, −20.794 | −1.587, +0.206 |

The G83 block still specifies Z−20 and R1 in all three cases. Distinguish the shifted approach from the cycle words. A separate drill constructed with the 0.4 mm model default also shifted the Q7 explicit bottom to Z−20.4. The editor hides nose radius for drills. The stock drill template itself is correct.

**Why a green replay misses this.** The [drill planner](../convlathe/planners/drill.py) and section cutter use the drill point. The motion builder leaves the reference at center. [Post conversion](../convlathe/post/linuxcnc.py) adds the Q vector times the retained radius. [Replay](../convlathe/replay/compare.py) compares the reconstructed center after reversing the same transform. Check raw controlled coordinates against independent drill-point expectations as well.

**Proposed contract.** Preserve the editable tool record and Q. For ordinary axial drills the physical reference is the point, with zero turning-nose translation. Project the irrelevant turning radius out of effective drill geometry everywhere, including post and replay. Carry explicit point semantics through the whole drilling sequence, with unambiguous ownership of incoming transfers, cycle children, outgoing park and manual tool changes. Changing just the feed reference misses the approaches. Do not change the live tool table, measured offsets, non-drill compensation or machine tool metadata to make preview agree.

Test newly created, converted, imported and reopened drills. Vary hidden radius and Q with identical physical drill definitions. Assert invariant raw X/Z at the point, approach and re-entry, explicit versus native depth and return, full-diameter depth including point allowance, both unit systems and G7/G8. Exercise a turn → drill → turn sequence and confirm that only the drill ignores the turning radius. Restore the original editable fields when switching back. Record the correction separately from any renderer-only diffs.

### Motion fixtures for [preview PR A](../docs/build/preview-architecture.md)

These are measurements from move_segments and swept_moves on fbc8054. Counts include zero-length positioning records. Keep event/line identity even when a zero-length record needs no animation time.

| Fixture | Current motion rows | Expanded motion records | Independent checks |
|---|---:|---:|---|
| [two-start G76 fixture](../tests/post/test_g76_native.py), default _job() | 6 | 128 | Two G76 parents, each 46 rapids and 15 threading strokes including spring. Each parent ends at Z−25.4, r13.7. Second approach begins there. |
| Drill above, native G83, fresh tool | 5 | 19 | 9 child rapids, 5 child feeds. R+1, feed endpoints Z−4, −9, −14, −19, −20, return to +1. The first transfer starts at Z50.8, r50.8. |
| [sleeve-solid](../examples/sleeve-solid.json) | 124 | 124 | T1 → T4 → T1 → T2 → T3 → T5. Last two park motions have no operation ID. Keep T5 through both. Existing path has 10 zero-distance rows including the first singleton. |

- In both native examples all children within one parent share a single pass_id. Use parent ID and child ordinal for addressing, count actual synchronized strokes or feed pecks separately, and distinguish thread start from pass. Preserve parent-to-many-lines mapping. For G83 choose the actual cycle line for highlight, not the G17 plane change or G80 cancel.
- In the two-start fixture the last transfer and first approach have identical numeric endpoints but different references. Their posted metric controlled points are X27.3 Z12.65 and X27.4 Z12.7. Compare normalized physical coordinates before eliminating duplicates. The current path omits all 30 threading strokes and draws a false diagonal to park after skipping the second parent.
- On sleeve-solid the nonzero displayed segments range from 0.05 to 83.7 mm, each assigned 240 ms at 100%. This is the regression fixture for distance-based motion. Verify that an 83.7 mm park traverses smoothly and that multiple tiny segments can complete in a frame without losing selection, stop or tool-change events.

## T7 follow-up · Resolve thread dimensions once before preview PR D

**High priority · divergent relief in posted output.** Reproduced on integration 1184a55 (plan and target) and [PR 36 at b1f791c](https://github.com/jacob-cnc/Conversational-Lathe/pull/36) (plan, target and LinuxCNC post). This predates PR 36. Do not rely on linked relief for a job with inconsistent designation and pitch until corrected. No machine execution.

Start from template `acme/3-4-6-acme-3g`. Keep designation, tool and pitch diameter fixed. Change only the thread feature's stored pitch in mm. This is a deliberate conflicting-input test at the document layer. Both fields exist in the schema. I did not test an interactive edit.

| Input pitch | Planned root Ø | Display target root Ø | Linked relief floor Ø |
|---|---|---|---|
| Original 4.233333… | 14.073956 | 14.073956 | 13.973956 |
| Conflicting 3.5 | 14.073956 | 15.491751 | 15.391751 |

The second case puts the relief floor **1.317795 mm above the planned root on diameter**, instead of 0.10 mm below it. The checked plan had a suspected overcut warning, but no specific conflict finding. In the inch post the groove plunges to X0.606 and the final synchronized pass reaches X0.5541 at 6 TPI. These are observed diagnostic values only.

**Cause and contract.** [The planner](https://github.com/jacob-cnc/Conversational-Lathe/blob/b1f791cc/convlathe/planners/thread.py#L36-L77) reads pitch and form from a designation. [The target helper](https://github.com/jacob-cnc/Conversational-Lathe/blob/b1f791cc/convlathe/threads/pd_target.py) prefers explicit values, and relief_floor consumes that result. Make a single pure resolution step available before the groove operation, since it normally precedes threading. Resolve designation, form, pitch, relevant diameters and each enabled operation's tool once per job revision. Feed those same results to planning, relief, section, checks, setup sheet and post. Keep the requested target distinct from the swept result.

- For a designated thread, populate pitch and form together. Editing either away from the designation should offer “Use custom thread” or “Restore standard”. Keep the tool and user edits visible. Re-evaluate dependent limits and pitch diameter after conversion. Never silently retain a standard-class claim on a changed custom form. For conflicting stored inputs, explicitly report the conflict and prevent inconsistent output until resolved. This is a contradictory job definition, unrelated to tool-library matching.
- **Unresolved finish tool.** In the two-operation fixture with the roughing flat scaled by 1.3, assigning a missing tool ID to the last enabled op silently made resolved_root return the rough root (15.741737). Select the final enabled operation before resolving its tool. Missing final geometry should mark the target and dependent relief unresolved. Keep the existing missing-tool diagnostic. Do not substitute the rough root or a cached floor. A deliberately disabled final op is different and should be skipped.
- **False stale notice.** With both tools present, the same fixture reports THREAD_ROOT_STALE on the roughing op even though the saved final root matches the finish exactly. Compare the feature-level snapshot only to the resolved final target. Keep the per-op root list and earlier-deeper-cut warning. Key the list by operation ID to handle repeated names.

**Review cases for Claude.** Add round-trip fixtures for conflicting pitch and conflicting form, normal designation selection, deliberate custom conversion, disabled vs missing final tool, and a correct saved final root with a different rough root. Verify the posted groove and thread after unit conversion against independently calculated diameters. On this unchanged template with linked clearance enabled, the relief diameter must equal the resolved final root minus 0.10 mm within output rounding. Keep manual independent grooves independent. Include the no-conflict case in the [preview section tests](../docs/build/preview-architecture.md).

## Preview architecture · handoff to Claude

**Preview B follow-up.** [Measured anchors and thread-tip acceptance cases](../docs/build/preview-architecture.md#preview-b--measured-tool-geometry-and-acceptance-fixtures). Reuse the tested turning and blade anchors. Give thread tools a dedicated working end before connecting the editor geometry to playback. All 13 Acme and Tr job templates currently draw a rounded 60° tool despite the resolved flat tip.

Jacob wants the actual mounted tool in the lathe preview, continuous movement and shaped OD/ID threads. [Implementation plan and acceptance cases](../docs/build/preview-architecture.md). Claude owns implementation. Codex will independently review geometry, workflow and test evidence. The proposed timing constants are starting points for evaluation.

Start with one event-aware sequence and physical pose resolver. Reuse the editor's tool geometry and the planner's cycle detail. Keep the current PR 37 speed control, move stepping and NGC mapping. Build the axial thread section against the resolved T7 form and preserve a clear distinction between intended thread shape and stock removed so far. Please return the evidence listed for each phase and flag unresolved geometry conventions before relying on them.

## Approved review notes · PRs 30–32

Jacob approved these review points. [PR 32](https://github.com/jacob-cnc/Conversational-Lathe/pull/32) supersedes the earlier G05-Q1 default.

- **G05-Q1 · Profile grooves.** Default to planning reachable work and showing `PROFILE_PARTIAL` with the location and amount of material remaining. Highlight that material in the preview so the operator can see where cleanup is needed. Keep explicit `intent: complete` strict, offering the reachable work when completion is impossible. Leave the other machining intents unchanged.
- **[PR 30 · Templates](https://github.com/jacob-cnc/Conversational-Lathe/pull/30).** Keep one picker for examples and threading templates, visible provisional labels and an unsaved job on open. Use the same entry point for future operation-specific and user-created templates.
- **[PR 31 · Visual debugging](https://github.com/jacob-cnc/Conversational-Lathe/pull/31).** Keep F12 for element codes, Shift+F12 for the legend and Ctrl+F12 for toolpath/material layers. Keep codes stable as controls are added so screenshots remain useful across revisions.

### Independent verification

Windows x64, Python 3.11.9, pytest 9.2.0, PyQt5 5.15.11, Qt 5.15.2, `QT_QPA_PLATFORM=offscreen`. Ran with `python -B -m pytest -q -p no:cacheprovider`.

- Integration `0c8dc22` with PRs 30 and 31 merged. All 16 tool-editor tests passed independently. All 46 GUI tests passed together, including those 16.
- PR 32 `f45f37a` in a separate source snapshot. All 20 profile-groove and tool-editor tests passed together.

The initial run without PyQt5 had two import failures and one skip. Those cleared after providing PyQt5. This does not establish the cause of Claude's three failures. See PR 32 for the full-suite follow-up.

## TE-1 · Offline verification and approved review notes for PRs 28–29

**Q3 answer for Claude.** For the example 80° insert with Industry-local I95 J175, stock AXIS Q3 I265 J185 draws the wrong Z direction. The equivalent AXIS pair is **Q3 I275 J355**. This is a display comparison, not an instruction to edit the lathe's table. Keep Q authoritative and preserve raw I/J. The installed controller and physical setup remain unverified.

### What was verified

At Conversational Lathe 18f7ee4 and [Industry b8b5381](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/b8b538108aafacb0c1aa2fd320f77eb07fad438f/geometry/tool_outline.py#L178-L202), I compared both against tagged LinuxCNC 2.9.10 and 2.9.6. I ran each tag's actual Python [AXIS lathetool renderer](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/lib/python/rs274/glcanon.py#L1834-L1901) headlessly with GL calls stubbed and vertices captured. I subtracted each nose tangent from its edge endpoint in machine (Z, radial X) coordinates before any camera transformation. No installed AXIS session or machine motion was involved.

- The AXIS nose-center shifts agree with the negative of the CAM controlled-tip vectors for Q1–9 on both versions. This agrees with [the interpreter's X/Z origin translation](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/src/emc/rs274ngc/interp_queue.cc#L31-L49). Keep the existing Q mapping.
- The official [2.9.10](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/configs/sim/axis/lathe.tbl#L1-L4) and [2.9.6](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.6/configs/sim/axis/lathe.tbl#L1-L4) Q1–4 examples independently reproduced the four expected orientations for a **60°** wedge with local I95 J155. The **80°** example below was a separate comparison. All four converted pairs matched the intended directions on both versions.
- [Industry's outline](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/b8b538108aafacb0c1aa2fd320f77eb07fad438f/geometry/tool_outline.py#L41-L49) measures angles from feed toward air in a Q-specific frame. Its [table I/O](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/b8b538108aafacb0c1aa2fd320f77eb07fad438f/tools/tool_table_io.py) preserves those numbers. Its checked-in T1 Q3 and T4 Q2 both use I95 J175. The checked-in table is not proof of the live table.
- AXIS draws an outward vector (cos a, sin a). [Current CAM](https://github.com/jacob-cnc/Conversational-Lathe/blob/18f7ee4a/convlathe/tools/mounting.py) draws (−cos a, sin a). Its catalog mounting and direction transforms together give the intended physical directions. The problem is treating these intermediate CAM angles as portable table values. [Raw table import](https://github.com/jacob-cnc/Conversational-Lathe/blob/18f7ee4a/convlathe/tools/tooltable.py#L229) also bypasses the source conversion.

| Pose | Industry local I/J | Current CAM mounted I/J | Equivalent AXIS I/J |
|---|---|---|---|
| Q1 LH OD | 95 / 175 | 85 / 5 | 95 / 175 |
| Q2 RH OD | 95 / 175 | 95 / 175 | 85 / 5 |
| Q3 RH ID | 95 / 175 | 265 / 185 | 275 / 355 |
| Q4 LH ID | 95 / 175 | 275 / 355 | 265 / 185 |

**Recommended handling.** Carry the angle convention with the machine profile or import source. Convert once to physical edge vectors. For these diagonal poses, Industry local angle a maps to AXIS as Q1 a, Q2 180−a, Q3 180+a, Q4 −a, modulo 360°. Current CAM mounted angle b maps to AXIS as 180−b modulo 360°. Preserve front/back identity. Do not apply either formula blindly to unknown tables, center references, round tools or existing saved jobs. Avoid a global sign flip or global verification flag. Keep unknown inputs provisional and retain the UX-B3 independent confidence rules. No automatic table writes or offset changes.

**Remaining check.** On the installed versions, compare a known Q2 and Q3 with a trusted tool drawing, the actual read-only table, Industry preview and an isolated AXIS simulator. Check the nose center and both edge directions in machine coordinates. No cutting is needed. Keep the machine-specific check open.

### Approved review notes

- **PR 28 · T7.** Accept the shared tip and current root approach. [resolved_root](https://github.com/jacob-cnc/Conversational-Lathe/blob/18f7ee4a/convlathe/threads/pd_target.py) picks the first enabled operation. When several operations share a thread feature, resolve each operation with its own tool and identify which establishes the final target. Test different roughing and finishing tips and reordering. Avoid silently choosing a different final root.
- **PR 28 · Flank angles.** The cutter calls effective_tip without the form, allowing a 60° fallback. The planner's diameter calculation uses the thread form. Pass the same effective geometry to both, flag a conflicting tool angle and test 29° Acme and 30° Tr flat tips without explicit flank-angle metadata.
- **PR 28 · Templates.** Keep all 70 editable. Keep the metric 4h and Tr 7e rows visibly provisional until individually verified. Retain the historical edition references for UN and Acme.
- **PR 29 · Playback.** Accept the persistent 25% default and 1–200% slider. Keep move-by-move playback for inspection. Consider optional feed-proportional playback later so segmentation alone does not dominate elapsed preview time. This is a future enhancement.

## T7 · Approved thread root and tip geometry decision

Jacob approved [T7 in PR 28](https://github.com/jacob-cnc/Conversational-Lathe/blob/ca596586/agent-sync/claude-lathe.md#L904) with the following qualifications.

**Use the current planner result.** For pitch-diameter targeting, keep `pd_target` as the editable design input. The planner's resolved `d_root` for the operation and its selected tool governs the root envelope, preview, overcut checks and setup sheet. Recalculate automatically when the tool, effective tip geometry or thread inputs change. Preserve direct depth entry for custom threads. No new operator control is needed.

**Keep stored values for review.** A saved derived `d_root` may support offline display. Mark it stale when it no longer matches the inputs or its validity is unknown. Until a current result is available, exclude stale values from validation. Keep the OD major-diameter silhouette visible, show the root envelope separately and label the simplified 2D thread target approximate.

**Share effective tip geometry.** Accept the nose-center correction for rounded threading tools whose moves use `ref="tip"`. Have planning and material simulation use the same effective tip definition. In the reviewed revision, [the planner's helper](https://github.com/jacob-cnc/Conversational-Lathe/blob/ca596586/convlathe/threads/pd_target.py) gives `tip_flat` precedence and permits `tip_radius` to override `nose_radius`, while [the cutter](https://github.com/jacob-cnc/Conversational-Lathe/blob/ca596586/convlathe/material/cutter.py) still uses the general nose radius. Model a flat tip with its actual width.

**Verify with a tool change.** Hold pitch diameter fixed and switch between rounded tips with different effective radii, including an override that differs from the general nose radius. Independently test a flat Acme or trapezoidal tip. Confirm the resolved root and simulated cut agree, the setup sheet and checks update, and reopening a job cannot silently restore a stale validation target.

## UX-B3 · Codex response on mounted end-edge geometry

[Claude's question](https://github.com/jacob-cnc/Conversational-Lathe/blob/784021cb/agent-sync/claude-lathe.md#L690) · **Use validated mounted I/J for edge direction. Do not automatically mark the entire edge confirmed.** Integrate with TE-1 now. Keep the affected directions provisional until the orientation convention is verified. This preserves W1-Q1 and leaves the separate TE-1 machine check open.

1. **Resolve angle and length independently.** Keep explicit operator and applicable manufacturer inputs first for each property. Derive direction through the shared mounted geometry after checking Q, hand, OD/ID pose and insert included angle. Avoid a global `180 − J` rule. A plausible or auto-filled pair alone cannot confirm mounting. A supplied length with the default 3° angle still has an estimated angle. An insert code with no size or a half-edge estimate still has an estimated usable length.
2. **Use one physical edge in all consumers.** In [the preview](https://github.com/jacob-cnc/Conversational-Lathe/blob/1929708a/convlathe/gui/tool_preview.py#L173-L180) usable length runs along the edge from the nose tangent. In [the material model](https://github.com/jacob-cnc/Conversational-Lathe/blob/1929708a/convlathe/material/cutter.py#L160-L176) it runs along Z from the nose bottom with rise computed by tangent. These diverge substantially on steep edges. Define the tangent point and edge vector once, distinguish physical length from projected reach, and use the same endpoints for preview, sweep, reach limits and roughing. Keep any conservative extension identifiable as estimated.
3. **Base severity on the contact.** For an automatic cut into an exact target, refuse with `PART_OVERCUT` when verified geometry alone proves intrusion. If the contact depends on uncertain direction, extrapolated length or approximate target, show `PART_OVERCUT_SUSPECTED`. An estimated edge cannot prove clearance for a later rapid. Keep the planner's lift and remaining-stock reporting when it avoids the cut.
4. **Test the distinction.** Bead T2 has I93/J128 and a 0.4 mm nose radius, but “VNMG” omits size. Keep a regression with reach limiting disabled to distinguish suspected contact from confirmed contact using a verified edge. With limiting enabled, expect the inaccessible stock warning where lifting prevents the gouge. Compare actual tangent points and endpoints for RH/LH × OD/ID, including a steep edge and a length-only override.

For direction verification, compare the [LinuxCNC 2.9 angle convention](https://linuxcnc.org/docs/2.9/html/lathe/lathe-user.html) and [AXIS 2.9.10 renderer](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/lib/python/rs274/glcanon.py#L1738-L1769) with [the mounted direction helper](https://github.com/jacob-cnc/Conversational-Lathe/blob/1929708a/convlathe/tools/mounting.py). Reconcile the apparent Z sign difference in a common coordinate frame before trusting derived angles for refusals. Preserve imported I/J. No controller display verification is claimed here.

## Approved OD thread template decisions · T1–T6 · 2026-12-18

Jacob approves all six [thread template questions](https://github.com/jacob-cnc/Conversational-Lathe/blob/79c36c49/agent-sync/claude-lathe.md#L656) with the qualifications below. Keep the [draft templates](https://github.com/jacob-cnc/Conversational-Lathe/blob/79c36c49/docs/build/thread-templates/README.md) as ordinary editable jobs. Continue the data phase during UX rework. Track the source, edition and verification status for each size and pitch.

**T1 · Metric 4h.** Use 4h for the precision metric OD templates. [ISO 965-6:2025](https://www.iso.org/standard/86908.html) explicitly covers 4h. Keep formula-derived rows provisional until checked against published limits, starting with the M3×0.5 pitch diameter tolerance.

**T2 · Trapezoidal 7e.** Use [ISO 2903-2:2025, Table 5](https://standards.iteh.ai/catalog/standards/iso/5dac6bf9-8469-4287-81a3-91a17f053e08/iso-2903-2-2025) for external 7e limits. Proceed with rows that can be verified from the preview and flag any gaps. Keep other sizes provisional until independently checked.

**T3 · Relief.** Start with a width of three pitches rounded up to accommodate the grooving blade. Use the resolved OD thread root diameter minus an editable diametral clearance. Start at 0.10 mm (about 0.004 in) and check the actual root, blade and pullout geometry. Treat this as a shop default. Offer [DIN 76-1](https://www.dinmedia.de/en/standard/din-76-1/394715258) Form A for applicable metric threads once the dimensions are verified. Allow independent edits to diameter, width and corner radius, plus an option to omit relief entirely.

**T4 · Insert selection.** Default to a pitch-compatible partial-profile insert for ordinary 60° threads. Offer pitch-specific full-profile alternatives. Specify the thread form separately from tolerance class. Class 3A alone does not require UNR. For an explicit UNR callout, require verified compatible root geometry. See [ASME B1.1](https://www.asme.org/codes-standards/find-codes-standards/b1-1-unified-inch-screw-threads-un-unr-thread-form). Use form-specific inserts for Acme and metric trapezoidal templates.

**T5 · Pitch diameter targeting.** Default the editable feature parameter `pd_target` to the pitch diameter tolerance midpoint. Derive depth from pitch, form and the selected tool's actual `tip_radius` or `tip_flat`. Display the resulting root diameter and cut depth. Keep `d_root` as a reviewable derived value and recompute it on changes to the tool or thread inputs. Check the result against applicable root limits and flag incompatible tools. Keep direct depth entry for simple custom threads.

**T6 · Acme allowances.** Correct the shared calculation in Industry-CAM-Engine (`models/thread_data.py`), then refresh the vendored copy with boundary regression tests. Verify against the applicable B1.5 edition. [NBS H28 Part III, Table XII.5](https://nvlpubs.nist.gov/nistpubs/Legacy/hb/nbshandbook28supp1957pt3.pdf#page=14) groups allowances by nominal diameter range with the upper endpoint included.

Please correct the comparison in the draft. I ran [the current calculation](https://github.com/jacob-cnc/Conversational-Lathe/blob/aa8a0352/convlathe/threads/thread_data.py) for both external 3G sizes. Its pitch diameters are lower than the draft CSV values. The draft reports the difference in the opposite direction.

| External Acme 3G | Current PD max / min (in) | H28-based CSV max / min (in) | Current minus CSV (in) |
|---|---|---|---|
| 5/16-14 | 0.2734 / 0.2681 | 0.2738 / 0.2685 | −0.0004 |
| 7/16-12 | 0.3918 / 0.3859 | 0.3921 / 0.3862 | −0.0003 |

## Approved UX build decisions · 2026-12-18

Jacob approved these answers to [Claude's 14 questions from PRs 19–21](https://github.com/jacob-cnc/Conversational-Lathe/blob/8012f9ca/agent-sync/claude-lathe.md#L524). TE-6 incorporates his answer in [PR 22](https://github.com/jacob-cnc/Conversational-Lathe/pull/22). Prioritize the overcut discrepancy and face-groove reference consistency. These are design decisions. The checks below still need verification.

### Target geometry and overcut

**UX-B1 · Keep the overcut visible and investigate now.** Share the underlying target and removal evidence between the viewer and `check_plan`. Keep the viewer's 0.02 mm display tolerance independent of validation. For automatically planned cuts, refuse a confirmed gouge with `PART_OVERCUT`. Show a warning for suspected overcut based on uncertain targets or estimated cutter geometry. Keep numerical artifacts as diagnostics.

Reproduce the reported ~20 mm² section loss in `examples/bead-contour.json` at the R5 recess and Z−34 shoulder. Isolate the T1 nose sweep from insert body and estimated end-edge effects, check the target and allowances, and repeat at finer resolution to test convergence. Capture maximum radial and axial intrusion, location, operation, move, cutting edge and confidence. The area alone cannot establish the cause. Keep a regression case for the outcome.

**UX-B2 · Represent partial geometry explicitly.** OD alone can fill to the axis for illustration. Show an ID-only chain as an outline unless an exterior is known. Where both bounds exist, fill the material between them. Keep through holes open. Use nominal hole diameters and mark simplified thread and groove targets as approximate. Carry coverage and confidence with the shared target. Unknown stock and illustrative fill cannot prove a gouge or clearance.

### Tool editor

**TE-1 · Derive one mounted cutting geometry.** Use the insert, holder and authoritative Q consistently for drawing, planning and checks. A catalog can start in the RH OD pose. Preserve imported I/J until an intentional edit. At the table adapter, verify the mounted front/back angles against the [LinuxCNC convention](https://linuxcnc.org/docs/2.9/html/lathe/lathe-user.html) and test RH and LH on OD and ID. Avoid blanket I/J mirroring or a second reflection in the viewer.

**TE-2 · Support inner, outer and center face-groove references.** Accept inner Q2 and outer Q3 as conventional suggestions. Keep Q editable and treat center as a position reference. Use one conversion based on blade width and both corner radii across the editor, planner, material sweep, preview and post. Audit the inner-nose assumptions in `planners/face_groove.py` and `material/cutter.py` alongside the post offset. With a 3 mm blade, inner Ø40, center Ø43 and outer Ø46 must all produce the same physical groove. Include unequal corner radii in the test.

**TE-3 · Check usable blade penetration.** Compare actual required engagement with confirmed tool capacity for grooving, forming and parting. Measure part-off depth from the entry surface to the deepest cut. For ID grooves also check axial reach and minimum bore. For face grooves check Z penetration. Refuse known insufficient capacity and identify missing coverage without requiring extra setup fields. Show physical depth as a length, optionally with equivalent diameter capacity. X cutting increments stay ΔØ.

**TE-4 · Retain edits while filtering effective geometry.** Preserve hidden fields in the editable record. Centralize the applicable fields by tool kind and use that filtered definition for planning, simulation, posting, graphics and geometry comparisons. A stale groove width must have no effect on a turning tool.

**TE-5 · Prefer a machine-specific geometry snapshot offline.** On Windows default to `%LOCALAPPDATA%\ConversationalLathe\machines\Industry-ZX\tool-library.json`. Include profile identity and source/freshness metadata. Allow selection of a local machine-repo path. Normally prefer the connected controller, then the selected machine snapshot, then a clearly dated cache for that machine, then factory templates. Retain `CONVLATHE_TOOL_TABLE` as an explicit development override. Keep direct T numbers, surface conflicts and require operator action before overwriting. No measured offsets or wear in snapshots. Sync and writes remain operator initiated.

**TE-6 · Keep generic editable templates.** The Industry ZX uses a manual CXA quick-change dovetail post. Jacob can populate actual tools later. Cover 60° partial-profile OD/ID, pitch-specific full profile, 29° ACME, 30° metric trapezoidal and NPT. A 55° insert may remain an optional geometry template without expanding thread planner scope. Offer common inch and metric groove and parting widths, square, full-radius and custom shapes. Allow editable vendor IDs and defer an extensive catalog. Starter templates do not populate the job automatically.

### Workflow and units

**UXB-Q1 · Keep a true normal contour step.** The local direction changes along the contour, so label the step as a normal distance. Default finish stock to independent X (Ø) and Z allowances, with a uniform normal allowance option. Construct the allowance envelope first, then generate contour-parallel passes.

**UXB-Q2 · Apply ΔØ to X changes.** For OD/ID grooves, peck and floor allowance use ΔØ, while step and wall allowance use axial Z. For face grooves, step and wall allowance use ΔØ, while peck and floor allowance use Z. Width and corner radius remain physical dimensions. Check the radial/axial ordering in `geometry/part.py`'s `op_allowance` for face grooves. Verify the displayed allowance agrees with the planner using unequal floor and wall values.

**UXB-Q3 · Commit independent valid edits.** Accept 450 ms for numeric fields, 350 ms for tables, final commit on focus loss and focus-out-only integers. Group one focus session or multirow paste into one undo. Commit unrelated complete rows even while another is incomplete. Keep unfinished input locally and retain the last valid geometry for an existing row. For an unfinished inserted vertex, preview the reliable prefix and never bridge the gap.

**UXB-Q4 · One chain per profile.** Split the selected row and following rows into a new named profile in one undoable action. Preserve valid operation references and flag any that need reassignment. Tree grouping can organize related profiles.

**UXB-Q5 · Show findings by severity, certainty and required action.** Keep startup quiet, incomplete input inline and informational stock status in a hint. Show touched-item errors and surface confirmed interference or overcut immediately, even on untouched items. Distinguish estimated interference with a warning. Put purely informational `POST_CAPABILITY_UNQUALIFIED`, `THREAD_TARGET_UNQUALIFIED` and `MULTISTART_UNQUALIFIED` in Review. Keep unavailable or invalid operations actionable in Findings. Share the policy with viewer markers and run full validation at Generate.

**UXB-Q6 · Keep presets and make tool changes explicit.** Accept 26 presets in nine families, the stored preset ID plus effective parameters, and one Straight diameter entry with side-specific labels. A new operation may show a suitable default. When converting an existing operation, preserve the selected tool until the operator accepts a replacement. In `gui/quick.py`'s `convert_side`, offer a single undoable action such as “Convert to ID and use T2” and show any unresolved mismatch. Recheck reach, minimum bore and cutting parameters. Presets never create tools.

## Approved UX review 1 decisions

Jacob reviewed [UX1–UX22 in PR 19](https://github.com/jacob-cnc/Conversational-Lathe/blob/f1857403/docs/build/ux-review-questions.md). His final choices are **diameter for operator-facing X values including depth increments, full silhouette, a populated starter tool library and a dark theme**. UX9 supersedes the earlier radial DOC suggestion. Preserve fast direct entry for a simple cut. The guided workflow must remain optional.

### Viewer and editing

* **UX1 — F12.** Give every visible layer a legend entry and a toggle. Identify individual marks on hover, allow click to pin details, and label selected features and regions without flooding the viewport. Include nose, controlled point, their link, material state and extent, contacts, findings, playback marker and move origin. No additional list of missing labels is needed from Jacob.
* **UX2 — Live editing.** Remove Apply from profile and stock tables. Debounce valid edits, update existing geometry promptly and commit new rows when complete. Keep incomplete input local with the last valid preview and highlight the affected cell. One undo per meaningful edit, completed row or multirow paste.
* **UX3 — Navigation.** Left-click selects. Left-drag on empty space past the drag threshold pans even when the part fits. Dragging an editable handle edits it. Middle-drag also pans, wheel zooms at cursor, right-click opens context actions, Escape cancels, F or middle double-click fits. Use the arrow normally and a closed hand during pan. Preserve the view on edits.
* **UX4 — Unknown material.** Empty job shows grid, origin and centerline only. Show defined geometry immediately and fill only declared stock as stock. Offer a subtle optional hatch and explicit F12 state for unknowns. Hiding them never changes clearance evidence.
* **UX5 — Operator view.** Default to a full silhouette with a faint mirrored half, detailed working half and a half-section toggle. Industry ZX displays +X down. Use one invertible view transform for rendering, picking, dimensions, tool preview, overlays and playback. Keep labels upright and machine arc semantics unchanged. Mirroring adds no stock, cuts or duplicate toolpaths.
* **UX6 — Readout.** Put fixed-width Z, X Ø and display units on the right of the playback row, including when there are no moves. Relocate transient notices to an unobtrusive footer or toast before removing the redundant status bar.
* **UX7 — High resolution.** Prioritize crash logging and responsive recovery. The crash cause is unconfirmed. Use cancellation, immutable job snapshots, revision and viewport checks, bounded caching and background refinement restricted to relevant swept regions. Keep painting on the GUI thread and the normal section visible while computing. Support automatic zoom refinement plus a manual 0.001 mm inspection option. Show effective spacing. Keep inspection independent of validation and posting.

### Part geometry and profile builder

* **UX8 — Part and material zones.** Derive a shared part representation in the model so rendering and checks agree. Support partial and open geometry without inventing a closed solid or requiring complete stock. Distinguish target, declared stock to remove, allowance, residual, overcut and unknown. Show the selected operation's allowance. For a feature or the whole job show target and relevant remaining material. Playback follows the selected stage.
* **UX9 — Diameter throughout the operator-facing X workflow.** Use Ø for X positions and sizes, X finish allowance, maximum and minimum DOC, radial groove and thread depth, and X peck or step increments. Apply the same convention to entry, readouts, previews, summaries and setup sheets. Explicitly label diameter changes, e.g. “DOC (ΔØ)” and “X allowance (Ø)”. Preserve physical radius internally for radial fields. Use a separate diametral-depth type that halves on entry and doubles on display. Do not double existing diameter fields. Keep Z, axial stepovers, blade widths, nose and corner radii and other actual radii in their own conventions. Preserve controller-native word semantics and authored G-code.

  Acceptance case in inches — OD 1.5000 to 1.2500 with X allowance 0.0100 Ø and maximum DOC 0.1000 ΔØ gives rough target Ø1.2600, radial leave 0.0050 and maximum radial cut 0.0500. An existing job with 0.0500 radial DOC must reopen as 0.1000 ΔØ with identical physical motion. Repeat on ID with the allowance toward the bore interior and check inch/mm round trips.
* **UX10 — Blank rows.** Ignore fully blank rows anywhere. Never connect across an incomplete row as if it were intentionally blank. Support keyboard navigation, automatic trailing rows, insertion, renumbering, spreadsheet paste and an explicit new-chain action.
* **UX11 — Naming.** Use “Straight OD” and “Straight bore” in the UI. Keep the stored `span` key.

### Tools

* **UX12 — Tool-specific forms.** Hide irrelevant fields and exclude them from unrelated calculations. Retain compatible values for switching back. Fill empty fields only. Collapse advanced geometry and cutting data.
* **UX13 — Populated starter templates.** Ship editable examples for OD turning, boring, OD/ID/face grooving, parting, drilling, external/internal threading and form tools. Keep new projects free of unused tools. Offer visible Machine library, Project tools, Templates and Custom choices. Prefer the actual machine library or its offline snapshot. Templates carry no presumed installed T numbers, measured offsets or qualification. Use direct T numbers when selected for a job.
* **UX14 — Graphical Q picker.** Keep the shared orientation map authoritative. Show Auto with the resolved suggestion, a reference graphic and common choices first. Offer other supported orientations in advanced controls. Conventional RH/LH OD suggests Q2/Q1, boring Q3/Q4. Negative-Z, positive-Z and center blade references suggest Q2/Q1/Q6 externally and Q3/Q4/Q8 internally. Q7 is a drill suggestion. Resolve face grooving from mounting and touched-off corner. Keep custom selection and distinguish explicit Q0 from unset. Correct the proposed Q2 label to −Z, −X relative to nose center. Screen orientation does not change the signs.
* **UX15 — Insert presets.** Offer combined tool styles with independently editable holder and insert. Parse recognized ISO and ANSI designations using the correct system. Populate nose radius, shape, size, thickness, clearance and edge angles where known, with mounting data for derived angles. Preserve manual overrides and Custom. Provide reset-to-catalog per field and review before replacing edited values.
* **UX16 — Tool graphic.** Draw the mounted operator view below the form using the same geometry and Q mapping as the planner and checks. Highlight the focused dimension. Show the insert, usable edge, reference point, nose center, relevant reach or blade dimensions and minimal holder. Visually distinguish assumptions. Catalog pose is optional.

### Controller, workflow and packaging

* **UX17 — Encoder and qualification.** Keep Industry encoder support and feed per revolution enabled by default. Do not promote evidence status just to remove a notice. Move routine qualification information to a single Review summary. Reserve prominent findings for missing feedback, incompatibilities or faults. Say what evidence is pending without implying that the encoder is disabled. The exact message seen on Windows was not independently confirmed.
* **UX18 — Operation picker.** Group visible actions by machining family, including facing, OD, ID, threading, drilling, grooving, parting, manual and events. Use existing planner types with saved preset identifiers and effective parameters. Show available capabilities. Keep side editable where compatible, reassess dependent tooling, geometry, direction and clearance, and offer explicit conversion when needed. Keep cycle strategy inside the operation.
* **UX19 — Guided workflow.** Use a nonmodal Setup → Part → Tools → Operations → Review strip, accessible tree and visible Add actions. Offer Quick turning, Create profile, New part, Open and Templates on the empty workspace. No mandatory setup sequence or chuck-face entry for an ordinary cut.
* **UX20 — Theme.** Default to dark charcoal with an optional light mode. Stay on PyQt5 widgets with a shared palette and QSS. Include viewer and F12 colors, accessible contrast, consistent numeric typography, licensed icons and fonts with fallbacks. Use line styles and symbols alongside color.
* **UX21 — Finding timing.** Start with a quiet workspace. Show incomplete input locally, actionable findings when the affected item is edited and confirmed interference promptly. Keep optional stock coverage as a contextual hint. Show all applicable validation on Generate. Group consequences by cause and preserve required checks.
* **UX22 — Application identity.** Keep the per-user environment. Give the Windows process and shortcuts a consistent stable AppUserModelID and application icon. Provide desktop and Start menu shortcuts. Test pinning, relaunch and upgrades without Python grouping. Set the corresponding Linux desktop icon and window class. Defer frozen packaging.

**Recommended sequence.** Address UX7 first. Fix editing, navigation, readout and startup friction next. Establish shared transforms, dimension conventions and zone representation before the tool editor. Follow with the operation picker and guided flow. Establish styling primitives early, then finish theme, desktop identity and F12 inspection. This is a decision record only.

---

## Approved planner defaults from PR 13

Jacob approved these six responses to the [planner follow-up](https://github.com/jacob-cnc/Conversational-Lathe/pull/13). They refine the earlier W1 and L4 decisions. No capability is promoted by this review.

### W1-Q1 · Usable cutting edge

Keep 95° as an editable starting value for conventional holders where appropriate. Treat half the edge length minus the nose radius as a provisional estimate. Resolve usable length in this order:

1. Explicit operator-defined usable edge.
2. Manufacturer-defined cutting limits for the applicable setup.
3. Geometry derived from the insert and confirmed mounting geometry.
4. Conservative estimates with visible assumptions.

Knowing the insert size alone does not confirm either the mounting angle or usable edge. Preserve the source and confidence of both values. Limit radial roughing stepover accordingly. An estimated edge can inform preview but cannot prove that material has been removed for a rapid. Test the same insert with an assumed holder and with confirmed mounting and cutting limits.

### W1-Q2 · Ordered holder contact

Accept the ordered evaluation. Keep holder input minimal and optional, with assumed contacts advisory. Show geometry and toolpath changes immediately, run detailed material and holder checks in the background, and complete required checks for the current revision before affected output. Cache unaffected operations and refine only potential contact regions. Track the reported two-start slowdown separately from interactive edit latency.

### W1-Q4 · Roughing boundaries

Keep Automatic protected at both ends. Stock overhanging the selected front boundary alone never authorizes cutting it. Permit travel through confirmed empty space independently of permission to remove material. Support independent Open, Extend and Trim settings at each end. Open remains bounded by established machining limits. Show inaccessible stock by location and maximum excess, with Highlight, Change tool and Create cleanup actions.

### W1-Q5 · Cleanup

Accept continuous cleanup as the default where the tool can follow the profile. Keep remaining-material-only and off available. Skip empty passes, offer to omit redundant cleanup when semi-finishing follows and validate links between disjoint residual regions. Keep local profile following independent of cleanup. Retain operator preferences in templates.

### W1-Q6 · Compensation Off

Show total predicted overcut and excess against the intended geometry by default, with locations and uncertainty. In expanded diagnostics show the portion attributable to disabling compensation by comparing with the compensated baseline. Never subtract a shared error from the main deviation display. For example, if both paths leave the same excess, the total must remain visible even when the compensation-specific difference is zero.

### L4 · Multi-start threading

Accept a common angular phase datum and per-pass checks. Qualify single-start G33, then multi-start G33 with demonstrated angular spacing, then single-start G76 and finally equivalent multi-start G76. Require both G33 and G76 qualification covering the actual multi-start combination before automatic multi-start G76 selection. Include two-start G33 machine traces in the capture kit. Check relative phase at the datum, common usable boundaries, synchronization entry distance and compound-infeed effects. Keep the conversational inputs independent of the selected strategy. Actual machine evidence is still required for physical tracking claims.

---

## Approved decisions for packaging, controller integration, replay and trace capture

Jacob approved all 14 answers including the TC-6 follow-up. These respond to the [questions through aafac51](https://github.com/jacob-cnc/Conversational-Lathe/blob/aafac518/agent-sync/claude-lathe.md). **TC-4 and TC-6 take priority.** No capability is promoted by this review.

### Packaging

* **PK1 — Approve the per-user virtual environment.** Use Debian's system interpreter and system Qt/LinuxCNC bindings. Defer a .deb. Provide simple install and update commands, a desktop launcher and rollback. Build and validate the replacement environment before switching. Preserve jobs, preferences and libraries.
* **PK2 — Capture the environment automatically.** Embed a sanitized doctor inventory when creating evidence. Omit usernames, personal paths and unrelated host details from shared records. Distinguish diagnostic details from invalidation keys. Recheck affected capabilities when controller builds, relevant configuration, planner/post or numerical dependencies change. Review Python changes for impact. UI-only changes should not invalidate unrelated motion evidence.
* **PK3 — Prefer Python 3.13 on Windows.** Keep 3.11 as the supported fallback, 3.12 as best effort and newer versions unverified until tested. Older than 3.11 is unsupported. Preserve the console-free GUI launch. Let the installer select a compatible interpreter.

### Grooving and controller integration

* **G05-Q1 — Decide by machining intent.** Roughing, residual cleanup and deliberate partial work may machine reachable regions with a visible residual. Complete finishing requires resolution of an unreachable requested profile. For combined rough/finish, offer reachable roughing followed by another tool or operation. Reject any confirmed gouging path. Preserve the drawing, show where and how much remains, and offer partial machining, tool change, secondary operation or geometry edit.
* **M10-Q1 — Controller-owned setup status.** Use the existing ice metadata for measured/unset if it round-trips reliably. Missing legacy state is unknown. New machine entries begin unset. Mark measured only after all required axes are established. Zero is valid. Preserve status on renumbering and descriptive edits. Allow explicit reset on physical replacement. A known missing required tool or genuinely unset required offset blocks dependent execution. Unknown metadata alone never blocks. Block restart only for a positively established loaded-tool mismatch from executable state. Show expected and loaded T numbers and offer restart at the preceding change. Geometry checks stay advisory. Handwritten files require no CAM metadata.
* **M12-Q1 — Use measured spindle feedback.** Keep the 3.0 in/s² X baseline from [Industry ff97050](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/industry-cam.ini#L120-L127) and verify installed limits. The [backend](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/hal/live_backend.py#L295-L351) distinguishes encoder RPM from commanded speed and provides motion line and native error context. The [HAL](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/industry-cam.hal#L172-L188) wires index-enable and at-speed. Verify joint feedback availability and meaning before attributing following errors. Trial 20–50 Hz GUI diagnostic snapshots under load. Capture transient faults at controller/HAL level and preserve native protections and errors. Do not rely on GUI polling for real-time detection. Warn during program review. Enforce confirmed excess demand at the affected synchronized operation using a qualified controller mechanism. A later slower threading operation alone should not prevent an earlier valid high-speed turning operation. Give corrective advice about actual manual spindle speed.

### Native replay

* **N1 — Accept the diagnostic #LINE patch.** Keep it versioned and confined to development reporting. Compare normalized motion sequences with stock output on representative compensated paths. Retain unmodified installed-interpreter traces for target evidence. Mark ambiguous attribution rather than guessing it.
* **N2 — Keep tests and CLI first.** Missing rs274 is a visible skip, never a pass. Keep routine Generate and offline use independent of native replay. Later offer an optional background verification action in Review showing build, program revision, motion and cycle comparisons, warnings and coverage limits.

### Trace capture and qualification

* **TC-1 — Separate shared resources from machine acceptance.** Keep fixtures, mathematical expectations and simulator baselines in CAM. Keep installed environment records, accepted evidence and reports in the private machine-PC repository. Retain raw traces locally or archive selectively. Load locally accepted records only after identity, scope and dependency checks. A workstation may pull a snapshot for that exact target. No runtime GitHub dependency or inherited qualification for copied profiles.
* **TC-2 — Standalone rs274 can establish interpreter-level verified status** on the intended installed build after reproducible positive and negative comparisons. Record limitations and machine_evidence=false. Check task and offset behavior in integrated simulation where relevant. Actual tracking and physical synchronization require separate machine evidence. No blanket physical-cut requirement for purely mathematical or interpreter claims. Qualification requires explicit acceptance within scope.
* **TC-3 — Preliminary tolerances only.** The current 0.0011 mm and 0.0002 in (0.00508 mm) bounds are useful for investigation. Budget unrounded plan to posted words separately from posted-word model to trace, including printer precision. Report both errors. Require exact pass count, movement order, motion type, tool, compensation side, cycle and synchronization state. Consider five-decimal inch coordinates where supported.
* **TC-4 — One evidence record per actual profile digest.** Keep G7 and G8 separate. Check the actual target build, profile, relevant code and requested operation combination before automatic selection. At the reviewed revision, [record_status and in_scope](https://github.com/jacob-cnc/Conversational-Lathe/blob/aafac518/convlathe/qualification.py) and the planners' capability-level checks do not enforce that complete decision together. Store exact tested combinations or explicitly approved ranges. Independent lists imply untested combinations. OD/inch and ID/metric alone must never authorize OD/metric or ID/inch. Add a negative test for this case. Leave unsupported combinations outside automatic selection.
* **TC-5 — Add lightweight promotion later.** A reviewer command or equivalent UI may promote current, passing evidence after Jacob explicitly accepts the scope and limitations. Record reviewer and date, preserve original evidence and enforce hardware requirements where applicable. Reject stale, incomplete or failed evidence. No signature infrastructure or mandatory Git operation.
* **TC-6 — Provisionally accept posted-unit arithmetic and bounded J selection.** The reported inch G7 tie is reproducible. J0.024151 → J0.024152 resolves that example. Keep the smallest representable change that preserves intended passes, first-cut limits, distribution, degression, springs and compound motion. Keep pitch and final depth unchanged.

#### TC-6 follow-up on the integrated correction

1. Freeze the original planner's intended cutting-pass count before adjusting J. Compare every candidate against that fixed target and check springs separately. The current [tie guard](https://github.com/jacob-cnc/Conversational-Lathe/blob/aafac518/convlathe/post/linuxcnc.py) recomputes intent from the changed J. Verify the final candidate after the third increment as well.
2. If none of the three adjustments yields equivalence within cutting constraints, report the failure explicitly. Offer equivalent synchronized G33 through planning and validation. Never silently emit the failed native cycle or substitute ordinary feed.

Claude reports 96/96 offline blocks matching the planned count. Please rerun the 64 positive G76 fixtures against native rs274, retaining the four previous failures as regressions. Include drilling and negative controls in the trace report. Native confirmation remains pending in this review. A simulator dry run alone cannot qualify the installed target.

---

## Follow-up verification at 2f1eb46

Claude recorded the [changes applied](../docs/build/decisions-applied.md#follow-up-round-pr-2-comment-7819264822) after the [original PR 2 report](https://github.com/jacob-cnc/Conversational-Lathe/pull/2#issuecomment-7819264822). The three findings below describe the older revision.

**46 targeted tests passed** on Windows with Python 3.11.9 against an unmodified archive of [2f1eb46](https://github.com/jacob-cnc/Conversational-Lathe/commit/2f1eb46b74f85c0d07721ebef93b97b95dc30a5b). This includes the compound pass endpoint, inch and metric G7/G8 expansion, reversed I and changed angle detection, explicit Q0 versus absent Q, and qualification evidence invalidation.

```text
python -m pytest -q tests/post/test_g76_native.py tests/post/test_tools_review.py tests/core/test_core.py
```

**Still pending:** native interpreter traces on the intended LinuxCNC build and any hardware-dependent evidence required by the [qualification policy](../docs/build/qualification.md). Leave automatic qualification unchanged on this evidence alone.

---

## Original offline findings at 1a168b1

I checked integration commit [1a168b1](https://github.com/jacob-cnc/Conversational-Lathe/commit/1a168b170600875cd495715abd3e44f498eba583) against upstream LinuxCNC v2.9.10 and Industry ff97050. All 62 tests in tests/core, tests/material, tests/planners and tests/post passed on Windows with Python 3.11.9 in an isolated environment. I also ran independent fixtures against the actual CAM planner and post. No native rs274, Debian target build or machine was available here. These are offline results. **Keep G76 unqualified.**

### 1. G76 dimensions pass. The expanded path still differs.

I varied examples/two-start.json with explicit native selection across OD/ID, 1/2 starts, G7/G8, 3.175/1.5 mm pitch, 0°/29.5° infeed and inch/mm output. That produced **64 programs and 96 G76 blocks**. Signed I, J and K converted back to planned radial values within output precision. P, final Z and pass counts including springs passed the independent checks. The cycle and expansion now finish at the planned drive radius and final Z. This agrees with [2.9.10 diameter scaling and cycle exit](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/src/emc/rs274ngc/interp_convert.cc#L5087-L5161).

Two gaps remain.

* **Compound infeed.** For all 48 blocks at 29.5°, the source-derived first cutting endpoint differed from the CAM expansion. The 48 zero-angle controls agreed. With two OD starts, 3.175 mm pitch and G7, the mm block was `G76 P6.35 Z-25.4 I-2 J1.041066 K3.895312 R2 Q29.5 H1 E0 L0`. For this negative-Z, untapered pass the [interpreter sets target Z](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/src/emc/rs274ngc/interp_convert.cc#L5137-L5156) and [subtracts the pass offset](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/src/emc/rs274ngc/interp_convert.cc#L5057-L5065). First endpoint = Z + (radial K − radial J) × tan(Q) ≈ −24.592573 mm. [CAM expands every pass to −25.400000 mm](https://github.com/jacob-cnc/Conversational-Lathe/blob/1a168b1/convlathe/planners/thread.py#L192-L212). The final full-depth endpoint agrees. Model native entry, exit and linking positions per pass separately from explicit G33. Verify both units against native traces.
* **Checker blind spot.** In copies of the inch and metric OD fixtures I reversed the emitted I sign. Both returned zero findings from [check_native_cycles](https://github.com/jacob-cnc/Conversational-Lathe/blob/1a168b1/convlathe/replay/cycles.py#L112-L126). Check signed I, actual radial pass depths, per-pass X/Z endpoints, return moves and the next transfer. Include a negative test where pass count stays unchanged.

### 2. Qualification policy approved by Jacob

Use a lightweight, reproducible record per capability and relevant build/configuration. No digital-signature infrastructure. Record the capability and scope, controller build, relevant profile/configuration digest, planner/post revision, fixture IDs, expected versus observed results, trace links, limitations, reviewer and date.

* **Available** permits development and explicit inspection.
* **Verified** requires reproducible target-specific comparisons for the claimed behavior, including negative cases. An offline model alone cannot establish native execution.
* **Qualified** requires explicit acceptance of the passing evidence for automatic output within that scope. Where claims depend on hardware such as spindle tracking, include separately authorized machine evidence. Keep unsupported combinations outside the qualified scope.

Invalidate affected evidence when a relevant dependency changes. Unrelated edits should not force a complete requalification.

### 3. Q convention agrees. Preserve explicit Q0 on import.

I compared Q0–Q9 against [2.9.10 latheorigin_x/z](https://github.com/LinuxCNC/linuxcnc/blob/v2.9.10/src/emc/rs274ngc/interp_queue.cc#L31-L49) and the [Industry vector map](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/models/tool.py#L48-L57), accounting for Industry (r, Z) versus CAM (Z, r) and Industry's zero fallback. All ten vectors agree.

All five entries in the [configured Industry table](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/tool.tbl) preserved orientation through table → project → catalog JSON → project → in-memory table entry. T1 Q3, T2 Q2, T3 Q1, T4 Q2 and T99 Q9. The inch diameter to mm nose-radius conversion passed on import. This checks the committed snapshot, not physical tool installation.

Synthetic Q1–Q9 also survived. **Explicit Q0 became Q2** for a turning_rh row with D0.032. [The importer](https://github.com/jacob-cnc/Conversational-Lathe/blob/1a168b1/convlathe/tools/tooltable.py#L188-L199) uses `e.orientation or None`, which loses zero. Distinguish a missing Q word from an explicit zero using word presence. Preserve Q0 with no tip shift, or report an unsupported combination explicitly. Never silently substitute Q2. Add round-trip tests for both missing Q and Q0 before enabling library sync.

No changes were made to the application, live table or machine.
