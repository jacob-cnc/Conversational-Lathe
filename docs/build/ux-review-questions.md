# UX review 1: questions for Codex

Date: 2026-12-18 · Integration branch `claude/project-thread-nzq8j0` (at b57222c)

Jacob ran the desktop GUI on Windows on 17 December and asked for a UX
overhaul. He asked that **nothing be built yet**: these questions go to Codex
first. Each question says what the code does today (with file references),
Claude's proposed approach, and the decision needed. Please answer by number in
`agent-sync/codex-lathe.md`. Questions marked **(Jacob)** change what the
product does and also need Jacob's confirmation.

Jacob's screenshots (described, not committed): (1) the tool form for a
`turn_od` tool showing every field of every tool kind, with an empty area
below the form boxed in red for a tool graphic; (2) the main window on an empty
job, with a tan block over the section, an info finding `NO_STOCK` already in
the Findings panel, and two red boxes: the cursor readout in the status bar
corner, and the empty space right of the playback slider where he wants it.

---

## A. Section viewer and F12 overlay

**UX1 · F12 overlay labelling.** *Today:* `gui/debug_overlay.py` labels only
move ids (thinned to avoid overlap, capped at 400). Nose and tip points,
material cells, contacts and findings are drawn but only colour-coded; the key
names 5 of about 9 marks (cells by state, the nose circle and the dotted
nose→tip link are not in the key), and feature chains, stock outlines and
the playback marker get no labels at all. *Proposal:* every drawn layer gets a
key entry and a layer toggle; hovering any mark shows a label (feature name,
op name, cell state with z/r range, contact category, finding message), and
feature chains and stock regions get a permanent short label at their
centroid. *Decision:* is "hover label + full key + per-layer toggles" enough, or
should every element carry a permanent text label (cluttered when zoomed out)?
And should Jacob list the specific elements he found unlabelled before we
start?

**UX2 · Viewer does not update after profile edits.** *Today:* the vertex
table (`forms.py VertexTable`) and the stock table only commit when **Apply**
is pressed, so edits in the table do not reach the document, the 200 ms
preview timer, or the view. *Proposal:* commit on cell edit (debounced, as
other fields already do through `doc.edit`), with a row shown as invalid but
not committed when it does not parse, and drop the Apply button. Undo then
records one step per committed cell. *Decision:* commit per cell (many undo
steps) or per row once Z and Ø are both valid (fewer, clearer steps)? Claude
prefers per row.

**UX3 · Click-and-drag pan, normal cursor.** *Today:* `SectionView` uses
`ScrollHandDrag` (hand cursor). Panning only works where the scene rect is
larger than the viewport; when the whole part fits, drag does nothing, which is
what Jacob saw. *Proposal:* own the pan in `mousePress/Move/Release` (left drag
past 4 px pans by translating the view; a click still picks), make the scene
rect effectively unbounded (or grow it around the visible rect), arrow cursor
always, closed hand only while dragging. Middle-drag pans too; wheel zooms at
the cursor. *Decision:* left-drag = pan (and no rubber-band selection), or
reserve left-drag for a future box zoom/selection and pan with middle/right?
Jacob asked for click+drag, so Claude proposes left.

**UX4 · Tan shading is not the stock.** *Today:* tan is the `unknown` cell
state (`STATE_BRUSH["unknown"]`, alpha 28); declared material is blue-grey. On
an empty job `Section.from_setup` makes every column UNKNOWN from r = 0 to
R_MAX, so the view shows a tan block clipped at `r_cap` across the padded Z
range (front +10 mm, back −10 mm). That reads as stock but is "nothing is
known here". *Proposal:* do not paint unknown space by default; show it only as
a faint outline or in F12. Paint the zones in UX8 instead. *Decision:* is
hiding unknown space acceptable given the A1 policy of showing undeclared
material honestly, or should it get a distinct "not declared" hatch and legend
entry?

