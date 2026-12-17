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
| `face` | `z`, `d_outer`, `d_inner`, `doc`, `feed`, `rpm`, `finish_leave` | P2 |
| `rough_turn` | `side` od/id, `direction` z/x, `doc`, `leave_radial`, `leave_axial`, `depth_mode` equal/max_first/balance_last_two, `min_doc`, `feed`, `rpm`, `z_front`, `z_back`, `stock_d` | P2/P3 |
| `finish` | `side`, `passes`, `leave`, `feed`, `rpm`, `comp` computer/control/off, `lead_in`, `lead_out` | P2 |
| `drill` | `diameter`, `z_start`, `depth`, `peck`, `retract` full/chip_break, `feed`, `rpm`, `native` | P2 simple |
| `groove` | feature `groove` + `strategy`, `step`, `peck`, `leave_wall`, `leave_floor`, `finish` | P4 |
| `part` | `z`, `datum` finished_face/front/back/center, `d_stop`, `chamfer`, `feed_reduce_d`, `separation_pause` | P4 |
| `thread` | feature `thread` + `passes`, `first_doc`, `infeed_angle`, `spring_passes`, `native` | P4 |
| `quick_moves` | `moves`: list of {kind, z, d, inc, feed, arc} | P2 simple |
| `event` | `event`: stop/inspection/dwell/spindle/coolant/comment/retract/work_offset/custom | P4 |
