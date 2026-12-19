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

## Rev 5.2 · R2 profile stages, finish schedule and face (2026-12-18)

Planning model only; the inspector is R6, extent editing R7, entry
approach R3. Nothing here was run on the machine.

| Item | Applied | Where |
|---|---|---|
| A1 one profile toolpath | `profile` operation (OD/ID) owns side, geometry, stages, tools, feeds, rpm, X/Z allowances, face, extent and finish extent; expanded into ordered stage requests with stable `parent#stage` ids through moves, stock, findings (`stage`), NGC headers. Both stages off: `PROFILE_EMPTY` (warning, action Disable toolpath), no motion. Existing rough_turn/finish ops are not merged. | `model/profile_op.py`, `plan/job_planner.py` |
| Q2/Q9 face order | Rough face first whenever roughing is on. Default: rough face → rough profile → finish face continuously into the profile (one chain from the centre/band edge across the rim, entered along −Z). `finish_first`: rough face → finish face → rough profile → finish profile. When the join is infeasible (finish range not at the rim, face Z ≠ profile front, left-hand tool, comp off, internal tool on OD) the face and profile finish separately with `FACE_SEPARATE_FINISH` naming the reason. Rough-only: face then profile, no finish. Finish-only: joined finish. | `model/profile_op.py`, `planners/finish.py` |
| Q3 finish schedule | One cut default; equal cuts over independent X and Z stock; optional `final_x`/`final_z` reserved first; impossible splits refused at planning (`FINISH_SPLIT`); spring passes separate (`pass_kinds`). Intermediate cuts follow the profile dilated by the remaining stock as an axis-aligned box then the nose disk (no scalar normal offset, no uniform Z shift); the last cut is the exact offset. Old finish ops (no `leave_radial`/`leave_axial`) keep the legacy scalar `allowance`. | `planners/finish.py` |
| Q4 rough only | Allowances retained (`ROUGH_ONLY` info names them); `profile_op.zero_allowances` is the explicit one-edit Zero X and Z. | `model/profile_op.py` |
| Q5 tools | Rough and finish each have their own tool, feed and rpm; same T: no tool change, spindle event per stage. | `plan/job_planner.py` |
| Q7/Q8 extent | One vertex interval for both stages, optional narrower finish extent inside it; a break at a range end belongs to the following segment unless `break_owner: "previous"`. Rough uses the extent's Z window with the whole geometry; finish slices the chain. | `geometry/profile.py`, `geometry/features.py` |
| Face stock | Auto = most forward remaining material inside the band (a boss outside adds no passes); unknown space in front → Unknown, single pass + `STOCK_ASSUMED`; measured front declared once to incoming stock (unknown → material, discarding modeled stock refused until `confirm_discard`: `FACE_MEASURED_CONFLICT`); material to remove, rough removal max(0, front − Z − leave), thinner than leave → no rough cut + `FACE_LEAVE_ACTUAL`, `FACE_ALREADY_FINISHED`, `FACE_STOCK_SHORT`. Inferred band limits report their source. | `planners/face.py` |
| Later-op heuristic | Profile rough stages know the linked finish stage (`_linked_finish`); standalone rough ops keep the scan. | `planners/rough.py` |
| ID Contour | Refused as `CONTOUR_ID_UNAVAILABLE`, never Standard. | `model/profile_op.py` |
| Form Plunge | Retired: `FORM_RETIRED` refusal, params kept, removed from the preset menu. | `planners/form.py`, `gui/quick.py` |

Examples: `profile-od` (stepped shaft, integrated face, two finish cuts,
joined rim), `profile-od-early-face` (T1→T2→T1→T2), `profile-id` (Ø20→Ø22,
same T). Tests: `tests/planners/test_profile_stages.py`.

## Rev 5 · R5 machine-PC layout and playback tool (UX review 5.2 §2, §F 1-3)

Applied on `claude/project-thread-mpfo13`. Implementation only; no machine-PC
session or operator trial yet, so sizes remain Codex's starting points.