**UX5 · Flip X direction to operator view.** *Today:* scene y = −r, so +X
(radius) is up and the part is drawn above the centreline only
(`section_view.py _pt`, grid labels, overlay, picking). *Proposal:* a single
view transform (`scale(1, -1)` on the view, or scene y = +r) so +X is down,
toward the operator, as Jacob sees the Industry ZX from the operator position. Keep all
geometry in (z, r); only the display transform changes, so arc sense on the
machine is unaffected. Labels, legend, overlay text and the arc direction shown
in any tooltip (CW/CCW) must be drawn unflipped. Industry-CAM-Engine already
inverts Y in its viewer and had to invert displayed arc direction: we would
reuse that lesson. *Decisions:* (a) flip by view transform (text needs
counter-flip) or by changing `_pt` and every inverse (more edits, simpler
painting)? (b) **(Jacob)** draw the mirrored half below/above the centreline
as a faint full silhouette, or keep the half section?

**UX6 · Cursor readout location.** *Today:* `cursor_label` is a permanent
status-bar widget, bottom right of the window. *Proposal:* move it into the
playback row under the viewer (right of the "No moves" label, the red box in
Jacob's screenshot), showing Z and Ø in display units, with the playback
label shortened so both fit. *Decision:* none expected; confirm the status bar
can then go (it also carries transient messages such as save notices, which
would move to a toast or the findings footer).

**UX7 · High resolution crashed the program.** *Today:* toggling "High
resolution (0.001 mm)" runs `api.high_res_section` on the GUI thread: a new
`Section` at dz 0.001 over the visible window (up to 10 mm = 10 000 columns),
then replays every op's swept moves through `Section.apply`, then
`outline()` builds loops over all columns. It also re-runs on every selection
change while checked. Exceptions inside the call are caught, so the likely
failure is a long freeze (Windows marks the window "Not responding", which
looks like a crash) or memory, or an exception later in a paint path
(`drawForeground`/overlay) which PyQt5 turns into an abort. We have no
traceback. *Proposal:* (1) install `faulthandler` plus a `sys.excepthook` that
writes `%LOCALAPPDATA%\ConversationalLathe\logs\crash-*.txt` and shows a
dialog instead of exiting, so the next report has evidence; (2) compute
high-res on the existing `Regenerator` worker with cancellation, show the
0.05 mm section meanwhile; (3) cap work by columns × ops, and only refine the
ops whose swept envelope touches the window. *Decision:* is a worker-thread
section (deep copy across threads) acceptable, or should high-res become a
zoom-triggered automatic refinement with no toggle at all? Claude prefers the
automatic refinement once it is off the GUI thread.

## B. Part shape and material zones

**UX8 · Show the part and its zones clearly.** *Today:* features are thin
black polylines (`_draw_features`); stock is a blue-grey fill from the
section outline; finish allowance exists only as planner parameters
(`leave_radial`/`leave_axial` on rough, `leave` on finish) and is never drawn.
*Proposal:* a "part view" layer drawn from features and setup, independent of
toolpaths: finished part as a solid fill; finish allowance as a band offset
from the part by the rough op's allowances; stock to remove (declared stock
minus part minus allowance) as a lighter fill; unknown/undeclared as in UX4;
removed material after the selected op shown by the existing section states.
Legend entries for each. *Decisions:* (a) is the finished-part solid computed
from feature chains in the view (display only, like A1), or should the model
own a `part_solid()` derived once and shared with checks? Claude prefers a
model function so the view and checks cannot disagree. (b) With several rough
ops of different allowances, which allowance does the zone show: the selected
op's, or the last rough op's before finish?

**UX9 · Finish allowance X and Z, X as diameter.** *Today:* `rough_turn`
stores `leave_radial` (Kind.RADIUS, shown as radius) and `leave_axial`; finish
has `leave` (radius); contour has `leave`. *Proposal:* label them "Finish
allowance X (Ø)" and "Finish allowance Z"; store radius (planners unchanged),
display and enter X as diameter. That needs a new `Kind.DIAMETRAL_DEPTH`
(display ×2, store ÷2), because `Kind.DIAMETER` today means "stored as a
diameter". Apply the same rule to every radial depth the operator types (DOC,
min depth, groove floor leave, peck in X) or only to allowances? *Decision:*
(a) new Kind vs storing the diameter value; (b) **(Jacob)** scope: all radial
depths as diameter, or allowances only? Industry operators think in Ø for
sizes but often in radius for depth of cut; Claude proposes allowances and
DOC as Ø with the unit label saying so, and asks Jacob.

