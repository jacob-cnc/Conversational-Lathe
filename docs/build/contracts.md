# Build contracts (implementation 0.3, started 17 December 2026)

Jacob authorized implementation on 17 December 2026 ("merge and begin
building"). The build follows [architecture 0.2](../architecture.md). This page
fixes the interfaces that parallel workstreams code against. Change a contract
only through the integration branch, and say so in the PR.

**Integration branch:** `claude/project-thread-nzq8j0`. Each workstream
branches from it and opens a PR back into it. Never force-push another
workstream's branch.

## Hard rules

* The core (`convlathe/` outside `convlathe/gui/`) imports the standard library
  only. Qt lives in `convlathe/gui/`. Python ≥ 3.11 (target 3.13, fallback 3.11).
* Storage is millimetres. `z` is axial, `r` is physical radius, `d` is diameter.
  `Job.units` is display and output only. Feeds are mm/rev unless a key ends
  in `_min`.
* Section frame: z to the right, r up. Counter-clockwise there is G3 in G18.
* Plan moves are **nose-centre** positions. The post turns them into the
  controlled point (imaginary tip for Computer and Off, nose centre path with
  G41/G42 for Control).
* Planners never add startup, tool change or park motion. The job planner does.
* Report what you cannot do as a `Finding`, never as an empty success.
* Direct T numbers end to end. No measured offsets or wear anywhere in CAM.
* Manual spindle on Industry ZX: no CSS, S is advisory, `M3` enables encoder
  feedback for G95.

## Computational accuracy

Jacob approved **0.001 mm (1 µm) or better** as the maximum absolute computational error for motion-critical geometry. This covers remaining stock boundaries, roughing and intermediate finishing envelopes, compensated paths and predicted distance to first material contact. Apply the limit to the resulting calculation across all approximation steps. Grid spacing alone does not establish accuracy.

Claude owns the implementation choice. Use whichever method meets the requirement efficiently. Preserve analytic geometry where practical. Display refinement must never change planning or validation. Use sufficient posting precision to preserve the calculated geometry and check rounded output separately. Keep machine accuracy and uncertainty about actual stock distinct from computational error.

Compare against analytic or independently finer references. Report worst errors, changed motion decisions, regeneration time and memory. Include thin features between samples, shallow tapers, arcs, grazing contact and long parts. Flag unresolved cases explicitly. This is an acceptance requirement pending verification.

## Modules and owners

| Module | Contract | Owner |
|---|---|---|
| `units.py` | `Units`, `Kind`, `to_internal`, `from_internal`, `fmt` | core |
| `model/document.py` | `Job`, `Setup`, `Feature`, `ProjectTool`, `Operation`; unknown keys kept in `extra` | core |
| `model/io.py` | `save(job, path) -> sha256`, `load(path) -> Job`, atomic writes | core |
| `geometry/entities.py`, `profile.py`, `offset.py`, `features.py` | `Line`, `Arc`, `Chain`, `build_chain`, `offset_chain(chain, d)` (left of travel for d > 0), `feature_chain(feature)` | core |
| `plan/moves.py` | `Move`, `MoveKind`, `Purpose`, `OpResult`, `Plan` | core |
| `planners/base.py` | `@register(type)` class with `plan(op, ctx) -> OpResult` | core (interface), planners stream (implementations) |
| `profiles.py` | `MachineProfile`, `INDUSTRY_ZX`, `get_profile` | core |
| `validation/findings.py` | `Finding`, `Severity`, `blocking()` | core |
| `material/section.py` | `Section.from_setup`, `copy`, `state`, `apply(moves, tool) -> [Contact]`, `radial_extent`, `bands` | material stream |
| `post/base.py` | `post(plan, job, profile, units=None) -> PostResult` with line map and digest | post stream |
| `replay/base.py` | `replay(text, profile, tools=None) -> ReplayResult` | post stream |
| `plan/job_planner.py` | `plan_job(job, profile=None) -> Plan` | core |
| `gui/` | PyQt5 client over the headless API | GUI stream |

## Operation types (planner registry names)

| type | params (mm) | phase |
|---|---|---|
| `face` | `z`, `d_outer`, `d_inner`, `doc`, `feed`, `rpm`, `leave_z` (legacy `finish_leave`), `stage` both/rough/finish, `stock_front` (None = Auto, number = measured), `confirm_discard`, `direction` inward/outward, `passes`, `final_z`, `spring` | P2, rev 5 R2 |
| `profile` | OD / ID Profile with stages (rev 5 R2, `model/profile_op.py`): `side`, `extent` {start, end}, `leave_radial`, `leave_axial`, `face` {enabled, finish_first, z, d_outer, d_inner, doc, stock_front, confirm_discard}, `rough` {enabled, tool_id, strategy standard/contour, direction, doc, feed, rpm, ...}, `finish` {enabled, tool_id, passes, final_x, final_z, spring, feed, rpm, comp, extent}. Expanded by the job planner into stage requests `parent#face_rough`, `#face_finish`, `#rough`, `#finish` | rev 5 R2 |
| `form` | retired (rev 5 §6): plans nothing, `FORM_RETIRED` refusal; saved params kept | — |
| `rough_turn` | `side` od/id, `direction` z/x, `doc`, `leave_radial`, `leave_axial`, `depth_mode` equal/max_first/balance_last_two, `min_doc`, `feed`, `rpm`, `z_front`, `z_back`, `stock_d` | P2/P3 |
| `finish` | `side`, `passes`, `leave`, `feed`, `rpm`, `comp` computer/control/off, `lead_in`, `lead_out`; schedule mode (rev 5 R2) when `schedule` or `leave_radial`/`leave_axial` are set: `final_x` (radial), `final_z`, `spring` | P2, rev 5 R2 |
| `drill` | `diameter`, `z_start`, `depth`, `peck`, `retract` full/chip_break, `feed`, `rpm`, `native` | P2 simple |
| `groove` | feature `groove` + `strategy`, `step`, `peck`, `leave_wall`, `leave_floor`, `finish` | P4 |
| `part` | `z`, `datum` finished_face/front/back/center, `d_stop`, `chamfer`, `feed_reduce_d`, `separation_pause` | P4 |
| `thread` | feature `thread` + `passes`, `first_doc`, `infeed_angle`, `spring_passes`, `native` | P4 |
| `quick_moves` | `moves`: list of {kind, z, d, inc, feed, arc} | P2 simple |
| `event` | `event`: stop/inspection/dwell/spindle/coolant/comment/retract/work_offset/custom | P4 |

## Additions (19:08 UTC, integration)

* `Move.ref`: `"centre"` (default, nose centre) or `"tip"` (already the
  controlled point: threading, drilling, Quick Moves). The post shifts only
  `ref == "centre"` moves.
* THREAD moves: `feed` = axial lead (mm/rev); `cycle["k"]` = the K to post
  (already taper-corrected, C3). Post inch K with 6 decimals.
* G76 CYCLE moves: `cycle = {"g": "G76", "p": lead, "z", "i_radius",
  "j_radius", "k_radius", "r", "q", "h", "e", "l", "start", "phase_deg"}`;
  lengths in radius mm (L5: the post decides G7 diameter handling).
  `expand` holds the expected explicit passes.
* Drilling CYCLE moves (W1): `cycle = {"g": "G83"|"G81"|"G73", "z", "r", "q", "f"}` in mm.
* Events: `event["type"]` in `first_tool`, `tool_change`, `spindle`,
  `stop`, `optional_stop`, `inspection`, `dwell`, `coolant`, `comment`,
  `custom` (with `text`, `units`), `work_offset`, `separation`.
  `first_tool` = physical setup confirmation + `T M6 G43`; `tool_change` is
  emitted only by the job planner, after a park transfer.
* `convlathe.blocks.convert_block(text, src, dst)`: the post must use it for
  custom blocks whose `units` differ from output units, and surface
  `ambiguous` as findings.
* `convlathe.model.service.DocumentService`: transactions, undo/redo,
  save/Save As with external-change detection, ten explicit revisions,
  recovery drafts. The GUI should wrap this rather than keep its own model.
* `convlathe.regen.Regenerator(on_result)`: background planning with stale
  results dropped. GUI marshals `on_result` to the Qt thread.
* `convlathe.api.quick_journal(job, d, z_front, z_back, stock_d, ...)`.
* `plan.section` (set by `plan_job`) is the predicted outgoing material.

## Additions (21:45 UTC, native replay)

* `convlathe.replay.native`: `native_replay(text, profile, tools, rs274=None,
  ini=None) -> NativeResult` (a `ReplayResult` from LinuxCNC's rs274),
  `compare_plan(plan, post, native)`, `compare_replays(ours, native)`,
  `check_job(job, units=None)`. rs274 from `$CONVLATHE_RS274` or PATH.
  Simulator only: never qualification evidence. See
  [native-replay.md](native-replay.md).

## Answers to W2 questions (integration, 19:15 UTC)

* W2-Q1: renamed to `MachineProfile.x_limits_r_mm` (radius). Done.
* W2-Q2: grooving and parting tools reference the **back (-Z, chuck-side) corner
  nose**; the blade extends +Z by `width`. W1 and W3 use this. Override with
  `extra["ref_corner"] = "front"`.
* W2-Q3: holder and edge length stay in `ProjectTool.extra` for now.
* W2-Q5: agreed.
* W2-Q6: the job planner writes `event["tool"]` (and `event["previous"]` on changes).

## Additions (21:30 UTC, profile grooves and controller services)

* Groove features become profile grooves (G05) with `params["profile"]`
  (vertex dicts as for `profile` features, across the groove) or the
  trapezoid shorthand `wall_angle` (deg from radial), `floor_corner`,
  `top_corner` on the usual `z_ref`/`ref_edge`/`width` (top opening) and
  `d_floor`. Op params: `leave` (disk offset, default 0.1 with finish),
  `step`, `strategy`, `peck`, `retract`, `finish`, `finish_feed`,
  `residual_tol` (0.02), `intent` (partial default | rough | cleanup |
  rough_finish | complete). Codes: `PROFILE_UNREACHABLE` (refuse, only
  with `intent: complete`), `PROFILE_PARTIAL`, `PROFILE_STEPPED`, `PROFILE_INVALID`.
  `feature_chain` returns the profile chain for display.
* `convlathe.controller` (stdlib, no CAM metadata needed):
  `check_readiness(text, table, setup=None, start_line=1, loaded_tool=None)
  -> Readiness` (M10); `sync_segments(text, profile)`,
  `precheck(text, profile, rpm, operation_of=None, run_up=None) -> [Finding]`
  and `diagnose(Snapshot, segments, profile) -> Diagnosis` (M12). Joint map
  for Industry ZX: joint 0 = X, joint 1 = Z.

## Additions (W1-Q2 background checks)

* `plan_job(job, profile=None, section=None, checks=True)`. `checks=False` is
  the interactive preview. It gives the same moves and material removal, but
  skips holder contact testing (`Section.check_holder = False`) and does not
  run `check_plan`. The returned plan has `Plan.checks_pending = True`.
* `plan.job_planner.run_checks(plan, job, profile=None, section=None) -> [Finding]`
  runs `check_plan` replayed from the pre-machining section. It is safe on a
  worker thread with a job snapshot and does not modify the plan.
* `Regenerator(on_result, debounce_s, on_checks=None)`. With `on_checks`, a
  request first delivers the fast plan (`Result.phase == "plan"`). It then
  delivers that plan's checks (`phase == "checks"`, `findings`). A newer
  request drops both.
* Output gate: a plan with `checks_pending` must have `run_checks` completed
  before posting. The desktop posts from a plan whose background checks
  finished for the current revision, and otherwise plans with checks inline.
* `validation.checks.CheckCache` is the per-operation check memo. Use it as
  `check_plan(..., cache=cache)` or `run_checks(..., cache=cache)`. Each entry
  is keyed by the incoming material digest, tool position, active and
  reported tools, the operation's moves, its record and features, all tool
  records, the machine limits and the face Z. A hit restores the outgoing
  state and replays the recorded findings, so findings are identical with or
  without the cache. The Regenerator keeps one cache across revisions.

## Additions (rev 5 R2, profile stages)

* Stage IDs: a profile stage is planned as its own unit with id
  `<parent op id>#<stage key>`. `Move.op_id`, `OpResult.op_id`,
  `Plan.incoming` keys and NGC section headers use the stage id;
  `Job.operation(stage_id)` resolves to the parent; `model.profile_op`
  has `split_stage_id`, `parent_id`, `stage_label`. Findings keep
  `op_id` = parent and carry `Finding.stage` (included in the key only when
  set, so existing acknowledgments keep their keys). `Plan.stages[parent]`
  holds the resolved sequence and summary (extent, face join and reason).
* A measured face front is reported by the face planner in
  `stats["declare_front"]` and applied once by the job planner to the
  incoming section (`planners.face.declare_front`) before it is recorded.
* `OpResult.stats["parent_id"]` / `["stage"]` on every planned unit.
* Extent slicing: `geometry.profile.slice_extent`, `build_chain_tagged`,
  `resolve_vertex` (index, stored vertex `id`, or label A, B, ...),
  `geometry.features.extent_chain`, `feature_vertices`. A vertex dict's
  `break_owner: "previous"` overrides Q8's following-segment default.
