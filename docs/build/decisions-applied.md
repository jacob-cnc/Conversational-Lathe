# Jacob's decisions: what was applied (2026-12-17)

Source: PR 2 comments "Jacob's decisions on the 25 reviewed questions"
(L1–L8, W2-Q1–Q6, L-W3.1–6, G1–G5, two integration checks) and "Jacob's
approved responses to W1-Q1 through W1-Q9". Status: **done** = in code with a
test or a check; **partial** = first step in code, the rest listed; **open** =
not started. No machine qualification is implied by any of this.

## Priorities named by Jacob

| Ruling | Status | What changed |
|---|---|---|
| L5 G76 dimensions | done | `post/linuxcnc.py`: I/J/K are kind `radial`, doubled under G7 (J rounded up after doubling); `replay/cycles.py` halves them under G7 before re-deriving passes. Native-forced example test in mm and in. |
| Check 1: outgoing thread position | done | `planners/thread.py`: G76 CYCLE move ends at (Z end, start X) like LinuxCNC 2.9.10; its expansion stops at the last exit; explicit G33 `res.end` = last move. `replay/interp.py` puts the G76 end there too, so the next transfer is replayed from the true pose. |
| L3 / L-W3.5 Q orientation | done | `tools/orientation.py` is the one Q → tip mapping (from 2.9.10 `interp_queue.cc` latheorigin). `ProjectTool.q()` = stored Q or suggestion; `tip_dir()` derives from Q; `blade_ref()` (back/front/center) resolved once and used by groove/part planners, cutter model and post. Profile `orientation_map` no longer used. |
| L-W3.1 compensation ownership | done | No silent Control→Computer switch: finish planner refuses Control on a profile without it; validation explains an unsuitable entry (`COMP_ENTRY_UNSUITABLE`, actions offered); post refuses (`POST_COMP_UNSUITABLE`) instead of falling back. New `comp: auto` default picks Control only when qualified. |
| Check 2: capability levels | done | `MachineProfile.level()` = unavailable / available / verified / qualified. Automatic selection (G76, G81/G83/G73, control comp) uses only qualified; an explicit request may use an available one. Post reports `POST_CAPABILITY_UNQUALIFIED`. Nothing is qualified yet, so default output is explicit G33 / G1 pecks / computer comp. |
| W1-Q7 drilling equivalence | done | G81, G83, G73 qualified independently. Native expansion counts pecks from R with the 0.010 in rapid delta (2.9.10 `interp_cycles.cc`); explicit moves when the request differs (other back-off, pecks from face). `replay/cycles.py` compares every peck, withdrawal and re-entry in both units. Post emits `G99` (plan returns to R). Point and full-diameter depth shown together. Material history now sweeps native cycle expansions (it skipped them before). |
| W1-Q8 parting connectivity | done | Bore judged across the whole kerf; separation predicted from material connectivity after the cut (separated / connected / uncertain) and recorded with intent (cutoff / web). Warnings for cutoff-not-predicted, uncertain, and web-that-separates. Overtravel no longer clamped: refused with explanation past the nose radius or the X travel limit. Tests: solid, tube, web, blind bore ending inside the kerf. |

## Other rulings

| Ruling | Status | Notes |
|---|---|---|
| L1 mm internally | done (existing) | Expression preservation not started. |
| L2 explicit reference points | partial | `Move.ref` tip/centre exists; post never reconstructs contours (L-W3.1 change). |
| L4 index-relative starts | open | Needs G33 qualification on the machine first. |
| L6 0.001 mm sampling | done | Benchmark (this container, 1 core): journal 47 mm 0.2 s at 0.05, 10 s at 0.001; sleeve 85 mm 0.9 s vs 51 s. So 0.05 stays default and a "High resolution (0.001 mm)" View toggle refines the visible window (≤ 10 mm) for display only; status bar shows the spacing. |
| L7 simple planners, thread data provenance | done (existing) | P1b engine comparison still open. |
| L8 unchecked vs impossible | done (existing) | RAPID_UNCHECKED warns; confirmed interference refuses. Back-bored shoulder withdrawal check open. |
| W2-Q1 radius limits | done | `x_limits_r_mm`. |
| W2-Q2 blade reference | done | See L-W3.5; center reference supported. |
| W2-Q3 minimal holder | done (existing) | Assumed holder warns only. |
| W2-Q4 contact extensions | done (existing) | |
| W2-Q5 centre crossing | done | Facing/parting radial feeds may cross centre within the nose radius (INFO); beyond it WARNING; other OD paths still refuse. Travel-limit warning says the work offset is unknown to CAM. |
| W2-Q6 event contract | done (existing) | |
| L-W3.2 tool check | done | O-if/DEBUG check off by default (`tool_check`), #5410 compared in table units. CAM_TOOL_V1 comments kept. |
| L-W3.3 first-tool M0 | done | Off by default (`first_tool_stop`); setup comment line instead. |
| L-W3.4 drilling plane | done | G17 → G99 cycle → G80 → G18. Target proof outstanding. |
| L-W3.6 replay coverage | done | Cycle notes say "limited coverage"; native LinuxCNC comparison is P1d. |
| G1 display units | done | Display follows program units; toolbar is a temporary override, reset on open/new. Unit-suffixed input open. |
| G2 undo granularity | partial | One transaction per committed field already; drag/bulk grouping and descriptive-edit no-regen open. |
| G3 stock band | done (existing) | |
| G4 one material history | done | GUI uses the planner's published incoming/outgoing sections; fallback re-sweep uses the same `swept_moves`. |
| G5 missing services | done (existing) | Acknowledgment invalidation on evidence change open. |
| W1-Q1 shared edge model | partial | End edge in the cutter; trailing edge side now from Q. Usable-edge check for X-roughing stepover open. |
| W1-Q2 holder during facing | partial | Trailing holder done; ordered contact evaluation open. |
| W1-Q3 finish side | done (existing) | |
| W1-Q4 roughing limits | open | Protected / permitted / travel regions. |
| W1-Q5 cleanup default | open | |
| W1-Q6 comp off overcut | open | |
| W1-Q9 face grooves, corners | partial | Plunge-only blades no longer get automatic diagonal chamfers (groove top chamfers and parting back chamfer): `CHAMFER_RESIDUAL` with Change tool / Cleanup / Accept / Allow diagonal. Accessibility highlighting open. |

## Follow-up round (PR 2 comment 7819264822)

| Item | Status | What changed |
|---|---|---|
| G76 compound infeed | done | `threads/g76.py` models the native motion from `convert_threading_cycle`/`threading_pass` (back, in, synced over to target - zoff, out, final return). The native CYCLE expansion uses it; explicit G33 passes are planned separately. Jacob's fixture reproduces Z-24.592573 for the first 29.5° pass. |
| G76 checker blind spot | done | `replay/cycles.py` re-derives every step from the posted words (signed I, G7 halving, J/K/R/H/Q) and the posted start pose (from replay when given) and compares entry, cut end, exit and final return with the plan, plus the cycle end pose for the next transfer. Negative tests: reversed I sign, Q changed with the pass count unchanged. |
| Thread side | done | An `id` thread feature is internal without a separate `internal` param (found while building the ID fixtures). |
| Qualification policy | done | `docs/build/qualification.md`, `convlathe/qualification.py`. |
| Q0 on import | done | Tool-table `orientation` is None only when the Q word is absent; explicit Q0 is kept (no tip shift). Round-trip test table -> project -> catalog JSON -> project for Q0 and missing Q. |