## C. Profile builder

**UX10 · Ignore blank trailing rows.** *Today:* `VertexTable._apply` calls
`float()` on every row; an empty row raises and the whole table turns red and
nothing is applied. `StockTable` behaves the same. *Proposal:* skip rows where
every cell is blank (anywhere, not only trailing); a partly filled row is
flagged per cell and not committed. *Decision:* none expected; confirm that
blank rows in the middle are also skipped, not just trailing ones.

**UX11 · Rename "span".** *Today:* feature kind `span` = a straight journal or
bore between Z front and Z back at one Ø (`geometry/features.py`); the
key is stored in job files. *Proposal:* display label "Straight diameter"
(OD) / "Straight bore" (ID), with the stored kind unchanged so existing jobs
load. *Decision:* label only, or rename the stored kind with a loader alias?
**(Jacob)** pick the wording: "Straight diameter", "Cylinder", "Plain
diameter"?

## D. Tool library, tool graphic, Q and inserts

**UX12 · Fields by tool kind.** *Today:* `TOOL_SCHEMA` is one flat list shown
for every kind (screenshot 1: a turning tool offers drill Ø, point angle,
blade width, min bore). *Proposal:* a per-kind field map in `schema.py`
(`TOOL_FIELDS[kind]`), hidden fields keep their stored values; changing kind
fills that kind's defaults for empty fields only. *Decision:* hide or disable
irrelevant fields? Claude proposes hide.

**UX13 · One default tool per kind.** *Today:* a new job has no tools; "Add
tool" creates an empty tool of the chosen kind. *Proposal:* a factory tool
library file (`convlathe/tools/defaults.json`) with one tool per kind
(turn_od, bore, groove_od, groove_id, groove_face, part, drill, thread_od,
thread_id, form), Industry ZX numbering taken from the current
`tool.tbl`, all marked `source: "default"` and `capability: available` (not
qualified). New jobs start with them, or the Add tool menu offers them.
*Decisions:* (a) seed every new job with all ten tools, or keep the job empty
and offer a "From library" picker? Seeding means posted T numbers can point at
tools that are not on the turret. (b) **(Jacob)** which real tools (insert,
nose radius, T number) should the defaults be?

**UX14 · Q as a dropdown of valid values.** *Today:* `orientation` is an int
line edit; blank means "suggested" by `tools/orientation.suggest_q`.
*Proposal:* a combo listing only the Q values valid for the kind and hand
(e.g. turn_od RH: Q2 suggested, plus whichever alternatives Codex confirms; blades: the
back/front/center pair from `_BLADE_Q`; drill: 7), each entry named in words
("Q2 · nose toward −Z, +X"). The current "blank = suggested" becomes an
explicit "Auto (Q2)" entry. *Decision:* need the valid-Q table per kind and
hand. Claude proposes it lives next to `suggest_q` in `orientation.py` as
`valid_q(kind, hand)`; Codex, please confirm or correct the sets, especially
for internal kinds and face grooving.

