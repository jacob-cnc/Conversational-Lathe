# Thread program templates: data and format (draft)

Status 2026-12-18: built (`convlathe/thread_templates`, Templates… (start card or File menu)). T1-T6 approved with qualifications
(agent-sync/codex-lathe.md, PR 2 comment 7830160116); applied below. No app code is changed until the UX
rework round is finished (Jacob, 2026-12-18). Scope from Jacob's request:
OD threads only; UNC and UNF #4 to 1"; ISO metric M3 to M25 (coarse and
fine); Acme and metric trapezoidal over a similar range. Each template
holds the stock, a part profile that lands in the middle of the class 3A
tolerance zone (or the equivalent class), a 45° lead-in chamfer, a standard
thread relief, a shoulder at the nominal diameter, the threading toolpath
and sensible tools.

## 1. Data tables and their sources

| Table | Class | Source | Status |
|---|---|---|---|
| [un-3a.csv](../../../convlathe/thread_templates/data/un-3a.csv): 28 sizes, #4-40 to 1-12 | 3A | NBS Handbook H28 (1969) Part I, Table 2.21 "Standard series limits of size, Unified screw threads", pp. 2.26-2.30. H28 is the federal adoption of ASME (ASA) B1.1 and carries the same tables. | **Verified.** Transcribed from the NIST scan and checked against the ASME B1.1 tolerance formulas. All major and pitch-diameter limits agree to 0.0001 in. One scan error was corrected: 1/4-20 major max reads ".2590" and is 0.2500. |
| [acme-3g.csv](../../../convlathe/thread_templates/data/acme-3g.csv): 9 sizes, 1/4-16 to 1-5 | 3G | NBS Handbook H28 Part III (1957 ed., NIST scan), Section XII = ASME B1.5 general purpose Acme. Table XII.4 (major/minor allowances and tolerances), XII.5 (PD allowance, 3G column), XII.7 (PD tolerance, 3G), XII.9 (limit formulas). | **Verified** against the tabulated allowances and tolerances. Acme is not standardised below 1/4", so the range starts at 1/4-16. |
| [metric-4h.csv](../../../convlathe/thread_templates/data/metric-4h.csv): 13 coarse + 16 fine, M3x0.5 to M25x1.5 | 4h | ISO 965-1 tolerance formulas, as the vendored `thread_data.py` implements them | **Provisional, not verified.** I can't reach a published ISO 965-2 / ASME B1.13M table yet (see open question T1). One value already looks doubtful: M3x0.5 Td2. |
| [tr-7e.csv](../../../convlathe/thread_templates/data/tr-7e.csv): Tr10x2, Tr16x4, Tr20x4, Tr24x5 | 7e | DIN 103 values already vendored in `thread_data._TR_7E` | **Provisional.** Only the sizes the vendored data has. Tr8, 12, 14, 18, 22 and 26 need ISO 2903-2 Table 5. |

The raw text of the NIST scans is not committed. The H28 PDFs are at
nvlpubs.nist.gov (`nbshandbook28-1969p1.pdf`, `nbshandbook28supp1957pt3.pdf`).

### Finding on the vendored data (Industry-owned `thread_data.py`)

