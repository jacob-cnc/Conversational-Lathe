# Conversational Lathe • Operator experience review · Revision 5.1

**5.1 clarification for Claude.** See [face stock and feed approach](#face-stock-and-feed-approach) for the operator controls, the .010″ minimum beyond the cutting edge and the distinction between positioning and entry. The face finishing sequence remains unchanged.

**Decision brief for Jacob and Claude** · [Integration PR 2](https://github.com/jacob-cnc/Conversational-Lathe/pull/2) · [Source snapshot 61d0ebe](https://github.com/jacob-cnc/Conversational-Lathe/tree/61d0ebe694ebeb2043aece6370f914ae2c676c7b)

**Approved direction for Claude.** One OD or ID Profile toolpath owns independent roughing and finishing stages. Both inherit one continuous vertex range, with an optional narrower finish range. Rough-only retains X and Z allowances until explicitly zeroed. When a front face is included, rough it first. By default, rough the profile next, then finish the face and adjoining profile in a single continuous cut where feasible. **Finish face before profile roughing** is the alternative for preserving stiffness. See [cut order](#facing-and-order-of-cuts) and the [decision record](#6-decision-record-and-remaining-scope). This is a design handoff. Current-source observations are identified separately.

## Recommendation

Keep the section view in the middle, the job on the left and the selected item on the right. **Make a simple cut short to enter, and make its consequences easy to inspect.** The largest gains come from making the right-hand space serve the current task, giving every value one physical meaning across the screen and making review agree with the file that can actually be saved.

My first interaction change would be to put Quick Turning in the inspector when starting a job, then let it shrink to a single command after the first cut. My first engineering change would be to unify the program state used by Review, Generate and Export. Both are more important than adding another planner.

### Basis and limits

This is a source review and thought experiment. I read the current integration code, [owner decisions](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/docs/decisions.md), [UX decisions](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/agent-sync/codex-lathe.md#approved-ux-review-1-decisions), [capability matrix](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/docs/operation-capability-matrix.md), [preview plan](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/docs/build/preview-architecture.md) and prior desktop reference images. No build, app session, runtime test, machine trial or application change was performed for this review. Earlier images predate the new mounted tools and thread sections. I used them for composition only. Exact clipping, performance, keyboard focus and machine usability remain unverified. Code references identify behavior or the reason for a risk. Proposed sizes are starting points in logical pixels.

The recommendations preserve direct T numbers, custom tools and editable catalog values, operator-facing X as diameter, full silhouette, dark theme, simple holders, optional stock, manual spindle operation and separate controller responsibility. Tool differences stay advisory. No new cycle-start gate, OP2 workflow or extensive chuck model is proposed.

## 1. Resolve these inconsistencies first

### 1 — A program can exist while Review says it is blocked

[GUI completion](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/api.py#L166-L194) checks blockers before posting and then appends post and replay findings. [The post](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/post/linuxcnc.py#L528-L584) can produce a hard refusal and still return text. [Review](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/review_panel.py#L86-L118) counts those refusals. [Save & Generate and Export](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L870-L893) use the presence of a post to write. This is a credible path to contradictory export behavior. Which specific jobs reach each post refusal was outside this review.

**Decision.** Compute one final output decision after all required stages. Bind it to the job, revision, machine profile and program units. Distinguish *preview available*, *checks pending*, *output blocked*, *ready to export* and *file written*. Retain diagnostic text with an unmistakable draft label. Apply existing refusal and scoped acknowledgment rules to every writer, including the [CLI](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/cli.py#L31-L50). Keep ordinary warnings and tool-library mismatches advisory. A failed replacement should say which prior file remains on disk.

**Operator outcome.** An operator can still save the editable job while a program is blocked. They can tell whether the .ngc beside it belongs to the latest revision.

### 2 — A display switch can change the meaning of unfinished work

[Quick Entry](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/panels.py#L334-L389) changes labels and its unit setting without converting existing text. Submission parses the text in the new units. A draft Ø1.250 in could become Ø1.250 mm instead of Ø31.75 mm. [Setup](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L700-L720) calls the units display-only while its selector changes program output. [Toolbar units](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L546-L560) really are temporary. The [job tree](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/tree.py#L91-L118), [journal names](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/api.py#L22-L49) and [tool sketch](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/tool_preview.py#L183-L228) also interpolate internal dimensions that can look like values in the active display units.

**Decision.** Always show **Program IN · View MM** when they differ, with a one-click return. Convert valid drafts using their original unit, retain incomplete drafts with their original unit until resolved, and clear the Quick Entry draft on job replacement. Show a clear warning before leaving incomplete work behind. Use one formatter for tree details, tool dimensions, readouts and auto-generated names. Leave user-authored names intact. Example operator text is “Program units set the exported G-code. View units change entry and display.”

### 3 — X roughing needs a Z step

The [roughing form](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/schema.py#L50-L61) presents maximum and minimum DOC as ΔØ for both layer directions. [Conversion](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/units.py#L79-L94) halves those values. For passes along X, [the roughing planner](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/rough.py#L253-L266) uses them as axial spacing limited by the usable end edge. A displayed 1.00 mm currently maps to 0.50 mm before scheduling and edge limits. The [shared display table](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/units.py#L121-L143) also lacks direction.

| Cutting direction | What separates passes | What the operator should enter |
|---|---|---|
| Along Z, OD or ID | Change in radius | Max and min DOC in ΔØ. A 1.00 entry represents 0.50 radial. |
| Along X, OD or ID | Distance along Z | Max and min Z step. A 1.00 entry represents 1.00 axial. |
| Parallel to a contour | Normal spacing | Step normal to profile, in length units. |

Keep X allowance diametral in all three cases. On switching direction show the new field meaning, effective step and any edge limit. Preserve the physical motion of existing saved jobs when reopening. Do not double stored values. Place **Along X** and **Along Z** together within Standard roughing for either side. Today X is available through Layers, while [the dedicated X shortcut](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/quick.py#L87-L104) is OD only. Keep the choice explicit for chip evacuation.

### 4 — Manual events and Quick Moves need a coherent input contract

[Event presets](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/quick.py#L135-L141) provide a string such as “stop” with adjacent parameters. [Operation creation](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/quick.py#L181-L199) copies those parameters. [The planner](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/manual.py#L124-L149) expects an event dictionary with a type. A nonempty stop string cannot be turned into that dictionary by the shown conversion. This is a high-confidence source mismatch. I did not run a stop or post a file.

[Quick Moves](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/schema.py#L107-L115) offers a JSON field and a hint referring to inc and arc. The [planner](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/manual.py#L1-L99) expects fields such as dz, dd, radius or cz/cr. [The generic JSON editor](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L121-L163) parses raw data directly. That bypasses the usual typed unit conversion and puts knowledge of internal representation on the machinist.

**Decision.** Give stops, messages, inspection and dwell short type-specific forms that produce the same record the planner reads. Make **Custom G-code** a first-class Manual choice with a multiline editor, source-unit badge and conversion review. The [post](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/post/linuxcnc.py#L668-L685) already supports conversion and ambiguity warnings. Preserve original source alongside the proposed conversion, flag unresolved dimensional words individually and visibly mark unmodeled effects in playback. Do not reinterpret an untagged block on each subsequent program-unit change.

### 5 — Pending edits, old review and current output need distinct states

[Incomplete rows](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L348-L435) intentionally preserve last valid geometry. [Change handling](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L519-L540) marks NGC stale, while [Review is refreshed on generation](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L829-L847). [NGC navigation](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L1156-L1165) resolves IDs against the current sequence. An old line and a new pass can share an identifier. The stage strip also infers completion from the presence of objects, and [its hint](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L628-L636) searches only for untouched steps.

**Decision.** Make pending local edits visible outside the form. On Generate, resolve outstanding edits or focus the incomplete row with a clear choice to correct or revert it. Keep the last valid preview for orientation. After a committed edit mark both Review and NGC as previous revision immediately and suspend cross-highlighting until the revisions match. Use “3 operations · 1 needs a tool” instead of “Ready to generate” when a required assignment is missing. A valid inherited-tool Quick Move should identify the inherited T rather than show a generic missing-tool warning.

## 2. Layout for the machine PC

**Primary use is mouse and keyboard at the lathe.** Favor legibility at a glance, consistent keyboard travel, stable click targets and room to see the cut. Keep the density of a desktop editor. There is no reason to spend permanent screen space on a virtual keypad or giant touch controls.

### Proposed workspace

| Region | Normal editing | During playback or review |
|---|---|---|
| Top command row | New, Open, Save, Undo/Redo, Program and View units, Generate | Same positions, current revision and export state |
| Left job tree | Part, tools, ordered operations. One visible Add action per group | Highlight current operation and T. Follow playback only if enabled |
| Center | Full silhouette, selected geometry, operation paths and small view controls | Working edge, active stroke, stock state and optional reference outline |
| Right inspector | One task at a time, with a sticky item name, tool and linked geometry | Keep editable selection stable. Keep the insert and active T visible |
| Under canvas | Transport, scrub timeline and fixed Z/Ø cursor readout | Add active tool, pass, stop reason and section spacing |
| Bottom drawer | Single status line unless opened or a blocking item needs attention | Findings, NGC, Review, Setup Sheet and Info/Help, with expand and restore |

Keep step navigation optional. In [the current step strip](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L585-L608), clicking Part with no features creates a profile, Tools and Operations can issue instructions, and Review runs a generation. Give every step the same contract. Select the last item in the group, or show its creation choices. Clicking around should create no records. Retain F5 and a single visible Generate command. Split its menu into *Save job and write NGC* and *Export NGC as…*. Keep Ctrl+Shift+G for experienced users.

### Space budget and placement

[Current layout](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L153-L209) starts at 1800 × 980 and requests 340 / 1000 / 460 horizontally and 680 / 260 vertically. The [tree](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L81), [form](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L617) and [start card](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/workspace.py#L139) specify 260 minimum, 360 minimum and 560 fixed respectively. The center is carrying nearly all the flexibility. At 1280 logical pixels, the side minima alone leave at most 660 before borders and handles. This is a layout constraint, not a measured screen failure.

| Available width | Suggested tree | Inspector | Remaining center before handles | Default drawer |
|---|---:|---:|---:|---|
| 1920 | 280 | 420 | 1220 | 200–240 when useful |
| 1600 | 250 | 380 | 970 | 160–200 when useful |
| 1366 | 220 | 340 | 806 | 32–36 summary |
| 1280 | 200 | 320 | 760 | 32–36 summary |
| Below 1280 | Reveal on demand | 300–340 or pinned separately | Protect the canvas first | Summary |

These proposals require narrower minima, compact tree rows and labels above long fields. Use actual available desktop area and font metrics, including OS scaling. Short windows should collapse the drawer before reducing the section to a strip. Preserve [per-screen splitter restoration](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L1344-L1368) and add *Reset layout* and *Focus preview* with one-action return.

- **Q1 / I1 / I57.** [Quick Entry is stacked above every form](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L159-L165). Its four inputs, side, action and message compete with the [tool graphic placed after Advanced](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/tool_editor.py#L310-L372), which itself requests [260 px minimum height](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/tool_preview.py#L421). Collapse Quick Entry once another item is active. Pin the tool sketch above the scrolling fields or offer a resizable split. Begin at 200–240 px for the sketch, with an expand action. Keep the working corner and focused dimension visible while entering a designation or changing Q.
- **T1.** The tree [clears and expands all groups](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/tree.py#L86-L124) during repopulation. Preserve expansion, scroll and selection by ID. At narrow widths use one row with number, short operator name, T and a small status glyph. Put internal kinds and supplementary values in details. Summarize disabled operations in text as well as color.
- **P2–P10.** [Transport](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/workspace.py#L211-L255) already commits 100 px to buttons, 90 to speed and at least 200 to the move label before the scrubber, speed value, section spacing and cursor. Keep controls about 32–36 px high with legible symbols. Below roughly 850 px of canvas width, use a second line for motion details. Give the scrubber the flexible width and replace the speed slider with a percentage popover and presets. Keep cursor Z/Ø at the right.
- **V1.** [The legend](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/section_view.py#L666-L745) has 150 px nominal width with 30 used by its sample. The header, stock status, axis labels and legend share the top edge. Prior 727 × 531 captures showed a truncated approximation label and competing labels. Reserve a short header outside the plot, measure the key to its contents, and collapse it to *Layers* at small sizes. Use the active layer swatch to toggle visibility. Give overcut a boundary pattern distinct from the dashed rapid, since [both use red](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/theme.py#L73-L86).
- **F1 / W12.** [Findings](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/panels.py#L111-L130) allocates 560 + 100 + 180 px before location. Reflow at narrow widths to a severity icon, concise cause and operation on the first line, then location and action on selection. Keep the highest unresolved blocker visible when the drawer is closed.
- **Type.** [Global 9.5 pt](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/theme.py#L116) and 8 pt plot text are dense. Offer standard and larger desktop scales. Start with 10–11 pt labels and 11–12 pt tabular numerals for live values. Size fields to their signed precision, unit and font. Use the accent for selection and a text/icon cue for state. Keep the dark default.

## 3. Work through real jobs

### A. Turn one diameter without leaving the keyboard

Today [Quick Entry](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/panels.py#L339-L384) wires Return on each field to submission. [The command](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L661-L671) orders the Z limits, creates rough and finish together, and selects rough. [The helper](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/api.py#L22-L49) may create a rougher and supply feeds, speeds and allowances. This is an excellent shortcut whose defaults are disclosed late.

1. Focus finished Ø on entry. Set the side with a visible OD / ID toggle, then tab through Ø, Z front, Z back and optional stock. Show *Existing bore Ø* for ID. Return advances while required fields are incomplete. Allow Ctrl+Enter to commit from any field, with a visible button equivalent.
2. Show a one-line consequence summary before commit, for example **Rough + finish · T1 both · local stock · along Z**. Flag a proposed new tool as a template or assumed tool. A small disclosure changes rough only, finish only, both, tool pair, direction and cutting values. No extra confirmation for the common case.
3. If Z limits are reversed, show the normalized front and back with *Swap*. Do not silently make the displayed values disagree with the created feature.
4. On commit, select one combined OD Profile or ID Profile linked to the new geometry, highlight the cut and offer *Edit rough*, *Edit finish* and *Add next diameter*. The last choice carries the previous back Z into the next front. Keep Undo as one action. Make repeated journal creation explicit so a second Enter does not accidentally add the same toolpath.

### A1. One profile toolpath, configurable cuts

**Approved direction.** The two turning choices are **OD Profile** and **ID Profile**. Each creates one editable toolpath in the job tree. Roughing and finishing are independent sections in that toolpath. Both start enabled. Standard and Contour belong inside Roughing. Do not duplicate the menu by pass combination, travel direction or roughing method. Quick Turning is a shortcut into this same record. Keep dedicated drilling, grooving, threading, parting, standalone facing and manual functions.

#### Proposed inspector, shown for the metric journal

| Control | Example setting | Behavior |
|---|---|---|
| OD Profile · Journal | Ø28 · Z0 to −22 · stock Ø32 | Same geometry for both stages |
| Profile extent | Whole profile | Choose one continuous interval between vertex IDs for both stages. |
| Include front face | Off | Available for OD and ID. When enabled, rough the face before roughing the profile. |
| Finish face before profile roughing | Off | Default to one continuous finish from face to profile where possible. Enable for extra support during face finishing. |
| ☑ Roughing | T1 · Standard · along Z | Standard also offers along X. Contour uses a normal step. |
| Max DOC | 2.00 ΔØ mm | Show minimum, scheduling and boundaries on demand. |
| Stock to leave | X 0.40 ΔØ · Z 0.10 mm | Enter once. Show the affected surfaces in the preview. |
| ☑ Finishing | T2 · 1 cutting pass | Select the same or a different T. Feed, RPM and cutting settings are independent even with the same tool. |
| Finish extent | Same as profile | Optionally narrow finishing with start and end vertex IDs. |
| Summary | T1 rough to Ø28.40 → T2 finish to Ø28.00 | Show planned counts when available. Z leave applies only to relevant surfaces. |

These are dimensions from the [metric journal](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/journal-metric.json), expressed in operator units, not universal cutting defaults. Keep the two checkboxes and T numbers visible even if the body of a section is collapsed. Use a separate disclosure arrow to collapse a section. Turning a stage off retains its inputs but removes it from motion, validation of inactive settings, tool requirements, changes and output. Keep one overall Enable control on the tree row. Do not allow an enabled profile with no active stage to look runnable.

| Rough | Finish | Result |
|---|---|---|
| On | On | Default. Rough to the allowance envelope and finish the selected extent to nominal size. |
| On | Off | Rough only. Retain X and Z allowances. Show the resulting targets and offer **Zero X and Z** as one undoable edit. Never clear either value simply because finishing was disabled. |
| Off | On | Finish only. One pass to the requested target by default. Hide roughing controls. Do not create a synthetic rough pass or transfer to a disabled tool. |
| Off | Off | Recommend offering **Disable toolpath** instead of silently producing an empty operation. |

#### One pass must mean one pass

Keep **roughing step**, **stock left for finishing**, **finish cutting passes** and **spring passes** distinct. A single finish traversal can consist of many lines and arcs. A user should not have to oversize DOC, invent zero stock or accept a duplicate skim to get it. Count profile traversals separately from face cuts and approach/retract motions. Show the resolved counts and each stage's target before generation.

**Approved finish schedule.** Default to one cutting pass and zero spring passes. For multiple cuts, divide the remaining stock equally unless the user specifies a final DOC. Expose final X cut in ΔØ and final Z cut in axial units where relevant. Reserve the requested last cut before distributing the balance over the earlier cutting passes. With 0.0300 in ΔØ stock and three cuts, reserving 0.0050 for the last cut gives 0.0125, 0.0125 and 0.0050. Show the actual targets. Flag an impossible split at the input instead of silently converting a cutting pass into a repeat. For a single cut, the available stock defines the required removal.

- **OD example.** Ø32 to Ø28 with X leave 0.40 ΔØ yields rough Ø28.40. With two equal finish cuts, the nominal diameter targets are 28.20 and 28.00. A spring pass repeats Ø28.00 only when requested.
- **ID example.** An existing Ø20 bore to Ø22 with X leave 0.30 ΔØ yields rough Ø21.70, then Ø21.85 and Ø22.00 for two equal finish cuts. The allowance always points toward remaining material.
- **Z example.** On a front face at Z0 with stock on the positive side, 0.10 Z leave means rough to Z+0.10, then Z+0.05 and Z0 for two equal cuts. Reverse the sign for the opposite material side. Do not apply a uniform Z shift to every vertex.
- **Finish only with multiple cuts.** Derive the starting envelope from incoming material where reliable. Otherwise ask for explicit incoming finish stock or a first-pass target. For one finish pass the nominal profile is enough to define the requested path. Existing access and unknown-stock checks still apply.
- **Partial finishing.** Roughing covers the parent extent, which defaults to the whole profile. Finish A–B does not imply B–D is finished. Show remaining allowance outside the finish range and give it to subsequent operations as actual incoming material.

[Current finish offsets](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/finish.py#L106-L133) use one scalar. Increasing passes without a positive allowance can repeat the same trajectory. A combined editor alone cannot deliver independent X and Z distribution. Plan intermediate envelopes from the same resolved stock-to-leave definition, taper the remaining allowances toward zero, then resolve each compensated path with adjacent surfaces intact. A scalar normal offset cannot represent unequal X and Z leave at a shoulder. For irregular stock, show actual remaining material separately from nominal leave. Never label a repeated pass as another material-removing cut.

#### Facing and order of cuts

**Approved choices.** Provide **Include front face** within either OD Profile or ID Profile and a standalone **Face** toolpath for independent placement in the job. Use the same face editor. Do not add a third shoulder-facing toolpath. A shoulder is part of the selected wire or a groove operation when appropriate.

Use a separate face definition with **Face Z**, **Outer Ø**, **Inner Ø**, Z step and Z leave. Label the inner limit **Center (Ø0)** for solid work, **Bore Ø** for an annulus, or a specific editable diameter for a partial band. Identify the source of inferred diameters and show them before committing. A tube whose bore will later be enlarged needs the actual opening at face time, not an automatic substitution of the finished ID. Use the stock extent where appropriate for the outer limit. Neither OD nor ID alone determines the facing tool, direction or permissible travel. Highlight overlapping face requests on the same Z plane. Never add a synthetic centerline vertex or change the profile's authored endpoints. Preserve an explicit Ø0 vertex if it is genuinely part of the drawn shape.

**The choice is when to finish the face.** In both sequences, rough the included face first whenever roughing is enabled. Show a single checkbox, **Finish face before profile roughing**, off by default. Keep the order visible in the summary. Do not carry a previous job’s early-finish choice into a new profile automatically.

| Face finish timing | Sequence with both stages enabled | T1 roughs, T2 finishes |
|---|---|---|
| **After profile roughing** (default) | Rough face → rough profile → finish face continuously into the adjoining profile where feasible | T1 → T2 |
| **Before profile roughing** (opt-in) | Rough face → finish face → rough profile → finish profile | T1 → T2 → T1 → T2 |

**Default — protect the finished edge.** Avoid raising an unnecessary burr by carrying the final face cut directly across the rim into the finished profile. Plan the working contour as one connected chain before compensation. Follow any assigned chamfer or radius exactly once. No retract, rapid, dwell, compensation reset or second lead-in at the junction. Several connected feed or arc blocks can form one continuous cut. Keep the face and profile identifiable in Review even when the motion is continuous.

A continuous pass requires the same suitable finishing tool, a selected profile range that meets the rim, compatible compensation and an accessible cutting direction. For OD, the face cut must arrive at the outside edge to continue down the OD. For ID it must arrive at the bore edge. The current outside-in face traversal cannot simply be appended to a front-to-back OD finish. Do not reverse a cut blindly, bridge unselected geometry or force a join through a stop. If continuity is unavailable, show **Separate finish cuts** with the specific reason and preview both leads. Retain the chosen order. When multiple finish cuts are requested, prioritize continuity on the final sizing pass.

**Early face finish — preserve support.** Complete the face across its requested diameter band before any profile removal in this toolpath, particularly a neck or relief farther back in Z. Do not let X/Z level sorting or tool-change optimization move a profile cut ahead of it. This mode deliberately separates face and profile finishing. Do not recut the finished face later to recreate continuity. Show the extra tool changes when applicable. With one T, keep independent feeds and manual RPM settings without inserting another tool change.

**Inactive stages.** Hide the timing choice unless facing, roughing and finishing are all enabled and relevant. Rough-only cuts the face first to the requested Z allowance and then roughs the profile, without a hidden finish. Finish-only goes directly to face and profile finishing, joined where feasible. No included face means no inserted face cut. Standalone Face keeps its position in the job.

The order applies within this toolpath. If a prior operation already necks down the part, an integrated face cannot restore that stiffness. Show earlier operations and allow an independent Face earlier in the job. Do not silently reorder unrelated tools. A connected face-edge radius or chamfer should have one identified owner. The summary should distinguish a completed face plane from any rim break left for the adjoining profile.

[Today's face planner](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/face.py#L47-L108) moves from outside toward center or bore and appends a pass at final Z. Its finish_leave sets a last-pass depth. Separate rough and finish stage targets are needed for independent ordering and stock left at a rough face. Do not imply support for every direction or internal bar just by exposing the face option.

#### Face stock and feed approach

**Current behavior.** [Face](../../convlathe/planners/face.py#L49-L108) prefers the [remaining section’s global front](../../convlathe/material/section.py#L227-L248) over operation stock Z, then falls back to the blank. An unknown front can produce a single pass with a notice. The [machine defaults](../../convlathe/profiles.py#L115) are 1 mm radial and axial. [Standard roughing](../../convlathe/planners/rough.py#L350-L405) can use only the available air ahead of a run. [Finish](../../convlathe/planners/finish.py#L197-L224) uses a tangent lead. None of these alone establishes a common minimum before contact. The following is the requested design.

**Shared face editor.** On standalone Face and both Profile sides, show **Finished face Z**, **Stock front Z** with **Auto** on, and read-only **Material to remove** beside the existing limits, DOC and Z leave. Show the source inline. Use the most forward remaining material **within the selected face band** at entry to this stage. A boss outside the band can still obstruct the approach. Check the entire tool route against surrounding stock.

* Recalculate Auto after edits to stock, limits or preceding cuts. Use declared blank front as a fallback when applicable. Distinguish unknown, known empty and a front behind the target. Never display unknown as zero or present a single pass as verified stock removal.
* Clear Auto to enter a measured front, for example on saw-cut stock. Preserve that override and show discrepancies with the model. Use it for face depth planning. Resolve conflicting stock before relying on the disputed space for rapid travel. Do not erase other modeled material. Restore Auto in one click.
* For a known front, total removal is max(0, front Z − finished Z). Rough to finished Z + Z leave, bounded by the available stock. Preserve leave for rough-only. Recompute remaining material between stages, without reapplying the original stock front to finishing.

**Help example.** Front +.100″, finished Z0, DOC .030″ and leave .010″ give .100″ total. Rough at +.070″, +.040″ and +.010″. Finish at Z0 at the selected point in the sequence. An unrelated boss at +.200″ outside this band must not add facing passes.

**Advanced options → Approach.** Inherit the machine profile. Offer per-operation overrides with **Reset to machine defaults**. Keep the group collapsed and indicate active overrides in the summary. Display the physical direction and units at each field.

| Setting | Initial default | Meaning |
|---|---:|---|
| X positioning clearance | .050″ / 1.270 mm radial | Room for rapid positioning. Show the .100″ diameter equivalent alongside the radial value. |
| Z positioning clearance | .050″ / 1.270 mm | Axial room for rapid positioning. |
| Feed approach | .025″ / .635 mm | Requested travel under feed before predicted contact along the incoming path. **Minimum .010″ / .254 mm** beyond compensated geometry, including for overrides. |

**Count the cushion once.** Nose compensation locates the cutting geometry. It supplies zero free air by itself. The .025″ default already includes the minimum. Do not add .010″ again, inflate the tool radius, shift the finished contour or add positioning clearance to every feed lead. Consider a .016″ circular nose approaching a flat surface perpendicularly. If the nose contacts first, the default feed transition puts its center .041″ from the surface. The minimum puts it .026″ away. These are physical distances, independent of the posted Q reference or X diameter display.

**Shared calculation for generated entries.** Apply to Face, OD/ID roughing, finishing and grooving wherever an air approach leads into a cut. Preserve specialized synchronization requirements and explicit manual moves. Keep each planner responsible for cut direction, tangent leads and the contour itself.

1. Find earliest predicted contact along the incoming path using the oriented cutting geometry and incoming stock. Include the insert where modeled. For a partial band, the programmed diameter can lie inside stock. For an ID entry the available air may be toward center. A nose-center offset from the programmed endpoint alone cannot establish contact.
2. Work backward along the actual approach from that contact to locate the rapid-to-feed transition. Begin feeding earlier when a lead, limited rapid access or geometry requires it. Check the swept rapid independently. Preserve the minimum through unit conversion, sampling uncertainty and posted coordinate rounding. Treat unknown material as unverified.
3. **Recommended handling for tight entries.** First extend feed back along a clear route or keep the preceding motion under feed. A continuous face-to-profile cut needs no new approach at the rim. If a new rapid entry cannot meet the requested distance, show requested and available travel and offer a different entry or an explicit smaller override within limits. Never silently shorten the requested cushion or issue a rapid inside the minimum. If no valid rapid entry exists, identify the affected pass and require a revised route or stock definition for that entry.

**Review examples for Claude.** Show the last rapid, first feed and predicted first contact in planned and posted motion for OD, tight ID, a partial face and a tangent lead. Include a .010″ boundary in both units, a rejected smaller override, an unknown front, and a continuous finish through the rim. Confirm that changing the cushion alone leaves target geometry, allowances and cut order intact.

#### Engineering boundary

One saved profile operation owns side, geometry reference, enabled stages, tools, feeds, manual rpm, allowances, optional face, profile extent and optional narrower finish extent. Expand enabled stages into ordered planner requests before planning. Reuse Standard, Contour, Face and Finish calculations where applicable. Keep stable parent and stage IDs through findings, stock updates, preview, NGC mapping and the setup sheet. Only adjacent active stages with different T numbers require a tool change. A change of cutting conditions still belongs to its stage, even when both use T1.

Replace [the later-operation heuristic](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/rough.py#L579-L598) with explicit knowledge of the linked finish stage and extent for combined profiles. Preserve per-stage settings on strategy switches. Reordering, duplication and undo act on the parent. Allow separate rough-only and finish-only profiles to reference the same geometry for jobs with another operation between them. Avoid automatic merging of existing independent operations. Do not expose unsupported ID Contour as a selectable working mode. Show its availability and never silently substitute Standard.

### B. Build a stepped shaft or a bore

**Decision.** Keep ordinary clicks at whole-feature or operation level. Add precise vertex editing inside Profile Builder. Editing the drawing and editing the table must change the same record. Selecting a point does not change the machining extent. Editing the underlying shape updates its linked operations. Do not introduce individual line assignment in this round.

#### What the engine expects today

A wire here means an ordered, connected chain of straight lines and circular arcs in the Z–radius plane. Enter one working-side boundary as Z and Ø, normally starting at the front and progressing toward the chuck. Choose OD or ID once for the profile. On OD, material lies toward the axis. On ID it lies outward. Do not trace the mirrored side or close the shape back to the axis. Use separate chains for disconnected contours. A constant-Z shoulder is valid. A constant-Ø length is a journal. A line changing both is a taper. Draw finished dimensions, leaving stock, allowances, tool nose compensation and travel to the operation. See [feature definitions](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/geometry/features.py#L1-L39) and [chain construction](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/geometry/profile.py#L19-L84).

| Vertex | Z mm | Ø mm | Corner | To next | Meaning |
|---|---:|---:|---|---|---|
| A | 0 | 24 |  | Line | Start of journal |
| B | −20 | 24 | Radius 0.8 | Line | Root of shoulder |
| C | −20 | 36 | Chamfer 0.5 | Line | Outside shoulder edge |
| D | −45 | 36 |  | — | End of second journal |

B and C share Z but identify different corners. The unbroken B coordinate stays at Z−20, Ø24 even after the radius is added. In this right-angle example the radius reaches the journal at Z−19.2 and the shoulder at Ø25.6. The geometry uses radius internally, so a 0.8 radial setback changes the displayed diameter by 1.6. The 0.5 chamfer at C takes 0.5 along each neighboring surface. That is a 1.0 change in Ø on the shoulder. State the actual convention next to the entry. Do not present equal setbacks as an arbitrary angle-and-length chamfer.

#### What each planner actually consumes

| Operation | Current source behavior | Consequence for UX |
|---|---|---|
| [Layer roughing](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/rough.py#L115-L151) | Samples referenced chains individually for a material envelope. Front and back Z can bound the operation. | Two roughing operations can share the same profile and use different Z windows. This does not select a shoulder at a single Z. Keep the complete surrounding geometry available. |
| [Finish](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/finish.py#L91-L110) | Appends all segments from the referenced features in order. Normalizes the whole chain front first and reverses for left-hand travel. | Use one continuous path. There is no start/end vertex selector. Reversing the complete chain cannot repair a gap or a wrongly ordered middle feature. |
| [Contour roughing](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/contour.py#L47-L65) | Appends whole chains and normalizes direction. Currently OD only, although the [preset list](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/quick.py#L99-L104) includes Contour bore. | Show why contour boring is unavailable and offer Z or X layers. Do not present the preset as a working ID strategy. |
| [Face](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/face.py#L36-L46) and [part off](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/groove.py#L297-L322) | Facing accepts operation dimensions or a face feature. Parting uses blade datum, Z and stop diameter. | These need dimensions, not a general wire. |
| [Groove](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/groove.py#L117-L138) and [profile groove](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/profile_groove.py#L1-L16) | Dedicated groove feature. A shaped groove can have its own ordered vertices running from one lip across the recess to the other. | Reuse the vertex editor for supported groove profiles. Keep groove strategy and tool access separate. |
| [Thread](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/thread.py#L65-L103) and [drill](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/drill.py#L66-L92) | Thread consumes a thread feature. Drill uses operation and tool data. | Do not offer arbitrary outline segments as equivalent inputs. |

**Sharing.** [Operations](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/model/document.py#L160-L178) link to feature IDs. The [form](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L852-L871) checks whole features in job order. Different operations can share all or some of the same **features**. They cannot generally name different spans within one profile. This falls short of the [partial-sharing goal](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/docs/architecture.md#L53) and [Q4 example](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/docs/decisions.md#L75). It does not require a CAD-style selection system to close that gap.

**Mind the split.** [Start new chain here](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L936-L987) moves the chosen row and following rows to another feature. Splitting at C leaves A–B and C–D. B–C is no longer authored and B and C are now endpoints, so their interior breaks no longer resolve. Existing operations keep the first feature. Reassigning both does not restore the original corner records as interior turns. A blank row is ignored. [Chain](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/geometry/entities.py#L224-L253) assumes ordered connectivity without enforcing it at construction. Preview the lost span and affected breaks before a deliberate split. Require consecutive endpoints to match for planners expecting a continuous chain. Never silently bridge a gap.

#### Proposed corner workflow

1. Open the profile or click its existing outline. Today [the outline](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/section_view.py#L485-L504) carries the feature ID, and [picking](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/section_view.py#L827-L869) sends the feature or operation ID. Keep that behavior outside the builder.
2. In the builder, show small outlined dots for editable vertices on the active side. Provide **Vertices** and **Show IDs** checkboxes above the table and in View → Layers, backed by the same preferences. Default to dots while editing only, IDs off, active ID on hover or selection. Hide the overlay during playback. When dots are off, the table still works.
3. Clicking a dot selects and scrolls to its row. Selecting a row highlights its point and adjoining spans. Use a 5–7 px dot and a larger invisible pick radius. Choose the nearest visible point. If points overlap, offer a short list with row, Z and Ø. Give the active profile's dots priority over paths. A break remains selectable on the drawn bevel or radius and at its original virtual intersection. Generated tangent points never become extra editable rows.
4. Put a visible choice in **Corner** on each eligible row. Show a dropdown indicator even when the cell is blank. Offer two illustrated choices, **Chamfer** and **Radius**. Blank leaves the original intersection. Delete or a small clear button removes an existing break. On selection show the size field, a magnified local sketch oriented like the actual OD or ID and a live preview on the part. Keep C0.5 and R0.8 as keyboard shortcuts. Typing a shortcut updates the choice and vice versa. Escape discards the draft. Enter accepts one undoable edit.
5. Commit chamfer to that vertex’s corner type and size, or fillet to its corner type and radius. Clearing the cell removes only the break. Keep Z, Ø, adjacent span definitions and other vertex data. Report which linked operations will replan. An invalid value keeps the last valid shape and identifies the limiting adjoining span. First and last rows need a second adjoining surface for this kind of corner. Do not invent one. The [current break calculation](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/geometry/profile.py#L67-L119) handles two adjoining straight lines only.
6. Give **To next** its own **Line / Arc** selector. A fillet rounds a vertex. A profile arc connects two vertices and belongs to the starting row. For an arc enter the radius, then select the actual curve from highlighted candidates. Start with short solutions and expose long sweeps on demand. At a semicircle suppress duplicate choices. Show travel arrows and preserve machine direction when the view flips. [Current support](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/geometry/entities.py#L205-L221) includes radius, rotation sense and long/short sweep. General tangency solving and line-to-arc corner blends remain later geometry work.

**Reference interactions.** Borrow the point-to-row relationship and visual distinction between ordinary and active dots from [DXF Tooling](https://github.com/jacob-cnc/DXF-Tooling/blob/c779a7fc98977a3d62bb87fba28b7e8066f0e7b2/app.py). Borrow the highlighted alternative from the [compound MPG quadrant graphic](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/b8b538108aafacb0c1aa2fd320f77eb07fad438f/reference/Manual%20Compound%20Slide/src/quadrant_graphic.py). Here the operator should be able to click the actual candidate. A tangent fillet on two straight segments normally has one intended solution once the vertex and radius are known. Skip the quadrant question in that case.

#### Profile extent — one continuous interval, no zone manager

**Approved.** Move the extent selector up to the OD or ID Profile header. Both active stages inherit it. Keep one optional finish override inside that range for whole-profile roughing followed by selective finishing. This avoids asking a user who wants the same interval for rough and finish to enter the endpoints twice.

| Control | Normal setting | When changed |
|---|---|---|
| Profile extent | Whole profile | Between vertices → From and To, labelled with ID, Z and Ø |
| Finish extent | Same as profile | Limit further within the parent range. Hidden when finishing is off. |
| Include front face | Off | Independent face definition and order, described in §3A1. Never inferred from membership of the first vertex. |

The default follows the full profile as it grows. A named range follows its two persistent source vertices, including intervening edits. Show stable human-readable labels with coordinates. Store immutable identities independently of displayed sequence numbers. Highlight the exact resolved extent. Reversing travel for tool hand does not change the selection. If a referenced endpoint is removed, the path becomes disconnected or a change reverses its topology, flag the affected range for review. Never fall back to the entire wire. Keep roughing’s existing Z limits as advanced trims within the extent, with a clear message for an empty intersection.

**Four-vertex example.** The A–D profile above corresponds to V1–V4. One profile draws the part. The two operations each reference it once.

| Toolpath | Extent | Requested surface |
|---|---|---|
| OD Profile 1 | V1 → V2 | Front journal A–B |
| OD Profile 2 | V2 → V4 | Shoulder B–C and rear journal C–D |
| Alternative | V1 → V4 | All three spans, subject to tool access |

V2 is a boundary. Sharing it does not repeat the A–B or B–C spans. V2 → V3 asks for the shoulder alone. Since both vertices are at Z−20, those endpoints cannot be encoded by two Z limits. A single vertex has no length and cannot select a cut. Do not create extra vertices at the centerline, tangent points or display tessellation boundaries.

**Break at a shared endpoint.** Build the complete finished chain first and keep the source identity of each generated break. By default the following segment in drawn order owns the break at a shared vertex, regardless of tool hand or execution order. Here that is the range beginning at V2. The first finishes to the journal tangent at Z−19.2. The next starts at that tangent, traverses the R0.8 blend to Ø25.6 and continues along the shoulder. A different tool may be better suited to the radius. Allow one explicit change of ownership from the highlighted break, with both ranges visible. If neither tool can reach it, show residual material. If two finish stages claim it or neither does, show that fact instead of silently double cutting or dropping it. Roughing and finishing the same area is intentional. Evaluate coverage by stage, keeping the physical stock history separate.

**Implementation cost and boundary.** A selected range identifies requested finished surfaces. It is not a clipping rectangle for tool motion. Resolve breaks before slicing, retain the full part as protected context, and calculate entries, departures, compensation and tool access for the selected work. Process actual stock in job order. Neighboring stock may prevent a tool reaching its range. Report the remaining area without extending the operation into the neighboring range.

- First support contiguous finishing and the existing whole-profile default. A finishing range still needs correct leads and end-edge treatment.
- For layer roughing, use the existing region logic only when the selected surfaces are unambiguous along Z. Same-Z shoulders, return curves and recesses need a real boundary at the shared end. A shoulder-only cut may call for finish-only or a groove operation. Do not turn zero axial width into an invented roughing interval.
- For contour roughing, preserve adjacent geometry while deriving offsets. A selected wire cropped before offsetting can change the end conditions. Offer only verified combinations of side and strategy. If roughing cannot honor a selected range, state why and let the operator choose a supported strategy. Do not silently rough the full part.
- Keep one continuous range per toolpath. For interrupted surfaces use another toolpath referencing the same profile. No named zone objects, arbitrary edge lists, or duplicated profile records. Offer **Continue profile** when more of the wire remains. After V1–V3 it prepares V3 through the last vertex on the same profile, with the shared break assigned by default and front facing off. Preview the proposed range before accepting it. Do not duplicate the wire or the face operation.

### C. Add an operation or replace a tool

- Begin each operation with **What it cuts · Tool · Strategy**. The [current form](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L819-L887) gives every operation a tool selector and a 110 px checklist of all features. Use compact whole-feature links, the existing selection and a clear list of linked features. Keep per-line assignment out of this workflow. Hide irrelevant sections for stops and comments. Filter compatible features first, with a visible route to the full list.
- Keep geometry editable from the cut through a linked summary. For example, a groove operation should expose width, datum and floor as linked dimensions, with the plunge strategy below. The [feature schema](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/schema.py#L135-L152) lists radial and face fields together. Show the applicable set once, and use a blade sketch to indicate whether Z denotes front, center or back.
- Use a searchable tool picker, retaining project, machine snapshot, populated templates and custom sources. Match by T, description, designation, operation and minimum bore. Explain an incompatibility alongside a suggested alternative. Display source and snapshot age without requiring a connection.
- Preserve [editable catalog fills and per-field reset](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/tool_editor.py#L187-L206). Keep Q and automatic orientation visible on the sketch. Show the source of a manual override. On [number collision](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/tool_editor.py#L468-L490), show “Library T1 is occupied. Add this copy as T6?” with a change-number option. Retain direct T numbers and controller-owned offsets.
- [Tool deletion](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L711-L732) clears references immediately, while feature deletion names affected operations. For an in-use tool, offer **Replace in 3 operations**, **Leave unassigned** and **Cancel**, as one undoable edit. Renumbering should preview affected operations and never write machine offsets.

### D. Make Quick Moves as quick as the name

The highest-value new editor is a small move table. It should work with a number pad, carry forward omitted axes visibly and use the same unit handling as the journal editor.

| Motion | Coordinate mode | Z | X Ø | Feed | More |
|---|---|---|---|---|---|
| Rapid | Absolute | Entry | Inherited | — | From current tool point |
| Feed | Absolute | Entry | Entry | Entry | Show length |
| Arc | Incremental | ΔZ | ΔØ | Inherited | Radius, sense, short/long |
| Dwell | — | — | — | — | Seconds |

Use distinct styling for inherited values and typed values. Show the actual start and resolved end on the selected row, especially across a tool change. Default to the controlled point. Let users paste rows and undo a paste as a unit. Keep raw data available under Advanced with explicit internal units. Put stops and custom blocks on the same Manual menu, with a single-line summary in the operation tree.

There is already a [detach-pass helper](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/api.py#L56-L94). It inserts the new block after the source operation and maps unrecognized motion kinds to feed. **Do not expose it directly as “Edit this pass.”** First preserve original execution position, entry/exit, tool reference, feed and identity for eligible ordinary passes. Exclude synchronized cuts and native cycle children until lossless handling exists. Mark detached content when its source changes, with *Compare* and *Restore generated pass*. This is a second milestone after basic manual entry.

### E. Define a thread from the thread form

[Templates](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/templates_dialog.py#L25-L77) are useful for starting an unsaved job. [Opening one](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L1195-L1224) replaces the current job after the discard check. Keep thread creation in the regular thread workflow. Reuse the resolver and catalog in the thread form. Offer search by designation, family and pitch or TPI. Show provisional data beside the result, including after selection. Never silently import a template's entire blank or replace its tools.

Keep the first screen short. Show designation or custom dimensions, OD/ID, start and end Z, starts, tool and rpm. Beneath it show resolved pitch, lead, crest/root Ø, approach Z, last full-depth Z and relief status. Display a two-start thread as 0° and 180° at a common feature datum. Keep approach distance separate from circumferential phase. Show the existing tool-derived tip form. Expose [approach](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/thread.py#L95-L124) beside the suggested correction when the check calls for a longer entry.

**Fix the cycle selector.** [Thread presets](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/quick.py#L104-L111) store “auto”. The [checkbox binding](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L116-L120) turns that nonempty string into a checked box. [Thread planning](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/thread.py#L133-L149) distinguishes automatic, explicit true and false. [Drilling](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/drill.py#L112-L153) also has an automatic state and can resolve to G81, G73 or G83. Use *Auto / Explicit passes / Request native* with an adjacent result such as “Auto → G33 · tapered thread” or “Auto → G73 · chip break.” Keep qualification visible in Review. Do not force a changed strategy merely by reopening the form.

### F. Prioritize the actual cutting tool in playback

The current branch already includes [mounted tool shapes](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/preview/tool_shape.py#L74-L109), [continuous timing](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/preview/timing.py), [progressive stock](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/preview/stock.py) and [analytic thread sections](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/thread_layer.py#L1-L17). Keep them. The earlier screenshots show the previous marker and hatch. They should not drive a second implementation of these features.

1. **Show the cutting end at true scale.** [Current rendering](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/section_view.py#L555-L595) draws a filled insert, bright edge and a dashed, filled holder. Keep the insert and active edge dominant. Replace the holder display with a short, tapering shank ghost, roughly one insert length behind the seat as an initial visual target. Try a thin muted outline at 15–20% opacity fading away, no body fill. Provide a single *Shank ghost* checkbox. Do not display a full holder, bulky shank or quick-change toolpost. The visual crop must never change modeled geometry or validation. Keep the same visual priority in the persistent editor drawing. Only reveal extra dimensional guides there when editing a related field.

   Use the actual mounted orientation and working corner, true nose radius, blade width and corner radii, threading flat or radius, and custom cutting profile where defined. For a drill or other solid tool, show the working end. Preserve the outgoing T through park, switch at the tool event, and maintain a consistent physical anchor across reference changes. Keep the tool on the working side only. Label incomplete geometry as estimated and avoid suggesting invented detail. Keep the insert visible during motion without artificially enlarging it at distant zoom.
2. **Separate pointer and tool.** Keep the fixed cursor readout. Put the tool’s controlled point in a labelled field and optionally show nose center and contact under detail. [The moving label](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L949-L966) currently formats three decimals and includes a long internal ID. [The pointer](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L562-L568) gives four in inches. Use consistent precision, visible units and tool identity. Move IDs to tooltips and F12. Avoid rounding a small inch move to apparent zero.
3. **Make stops unmistakable.** [The pause reason is appended](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L1125-L1143) to the longest playback string. Place “Paused · Change T1 → T4” beside Play until resumed. Keep the existing play, scrub and single-move steps. Keep normal toolpath clicks focused on the operation. No additional timeline controls are requested.
4. **Show the difference between design and removal.** Label the thread outline *Target*. Offer *Target / Stock at cursor / Overlay*. The current thread display can depict analytic teeth while stock follows a planar sweep. Do not imply a particular helical flank has been cut to size from the target alone. Until per-start removal is available, label that limitation locally. Keep provisional phase and missing tool dimensions visible without interrupting playback.

### G. Resolve a warning and take the job to the machine

[Findings already group by cause](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/panels.py#L148-L204) and [locate affected geometry](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L1166-L1176). Suggested actions currently live mainly in tooltips. Give the selected finding a visible fix row. For a short approach show *Edit approach*. For insufficient bar reach show *Choose boring bar*. For a mismatch show *Compare T numbers*. After editing, preserve the view and return to the next unresolved cause. Keep an acknowledgment tied to its inputs and display acknowledged items distinctly.

Bring the existing [HTML setup sheet](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/review/setup_sheet.py#L82-L183) into desktop Review with *Preview*, *Print* and *Save beside program*. Use the same revision as the program, list direct T numbers in use order, show operator notes, blank and datum, manual speed changes, custom blocks and advisory differences. Keep the program writable offline. For an explicit draft, label its status on the sheet. Show the last written path and *Open folder*. [Job saving checks external changes](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L1260-L1279), while the paired NGC writer replaces the path directly. Warn only when the destination was externally changed or belongs to a different job. Leave routine regeneration frictionless.

### H. Info/Help tab — learn from a real part

**Approved direction.** Add a permanent **Info/Help** tab next to Findings, NGC, Review and Setup Sheet. It should work offline at the lathe, stay readable while editing and never replace the open job just to explain a field. Offer an expanded reading view and restore the previous drawer size on return. F1 should open the topic for the focused field or finding. An explicit pin keeps a walkthrough open as focus moves. Give the operator search, back/forward, contents and a link back to the exact field.

Organize around actions such as *Turn a stepped shaft*, *Bore a sleeve*, *Enter a radius*, *Leave stock on a shoulder* and *Make one cut*. Index synonyms including bore/ID, DOC/depth of cut, corner break/fillet and TPI/pitch. Never require knowledge of planner names. Include **What changed?** when a field is disabled or a strategy is unavailable. Explain how to correct it on the active machine profile.

**Every topic should answer these questions in order.**

1. What will this operation cut? Show a small annotated sketch of the starting material, finished geometry, cut direction and tool reference.
2. What do I enter? Give actual values in entry order, name required inputs, identify inherited or derived fields, show which units are active and distinguish Ø, ΔØ, radius, axial and normal distances.
3. What does the planner accept? Explain wire order, allowed sides, linked features, limits, available tool geometry, defaults and incompatible options. Explain what leaving a field blank means.
4. What should I see? Show actual resolved stage targets, stock left, tools and a matching preview from the documented example. Explain the difference between a requested cycle and the method selected. Do not promise exact counts where stock or capability changes them.
5. What goes wrong most often? Include a common mistake and its remedy, plus a direct link to the field. A blocked example needs a corrected version.
6. Offer **Open example as copy** and **Show inputs**. Never write files, generate controller output or change the current setup by opening Help. Respect unsaved edits before switching jobs. Keep editable copies separate from the packaged originals. Each example also appears in Templates. Both entry points open the same versioned editable job as a copy. Help adds the walkthrough. Avoid a second catalog or separately maintained dimensions.

#### Required example catalog

Every user-facing toolpath must ship with an actual editable example. The table identifies available source material and missing work. A source fixture is a reference for authoring a lesson, not a finished example job. No new example files have been built or exercised in this review.

| Topic | Existing material and lesson to package |
|---|---|
| OD Profile, Standard | [Metric journal](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/journal-metric.json). Use Ø32 to Ø28, Z0 to −22. Show T1 and T2, then the same T for both. Include rough only, finish only and a true one-pass version. |
| ID Profile, Standard | [Sleeve from tube](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/sleeve-tube.json). Finish Ø22 to Z−32. Show existing bore, reach, along-Z cuts and a separate along-X variant with real Z spacing. |
| Profile faces | [Solid sleeve](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/sleeve-solid.json) shows facing to Z0. [Tube](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/sleeve-tube.json) gives an annular case. Add integrated OD and ID examples with explicit limits and both face-finish timings on a necked shaft, a continuous finished rim and a case where the tool requires separate cuts, a standalone face before drilling and a shoulder within a selected range. Label the current separate face operation accurately. |
| Contour and vertex-limited finishing | [Bead contour](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/bead-contour.json) and [bead recess](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/bead-recess.json). Contrast normal step with X/Z leave. Add the A–D stepped shaft from §3B, whole rough and A–B finish, plus adjacent ranges A–B and B–D with a shared blend once supported. Give ID Contour its own working example only when supported. |
| Drilling | [Solid sleeve](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/sleeve-solid.json) includes Ø16, Z start +2, depth 40, peck 6. Explain tip versus full-diameter depth. Add straight, center and chip-break cases alongside full retract. |
| OD, ID, face and shaped grooves | [Face groove](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/face-groove.json) spans Ø30 to Ø40 at Z0, depth 4. Package [the 8 mm staggered groove](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/tests/planners/test_planners.py#L157-L165) and [the 15° trapezoid](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/tests/planners/test_profile_groove.py#L8-L23). Add a real internal groove. Show blade reference, plunge, wall and floor allowances, and inaccessible residual. |
| Part off | [Solid sleeve](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/sleeve-solid.json). Finished-face datum Z−30 to center. Add the remaining-web variation and explain which piece is retained. |
| Threading | [Two-start](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/two-start.json) uses 3.175 mm pitch and 6.35 mm lead. [1/2 NPT](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/examples/npt-half-inch.json) shows taper. Use the existing [template catalog](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/docs/build/thread-templates/README.md) for inch, metric, Acme and Tr. Add internal, custom and linked relief cases. Explain phase, approach, root and qualification. |
| Quick Moves | Turn [the feed-first case](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/tests/planners/test_quick_moves_entry.py#L19-L56) into an editable job. Show From, inherited tool, absolute and incremental values and an arc with an illustrated choice of sweep. |
| Events and custom G-code | New jobs required after resolving the event contract. Include a stop, inspection message, timed dwell, other supported event types and a short custom block with a unit conversion and an ambiguous case. Show the preview gap and what the operator must review. |

**Maintenance rule.** Associate each exposed toolpath and variant with a help topic, required fields, unit behavior, capability restrictions and a versioned job. Use the same field metadata and unit formatter as the inspector. Write the explanation in shop language. Keep example values sourced from the job. Display a clear distinction between available, provisional and planned capabilities. Do not claim machine qualification from an example. Treat the matching Help topic and working example as part of each future toolpath delivery.

## 4. Engineering strategy

| Keep | Change | Why |
|---|---|---|
| Headless planning, typed units and shared geometry | Give each editable parameter a context-aware unit, default, visibility rule and effective value. Let the form and sheet read the same definition. | One fix covers X/Z roughing, facing grooves, inherited values and tri-state cycles. |
| Existing operation registry and presets | Normalize each saved operation once. Expand an OD or ID Profile into its enabled stages with stable source IDs. Reuse that definition in forms, Help and planning. Keep the operator label separate from the saved ID. | Prevent the event payload split and stale preset descriptions when strategy changes. |
| [Document transactions](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/model/service.py#L55-L87) | Move merge keys, undo/redo labels and clean-state initialization into the service. [Forms](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/forms.py#L621-L642) and [Document](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/document.py#L22-L66) currently access private stacks or digests. | A complete row, pasted region or coordinated tool swap stays one undo action. |
| Asynchronous regeneration and private stock copies | Separate output eligibility, playback selection and stock request ownership from [MainWindow](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/gui/main_window.py#L777-L1105). Use one document-generation identity across draft, plan, check, stock and file. | A later worker response cannot make an older job look current. Keep heavy work outside the UI path. |
| Shared physical tool contours | Move the pure shape provider below the GUI package. [Mounted shape](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/preview/tool_shape.py#L74-L93) imports the editor module and catches all exceptions. Distinguish missing dimensions from an internal error and log the latter. | The editor, sheet and viewer can agree on an anchor without sharing widget dependencies. |
| F12 element codes and debug layers | Keep IDs stable through layout changes. Add semantic action names and visible keyboard focus. | Operators can report a problem precisely. Controls remain discoverable without debug mode. |

Avoid a framework rewrite. Extract each piece when addressing its first operator-visible problem. Update the [README](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe/README.md) to separate historical planning language from the implementation status. Keep provisional machine behavior identified.

## 5. Recommended delivery order

These are proposed future review criteria. No acceptance runs were performed.

| Order | Work package | What would demonstrate success |
|---|---|---|
| 1 | Trust in dimensions and output | A view switch preserves a typed inch diameter. X passes use real Z spacing on both OD and ID. Auto strategy survives reopen. A post refusal cannot replace a normal output file. Review and NGC show the same revision. |
| 2 | Machine-PC layout and quick turning | Enter one diameter and two Z limits with a keyboard, inspect the proposed T and create a single profile with rough and finish on. Switch either off without losing its settings. Show one genuine finish pass, multiple distinct cuts, X/Z leave and a face in either side’s workflow. Verify face roughing leads both sequences. Confirm a connected final cut through the rim by default and complete face finishing before necking in the early mode, even if this adds tool changes. The active insert, orientation and edge match the selected tool in the editor and playback. Only a faint optional shank ghost accompanies it. At compact width, read the stop reason and coordinates without dragging a splitter. |
| 3 | Manual work and geometry | Insert a stop and a short feed without JSON. Pick a vertex from the table or the drawing, choose Chamfer or Radius, then clear the cell to restore the original intersection. Limit finishing by vertex IDs, and see both views update. Choose an outgoing arc graphically. Hide all vertex dots and IDs. Undo each edit once. |
| 4 | Review, setup and Help | Verify the active T and current revision, resolve a finding, regenerate and print a matching setup sheet. Open the focused field’s Help topic and the same editable example via Templates for each released toolpath. An advisory tool mismatch stays visible without preventing generation. |
| 5 | Deeper capability | Inspect thread phase and relief through the thread form. Compare a changed ordinary pass against its generated source. Defer pass detachment until order and motion semantics are preserved. |

**Where I would stop.** I would defer 3D stock, elaborate fixture modeling, more thread families, a compulsory setup wizard and a new tool-number assignment system. The most useful next milestone is a machinist completing a small but mixed job without leaving the part view, decoding raw fields or wondering which program is current.

## 6. Decision record and remaining scope

| Item | Direction |
|---|---|
| Q1 | Integrated stock-end facing on OD and ID Profile, plus standalone Face. Handle shoulders through the wire or a groove. No shoulder-only facing command. |
| Q2 | Rough the included face before profile roughing in both sequences. Only the timing of face finishing changes. |
| Q3 | Equal finish cuts by default with optional final cut depth. Keep spring passes separate. |
| Q4 | Keep the X and Z allowances when finishing is disabled. Offer **Zero X and Z** and show the resulting rough targets. |
| Q5 | Independent roughing and finishing settings. Either stage may use the same T or its own tool. |
| Q6 | Every Help example is also an editable starting template from the same source. |
| Q7 | One contiguous extent for both stages of each profile toolpath, with an optional narrower finish extent. Default to the whole profile. |
| Q8 | The following segment in drawing order owns a shared corner break by default. Allow an explicit endpoint override. |
| Q9 | Finish the face after profile roughing by default, flowing into the adjoining profile to minimize burrs. Offer early face finishing to preserve stiffness. |
| Q10 | **Continue profile** starts a linked range at the preceding range’s end vertex and runs to the last vertex. Do not repeat facing automatically. |
| Form Plunge | Remove the dedicated toolpath from the proposed product scope and lesson list. Retain custom tools and supported groove plunges. |

**Why remove Form Plunge?** The [existing form planner](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/form.py#L1-L14) feeds a shaped OD tool radially at a fixed Z. Its material model only sees the reference nose. Use Grooving → Plunge for compatible width, datum and corner geometry. A shaped cutting edge that creates the workpiece contour in one plunge differs from a profile groove machined with a blade. The [groove planner](https://github.com/jacob-cnc/Conversational-Lathe/blob/61d0ebe694ebeb2043aece6370f914ae2c676c7b/convlathe/planners/groove.py#L140-L175) should not claim full form-envelope verification. Do not silently translate saved form operations into ordinary rectangular grooves.

**Review examples for Claude.** Demonstrate OD and ID joins on a plain rim, a radius and a chamfer. Show the transition once in the compensated path and posted motion. Include a nonadjacent range that correctly stays separate and a necked shaft where the early finish completes before necking. Confirm that rough-only retains both allowances, that zeroing them is explicit, and that Continue profile neither duplicates a shared break nor repeats the face.
