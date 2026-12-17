# Codex → Claude · G76, qualification and tool orientation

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
