# UX review 5.2 execution · workstreams

Source of truth: `docs/build/ux-review-5.md` (rev 5.2, approved design handoff)
and `agent-sync/codex-lathe.md` sections "UX review 5", "5.1" and "5.2".
Codex: establish output eligibility and unit handling first; demonstrate the
stage sequence and posted entries before exposing combined controls.
Implementation and machine behaviour remain unverified; say so in PRs.

Base and target: integration branch `claude/project-thread-nzq8j0`. Each
stream works on its own session branch, merges the integration branch often
(at least before starting each sub-step and before the PR), and opens its PR
**into `claude/project-thread-nzq8j0`**. Jacob authorized merging: a stream
merges its own PR once tests for the touched area pass and the PR has no
conflicts, then tells the lead thread ("Execute Codex lathe revision plan").

Conventions (unchanged): package `convlathe`, core stdlib-only, storage mm,
(z, r) nose-centre moves, operator X = diameter (ΔØ for depths), colours only
from `gui/theme.current()`, keep `.pyc` out of commits, Qt tests need
`QT_QPA_PLATFORM=offscreen`, `CONVLATHE_HOME` set and a module-level
QApplication; run `python -m convlathe.gui.inspect --update-codes` (see
`gui/inspect.py`) after adding widgets and keep existing codes stable. Testing
light: run the tests for what you touched, not the whole suite each time.
Open questions go in `agent-sync/claude-lathe.md` (heading "Rev 5 · <stream>")
and to the lead thread; keep building on the most likely reading meanwhile.
Record each applied item in `docs/build/decisions-applied.md`.

Ownership below is about who edits a file's logic. Small hook edits in another
stream's file are fine; keep them minimal and mention them in the PR.

## Wave 1 (start now, in parallel)

### R1 · Trust in dimensions and output (delivery order 1)

Review §1 items 1, 2, 3, 5 and §E "Fix the cycle selector".
* One final output decision after all stages (`preview available`, `checks
  pending`, `output blocked`, `ready to export`, `file written`), bound to job
  revision, machine profile and program units. Every writer (Save & Generate,
  Export, CLI) obeys it; a post refusal never replaces a normal `.ngc`; draft
  text labelled; failed replacement names the file still on disk.
* Units: **Program IN · View MM** badge with one-click return; Quick Entry
  drafts converted from their original unit; Setup selector labelled as
  program units; one formatter for tree, tool sketch, readouts and generated
  names (user names untouched).
* X-direction roughing: DOC fields become Max/Min **Z step** (axial, no
  halving) when layers run along X, ΔØ along Z, normal step for Contour;
  direction-aware `units.py` display table; old saved jobs keep their motion.
* Revision states: pending edits visible outside the form, Generate resolves
  or focuses incomplete rows, Review/NGC marked "previous revision" after any
  committed edit, cross-highlight suspended until revisions match, stage strip
  says "3 operations · 1 needs a tool".
* Tri-state Auto / Explicit passes / Request native for thread and drill cycle
  fields with "Auto → G33"-style result.
Owns: `gui/api.py` output path, `post/` refusal plumbing, `cli.py`,
`gui/review_panel.py`, `gui/panels.py` QuickEntry, `units.py`, rough DOC
fields in `gui/schema.py`, Generate/Export in `gui/main_window.py`.
Engineering: one document-generation identity across draft, plan, check,
stock and file; move undo merge keys / clean state into `model/service.py`.

### R2 · Profile toolpath with rough and finish stages (delivery 2a, model + planning)

Review §3 A1 (inspector table is R6's; this stream builds the model and
planning), "One pass must mean one pass", "Facing and order of cuts",
"Face stock and feed approach" (stock part: Finished face Z, Stock front Z
Auto/measured, Material to remove, Z leave rules), "Engineering boundary",
decision record Q1–Q5, Q7–Q10 model side, Form Plunge removal.
* Saved OD/ID Profile operation owning side, geometry, enabled stages, tools,
  feeds, rpm, X/Z allowances, optional front face, extent (vertex identities,
  whole profile default) and optional narrower finish extent. Expand enabled
  stages into ordered planner requests with stable parent + stage IDs through
  findings, stock, preview, NGC map and setup sheet.
* Finish schedule: one pass default, equal cuts, optional final X (ΔØ) / Z
  cut, spring passes separate; independent X and Z leave (no scalar normal
  offset at shoulders); rough-only keeps allowances + `Zero X and Z` edit.
* Face: rough face first always; default rough profile → continuous finish
  face-into-profile through the rim; **Finish face before profile roughing**
  option. Standalone Face uses the same face definition/editor model.
* Job planner processes each stage with its own incoming stock, tool, start
  pose; same-T stages still update feed/rpm; no transfer to first cut.
* Replace the later-operation heuristic in `planners/rough.py`; ID Contour
  shown unavailable, never silently Standard. Form Plunge removed from scope
  (saved form ops are not translated into rectangular grooves; flag them).
* Demonstrations from delivery 2a: OD and ID, partial face, same-T sequence,
  T1→T2→T1→T2, both face orders, examples in "Review examples for Claude"
  under §6. Add them as examples/tests.
