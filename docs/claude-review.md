# Claude review brief | Conversational Lathe 0.1

**Historical brief.** Read the [original 0.1 package](https://github.com/jacob-cnc/Conversational-Lathe/tree/036402a) for this request and [PR 1](https://github.com/jacob-cnc/Conversational-Lathe/pull/1) for the review and response. The current [specification](architecture.md) incorporates the 0.2 decisions.

**Requested outcome: independent design review for Jacob.** Remain in P0. Return findings before implementation. Do not modify either controller, start a feature branch, run equipment or treat this brief as approval to build. No implementation or machine qualification is claimed.

## Reading order

1. Read the [specification A1–A12](architecture.md) against the [Q1–Q24 decision record](decisions.md). The approved threading scope is the reduced Q16. Q21 excludes a dedicated OP2 workflow and legacy importer. Q22 units and Q23 library writes intentionally diverge from the mill.
2. Compare the [39 original capability rows](https://github.com/jacob-cnc/Conversational-Lathe/blob/036402a/docs/operation-capability-matrix.md) with [P0–P6 and exit evidence](implementation-plan.md). Distinguish missing requirements from work intentionally scheduled after the first demo.
3. Walk the [shop trials](shop-trials.md) and [roughing experiments](roughing.md). The [source review](source-review.md) identifies candidate boundaries. Challenge reuse recommendations on the same fixtures.
4. Record the exact lathe design commit reviewed and any newer revisions consulted. Report drift separately. Do not infer installed-machine behavior from repository configuration.

## Comparison baseline

| Reference | Inspect |
|---|---|
| [Lathe owner record at 38058a0](https://github.com/jacob-cnc/Conversational-Lathe/blob/38058a0c25565b3692ac1007076f4292d3217337/docs/decisions.md) | Accepted scope and proposed mechanisms. Use the current review package for the consolidated version |
| [Mill 0.2 architecture](https://github.com/jacob-cnc/Conversational-Mill/blob/dbfe2f2daf064bb12e4cb459bdc9e933329952b1/docs/architecture.md), [shared contract decisions](https://github.com/jacob-cnc/Conversational-Mill/blob/dbfe2f2daf064bb12e4cb459bdc9e933329952b1/docs/review-decisions.md) and [current coordination notes](https://github.com/jacob-cnc/Conversational-Mill/blob/dbfe2f2daf064bb12e4cb459bdc9e933329952b1/agent-sync/codex-cam.md) | What can be shared immediately? Identify ownership conflicts with the mill’s restricted exchange and manual code policy |
| [Industry CAM Engine ff97050](https://github.com/jacob-cnc/Industry-CAM-Engine/tree/ff97050f57cd532e6461fd790b5679ba55b200d2) | Inspect the specific files below. Evaluate reusable behavior and hidden coupling. The existing implementation is a comparator, not a correctness oracle |

## High-priority review questions

| ID · needed by | Challenge and evidence requested |
|---|---|
| R1 · P1a | **Units and manual code, A3/A7/A11, M06/M08.** Resolve a block with inch and metric dimensions, feed mode changes, CSS, identifiers, a comment containing G21 and a variable reused as both a count and a length. Which values are convertible? Specify the smallest unresolved unit contract. At controller import, check actual program units separately from [display state](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/gui/unit_state.py) and [file opening](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/gui/edit_tab.py). Test refusal to switch without modifying the file. |
| R2 · P1b | **Motion ownership, A5, M03–M04.** Compare [pass records](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/models/results.py), [rough links](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/planners/rough_links.py), [transition planner](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/transitions/transition_planner.py) and [writer](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/outputs/gcode_writer.py). Enumerate any moves added after validation, including park or tool changes. What is the smallest adapter that exposes them? |
| R3 · P1c | **Stock evidence, A4, T10/G03/G07.** Challenge [material sweep](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/validation/material_sweep.py) with a missing outline, thin land and two radial bands. Could a reporting threshold hide interference or imply separation? Specify the uncertainty policy needed before optimizing a transfer. |
| R4 · P1d | **Compensation and first tool, A5, T12/M04.** Compare the first call and mid-job change against the [INI](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/industry-cam.ini) and [HAL](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/industry-cam.hal). Does software acknowledgment imply an actual swap? Trace roughing into a compensated radius and back into rapid. Check [replay attribution](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/validation/sim_path.py) against the exact posted bytes and [replay tests](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tests/unit/test_sim_path.py), especially lookahead and rounded trace output. |
| R5 · P1d | **Thread lead and exit, A6, S05–S06.** Compare [planner](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/planners/threading_planner.py), [writer](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/outputs/gcode_writer.py) and [G76 tests](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tests/unit/test_g76_threading.py) with [G33 distance along the drive line](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html#gcode:g33) and [G76 exit behavior](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html#gcode:g76). Verify axial lead against physical XZ distance on a taper. Challenge the last start’s usable run-in. Identify required inputs without restoring the expanded thread editor. |
| R6 · P1e | **Tool identity and write boundaries, A12, M07.** Trace [tool editing and wear](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/gui/tools_tab.py), the [table](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tool.tbl) and [offset tests](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tests/unit/test_tool_offset_persistence.py). Try T3 → T8 when occupied, active, offline or concurrently changed. Define transaction ownership, table reload behavior, physical binding, reconnection and stale output handling. Show why a library write cannot adjust wear or offsets. |
| R7 · P1e | **Sharing, A2/A10/A12.** Identify a minimal shared envelope and communication subset with an owner, version and incompatible-peer behavior. Confirm that mill connections cannot acquire lathe writes. Separate common quantity conversion from controller-specific code interpretation. Identify what must remain independent even if duplication looks attractive. |

## Product and completeness checks

| ID · needed by | Challenge |
|---|---|
| R8 · P2 | Count inputs and view changes for a journal, then convert the sleeve from tube to solid. Which fields can disappear without losing a required precondition? Does a setup assumption quietly become mandatory? |
| R9 · P3 | Detach the final rough pass, add a waypoint, change the shoulder and regenerate with a different pass count. Does the replaced motion return, collide or disappear? Specify the smallest meaningful mapping or a clear review state. |
| R10 · P3 | Check R5 arc reversal, true quadrants, corner identity and ID roughing along X. Compare physical results on the same blank. Identify any strategy switch that silently changes allowance or entry. |
| R11 · P4 | Exercise a 3 mm blade and a 2 mm groove floor, then a partial web and a through-bore cutoff. Check lateral capability, retained face, separation event and conditions for further work on held stock. |
| R12 · P5–P6 | Inspect one sequence on the shop screen with a late calculation, stale acknowledgment, unsaved NGC edit and target change. Can the operator tell what is current and recover without losing edits? Check that no imported approval, local replay or controller prompt silently authorizes execution. |

## Requested response

Return a short verdict, blockers first, then significant risks, owner decisions and smaller corrections. For each finding include its R ID, A/Q reference, matrix row, phase, evidence or reproducible counterexample, operator consequence, smallest proposed change and acceptance test. Distinguish observed defects from hypotheses. Flag any proposal that would reverse an approved decision.

Recommend **ready for owner review**, **ready with changes** or **blocked**, and identify which P1 tracks can proceed independently after authorization. Give a reuse recommendation for Industry, LibLathe, the material sweep and shared mill components. Name any requirement with no phase or no meaningful test. No code or equipment work is requested.
