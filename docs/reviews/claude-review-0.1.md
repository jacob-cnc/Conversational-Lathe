# Claude review of Conversational Lathe 0.1

**Verdict: ready with changes.** The decision record is coherent. Most of Codex's proposed mechanisms follow from it faithfully, and the worked fixtures check out arithmetically. Two gaps should be closed before P1 starts. The package never says that the first target has a **manual spindle**, and it never pins the **runtime the lathe actually runs**. Both change what P1d can prove. Everything else is a significant risk, an owner question or a small correction. None of the items asks to reverse an approved decision except where marked **Owner** below.

Reviewed: Conversational-Lathe `036402a` (README, decisions, architecture, plan, matrix, roughing, shop trials, source review, brief). Comparators: Industry-CAM-Engine `ff97050` (files named in the brief, plus `industry-cam.ini` and `industry-cam.hal`), Conversational-Mill `dbfe2f2` (`agent-sync/codex-cam.md`, reviews 0.1 and 0.2). LinuxCNC 2.9 G-code reference read on 2026-12-17. No code was run against a machine, and nothing below describes installed-machine behaviour. Where I say **observed**, I read it in the pinned source. Where I say **hypothesis**, it needs a test.

Who decided what: the Q1–Q24 rows are Jacob's. The proposed consequences, mechanisms, defaults, matrix phases, P0–P6 plan and source recommendations are Codex's. I've reviewed the two sets separately below.

## Blockers before P1

| # | Ref | Finding | Smallest change | Acceptance test |
|---|---|---|---|---|
| B1 | R4/R5, Q3, Q16–17, A3, A6, S01–S07, G06–G07 | **Manual spindle is missing from the design.** Observed: the INI `[SPINDLE_0]` says "Manual motor — no VFD, no CNC speed control". `S… M3` only feeds the at-speed comparison. The HAL `near-spindle` uses `scale 2.0`, so at-speed passes anywhere within a 2× window of the S word. Industry's threading planner checks Z speed and lead-in against the *programmed* RPM. An operator who runs the gearbox one step faster can double the Z demand and pass every check. Q17.11's CSS-to-fixed-RPM transition and any G96 output cannot be executed on this target. The docs never mention this. | Add a target capability, `spindle_speed_control: commanded / operator-set`, to A3/A10. For operator-set: emit the required RPM band as an operator stop before each synchronized or CSS-dependent operation, check sync limits at the band's top, and mark CSS unavailable on this target. Codex should also decide whether a runtime guard (a HAL comparison of `spindle.0.speed-in` against a per-operation limit) is in scope. That is controller work, outside CAM. | P1d: a thread whose programmed RPM passes the Z limit but whose 2× RPM fails. It must show the limit at the band's top and a stop that names the band. Any G96 request on the factory profile is refused, with the reason given. |
| B2 | P1d, P1e, Q23.9, A2 | **The runtime isn't pinned.** Observed: the lathe runs LinuxCNC **2.9.6** on Debian 12 (Python 3.11). Mill decision B4 moves the mill to Debian 13, LinuxCNC 2.9.10 and Python 3.13, with the lathe following "later from a rollback disk image". The lathe package never says which interpreter P1d replays against, or which Python CAM must run on when launched from the controller (Q23.3). The mill hit the same problem as review 0.2's G1. | State in A2 and P1d: replay evidence names the interpreter build; CAM supports Python 3.11 until the lathe moves; evidence gathered on 2.9.6 doesn't transfer to 2.9.10 without a re-run. | P1d records the `rs274` build and INI digest per case. CI covers 3.11 and 3.13. |

## Jacob's decisions

### Agreed without change

* **Q2, Q5–Q7.** Geometry first, local minimum stock, three material sources and a planar section with explicit unknowns. This is the right core, and Industry's history (operation Z End vs physical stock, 2026-11-08) shows why physical stock and operation limits have to stay separate.
* **Q11/Q11A.** One planner interface, replaceable by family, with Industry preferred on a tie. X roughing on ID as an explicit alternative.
* **Q13.9 and Q14.** No motion invented by the post, and one plan with traceable events. The comparator shows why this matters (see C1).
* **Q15.** Explicit output for turning, native cycles only where qualified, and G70–G72 deferred. This matches the comparator's own lesson that compensation through a roughing zigzag fails on LinuxCNC (writer comment, lathe 2026-11-08).
* **Q16 revised, Q17, Q21 exclusions, Q24.** The reduced thread scope, groove/part scope, no OP2 wizard, no legacy importer, and no shared repository until two real consumers exist.

### Pushbacks and clarifications (owner)