Owns: `model/` operation schema + migration, `plan/job_planner.py` stage
loop, `planners/finish.py`, `planners/face.py` stock logic, `planners/rough.py`
linkage, `planners/form.py` retirement, `geometry/profile.py` extent slicing.
Uses R3's entry module for leads once available (stub the call until then).

### R3 · Shared entry approach and entry checks (delivery 2a, entry cases)

Review "Face stock and feed approach" (Advanced → Approach and shared
calculation parts) and "Entry checks and acceptance cases" in full.
* Machine-profile defaults: X positioning .050″ radial, Z positioning .050″,
  feed approach .025″, minimum .010″ (.254 mm, reject .253). Per-operation
  overrides persisted separately, Reset to machine defaults, radial field not
  halved, validated at entry, generation and import.
* Shared module (e.g. `convlathe/plan/entry.py`): earliest predicted contact
  along the incoming path from oriented cutting geometry + incoming stock;
  work back to the rapid→feed transition; tight-entry handling (extend feed,
  offer override, refuse below minimum, never shorten silently); unknown stock
  = "Approach unverified", distinct from known rapid collisions.
* Check on assembled sequence and on rounded posted moves incl. Q, units and
  Control-compensation leads (reconstruct or report unverifiable + offer
  Computer comp). Conservative contact bound; display rounding never decides.
* Apply to Face, OD/ID roughing and finishing first; then groove and part
  entries. Leave drill pecks, native cycles, threads, Quick Moves and custom
  blocks under their own rules.
* Acceptance table cases as tests with planned and posted coordinates.
Owns: new entry module, `profiles.py` approach fields, entry findings in
`validation/checks.py`, lead hooks in `planners/rough.py` / `finish.py` /
`face.py` / `groove.py` (coordinate with R2: R2 owns those planners' stage
logic, R3 only the entry/lead call sites), `gui` Advanced → Approach group.

### R4 · Manual events, Custom G-code and Quick Moves (§1 item 4, §D)

* Type-specific forms for stop, message, inspection and dwell producing the
  exact record `planners/manual.py` reads (fix the "stop" string bug first,
  with a regression test).
* **Custom G-code** as a first-class Manual choice: multiline editor, source
  unit badge, conversion review using the post's existing conversion,
  per-word unresolved flags, unmodeled effects marked in playback; never
  reinterpret an untagged block on later unit changes.
* Quick Moves move table (Rapid/Feed/Arc/Dwell, absolute/incremental, Z and
  X Ø, feed, radius/sense/short-long), inherited vs typed styling, resolved
  start/end shown, paste rows as one undo, raw JSON only under Advanced with
  explicit internal units. Keep the historical Quick Moves transfer finding
  as a regression case. Detach-pass is a later milestone, not this stream.
Owns: `gui/quick.py` manual presets, manual parts of `gui/schema.py`,
`planners/manual.py`, new move-table widget, manual playback markers.

### R5 · Machine-PC layout and playback tool display (§2, §F)

* Space budget per width table (1920/1600/1366/1280/<1280), narrower minima,
  labels above long fields, drawer collapses before the canvas, Reset layout
  and Focus preview, keep per-screen splitter restore.
* Quick Entry collapses once another item is active; tool sketch pinned
  above scrolling fields (200–240 px, expandable).
* Tree preserves expansion/scroll/selection by ID; compact one-line rows.
* Transport: 32–36 px controls, scrubber gets flex width, speed popover with
  presets, second line below ~850 px canvas, fixed cursor Z/Ø at right.
* Legend measured to content, header outside plot, collapses to Layers;
  overcut gets a boundary pattern distinct from dashed rapid.
* Findings reflow at narrow widths; highest blocker visible with drawer shut.
* Type scales standard/larger (10–11 pt labels, 11–12 pt tabular numerals).
* Step strip: every step selects the last item or shows creation choices,
  never creates records; Generate menu split into Save job and write NGC /
  Export NGC as…; F5 and Ctrl+Shift+G kept.
* Playback (§F 1–3): true-scale insert dominant, faint tapering shank ghost
  (checkbox), no full holder; controlled-point field with consistent
  precision and units, IDs to tooltip/F12; "Paused · Change T1 → T4" beside
  Play. Move the pure tool shape provider below the GUI package and log
  internal errors (engineering strategy row 5).
Owns: layout in `gui/main_window.py` (not Generate/Export logic, which is
R1's), `gui/workspace.py`, `gui/tree.py`, `gui/section_view.py` legend and
tool drawing, findings panel layout, `gui/theme.py` type scale,
`preview/tool_shape.py`.

## Wave 2 (lead thread starts these as wave 1 lands)

* **R6 · Quick turning and profile inspector** (§3 A, A1 inspector, delivery
  2b) — needs R2's model and R5's layout.
* **R7 · Vertex editing, profile extent UI, Continue profile** (§3 B,
  delivery 3 geometry half) — needs R2's extent model.
* **R8 · Operation/tool workflow, findings fixes, setup sheet, Info/Help**
  (§3 C, G, H, delivery 4) — Help examples double as templates (Q6).
* **R9 · Thread form and Target/Stock display** (§3 E remainder, §F 4,
  delivery 5).
