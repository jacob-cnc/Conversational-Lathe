# Parallel workstreams (implementation 0.3)

Every stream: clone `jacob-cnc/Conversational-Lathe`, start from branch
`claude/project-thread-nzq8j0` (the integration branch), read
[contracts.md](contracts.md) and [architecture 0.2](../architecture.md), work on
your session's own branch, and open a PR **into `claude/project-thread-nzq8j0`**
(not main). Stay inside the files you own; if you need a contract change, say
so in your PR description and keep the change minimal. Testing is
intentionally light: a few pytest cases per module in `tests/<stream>/`.
Core imports stdlib only. Post open architecture questions in the PR and in
`agent-sync/claude-lathe.md` (append under your stream's heading).

## W1 · Operation planners (turning, holes, grooving, parting)

**Owns:** `convlathe/planners/` except `base.py` and `thread.py`; `tests/planners/`.

Implement registered planners for `face`, `rough_turn` (OD and ID, Z-axial
and X-radial layers, equalized / max-first / balance-final-two depth schedules,
independent radial and axial leave, protected intervals so a pass never
crosses a bead, residuals reported as findings), `finish` (one or more
passes along `offset_chain` of the feature chain by nose radius; `comp`
computer/control/off sets `Move.comp`; lead-in and lead-out), `drill`
(explicit pecks plus a `CYCLE` move with `cycle={"g": "G83", ...}` and the
expected detail in `expand`), `groove` (plunge, progressive, staggered;
wall/floor leave; blade width; lateral only when `tool.lateral`), and `part`
(datum finished_face/front/back/center with blade-width correction, `d_stop`
web, optional chamfer, feed reduction, separation event `{"type":
"separation"}` when cutting to centre and `separation_pause`).

Moves are nose-centre (z, r) mm. Use `ctx.material.radial_extent` when stock
is known; otherwise use the operation's `stock_d` and say the stock source in
`OpResult.stats`. Never emit tool change, startup or park motion. Each pass
gets `pass_id`; use `Purpose` correctly (entry, cut, link, exit). Default
links: minimum retract (clear radial by `profile.defaults["clear_radial_mm"]`).

## W2 · Material section and validation checks

**Owns:** `convlathe/material/`, `convlathe/validation/checks.py`, `tests/material/`.

Harden `Section` (keep its public signatures): model the insert edge and
holder above the nose so a pass leaves no phantom ring of material (today a
Ø32 → Ø31.2 pass leaves a thin band above the nose disk), configurable
resolution, multiple bands, thin lands, unknown regions, detached bodies at
parting, and a polygon export for display (`outline()` returning closed (z, r)
loops per state). Raw contacts stay separate from display thresholds: a 0.003
in sliver must survive next to a thick hit with a 0.004 in display threshold
(P1c). Then write `validation/checks.py: check_plan(plan, job, profile,
section) -> list[Finding]`: rapid into known material (REFUSE), rapid through
unknown (WARNING, "unchecked"), feed beyond tool reach or bore entry, travel
outside profile limits, residual stock above leave (INFO with location),
X below 0 crossing centre on OD tools.

## W3 · LinuxCNC post, replay and controller-side review

**Owns:** `convlathe/post/`, `convlathe/replay/`, `convlathe/tools/`,
`convlathe/review/`, `tests/post/`.

`post/linuxcnc.py: post(plan, job, profile, units=None) -> PostResult`.
Follow the Industry conventions (Industry-CAM-Engine `outputs/gcode_writer.py`
@ ff97050): `%`, safety line `G20|G21 G7 G18 G40 G49 G80`, `G90 G95`,
`S<rpm> M3` (manual spindle: S is advisory, M3 enables encoder feedback),
manual change `M5 M0` + `(MSG, ...)` + `T<n> M6` + `G43`, end `M5 M30 %`.
Convert nose-centre moves to the controlled point: Computer and Off emit the
imaginary tip (`centre + nose_radius * tool.tip_dir()`), Control emits the
reference profile with G41/G42 and a lead move, G40 on exit. Diameter words
in G7. Arcs with I/K (I is radial, never doubled). THREAD moves become G33 K
with **6 decimals** in inch (C3); CYCLE moves emit their native words. Write
optional `; CAM_TOOL_V1 T1 UNIT=in INSERT=CNMG NR=0.008 Q=3` comments.
Fill `line_map`, `move_lines` and a sha256 digest.

`replay/interp.py: replay(text, profile, tools=None) -> ReplayResult`, written
independently of the post. `tools/`: LinuxCNC `tool.tbl` read/write
(preserving the Industry `;ice=2|...` comment fields), CAM_TOOL_V1 parse and
compare (M09 cases), offline catalog export/import that never carries offsets
or wear (M11). `review/`: external NGC unit analysis for the import prompt
(G20/G21 present, missing, mixed; ignore codes inside comments) (M08), and an
HTML setup sheet from a job revision (M11).

## W4 · PyQt5 desktop workspace

**Owns:** `convlathe/gui/`, `tests/gui/` (offscreen smoke only).

`python -m convlathe.gui.app [job.json]`. Layout for 1920×1080 at 15.6 in:
operation tree (left), section view (centre, QGraphicsView, z right, X shown
as diameter, zoom/pan, stock bands by state, feature chains, toolpaths
coloured by purpose, selected op highlighted), contextual form for the
selected feature/operation/tool (right), findings panel and NGC panel with
line ↔ move sync (bottom). Quick journal entry: Ø, Z front, Z back, optional
stock Ø, "Turn OD" button that creates the feature, a tool if none, and a
`rough_turn` + `finish` pair. File menu: New, Open, Save, Save As, Generate,
Save & Generate (native JSON + separate NGC), recent files, unsaved-change
prompts. Units toggle (display only). Playback slider stepping moves. Use
`plan_job(job)`, `post(...)`, `Section` and `check_plan` through the headless
API only; if one is not merged yet, guard the import and show "not
available". Undo/redo with QUndoStack over job snapshots.

## Core and integration (this thread)

Job planner (`plan/job_planner.py`: execution order, first-tool setup,
adjacent T changes, transfers, park, move IDs), threading (`threads/`,
`planners/thread.py`: vendored Industry thread data, straight G76, tapered and
multi-start G33, K for tapers, M12 spindle-rate checks), Quick Moves and
events, CLI, example jobs, merging the stream PRs and the end-to-end check.