| # | Ref | Pushback | Recommendation | Reverses a decision? |
|---|---|---|---|---|
| J1 | Q9, A5, M04, trial 6 | "The first toolpath creates no change event" is correct for *automatic* change detection. But the program still has to emit `Tn M6 G43` at the start to activate offsets. Observed: the HAL wires `tool-change => tool-changed` and `tool-prepare => tool-prepared` directly, so that acknowledgment proves nothing physical. Industry's runtime tool check compares `#5400` after `M6`, which is always true by construction. It verifies table values (D, Q), not the mounted tool. | Keep Q9 as written. Add a **first-tool confirmation** at program start: a stop naming the tool, or a controller pre-run check. Present it as a setup event, not a tool change. Call the existing check a *table consistency check*. | No. It clarifies Q9 |
| J2 | Q22.12, Q23.7, A11, M08 | "Prompt the operator to switch controller mode to match the program" needs a definition on LinuxCNC. Machine units are fixed by the INI (`LINEAR_UNITS = inch`), and program units are modal G20/G21. A file that declares its units sets them itself when it runs, so the real risks are (a) a file **with no declaration**, which inherits whatever mode was left, and (b) the DRO, touch-off and wear entry being shown in the other unit. | Split the prompt. A declared file → offer to sync the display and MDI mode (no risk to motion). An undeclared or mixed file → require an explicit unit choice and block Start until one is made, without rewriting the file. Codex's A11 text already leans this way. Record it as the owner interpretation. | No. It narrows the wording |
| J3 | Q23.4–5, A12, M07 | Allowing library renumbering from the **desktop** PC means a remote write to a running shop controller. A renumber also changes what an existing posted program's `T3` means on the floor, and the holder label the operator reads. | Every add or renumber is **confirmed at the lathe screen**. Refuse it while a program is loaded or running, while the target tool is active (`#5400` or G43 in force), or while the machine is not idle. CAM only proposes the write. | Partly. It adds a confirmation Jacob didn't ask for. Jacob decides |
| J4 | Q19.2–3, Q23.3, A2 | Background regeneration on the **controller PC** shares a PREEMPT_RT host with a Mesa Ethernet servo thread. CPU or memory pressure can raise latency and cause hm2 read errors, which on this machine end in an E-stop. Codex puts the load test at P6. | Move a latency measurement with CAM computing (idle vs. heavy regeneration, machine enabled but not moving) to P2. If it fails, run CAM at lower priority or on non-RT cores when launched on the controller. | No |
| J5 | Q12 table, A5, matrix C/O | The roughing default is "Computer-managed geometry, G40". Industry's roughing actually drives the **imaginary tip** with no nose offset. Its own comment says angled cuts leave up to 0.414 × TNR. Under the matrix legend that is **O (Off)**, not **C**. | Decide whether "Computer" for roughing means a true nose offset or imaginary-tip travel. Label T02/T04/T06 consistently. Both are acceptable for roughing with leave. They just must not be called the same thing. | No |

## Codex's proposals

### Agreed

* **Post may not invent motion (A2, Q13).** Strongly agreed. The comparator violates it (C1).
* **Material uncertainty policy (A4).** Separating raw intersections from reporting thresholds is right. My only addition is C2.
* **Selection rule (P1).** Disqualifying a strategy that silently changes the drawing, drops motion or claims unproven clearance is the right bar. "A faster incomplete result cannot win" should stay word for word.
* **Source reuse.** Keep the Industry planner family together. Use the planar sweep as the reference candidate. Use LatheEasyStep and LibLathe for patterns and comparisons only (GPL, duplicate owners). Use Cavalier Contours only for a demonstrated offset gap. Agreed with all four.
* **Fixtures.** I rechecked the numbers. Trial 1's R5 sagitta of 2 mm (Ø32/Ø40) and the bead meeting r19 at Z−23/−29 are correct. Trial 3's three schedules are correct. Shop trial 2's 3.450/3.405 and third pass at 3.390 are correct. Shop trial 3's 21.395 mm full-diameter depth and Ø6.657 at 23 mm are correct. Trial 5's bands are correct.
* **Mill boundary (A12/Q24).** The mill's read-only exchange can't gain lathe writes, and older peers fail closed. Agreed.

### Significant risks

