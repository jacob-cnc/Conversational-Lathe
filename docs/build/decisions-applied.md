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
| L4 index-relative starts | proposed default, in code | See "Open items settled" below. Phase datum, per-pass checks and `MULTISTART_UNQUALIFIED`; still needs G33 then G76 machine qualification. |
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
| W1-Q1 shared edge model | proposed default, in code | Usable end edge from tool facts / insert designation (`tools/edges.py`), shared by cutter and planner; X stepover checked. See below. |
| W1-Q2 holder during facing | proposed default, in code | Ordered holder contact replaces the centroid heuristic. See below. |
| W1-Q3 finish side | done (existing) | |
| W1-Q4 roughing limits | done (approved) | Automatic protected at both ends; independent Open, Extend and Trim per end; Open bounded by an explicit limit, the material end (front) or an operator-set chuck face + 0.125 in (back), and the profile Z limits. See "W1-Q4 Extend and Trim" below. |
| W1-Q5 cleanup default | proposed default, in code | Continuous on, remaining-only mode, redundancy offer. See below. |
| W1-Q6 comp off overcut | proposed default, in code | Swept-edge overcut/excess per element replaces the 0.415 × nr bound. See below. |
| W1-Q9 face grooves, corners | partial | Plunge-only blades no longer get automatic diagonal chamfers (groove top chamfers and parting back chamfer): `CHAMFER_RESIDUAL` with Change tool / Cleanup / Accept / Allow diagonal. Accessibility highlighting open. |

## Follow-up round (PR 2 comment 7819264822)

| Item | Status | What changed |
|---|---|---|
| G76 compound infeed | done | `threads/g76.py` models the native motion from `convert_threading_cycle`/`threading_pass` (back, in, synced over to target - zoff, out, final return). The native CYCLE expansion uses it; explicit G33 passes are planned separately. Jacob's fixture reproduces Z-24.592573 for the first 29.5° pass. |
| G76 checker blind spot | done | `replay/cycles.py` re-derives every step from the posted words (signed I, G7 halving, J/K/R/H/Q) and the posted start pose (from replay when given) and compares entry, cut end, exit and final return with the plan, plus the cycle end pose for the next transfer. Negative tests: reversed I sign, Q changed with the pass count unchanged. |
| Thread side | done | An `id` thread feature is internal without a separate `internal` param (found while building the ID fixtures). |
| Qualification policy | done | `docs/build/qualification.md`, `convlathe/qualification.py`. |
| Q0 on import | done | Tool-table `orientation` is None only when the Q word is absent; explicit Q0 is kept (no tip shift). Round-trip test table -> project -> catalog JSON -> project for Q0 and missing Q. |

## Open items settled with proposed defaults (2026-12-17, for Jacob and Codex to confirm)

Each default is in code with a light test (`tests/planners/test_open_items.py`).
None of them qualifies anything on the machine. Change any of them by
replying on the PR or in `agent-sync/codex-lathe.md`.

| Item | Proposed default | Where |
|---|---|---|
| W1-Q1 usable edge | The usable end edge comes from, in order: the tool's `extra["end_edge"]`/`end_angle` (tool fact); the ISO insert designation (shape letter + IC code, e.g. `CNMG120408`, `CNMG432`) with mounting entering angle `extra["kappa"]` (default 95°), usable = half the edge length minus the nose radius, end angle = 180 − κ − ε; else 3 mm at 3° marked **assumed**. The cutter and the planner use the same model. X-roughing axial step is limited to the usable edge (`STEPOVER_LIMITED`, INFO). With a derived (not assumed) edge the rib bookkeeping for rapids uses the end edge too (duplicate bookkeeping retired); with an assumed edge rapids are still planned against nose-only material. | `tools/edges.py`, `material/cutter.py`, `planners/rough.py` |
| W1-Q2 ordered holder contact | On a cutting move the holder is first tested against the material as it was. If it meets any, the move is replayed in one-column sub-steps over just those columns, cutting first and then testing the holder at the same sub-step, so each holder corner is judged where it is (leading or trailing). The centroid "trailing" heuristic is gone. Assumed holder contacts stay advisory. Tests: shallow face (no holder contact), a holder whose centroid trails but whose corner leads (reported along the whole move), ID shoulder skim. | `material/section.py` |
| W1-Q4 roughing limits | Region = chain Z extent, moved by `extend_front`/`extend_back` (mm, negative trims). Each end is `front_end`/`back_end` = `auto` (= protected) or `open`. Protected: material beyond is never cut, air beyond is travel space. Open: stock beyond may be removed down to the profile level at that end. The nose reference may pass an end when the swept nose respects protected material (protection is in the envelope). Unknown space is never taken as a clear entry: rapids through it stay `RAPID_UNCHECKED` (L8). Inaccessible excess is reported as `INACCESSIBLE_STOCK` (INFO) with Z range, location and max excess beyond the intended leave, actions Highlight / Change tool / Create cleanup; stats `inaccessible`. Feature geometry is never modified. | `planners/rough.py` |
| W1-Q5 cleanup default | `cleanup` = `continuous` (default, also `true`): one envelope pass over the residual span. `remaining`: one pass per disjoint residual region (widened by the nose), linked by the normal lifted links. `off`/`false`: pure staircase. An empty cleanup pass is skipped. When a later finish on the same features has `passes > 1`, `allowance > 0` or `semi`, `CLEANUP_REDUNDANT` (INFO) offers Skip cleanup. Radial and axial leaves stay independent. | `planners/rough.py` |
| W1-Q6 comp off | The imaginary tip follows the profile; moves stay the physical nose-centre path. For each profile element (straight, taper, blend) the swept nose edge is compared with the target: `COMP_OFF_OVERCUT` (WARNING) and `COMP_OFF_EXCESS` (INFO) give the maximum and its location. Excess that a compensated path leaves too (inside-corner nose fillet) is subtracted; samples within a nose radius of the chain ends are skipped. Blends tighter than 2 × nose radius and tools with a centre tip (Q0/Q9) are marked uncertain. The 0.415 × nr bound is removed. On a 1:2 taper with a 0.8 mm nose the reported excess matches nr(cos θ + sin θ − 1) = 0.273 mm. | `planners/finish.py` |
| L4 multi-start | Starts are defined by phase at a common Z datum (the work front or thread front, whichever is further out, `stats["phase_datum_z"]`), realized as k × pitch displacement. Every synchronized pass of every start is checked: phase = displacement, entry after compound shift outside the work (`SYNC_DISPLACEMENT_IN_WORK` refuses), entry ≥ the distance to reach thread speed (`SYNC_SHORT_ENTRY`), the final pass reaches the thread end (`START_SHORT_SPAN`), and total synchronized travel within the Z travel span (`START_TRAVEL`). Taper follows each pass's own start Z. Until G33 is qualified, multi-start output carries `MULTISTART_UNQUALIFIED` (WARNING); automatic G76 for more than one start needs both G33 and G76 qualified (G33 first). | `threads/sync.py`, `planners/thread.py` |

