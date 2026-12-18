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
| Groove profiles reuse the vertex editor | not started | groove features still use their own fields |

Not verified on the machine or in a desktop session; offscreen tests only.
