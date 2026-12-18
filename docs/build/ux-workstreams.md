# UX overhaul workstreams (UX1–UX22)

Base: `claude/project-thread-cocz62` (foundation 15e469a: `gui/theme.py` tokens,
`geometry/part.py` zones, new `gui/section_view.py`, `gui/crashlog.py`,
`gui/refine.py`). Each stream works on its own session branch, merges
`claude/project-thread-cocz62` regularly, and opens its PR **into
`claude/project-thread-cocz62`**; the UX coordination thread folds them into
PR 19 for the integration branch. Decisions: `agent-sync/codex-lathe.md`
"Approved UX review 1 decisions"; questions: `docs/build/ux-review-questions.md`.
Testing light: `pip install PyQt5`, `QT_QPA_PLATFORM=offscreen pytest tests/gui`.
Colours only from `gui/theme.current()`. Don't edit another stream's files
outside the hooks below; ask the coordination thread if a hook is missing.

## A · Tool editor (UX12–UX16)

Owns:
* `convlathe/tools/inserts.py` (new): ISO and ANSI designation parsing (shape,
  clearance, size, thickness, nose radius), combined tool styles with holder
  and insert editable separately. Angle convention = LinuxCNC I/J as in
  Industry-CAM-Engine `tools/insert_geometry_lookup.py` (front = entering
  angle, back = front + included; MCLNR 95/175, MDJNR 93/148, MVJNR 93/128,
  neutral D 62.5/117.5, V 72.5/107.5). Custom, manual overrides, per-field
  reset to catalog, review before replacing edited values.
* `convlathe/tools/templates.json` (new): one editable template per kind
  (OD turn, bore, OD/ID/face groove, part, drill, ext/int thread, form); no T
  number, offsets or qualification. New jobs stay empty.
* `convlathe/tools/orientation.py`: add `q_choices(kind, hand, blade_ref)`
  (common first, advanced rest; Codex table UX14); keep the map authoritative,
  distinguish explicit Q0 from unset.
* `gui/schema.py` TOOL_* only: per-kind field map, advanced group.
* `gui/tool_editor.py`, `gui/tool_preview.py` (new): graphical Q picker,
  insert/style picker, QPainter preview below the form drawn in the mounted
  operator view (`profile.display["x_down"]`), focused field highlighted, Q
  marker from `orientation.tip_vector`, assumptions shown distinctly.

Hooks: `ContextForm._tool` in `gui/forms.py` becomes a one-line delegate to
`tool_editor`; the tree's Add tool menu calls `tool_editor.add_tool_menu(menu,
emit)` (Machine library / Project tools / Templates / Custom). `ProjectTool`
fields unchanged; new data in `tool.extra`.

## B · Workflow, units and findings (UX2, UX9, UX10, UX11, UX17, UX18, UX21)

Owns:
* `convlathe/units.py`: `Kind.DIAMETRAL_DEPTH` (halve on entry, double on
  display). Labels "DOC (ΔØ)", "X allowance (Ø)". Acceptance case in the
  decisions, including 0.0500 in radial reopening as 0.1000 ΔØ.
* `gui/schema.py` OP_* and FEATURE_* (not TOOL_*), `gui/quick.py`: operation
  families (Facing, OD, ID, Threading, Drilling, Grooving, Part off, Manual,
  Events) as presets over existing planner types, preset id in
  `op.extra["preset"]`; "Straight OD" / "Straight bore" labels, `span` key kept.
* `gui/forms.py` VertexTable, StockTable, ParamForm: live debounced editing,
  no Apply, blank rows ignored, incomplete rows kept local and highlighted,
  paste, auto trailing row, explicit new-chain action; one undo per meaningful
  edit.
* `gui/tree.py`: visible Add actions and grouped operation menu.
* `gui/panels.py` FindingsPanel, `gui/review_panel.py` (new): quiet start,
  findings for touched items, everything on Generate, grouped by cause;
  qualification summary in Review (POST_CAPABILITY_UNQUALIFIED leaves the
  list; evidence status unchanged).

Hooks: the main window calls `FindingsPanel.set_findings(findings, job,
notes, touched=set(), generated=False)` and mounts `ReviewPanel(services)`
with `.set_result(result, job, profile)` in the step strip.

## Coordination thread keeps

UX1 F12, UX3–UX8 viewer and zones, UX6 readout, UX7 crash log and
refinement, UX19 step strip and empty workspace, UX20 theme application,
UX22 app identity: `gui/main_window.py`, `gui/section_view.py`,
`gui/debug_overlay.py`, `gui/theme.py`, `geometry/part.py`, `gui/app.py`,
`packaging/`, plus merging.