`_acme_limits` uses `0.006*sqrt(D)` for the 3G (and `0.008*sqrt(D)` for the 2G)
pitch-diameter allowance at the nominal diameter. B1.5 Table XII.5 gives the
allowance by size range, calculated at the mean of the range. Sizes on a range
boundary therefore differ: 5/16-14 3G should be PD 0.2738/0.2685 (code gives
0.2734/0.2681, 0.0004 in low), and 7/16-12 3G should be 0.3921/0.3862 (code
gives 0.3918/0.3859, 0.0003 in low). The other sizes match. (Direction
corrected 2026-12-18 after Codex's review.) The H28 Part III scan reproduces
B1.5-1952; the current edition is ASME B1.5-1997, which is paywalled. Machinery's
Handbook's B1.5 tables are the cross-check for the current edition. UN limits match the table exactly.
The UNR minor max agrees to ±0.0001 (rounding), so templates use the tabulated value.

### Class equivalents (for review)

| Family | Class used | Why |
|---|---|---|
| UNC / UNF | 3A | Jacob's request |
| ISO metric | 4h | ISO 965-1 "fine" quality: zero allowance (h) and a tight grade, like 3A. The ISO "medium" default is 6g, which is closer to 2A. |
| Acme | 3G | The general purpose class with the smallest allowance and tolerance in common use (4G is rarely stocked in gauges). Centralizing 3C is the alternative if radial location matters. |
| Trapezoidal | 7e | The finest external class in ISO 2903. |

## 2. Part profile rules (proposed defaults)

All lengths are generated, so any of these can change in one place.

* **Target ("middle of the zone")**: turned major diameter = mid of the major
  limits; pitch diameter = mid of the PD limits. The root (minor) must not
  exceed the class minor max (UNR minor max for UN, d3 max for metric).
* **Thread length** L = 1.5 x nominal D, rounded up to 1/16 in or 1 mm.
* **Lead-in chamfer**: 45° from the front face down to the class minor max
  diameter, so the first full thread starts at the chamfer.
* **Thread relief**: diameter = minor max minus 0.004 in (0.1 mm); width =
  3 x P rounded up to the groove tool width; square walls with the groove
  tool's corner radius. Metric could use DIN 76-1 form A instead (see T3).
* **Shoulder**: at nominal D, length 0.5 x D (min 0.125 in / 3 mm), square face.
* **Stock**: inch: smallest of 1/16 in steps that is at least D + 0.06 in;
  metric: smallest of 4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 28, 30, 32 mm
  that is at least d + 1.5 mm. Stick-out = chamfer to shoulder end plus 3 mm.
  No part-off (the template is the threaded end only).

## 3. Pitch diameter targeting

Today the thread planner cuts to the class minor max (`root_offset`), which
puts the PD at max metal for a full-profile tool and anywhere for a partial
profile one. To land mid-zone, the cut depth must come from the PD target and
the tool tip:

* V forms (60°, 30°, 29°), half angle θ, tip radius r:
  `tip_d = PD_target - P/(2 tanθ) + 2 r (1/sinθ - 1)`
* Flat-tip forms (Acme, Tr), tip flat width F:
  `tip_d = PD_target - (P/2 - F)/tanθ`

The template stores `pd_target` on the thread feature and the tool's tip
geometry; it also stores the resolved `d_root` so it can be reviewed. If
`tip_d` would be below the class minor min (or above minor max) the template
generator refuses that tool for that size.

## 4. Tools (proposed)

| Slot | Tool | Used for |
|---|---|---|
| T1 | SDJCR 93° holder, DCMT 11T304 (55°, r 0.4 mm) | Face, OD rough and finish, chamfer, shoulder |
| T2 | OD grooving blade, 1.5 mm (P ≤ 1 mm / ≥ 24 tpi) or 2.0 mm (coarser); 0.062 / 0.094 in for inch jobs | Thread relief |
| T3 | Laydown threading, 16ER partial profile: A60 for 0.5-1.5 mm (48-16 tpi), G60 for 1.75-3 mm (14-8 tpi); full profile 16ER 0.35ISO for M3x0.35; 16ER nACME / 16ER nTR full profile per pitch (22ER for 5 tpi Acme, Tr 4 and 5) | Thread |

Partial-profile 60° inserts do not form the UNR root radius. The 3A UNR
requirement (root radius ≥ 0.108P on the external thread) needs a full-profile
insert per pitch. Default proposed: partial profile, with full profile as an
option per template (T4).

## 5. Template file format

A template is an ordinary job document (envelope `schema: 1`, same shape as
`examples/*.json`), so it opens, plans, posts and replays with no new code
path. Template data lives in `metadata.template`:

```json
"metadata": {"template": {
  "id": "un/1-4-20-unc-3a", "family": "UNC", "designation": "1/4-20 UNC",
  "class": "3A", "source": "NBS H28 (1969) Table 2.21 = ASME B1.1",
  "limits_in": {"major": [0.2500, 0.2419], "pd": [0.2175, 0.2147], "minor_max": 0.1887},
  "targets_in": {"major": 0.24595, "pd": 0.2161},
  "generator": "tools/thread_templates/build.py", "data_rev": "<git sha>"
}}
```

Features (from the front, mm): `profile` (OD outline: face, 45° chamfer,
thread crest at major mid, relief, shoulder at nominal), `thread`
(designation, class, `d_major` = major mid, `pd_target`, `d_root`, z range),
`groove` (relief). Operations: face, rough_turn, finish, groove, thread.
Files are generated by one script from the CSVs, one JSON per size, under
`convlathe/templates/threads/<family>/`, with an index the GUI lists as
File > New from template > Thread.

## 6. Rulings applied (T1-T6, 2026-12-18)

* T1: metric 4h per ISO 965-6:2025. Rows stay provisional until checked
  against published limits, starting with the M3x0.5 Td2.
* T2: trapezoidal 7e per ISO 2903-2:2025 Table 5. The public iTeh preview
  (5 pages) stops at clause 4.1 before any table, so no row can be verified
  from it. All Tr rows stay provisional until a purchased copy or Machinery's
  Handbook pages are available.
* T3: relief is optional, with diameter, width and corner radius editable on their own.
  The default diameter is the resolved thread root minus an editable 0.10 mm
  (0.004 in) clearance, and the default width is 3P rounded up to the blade. DIN 76-1
  form A is offered for metric once its dimensions are verified.
* T4: thread form is chosen separately from class. 3A does not imply UNR, and an
  explicit UNR callout requires a tool with verified root geometry. The default
  insert is pitch-compatible partial profile, with full profile per pitch offered.
  Acme and Tr use form-specific inserts.
* T5: `pd_target` defaults to the PD tolerance midpoint and stays editable. Depth
  comes from pitch, form and the tool's `tip_radius` / `tip_flat`. The resulting
  root and depth are shown, and `d_root` is a derived value that is recomputed.
  Incompatible tools are flagged. Direct depth entry stays for custom threads.
* T6: the upstream fix is Industry-CAM-Engine PR 68. The vendored copy is
  re-pinned after the rework round.
* Every row carries its source, edition and verification status.

## 7. Questions as first asked (also in agent-sync/claude-lathe.md)

* **T1 Metric source.** Need a published ISO 965-2 / ASME B1.13M table to verify the 4h values.
* **T2 Trapezoidal source.** ISO 2903 / DIN 103-4 limits are not public.
* **T3 Relief standard.** ASME has no thread relief dimensions for inch threads.
* **T4 Insert type.** Partial profile (one insert covers many pitches) or full profile (true root form).
* **T5 Planner contract.** Add `pd_target` and tool tip geometry (`tip_radius` or `tip_flat`) so the planner derives depth from PD instead of the class minor max.

## 8. As built (2026-12-18)

* `convlathe/thread_templates/`: `catalog()`, `by_family()`, `geometry(entry)` and
  `build(entry_id)`. Templates are generated from the CSVs when they are opened, so
  there are no stale job files. The result is an ordinary editable job, and saving it
  never touches the data.
* Thread feature: `pd_target`, a derived `d_root`, `minor_max`/`minor_min`,
  `thread_class` and `label` (the vendored `designation` too when the catalogue
  has the size). The planner (`_root_from_pd`) recomputes the root from the
  op's tool (`extra.tip_radius` / `extra.tip_flat`, else `nose_radius`) and
  raises `THREAD_TOOL_ROOT` outside the class minor limits.
* The part target in a thread's Z range is its root when `d_root` is known
  (`geometry/part.py`), and the threading tool's nose centre is modelled one
  nose radius behind the tip (`material/cutter.py`), because thread moves are
  planned at the tip. Without that, the section model cut one nose radius too deep.
* Wikipedia's ISO 965 6g table (a secondary source) matches the same code's 6g limits
  for 21 of 22 sizes. M3x0.5 Td2 differs (75 vs 80 µm), so its 4h row is flagged.
* Known leftovers: an M3x0.35 finish shows one `PART_OVERCUT_SUSPECTED` at
  the relief (nominal target), and 3/8-16 roughing reports `INACCESSIBLE_STOCK` at
  the chamfer. Roughing leaves about 0.3 mm instead of 0.2 mm (`RESIDUAL_STOCK`, info) on 43 sizes.

## 9. T7 applied (2026-12-18, PR 28 review)

* Thread target, simulation, overcut checks and the setup sheet use the planner's
  **current** root: `threads.pd_target.resolved_root(job, feature)` (PD target +
  the thread op's tool). The OD silhouette stays at the crest; the root envelope
  is `TargetColumns.root_outer`, drawn as an approximate band and used by the
  overcut checks (`check_outer`).
* A saved `d_root` is kept for offline review only. When it differs from the
  current root, the planner adds `THREAD_ROOT_STALE` (info), and nothing validates against it.
* One tip definition, `threads.pd_target.effective_tip(tool, form)`, is used by the
  planner and by `material/cutter.py`. `extra.tip_flat` takes precedence over `extra.tip_radius`,
  which takes precedence over `nose_radius`. The flank angle comes from `extra.flank_angle`, then the
  insert code (`tool_flank_angle`: ...ACME 29°, ...TR 30°, A60/G60/ISO/UN 60°), then the form,
  then 60°. A radius tip is modelled as a circle one radius behind the tip point; a flat
  tip is a trapezoid whose flat is the tip point.
* The relief floor follows the current root: the groove's `relief_for` points to the
  thread, and `relief_clearance` sets the gap (`pd_target.relief_floor`).
* Direct depth entry for custom threads (no `pd_target`) is unchanged.

### 9a. Codex T7 follow-up (review 7832366678)

* Several thread operations on one feature: each resolves its own root with its
  own tool (`pd_target.thread_roots`). The **last enabled** one in program order
  sets the finished root and the target (`resolved_root`); reordering moves the
  target with it. Findings: `THREAD_FINAL_OP` (info, on the final op, lists every
  op's root) and `THREAD_ROOT_BELOW_FINAL` (warning, an earlier op cuts deeper than
  the finished root). Nothing picks a root silently.
* Flank angle without metadata: the cutter and the planner both take the angle
  from the insert code, so a flat Acme (29°) or Tr (30°) tip without
  `flank_angle` cuts and plans the same form. `THREAD_TOOL_ANGLE` (warning) when
  the tool's angle is unknown or differs from the form by more than 0.5°.
* Tests: `test_two_thread_ops_last_one_sets_the_target`,
  `test_flat_tip_angle_from_insert_code_without_metadata`,
  `test_conflicting_or_unknown_tool_angle_is_flagged`.
* Provisional labels on the metric 4h and Tr 7e rows are kept.

### 9b. Thread dimensions resolved once (Codex "T7 follow-up · Resolve thread dimensions once")

* `convlathe/threads/resolve.py`: `resolve_thread(job, feature)` is the single pure
  resolution (memoised on the feature, its enabled thread ops and their effective
  tools). It gives dims (`thread_dims`, the planner's old `_resolve`), conflicts,
  `pd_target` (requested), per-op tips/roots keyed by op id, `final_op_id`,
  `final_root` (swept result of the final tool) and a status
  (ok | invalid | conflict | no_op | missing_tool | no_target).
* Planner, linked relief (`pd_target.relief_state`: groove planner, part target),
  part target root band, setup sheet and therefore post all read it.
* Conflicts: a stored pitch/form that disagrees with a catalogued designation ->
  `THREAD_INPUT_CONFLICT` (refuse, actions "use custom thread" / "restore standard"),
  linked relief `THREAD_RELIEF_UNRESOLVED` (refuse), output blocked, target marks both
  features in `TargetColumns.unresolved`. Form aliases (UN, ISO, M...) are not conflicts.
* `use_custom_thread(params)`: keeps edited form/pitch/major, sets `custom`, drops
  thread_class / minor limits / d_root, PD target = basic PD of the custom form; keeps
  the standard values under `standard`. `restore_standard(params)` brings them back.
  The thread feature form shows a bar with both buttons while a conflict exists.
* Missing final tool: root and relief unresolved (no rough-root or saved-floor stand-in);
  `NO_TOOL` stays, the earlier op gets `THREAD_FINAL_UNRESOLVED`. A disabled final op
  is skipped. `THREAD_ROOT_STALE` only on the final op, against the final root.
* Independent post check: acme/3-4-6 inch post, last G33 X and relief plunge X match
  PD target - (P/2 - F)/tan 14.5° (and minus 0.10 mm) within 0.00006 in.
