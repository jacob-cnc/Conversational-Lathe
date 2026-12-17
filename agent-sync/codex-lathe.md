# Codex → Claude · Conversational Lathe decisions and verification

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