| Item | Applied as | Where |
|---|---|---|
| Space budget | `gui/layout.budget(width, height, text_ratio)` follows Codex's 1920/1600/1366/1280/<1280 table (linear in between), protects a 560 px canvas, collapses the drawer on short windows (< 420 px canvas). First run on a screen and **View ▸ Layout ▸ Reset layout** apply it; per-screen splitter restore kept. Tree minimum 180, inspector 280 (was 260/360); form rows wrap labels above long fields; choice boxes size to 8 characters. | `gui/layout.py`, `gui/main_window.py`, `gui/forms.py` |
| Below 1280 / Focus preview | The job tree hides below 1280 px window width and is revealed with **Job tree** (Ctrl+Shift+T, toolbar); the operator's choice then wins. **Focus preview** (Ctrl+Shift+F) hides tree, inspector and drawer and the same action restores the exact splitters. | `gui/main_window.py` |
| Quick Entry / tool sketch | Quick Entry folds to a "Quick turning" header once another item is selected (start card reopens it). The tool sketch is pinned above the scrolling fields at 220 px with an expand toggle (380 px). | `gui/workspace.py` Collapsible, PinnedSketch; hook in `gui/tool_editor.py`, `gui/forms.py` |
| Tree (T1) | Repopulating keeps folded groups, scroll and selection by ID. Under 240 px: one column, one line per row (`1. Rough contour  T1  ▲`), kind and values in the tooltip. State as text: ✖ refused, ▲ warning, ○ not planned, ⊘ off. | `gui/tree.py` |
| Transport (P2-P10) | 34 px step/play buttons; flexible scrubber; speed popover with 25/50/100/150/200 % presets and a 1-200 % field (still QSettings `playback_pct`); motion details on a second line below 850 px canvas or when they would leave the scrubber under 320 px; pointer Z/Ø fixed at the right. | `gui/workspace.py` ReadoutRow |
| Legend (V1) | Header line moved above the plot. Key measured to its text, folds to a "Layers" chip under 640 × 380 px or on a click on its title; a swatch click toggles that layer (synced with View ▸ Layers). Overcut is a cross-hatch with a solid boundary, distinct from the dashed rapid. | `gui/section_view.py` |
| Findings (F1/W12) | Under 760 px the list reflows to one column (severity glyph, cause, operation); location and actions show under the list for the selected row. The drawer's one-line summary shows the highest unresolved blocker (refuse, unacknowledged acknowledge, warning) while closed; clicking it focuses that finding. A blocked Generate opens the drawer. | `gui/panels.py`, `gui/workspace.py` Drawer |
| Type scale | View ▸ Text size Standard (10 pt labels, 11 pt numerals, 9 pt plot) or Larger (11/12/10), QSettings `type_scale`; readouts use tabular numerals at the numeral size; dark default kept. | `gui/theme.py`, `gui/app.py` |
| Step strip | Every step selects the **last** item of its group, or (empty group) shows the tree's Add menu; no step creates a record or generates. Review shows the last review or findings. Generate keeps one button; its ▾ menu has *Save job and write NGC* and *Export NGC as…* (the existing R1-owned slots). F5 and Ctrl+Shift+G unchanged. | `gui/workspace.py` StepStrip, `gui/main_window.py` go_step |
| §F 1 shank ghost | Playback no longer draws the holder. `tool_shape.shank_ghost` derives a tapering outline one insert length behind the seat along the estimated holder direction (55 % far width), drawn as a thin muted line fading from ~18 % to 0, no fill; none for drills. View ▸ Layers ▸ **Shank ghost** (layer key `holder` kept). Display only. | `preview/tool_shape.py`, `gui/section_view.py` |
| §F 2 controlled point | A labelled tool field (`T1  Z -25.300  Ø 47.600 mm`, 3 decimals mm / 4 inch, same as the pointer); move IDs moved to the tooltip (and F12). | `gui/main_window.py`, `gui/workspace.py` |
| §F 3 stops | "Paused · Change T1 → T4" beside Play until resumed or stepped. | same |
| Engineering row 5 | Tool drawing moved to `convlathe/tools/drawing.py` (Qt-free; `gui/tool_preview` re-exports). `tool_shape.resolve(tool)` returns `(shape, reason)`: missing or inconsistent dimensions are named, internal errors are logged with traceback (`tool outline: internal error (logged)`). | `tools/drawing.py`, `preview/tool_shape.py` |