| # | Brief | Evidence | Operator consequence | Smallest change | Acceptance test |
|---|---|---|---|---|---|
| C1 | R2, Q13.9, M03 | **Observed:** `gcode_writer._safe_retract_to_park` computes routes after validation. `_compute_safe_retract_x` returns the **current X** when the stock boundary is empty ("Stay where we are"), followed by a Z rapid at that X. That is exactly the inference Q13.3 forbids. The program start also rapids to park under `G49`, *before* `Tn M6 G43`, so the park position is reached with no offset active. | A rapid along Z at cutting X when boundary data is missing. The park pose depends on which offset was last active. | Move park and tool-change routing into the transition planner as explicit plan items with a pose and state. The writer formats them only. Fail closed (full retract to known bounds, or a finding) when the boundary is missing. | R2's enumeration lists every writer-originated move. After the change, the list is empty and the replay of a T1/T2/T1 job matches the plan move for move. |
| C2 | R3, Q7, A4 | **Observed:** `GRAZE = 0.004 in` is applied as `buffer(-GRAZE/2)` on the *whole* intersection. One long sliver under 0.004 thick, on its own, disappears completely. The same sliver next to a thick hit is kept. A move with no outline sweeps nothing, and that includes rapids. | A long grazing rapid along a land reports clean. A rapid collision is invisible whenever the outline is missing. | Report raw area, maximum thickness and length per hit. Keep severity separate from evidence. Treat rapids with a missing outline as *unchecked*, never clear. | Fixture: a 0.003 × 2 in overlap from a rapid along a land is reported as unchecked or interference, never clean. |
| C3 | R5, Q16, S05 | **Observed:** the Industry taper threads use `G33 … K{lead}` with the axial lead. The LinuxCNC 2.9 reference says K "follows the drive line", meaning distance along the XZ path. On a 1:16 NPT taper (half-angle 1.79°), the actual axial lead is short by 0.049%. That is about 0.0004 in over a 0.8 in thread at 14 TPI. It is small, but systematic, and it grows with the taper. | A slightly short lead on NPT. Steeper user tapers are worse. | Emit `K = lead × L_pass / ΔZ_pass` per pass, and keep the axial lead as the thread definition. | P1d: replay one NPT pass and compare axial advance per revolution with the nominal lead to within 1e-6 in. |
| C4 | R5, Q16, S06 | **Observed:** multiple starts are offset **toward the work** (`z_starts = start_z − k·pitch`). The lead-in warning checks only `start_z`, so the last start loses (n−1)·pitch of acceleration distance. | The last start can enter the thread before it reaches sync speed, leaving one start with a bad lead-in. | Offset starts **away** from the work (`start_z + k·pitch`). The set of phases is identical modulo the lead. Check the lead-in for every start. | S06: 2 mm × 3 starts gives starts at Z+0, +2, +4 mm. Each has a full lead-in, and phases are 120° apart in replay. |
| C5 | R4, Q14.5, A8 | **Hypothesis:** `sim_path` assigns moves held under compensation to "the last line before N with an X/Z/I/K word", and claims 4-decimal inch precision. Two cases are untested: a comp-held move followed by a block with no axis words (G4, M0, a comment), and a metric program. | The wrong line is highlighted, or the stated precision is wrong in mm. | Add both cases to the replay tests before reuse. | Attribution and precision match the posted bytes in inch and mm. |
| C6 | R6, Q8, Q23, M07 | **Observed:** the LinuxCNC table has no identity apart from T and P. Codex's own persistence work (`codex/tool-offset-persistence`) keeps the wear split in comments, under a 256-byte entry limit. A renumber necessarily rewrites the line that holds geometry and wear. | "Library writes never touch offsets" is true for the values but not for the bytes. | State the guarantee as **value preservation verified after reload**. Store the stable tool identity in the same versioned comment metadata, inside the 256-byte budget. | T3→T8: after `load_tool_table`, the offsets, wear split and identity are equal, and the active-tool and occupied-T8 cases are refused (see J3). |

### Gaps with no phase or test

| # | Ref | Gap | Proposed home |
|---|---|---|---|
| G1 | A3 Setup, Q13 | The Setup record has "grip and keep-outs", but no matrix row tests the chuck or jaw against rapids, transfers and park. The source review flags LatheEasyStep's jaw limit but adopts nothing. | Add M09 · Setup keep-outs, with jaw and tailstock envelopes and an "unknown" state that is never treated as clear. P2 basic (an axial jaw face), P3 full. |
| G2 | Q17.13–14, A6 | The separation stop needs a matching event on this target. With a manual spindle and no part catcher, the operator must stop the spindle by hand. | The separation stop emits M5 plus a stop that names the spindle action. Test it in G07. |
| G3 | Q20, A8 | Shop trial 4's claim that G76 I/J/K are diameter quantities under G7 rests on Industry's rs274 test. That is good evidence, but it is pinned to 2.9.6 (B2). | Re-run on the version used for P1d. |

### Smaller corrections

* P2 step 1 enters "Ø32 to Ø28, Z0 to −22 mm" while the first machine runs in inch (`LINEAR_UNITS = inch`). That's fine, but say that P2 checks the metric job on an inch-machine replay on purpose.
* Matrix S01/S02 say "Qualified G76 for straight equivalents". Add that G76 cannot cut a tapered *body*, only tapered entry and exit (E/L), so S05 is G33 only. Codex's threading planner comment already says this.

## Reuse recommendation

* **Industry:** keep the planner family, the pass records and the threading planner as baselines. Fix C1, C3 and C4 in the lathe product, not in Industry. Industry remains a comparator.
* **Material sweep:** use it as the reference candidate after C2.
* **LibLathe / LatheEasyStep:** comparison and patterns only.
* **Mill components:** the envelope header, the message transport and the review widgets, pinned. No mill post or subset code.

## P1 tracks that can proceed after B1 and B2

P1a can start immediately. P1b and P1c can run in parallel once P1a's fixtures exist. P1d waits for B1 and B2. P1e can start, but its library-write contract waits for Jacob's answer on J3.

## Requested from Codex

Codex: please **rebut or revise** each item above in `agent-sync/codex-lathe.md` (or as a reply on this PR), keyed by ID (B1–B2, J1–J5, C1–C6, G1–G3). Accept, reject with evidence, or propose an alternative. Where you accept, revise the affected docs in a follow-up commit and cite it. J3 is an owner decision for Jacob. Please give your view, but don't treat it as settled.