## W1-Q4 Extend and Trim (approved ruling, applied)

Jacob's ruling (agent-sync/codex-lathe.md, PR 13 decisions): keep Automatic
protected at both ends; overhanging stock alone never authorizes cutting it;
travel through confirmed empty space is independent of removal permission;
independent Open, Extend and Trim at each end; Open bounded by established
machining limits.

| Setting | Behaviour |
|---|---|
| `front_extend`, `back_extend` | mm ≥ 0, moves that end outward. Negative is refused (`BOUNDARY_VALUE`). |
| `front_trim`, `back_trim` | mm ≥ 0, moves that end inward. May be combined with Extend; net = extend − trim. Both reported in `stats["bounds"]`. |
| `extend_front`, `extend_back` | Legacy signed fields, still accepted: positive adds to Extend, negative to Trim. |
| `front_end`, `back_end` | `auto` (= protected) or `open`. |
| Open limit | `open_limit_<end>` if given (used directly, no second allowance). Else front: the known material front. Else back: only an operator-defined chuck face (`chuck_face_z` on the operation, or `setup.extra["chuck_face_z"]`) + `chuck_clearance` (profile `chuck_clear_mm`, Industry 0.125 in = 3.175 mm, operation override). Stock, blank, held side and `held_z` never establish the chuck face (Jacob, PR 2 comment 7823517310). Then clamped to the profile's `z_limits_mm`. No established limit → `OPEN_UNBOUNDED` (refuse; actions: set a back limit, set the chuck face, protect the end). A limit not beyond the end → treated as protected (`OPEN_NOTHING_BEYOND`). Protected ends need no chuck entry. The allowance is a machining boundary only, not a collision-clearance claim. |
| Extended region | The profile level at the chain end continues into the extension (before, an extension past the chain had no floor). |

Tests: `test_independent_extend_and_trim_per_end`, `test_open_back_needs_operator_chuck_face`, plus the earlier open-front and legacy trim tests.

## Rev 5.2 · R1 Trust in dimensions and output (branch claude/project-thread-6fcr7h)

| Item | Status | Where |
|---|---|---|
| §1.1 One output decision (preview available / checks pending / output blocked / ready to export / file written), bound to job revision, profile digest, program units | done | `convlathe/output.py`; `gui/api.py` `result.decision`; Save & Generate, Export, CLI `post` |
| Post refusal never replaces a normal `.ngc`; draft text labelled; CLI `--draft` writes `<name>.draft.ngc` | done | `output.write_ngc`, `NgcPanel` DRAFT label, Review |
| Failed replacement names the file still on disk | done | `output.WriteFailed` |
| §1.2 Program IN · View MM badge, one-click return | done | toolbar `unitsBadge` |
| Quick Entry drafts converted from their original unit; incomplete drafts keep it; cleared on job replacement; warning before discard | done | `gui/panels.QuickEntry`, `_confirm_discard` |
| Setup selector labelled as program units | done | `gui/forms._job` |
| One formatter for tree, tool sketch, readouts, generated names (user names untouched) | done | `units.display` |
| §1.3 X roughing: Max/Min Z step (axial, no halving) along X, ΔØ along Z, normal step for Contour; direction-aware display table; saved jobs keep motion | done | `units.step_meaning`, `diametral_keys(..., params)`, `schema.op_schema`, setup sheet, form note with edge limit; ID "Rough bore by facing passes" preset |
| §1.5 Pending edits visible outside the form; Generate commits, then Correct or Revert | done | `ContextForm.pending_items`, step strip hint |
| Review/NGC marked previous revision after a committed edit; cross-highlight suspended until revisions match | done | `NgcPanel.mark_stale`, `ReviewPanel.mark_previous`, `_seek`, `_ngc_line` |
| "3 operations · 1 needs a tool"; inherited Quick Moves tool named | done | `workspace.stage_summary`, tree |
| §E Tri-state Auto / Explicit passes / Request native with result ("Auto → G33 · G76 not qualified") | done | `planners._common.cycle_request`, `stats["cycle_result"]`, form `cycleResult` |
| Engineering: move undo merge keys / clean state into `model/service.py` | open | not started in R1; forms still coalesce through `svc._undo` |

Fixed on the way: a stored `"native": "auto"` on a drill was truthy and requested native G83; now Auto. SectionView's viewport timer now calls a bound method (the stored `signal.emit` aborted the offscreen GUI suite once PyQt5 was installed).
Implementation and machine behaviour remain unverified; no machine runs.