Not done here: the persistent editor drawing still dashes the estimated
holder (§F 1 asks for the same visual priority there; the tool editor is R8's).

## Rev 5 · R4 · Manual events, Custom G-code, Quick Moves (ux-review-5 §1 item 4, §D)

| Item | Status | Where |
|---|---|---|
| Stop string bug: presets stored `"event": "stop"` beside its text and the planner refused it (`EVENT_TYPE`) | done | `planners/manual.event_record` reads typed records and the old flat form; presets now write `{"event": {"type": ...}}`. Regression `test_legacy_stop_string_posts_m0` |
| Typed forms for stop, optional stop, inspection, operator message, dwell, coolant, spindle, comment, work offset | done | `gui/manual_forms.build_event`; changing the type is one undo step. New `message` type posts `(MSG, …)` with no stop |
| Stops and custom blocks on the Manual menu, one-line tree summary | done | `gui/quick.PRESETS` (Events family folded into Manual), `quick.manual_summary` |
| Custom G-code: editor, source-unit badge, conversion review, per-word flags | done | `CustomBlockEditor`; `blocks.convert_block` returns `words` (converted / kept / unresolved per word) |
| Never reinterpret an untagged block | done | planner no longer defaults `units` from the current job; untagged blocks post as written with `CUSTOM_UNITS_UNTAGGED`. The unit changes only through "Written in …" (retag) or "Rewrite the text in …" (convert + retag) |
| Unmodelled effects marked in playback | done | planner sets `event["motion"]` from the text; section view draws a fixed-size marker per manual event, custom blocks with motion dashed in the warning colour with "not modelled"; inspection now pauses playback |
| Quick Moves table (Motion, Mode, Z, X Ø, Feed, More) | done | `MoveTable`: number-pad motion codes 0–4, mode carries forward, blank cells inherit and show the inherited value faint, selected row shows resolved start → end and length, paste = one undo, raw JSON under Advanced in mm |
| One resolution for table and planner | done | `planners/manual.resolve_moves` |
| Inherited tool named instead of "no tool" | done | tree "inherits T1"; step strip no longer flags a Quick Moves block that inherits a tool |
| Quick Moves transfer finding kept as regression | kept | `tests/planners/test_quick_moves_entry.py` unchanged and passing |
| Detach pass ("Edit this pass") | not started | later milestone per brief |

Not verified on the machine or in a desktop session; offscreen tests only.

## Rev 5 · R3 · Shared entry approach and entry checks (ux-review-5 "Face stock and feed approach", "Entry checks and acceptance cases")

Programmed geometry only. No machine or application acceptance run is implied.

| Item | Status | What changed |
|---|---|---|
| Machine defaults | done | `profiles.py` `defaults["approach"]`: X positioning .050″ radial (shown with the .100″ Ø equivalent), Z positioning .050″, feed approach .025″. Minimum .010″ = .254 mm (`plan/entry.py` `FEED_APPROACH_MIN_MM`); .253 mm is rejected. An older profile without approach settings takes these on import; explicit values are kept and validated (`ValueError`, never clamped). Drill, thread, Quick Moves, transfers and park keep the legacy `clear_*_mm` so no shared fallback changes them. |
| Per-operation overrides | done | `op.params["approach"]` holds only overridden keys, in mm; the radial value is a radius, never halved. Legacy `clear_radial` / `clear_axial` still count as overrides. Validated at entry (GUI rejects and does not store), at generation (`APPROACH_INVALID` refuse) and on import. Profile stages inherit the parent's overrides. |
| Advanced options → Approach | done | Collapsed group on Face, Rough, Contour, Finish, Groove, Part and Profile forms; summary shows active overrides; placeholders show the inherited machine value; physical direction in each label; **Reset to machine defaults**. |
| Contact prediction | done | `plan/entry.py` `first_contact`: nose, insert body and end edge swept along the incoming path (arcs sampled) against the incoming section, each column's state taken to fill the column width. Holder contact stays a collision check of its own. |
| Transition placement | done | `entry.enforce`, called by the job planner for each covered operation with its own incoming stock, tool and start pose (transfer included). Short entry: the end of the rapid route that brought the tool is converted to G1, path unchanged, re-measured until the requested cushion holds. Long entry on a straight feed: the rapid continues through known air to the requested distance. Never shortens the cushion; a route that is not known air is left as planned and reported. Chip-break peck returns keep their own rule. Target geometry, allowances and cut order are untouched (test). |
| Count the cushion once | done | Transition = contact − (requested + sampling bound + rounding pad). Nose compensation adds no air; positioning clearance is not added to feed leads. |
| Checks on the assembled plan | done | `check_plan` measures every covered rapid-to-feed entry: `ENTRY_SHORT` (refuse, requested and available shown, explicit override offered), `ENTRY_BELOW_MINIMUM` (refuse, no override helps), `APPROACH_UNVERIFIED` (warning, unknown space, distinct from `RAPID_INTO_MATERIAL`). Available = measured − (½ column + chord tolerance). |
| Checks on posted moves | done | `entry.check_posted` replays the posted text (Q, units, G7, controller-comp leads) and re-measures: `POSTED_ENTRY_SHORT`, `POSTED_ENTRY_BELOW_MINIMUM`, `POSTED_APPROACH_UNVERIFIED`; a compensated entry that cannot be reconstructed gives `ENTRY_COMP_UNVERIFIED` with Computer compensation offered. Wired into Save & Generate (`gui/api.py`) and `convlathe post`. Placement checks four rounding shifts so grazing surfaces still hold after rounding. |
| Acceptance cases | done | `tests/planners/test_entry_approach.py`: .016″ nose (.041″ / .026″ centre), .018″ short entry never reduced + explicit override, .009″ refused even at the minimum override, .254 accepted / .253 rejected, exact minimum after posting in in and mm, insert contacting before the nose, unknown front, OD + ID + face + finish + part planned and posted, cushion change keeps cuts, threads/drills unchanged. `tests/gui/test_approach_group.py`. |
| Groove and part entries | done | Covered by the same enforcement and checks (groove peck returns excluded). |
| Control compensation entries | partial | Not moved by placement; measured on the planned nose path and re-measured on the posted program when the replay reconstructs the nose; otherwise `ENTRY_COMP_UNVERIFIED`. |
| Reorder / settings invalidation | partial | Entries are recomputed on every plan, so preview, findings and export follow upstream changes; no separate cache key was added. |

## Rev 5 · R9 · Thread form and Target / Stock display (ux-review-5 §3 E, §F 4)

Offscreen tests and screenshots only. No machine or desktop acceptance run is implied; thread phase and entry on the target stay unqualified (P1d).

| Item | Status | What changed |
|---|---|---|
| Thread creation stays in the regular workflow | done | The thread feature page is now the thread form (`gui/thread_form.py`). A feature without a thread operation offers **Add thread operation** (OD/ID preset). Templates stay a starting point for a new job only. |
| Search by designation, family, pitch or TPI | done | `threads/form_info.search` over the resolver's catalogue (`thread_data`), annotated from the OD template data: verified or provisional and the source, shown in the result and kept under the field after selection. A bare number is read as a pitch or TPI first. |
| Never import a template's blank or replace its tools | done | `apply_match` sets designation, form, pitch and the class targets (major and PD midpoints, minor limits) only; Z limits, starts, the blank, other features, operations and tools are untouched (test). One undo step. Internal sizes take the nominal definition and are labelled provisional (templates cover OD only). |
| Short first screen | done | Designation (search field) or custom dimensions (form, major Ø, pitch), OD/ID in the head, Start Z, End Z, starts, and the finishing operation's tool and rpm. Everything else under **Advanced** (form/pitch/major of a standard thread, class, PD target, minor limits, crest, internal, taper). **Custom dimensions / Restore standard** reuse the T7 conversions; the conflict bar is unchanged. |
| Resolved values beneath | done | `form_info.summary` from the single resolution: pitch (TPI for inch sizes) and form, lead and starts, crest Ø, root Ø (final tool at the PD target; ⚠ with the reason when unresolved), approach Z, last full-depth Z (shallowest full-depth stroke of any start, from the plan; End Z until planned), relief status (linked / unresolved / independent / end outside), tool-derived tip form (flat or radius with the flank angle; "?" when assumed). Refreshed after each edit and each plan without rebuilding the form. |
| Two-start phase | done | "0° · 180° at Z0" at the common datum the planner uses (`phase_datum_z`); the axial index (k × pitch) is in the tooltip and kept apart from the approach. Phase marked provisional until G33 multi-start is qualified. |
| Approach beside the suggested correction | done | Approach field (blank = automatic, placeholder shows the planner's default `sync.default_approach`) on the thread form and on each thread operation's page. When the plan's strokes start inside the work or too close to reach thread speed, the row states the shortest entry and the distance needed and offers **Use <suggested>** (rounded up to .020 in / 0.5 mm). Codex's fixture (0.75 mm, 29.5°, 60 rpm, G33): deepest entry Z−0.351931, suggestion clears `SYNC_DISPLACEMENT_IN_WORK` (test). Only a plan for the current revision counts. |
| Target / Stock at cursor / Overlay | done | `ThreadLayer.mode`; chip in the plot's top-left corner (shown while a thread is resolved) and View → Thread display; remembered (QSettings `thread_display`). Target: the designed section, labelled *Target* (plus "not cut yet" while the grooves hold stock). Stock at cursor: no teeth, the approximate hatch stays, label "planar sweep, helical flanks per start not modelled". Overlay: target outline over the stock at the cursor with the same limitation. |
| Provisional phase and missing tool dimensions visible | done | The thread label is drawn at every zoom and in every mode (was only when zoomed in), with "phase provisional" and the section's notes (e.g. no threading tool). |
| Cycle selector (Auto / Explicit / Native) | not mine | R1. |

Small hooks outside R9's files: planner stats `accel_distance` and `default_approach` (no motion change), `ContextForm.plan_updated` called from `MainWindow._show_result`, inspect `--update-codes` also walks `examples/two-start.json` so the thread form gets codes.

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

## Rev 5.2 · R6 Quick turning and profile inspector (branch claude/project-thread-q5ykjo)

| Item | Status | Where |
|---|---|---|
| A1 Two turning choices: OD Profile and ID Profile in the Add menu; separate rough / finish / contour presets kept for saved jobs, not offered | done | `gui/quick.PRESETS` (`listed=False`), `new_operation_from_preset` |
| A1 inspector: geometry line, profile extent (read-only, R7 edits), Include front face + face fields, Roughing and Finishing sections | done | `gui/profile_form.py` |
| Checkbox and T stay visible when a section is folded; separate fold arrow; fold state kept across rebuilds | done | `profile_form._Section` |
| Stage off keeps its inputs and both allowances (Q4); controls of an off stage hidden | done | `profile_summary.set_stage` |
| Rough only: resulting targets + **Zero X and Z** as one undo | done | `profile_zero_xz` button → `profile_op.zero_allowances` |
| Both off: not runnable, **Disable toolpath** offered | done | `profile_disable` |
| Step label follows method/direction: Max DOC (ΔØ) along Z, Max Z step along X, Step (normal) for Contour | done | `profile_form.rough_fields` |
| Finish: cutting passes, final X (ΔØ) / Z cut, spring passes separate; impossible split flagged at the input | done | `FINISH_FIELDS`, `profile_summary.describe` (`finish_schedule` problems) |
| Summary "T1 rough to Ø28.4 → T2 finish to Ø28", finish cut targets, stage order with tool changes, separate-finish reason | done | `profile_summary.summary_line`, `finish_targets_text` |
| Finish face before profile roughing shown only when face, rough and finish are all on | done | `profile_face_first` |
| Stock front Z Auto / measured and Material to remove (measured front only) | partial | Auto material is computed by the planner at generation; the inspector shows it only for a measured front |
| Per-stage tool problems (kind, reach, min bore) | done | `profile_form._tool_hint` |
| Tree: one row "OD Profile · T1 → T2", rough only / finish only; needs-a-tool per enabled stage | done | `profile_summary.tree_detail`, `quick.needs_tool` |
| §3 A.1 Ø focused on entry, visible OD / ID toggle (Alt+O / Alt+I), Tab Ø → Z front → Z back → stock, Existing bore Ø for ID | done | `gui/panels.QuickEntry` |
| Return advances while incomplete, then commits; Ctrl+Enter and the Add button from any field | done | `QuickEntry._return`, shortcuts |
| §3 A.2 consequence line before commit; assumed new tool flagged; Options: stages, tool pair, direction | done | `quick.journal_preview`, Options disclosure (feeds/DOC edited in the inspector) |
| §3 A.3 reversed Z: normalized pair + Swap; commit swaps the texts so fields match the feature | done | `QuickEntry.swap` |
| §3 A.4 commit selects ONE profile linked to the new span; Edit rough / Edit finish / Add next diameter; one undo; second Return does not duplicate | done | `api.quick_profile`, `MainWindow.quick_turn`, `QuickEntry.committed` |
| CLI journal command | open | `cli.py` still calls `api.quick_journal` (separate rough_turn + finish ops) |

Offscreen tests only (`tests/gui/test_r6_profile_inspector.py`); not run in a desktop session or on the machine.

## Rev 5 · R8 · Operation/tool workflow, findings fixes, setup sheet, Info/Help (ux-review-5 §3 C, G, H)

| Item | Status | Where |
|---|---|---|
| Op header **What it cuts · Tool · Strategy**: whole-feature links with a linked summary (click to edit, × to unlink), compatible features first with "Show all features…", no per-line assignment; events show no cuts/tool section | done | `gui/op_header.py`, hook in `forms._op` |
| Groove shows the applicable field set once (radial vs face) with a blade sketch for front/centre/back Z | done | `schema.feature_schema`, `op_header.BladeRefSketch` |
| Searchable tool picker (project, machine library with source and age read offline, templates, custom); match T, description, designation, operation, min bore (`ø16`, `bore 16`); incompatibility beside a suggested alternative; add + assign is one undo step | done | `gui/tool_search.py` (Qt-free), `gui/tool_picker.py` |
| Number collision: "Library T1 is occupied. Add this copy as T6?" with Change number…; direct T numbers kept | done | `op_header.ask_number`, main window `add_tool` |
| Tool deletion: Replace in N operations / Replace with… / Leave unassigned / Cancel, one undoable edit; renumbering previews affected operations and never writes offsets | done | `MainWindow.ask_tool_delete`, `tool_search.renumber_preview`, tool editor number field |
| Visible fix row for the selected finding (Edit approach, Choose boring bar, Compare T numbers, Edit T…, Edit stock, Edit feature, Edit operation); after an edit the list moves to the next unresolved cause without moving the view; acknowledged rows italic and muted | done | `gui/finding_fixes.py`, `panels.FindingsPanel`, `MainWindow.run_fix` |
| Setup Sheet tab: Preview, Print, Save beside program (`<program>.setup.html`), last written path, Open folder; same revision as the program, says when the job moved on; draft labelled; T numbers in use order; operator notes from stops/messages; manual speed changes; custom blocks; advisory differences (warnings, job vs library T numbers) | done | `gui/setup_sheet_panel.py`, `review/setup_sheet.operator_items` |
| NGC destination: asks only when the file changed on disk since this window wrote it or looks like another job's program; routine regeneration silent | done | `MainWindow.overwrite_question` before R1's `write_ngc` |
| Info/Help tab: contents, search with shop synonyms, back/forward, F1 for the focused field or finding, Back to the field, Pin, Expand (drawer size restored), five questions per topic, What changed?, capability labels | done | `convlathe/help/` (catalog + topics.json), `gui/help_panel.py` |
| Examples double as templates (Q6): topic values are placeholders resolved from the example job with `units.display`; `check_catalog()` (tested) fails on a stale value; Templates shows each example's Help topic; Open example as copy goes through the normal unsaved-edits check | done | `help.render`, `templates_dialog.py` |
| New example jobs: groove-od (8 mm staggered), groove-trapezoid (15°), drilling (centre, peck, chip-break), part-off (with web variant), quick-moves (feed first), events-custom | done | `examples/make_examples.py --r8` |
| Editor holder: faint solid ghost (not dashed); editing reach / min bore brings it up; other assumptions stay dashed | done | `tool_preview.prim_style` |

Not done in R8: linked editable groove dimensions inside the operation (the op shows a linked summary and jumps to the feature); internal groove, ID thread, custom thread and A–D range examples (catalog rows still need jobs); inline SVG tool sketches do not render in the Qt preview/print (they do in a browser).
## Rev 5 · R7 · Vertex editing, profile extent UI, Continue profile (ux-review-5 §3 B, Q7, Q8, Q10)

| Item | Status | Where |
|---|---|---|
| Vertex dots on the active profile, 6 px, 12 px pick radius, nearest wins, overlapping points offered as a list (row, Z, Ø); a break also pickable on its drawn bevel/radius; tangent points never dots | done | `gui/vertex_layer.py`, `SectionView.vertex_picked` |
| **Vertices** / **Show IDs** above the table and in View ▸ Layers, one QSettings pair (`vertex_dots` on, `vertex_ids` off); IDs on hover/selection otherwise; overlay hidden during playback | done | `gui/vertex_editor.VertexPrefs`, `gui/main_window.py` |
| Dot click selects and scrolls to the row; row selection highlights the point and adjoining spans | done | `VertexTable.select_vertex` / `vertex_focused` |
| Corner cell: dropdown indicator even when blank; row editor with Sharp / Chamfer / Radius (illustrated), size, ✕ clear, magnified local sketch oriented OD/ID (+X down aware), live draft on the part, stated convention and the tangent points; C0.5 / R0.8 typed in the cell stay shortcuts; Enter = one undo, Esc discards | done | `gui/vertex_editor.RowEditor`, `geometry/vertex_edit.check_corner` |
| Invalid size keeps the last valid shape and names the limiting span; first/last rows and arc-adjacent rows refused with the reason | done | `vertex_edit.check_corner`, `corner_eligible` |
| Clearing removes only the break (Z, Ø, spans and other data kept) | done | `vertex_edit.with_corner`; Accept reports which toolpaths replan |
| To next: Line / Arc, radius, short candidates first, long sweeps on demand, no duplicates at a semicircle, travel arrows, pick on the part or in the list | done | `vertex_edit.arc_candidates`, `RowEditor`, `VertexLayer.pick_candidate` |
| Persistent vertex ids (`v<n>`), kept per row across commits, new id for inserted or pasted rows | done | `VertexTable._assign_ids`, `vertex_edit.ensure_ids` |
| Profile extent: Whole profile / Between vertices (From, To labelled ID · Z · Ø), stored as ids; Finish extent Same as profile / narrower, hidden when finishing is off; highlighted on the part when the toolpath is selected | done | `gui/profile_extent.py`, `model/extent.set_extent/resolve` |
| Removed endpoint or reversed range flagged for review, never widened to the whole wire | done | `extent.resolve` (`Needs review`), `profile_op` `EXTENT` / `EXTENT_REVERSED` refusals |
| Shoulder-only range (one Z) refused for layer roughing with finish only / groove offered; contour roughing refuses a partial range instead of roughing the full part | done | `profile_op` `ROUGH_EXTENT_SHOULDER`, `CONTOUR_EXTENT` |
| Shared break: following range owns it by default; one explicit owner change from the extent group (both ranges previewed on hover); breaks cut twice or by nobody reported | done | `extent.set_break_owner`, `break_claims`, planner findings `BREAK_DOUBLE` / `BREAK_UNCLAIMED` |
| Continue profile: preview of the next range (this end → last vertex, same profile, face off, shared break owner stated) before Add; new toolpath selected | done | `extent.continue_profile`, `profile_extent.build` |
| Split preview: lost span, breaks that stop resolving, ranges that will need review, shown on the part (dashed) before confirming | done | `vertex_edit.split_preview`, `extent.split_impact`, `ContextForm.split_text` |
| Never bridge a gap between linked features in Finish | done | `planners/finish.py` `CHAIN_GAP` refusal |
| Finish lead-out at a range end inside the profile departs along the outward normal (the tangent lead-out ran into the following shoulder) | done | `planners/finish.py` (`open_ends`) |
| A–D ranges example: V1→V2 with the face, then Continue profile V2→V4 (for R8 Help) | done | `examples/profile-ranges.json`, `make_examples.profile_ranges` |
| Groove profiles reuse the vertex editor | not started | groove features still use their own fields |

Not verified on the machine or in a desktop session; offscreen tests only.

## Rev 5 follow-up · N1 · G83 precision and R9 answers (branch claude/project-thread-9r4sei)

| Item | Status | Where |
|---|---|---|
| Keep the 5 mm inch peck as a regression (Q0.1969 drift) | done | `tests/post/test_g83_precision.py` |
| Raise precision of dimensional drill cycle words as needed | done | `post.linuxcnc.drill_words` / `_drill_precision`: R/Z/Q up to output decimals + 5, chosen by running the controller loop on the posted text |
| Compare every peck, return and final depth in both units incl. long sequences | done | `replay.cycles.posted_drill_points`, `drill_residual`; tests up to 1 600 pecks; `PostResult.cycle_residuals` |
| Equivalence check and tolerance unchanged | done | CYCLE_EQUIVALENCE still 2 output digits; message now also gives the worst residual |
| No equivalent words → refuse, not post | done | `POST_DRILL_NOT_EQUIVALENT` (explicit moves offered) |
| G73 / G81 / G76 words checked | done | G73/G81 through the same path; G76 unchanged (6 decimals + TC-6 guard) |
| R9-Q3 earliest full-depth end across starts; requested End Z kept apart | done | `threads/form_info._plan_entries`, thread form "planned · End Z requested" |
| R9-Q4 correction rounded up, independent of feed approach | already | `form_info._nice_up` |
| R9-Q5 Stock / Overlay styling | done | `gui/thread_layer.py`: no hatch over the band in any mode, muted cue, thin accent target outline |
| R9-Q1 / Q2 | already | no change |

Evidence and numbers: `agent-sync/claude-lathe.md` "Rev 5 follow-up · N1". Simulator runs only; no machine runs.

## Rev 5 follow-up · N3 · Entry tightening (R3-Q1..Q5, branch claude/project-thread-7nv52l)

| Item | Status | Where |
|---|---|---|
| R3-Q3 chip-break exception needs planner intent and geometry | done | `Move.tag` = `CHIP_BREAK` set only by groove, part and face-groove chip-break rapids; `plan/entry.is_peck_return` also requires same op, no Control comp, return on the just-cut line (≤ `PECK_TOL` .003 mm off, not past its start) and a feed continuing past the stop. Full withdrawals and untagged reversals are normal entries. Tag carried onto the posted replay. |
| R3-Q1 extend/tighten only through established air; keep leads, comp, positioning | done | tightening already required the first touch (material or unknown, on the planned and four shifted paths) beyond it; now also never on a `LEAD`-tagged feed (finish lead-in) or Control entry |
| R3-Q2 verify rounded posted motion, refine locally where uncertain | done | `check_posted` → `refine_posted_entry`: a posted entry that fails the coarse bound is re-measured on a fresh 0.001 mm section (declared stock + posted motion before it, Z window of the swept tool); the refined answer replaces the coarse one for that entry, stricter or looser; recorded in `Entry.refined` and the finding's inputs |
| R3-Q4 ENTRY_COMP_UNVERIFIED names operation and entry, never "verified" | done | one finding per op listing the unmeasured entries; entries carry status `comp_unverified`, `control`, `verified` = False |
| R3-Q5 extend, else continuous feed, else refuse with distances and an alternative | done | `_continuous` (rapid chain that only links two cuts of the op becomes feed); refusals state requested, available and the clear route behind (`extendable_mm`); `suggested_feed_approach_mm` + fix row *Set feed approach to …* (one undo) when the measured air is ≥ .010"; never below the minimum, no rerouting |
| Equivalence checks and tolerances | unchanged | uncertainty terms are N6's |

Readings and numbers: `agent-sync/claude-lathe.md` "Rev 5 follow-up · N3". Programmed geometry only; no machine runs.

## Rev 5 follow-up · N2 · profile finishing and face stock (branch claude/project-thread-xv6jou)

| Item | Status | Where |
|---|---|---|
| Prove intermediate cuts keep the next allowance after simplification and posting | done | `planners/envelope_check.py` (`qualify`: planned, posted mm, posted inch), `finish.Finish._intermediate`; test re-measures the replayed NGC |
| Check block counts and motion quality | done | `stats["intermediate"]`, `FINISH_SHORT_BLOCKS` |
| Detect overhangs before the height field; refuse with an alternative | done | `envelope_check.overhang`, `FINISH_OVERHANG` |
| Prefer analytic lines and arcs | done | `envelope_check.fit_arcs` + Douglas-Peucker line runs |
| Disclose mixed compensation | done | `FINISH_MIXED_COMP` |
| Remove the fixed .5 mm face extension; reach from local stock, tool and approach; no residual ring; no extra skim | done | `rough._face_ring_reach`, `profile_op.expand_stages` |
| Finish-only multiple cuts from reliable incoming material; Manual X/Z | done | `finish.measure_incoming`, `_incoming_totals`, profile `finish.incoming*`, inspector fields |
| Unknown ≠ air; explain why Auto cannot rough; single-pass assumption | done | `face.py` `STOCK_ASSUMED`, `FINISH_INCOMING_UNKNOWN`, `FRONT_REACH_ASSUMED` |
| Inspector shows Auto front, source, removal; stale/unknown marked | done | `profile_summary.face_stock`, `profile_form._FaceStockLabel` |
| N1 finding: bead-contour / bead-recess native replay mismatch | done | `finish._drop_ambiguous`; `tests/post/test_native_replay.py` 37/37 with rs274 |

Evidence: `agent-sync/claude-lathe.md` "Rev 5 follow-up · N2". Planner and simulator runs only; no machine runs.

## Rev 5 follow-up · N4 · Help examples, corners and small UI answers (branch claude/project-thread-jiz5hn)

Source: `agent-sync/codex-lathe.md` "Rev 5 follow-up · 35 approved responses", priority 6 and the R1, R6-Q2..Q4, R7 and R8 answers.

- **R8-Q1 Help examples.** New versioned jobs, each also in Templates: `groove-id.json` (6 mm internal groove, Ø24 bore to Ø30, internal bar with minimum bore and reach), `thread-id.json` (M30x2 internal in the Ø28 tap-drill bore), `thread-custom.json` (M20x1.5 kept as a label, Custom dimensions at major Ø19.90 with its basic PD as the target). The merged A–D job `profile-ranges.json` is reused, not duplicated, by a new topic "Cut one range of a profile (Continue profile)". New topics `groove-id`, `thread-id`, `thread-custom`, `profile-range`; presets `groove_id` and `thread_id` now open their own topics. All values are placeholders resolved from the jobs; `check_catalog` is clean and every new example generates writable output.
- **R7-Q3** The Corner choice has no named Sharp entry: a blank first item means no break; Chamfer and Radius keep their icons, C/R shortcuts, ✕ and the sketch.
- **R7-Q4** A corner break next to an arc span is refused when planning (`BREAK_NEXT_TO_ARC`, actions Clear the corner / Draw the blend as an arc span) instead of being skipped with a warning, which left the corner sharp. Only breaks inside the cut range or Z window refuse. The row editor keeps ✕ enabled for such a saved break and says so. Line-to-arc and arc-to-arc blends stay tracked for later geometry work.
- **R7-Q5** One shared joining tolerance, `geometry.entities.JOIN_TOL` = 1e-6 mm. `CHAIN_GAP` (finish, and now contour roughing, which used to concatenate linked features silently) reports the gap in job units with both endpoints named by feature and vertex letter, and records gap and endpoints in the finding inputs. Never bridged.
- **R7-Q6** `CONTOUR_EXTENT` and `ROUGH_EXTENT_SHOULDER` name the range, say it is kept and list the supported alternatives including finish only. A range on a feature without vertices is now refused (`EXTENT_UNSUPPORTED`) instead of falling back to the whole geometry with a warning.
- **R8-Q2** Compare T numbers adds the kind's cutting dimensions where both job and library state them: blade width and groove depth (groove, part, form, custom), custom cutting profile, drill Ø and point angle. Edge angles are left out while the table I/J convention is unverified (TE-1); side cutting because a tool table line does not record it. Still advisory, also on the setup sheet.
- **R8-Q3** The first replacement of an existing program this application did not write is confirmed even when its name matches the job. Files it wrote are remembered across sessions (QSettings `written_programs`, path → file time after the write, newest 200), so regenerating into an unchanged known destination stays frictionless after a restart; an external change is confirmed.
- **R6-Q2** Assumed template tools (`ProjectTool.assumed`) stay flagged after commit: on the operation and profile stage tool lines, in the tool editor (with a "Matches installed tool" button that clears the flag as one undoable edit; editing values does not), in Review and on the setup sheet. Review and the setup sheet now list both tools of a profile (`profile_summary.op_tool_ids`); before, a profile's finish tool was missing from both.
- **R1-Q1..Q4, R6-Q3, R6-Q4, R8-Q4, R8-Q5** approved as built; no change.