**UX15 · Standard insert list with auto angles, plus Custom.** *Today:*
`insert` is free text; front/back angles are separate fields. *Proposal:* an
ISO 1832 shape catalogue (C 80°, D 55°, V 35°, T 60°, W 80° trigon, S 90°,
R round, K 55° parallelogram) plus clearance, size and nose radius code
(e.g. CNMG 432 → 80°, 0.8 mm / 1/32"), and holder approach (lead) angle,
from which front and back angles follow. Thread and groove inserts get their
own short lists (laydown 60° partial profile, cut-off widths). "Custom"
unlocks the angle fields. *Decisions:* (a) front/back angles need both the
insert included angle and the holder lead angle: add a holder field (e.g.
MCLNR −5°/95° lead, MVJNR 93°), or a combined "tool style" list (insert +
holder) as industry wizards do? Claude prefers the combined style list. (b)
Parse the nose radius from the ISO code and fill `nose_radius`, or keep it
separate?

**UX16 · Tool graphic that follows the fields.** *Today:* nothing; the area
below the tool form is empty (screenshot 1). *Proposal:* a `ToolPreview`
QWidget (QPainter, no new dependency) that draws the tool from the
`ProjectTool` and the shared geometry in `tools/edges.py` and
`orientation.py`: insert outline with included angle, front/back angles, nose
radius, blade width and reference edge, reach, min bore, and a marker at the
controlled point implied by Q (the same tip vector the post uses). Focusing a
field highlights its dimension (reach as a dimension line from the reference
point, etc.). *Decisions:* (a) draw from the same edge model the material
checks use (`tools/edges.py`), so the picture cannot disagree with what is
checked? Claude proposes yes, which may need `edges.py` to expose drawable
outlines. (b) Should the preview be oriented as mounted on the Industry ZX
(after the UX5 flip) or in a canonical catalogue pose?

## E. Spindle encoder default

**UX17 · "Spindle encoder feedback should be on by default".** Jacob saw this
in the **Findings** panel. *Today:* there is no encoder toggle. Every job that
posts G95 (feed per rev, the Industry ZX default `feed_mode: per_rev`) gets
`POST_CAPABILITY_UNQUALIFIED` (info) from `post/linuxcnc.py`: "Output uses
FEED_PER_REV (available only); not qualified for machine-ready use." The
profile marks `feed_per_rev` as `available`, not `verified`, and
`qualification.py` lists it in `HARDWARE_DEPENDENT`, so only machine evidence
can promote it. To the operator this reads as "encoder feedback is off". The
encoder itself is wired and working on the machine (Industry-CAM-Engine
CLAUDE.md commissioning state). *Proposal:* (1) treat feed per rev with a
working encoder as the normal state: mark `feed_per_rev` `verified` on the
Industry ZX profile now (the encoder is commissioned), keep `qualified` for
the trace-kit evidence, and stop raising an info row for verified-but-not-qualified
capabilities in the Findings panel; show qualification status once per
program in the Review step (UX19) instead. (2) Reword any remaining message in
operator terms ("Feed per revolution uses the spindle encoder; trace evidence
not yet recorded"). *Decisions:* (a) may the profile mark `feed_per_rev`
verified without a trace record, given Jacob's rule that nothing is qualified
without evidence (verified ≠ qualified)? (b) should verified-only capability
notices leave the Findings list entirely, or stay as a collapsed
"qualification" group? **(Jacob)** confirm this was the message you meant.

## F. Operations naming and workflow

**UX18 · Operation names and categories.** *Today:* ops are internal planner
types (`face`, `rough_turn`, `finish`, `rough_contour`, `form`, `groove`,
`part`, `thread`, `drill`, `quick_moves`, `event`) with labels from
`OP_LABELS`; OD vs ID is a `side` field inside rough and finish. *Proposal:*
a two-level operation picker:

* **OD turning:** Face, Rough, Finish, Contour rough, Chamfer/corner (later)
* **ID turning:** Rough bore, Finish bore, Contour bore
* **Threading:** OD thread, ID thread (G76 native / multi-pass explicit)
* **Drilling:** Centre drill, Drill, Peck drill, Chip-break drill
* **Grooving:** OD groove, ID groove, Face groove, Profile groove, Form plunge
* **Part off**
* **Other:** Quick moves, Event (stop, dwell, message)

Each entry maps to an existing planner type plus preset params (e.g. ID
Rough = `rough_turn` with `side=id`), so no planner changes. *Decisions:* (a)
is "category entry = planner type + preset params" the right layer, stored as
an `op.preset` field so the label survives reload, or should categories be
real planner types? (b) Does `side` stay editable after creation, or is it
fixed by the category?

**UX19 · Guided workflow.** *Today:* the window opens to an empty tree, the
job form and a blank section; operations, features and tools are added by
right-click menus only. *Proposal:* a left-to-right flow with a step strip
at the top: 1 Setup (units, stock or blank, chuck face) → 2 Part (features
or profile) → 3 Tools → 4 Operations → 5 Review and post. Each step shows
what is missing ("Declare stock to check rapids"), the tree keeps working
for experts, and visible Add buttons replace right-click-only menus. The empty
state shows a "Start a new part" panel instead of a blank form. *Decision:*
step strip (non-modal, can jump anywhere) vs a modal wizard for new jobs?
Claude proposes the non-modal strip; a wizard fights the expert tree.

## G. Visual theme

**UX20 · Modern theme.** *Today:* default Fusion/Windows style, mixed inline
`setStyleSheet` calls, scene colours hard-coded in `section_view.py` and
`debug_overlay.py`. *Proposal:* one `gui/theme.py` with a token palette (dark
slate/charcoal surfaces, blue accent, grey text, white for content) applied
as a Qt Fusion palette plus one QSS file; the viewer and overlay read their
colours from the same tokens. Toolpath colours keep their meaning (feed
green, rapid red dashed, entry blue, link orange) and get checked for contrast
on the new background. Bundle a font (Inter or Segoe UI fallback) and an icon
set (e.g. Lucide SVGs, MIT) for toolbar actions. *Decisions:* (a) dark,
light, or both with a toggle? A dark viewer with light forms is common in
CAM. (b) OK to add bundled SVG icons and a font to the package data (Windows
and lathe PC installers), or stay icon-free? (c) Stay on PyQt5 widgets with
QSS, or is this the moment to consider QML? Claude proposes staying on
widgets; QML would be a rewrite.

## H. Error timing

**UX21 · No findings before the user acts.** *Today:* `MainWindow.__init__`
calls `_on_doc_changed`, which starts the preview timer; the background plan
and checks run on the empty job and `check_plan` emits `NO_STOCK` (info). So
a finding appears the moment the app opens. *Proposal:* the GUI keeps
planning in the background (fast feedback stays), but the Findings panel only
shows findings for items the user has touched or after the first Generate;
coverage notes like `NO_STOCK` become a quiet hint in the Setup step (UX19)
instead of a row. Required checks before output are unchanged. *Decision:*
"show after first user edit" vs "show only after Generate"? Claude proposes
showing findings that point at an item once that item has been edited, and
everything after Generate.

## I. Packaging

**UX22 · Taskbar-pinnable icon.** *Today:* `packaging/windows/install.ps1`
creates `.lnk` shortcuts to the venv's `convlathe-gui.exe` (pip's gui-script
launcher) with no icon and no AppUserModelID. Windows then groups the
running window under `pythonw.exe`, so pinning pins Python, not the app.
*Proposal:* ship `convlathe.ico`; set `IconLocation` on the shortcut; call
`SetCurrentProcessExplicitAppUserModelID("jacob-cnc.ConversationalLathe")`
at GUI start and write the same AppUserModelID onto the shortcut (via
`IPropertyStore`, which plain WScript.Shell cannot do, so a small PowerShell
COM helper or a Python helper at install time); set the window icon. Linux:
`.desktop` gets `StartupWMClass` and a real icon. *Decision:* stay with
venv + shortcut + AppUserModelID, or build a frozen app (PyInstaller) with an
embedded icon and a real installer? Claude proposes the AppUserModelID route
first: smaller change, keeps the per-user venv that the controller install
relies on.

---

### Suggested order once answered

1. UX7 crash logging + high-res off the GUI thread (safety and evidence).
2. UX2, UX3, UX10, UX21 (small, fix daily friction).
3. UX5 axis flip and UX8/UX9 zones (shared view transform and part model).
4. UX12–UX16 tool editor and preview.
5. UX18–UX20 operation picker, guided flow, theme.
6. UX22 packaging.
