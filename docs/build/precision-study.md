# Precision study · N6 computational accuracy

Workstream N6 of [rev5-next-round.md](rev5-next-round.md), against the approved
contract [contracts.md § Computational accuracy](contracts.md#computational-accuracy):
**≤ 1 µm (0.001 mm) absolute computational error** for remaining stock
boundaries, rough and intermediate finish envelopes, compensated paths and the
predicted distance to first material contact, across all approximation steps.

Status: **met** for remaining stock boundaries and predicted first contact
(material model, this workstream). Intermediate finish envelopes are met by N2's
exact qualification (summarised below). Compensated paths are analytic and are
checked against the controller by N1/N2. Unresolved and flagged cases are listed
at the end.

Reproduce: `python tools/precision_study.py --base <checkout before N6> --json out.json`
(each checkout runs in its own process). Tests: `tests/material/test_accuracy.py`
(34 cases) against the analytic reference `tests/material/accuracy_ref.py`.

## 1. What changed in the material model

Before N6, `Section` stored a uniform grid of 0.05 mm columns, with the radii in
each column taken at the column's centre. The boundary error was therefore set
by the grid (half a column times the slope, plus the arc sagitta at 0.05 mm).
Thin features between centres disappeared.

N6 makes the columns exact and variable:

* **Column edges are placed where the geometry changes.** That means the swept
  tool's axial extremes and knots (hull vertices, disk centres, tangent points),
  plus every point where a cut line crosses a stored boundary.
* **Each interval is bounded by two straight lines** across its column
  (`(a0, a1, b0, b1, state)`). Straight and tapered boundaries are exact, to
  float roundoff.
* **Disk arcs (nose radius) are stored as chords** with a sagitta of
  `tol / 2`. Each chord is moved out to the arc's tangent (`chord_gaps`), so the
  removed band always contains the swept disk. The same tool retracing its own
  path therefore meets no leftover sliver.
* **Chords are fixed by the move alone,** set by its own break points and
  evaluated at whatever column edges exist. Applying moves one at a time (stock
  replay) or as a batch (planner) gives identical material. The replay
  equivalence tests hold to 1e-9 mm unchanged.
* **Path arcs (G2/G3) are swept as chord polylines** within `chord_tol`. The
  interior vertices use band plus wedge pieces, with the sliver ≤ `chord_tol`.
* **`Section.error_bound()` = `tol + chord_tol` = 0.4 + 0.2 = 0.6 µm.** This is
  the proven bound on stored boundary error. It does not depend on `dz`.
* **`dz` survives only as the nominal grid** for legacy readers (`cols`,
  `col_z`). Those are evaluated from the exact columns and never feed back into
  the planner. Display refinement (`high_res_section`) uses a separate section,
  so planning is the same at any display `dz`. The test is
  `test_dz_independence`.
* **Dust filter:** bodies thinner than `error_bound` (sub-µm slivers between
  chords) are not treated as detached parts.

## 2. Remaining stock boundaries vs analytic reference

The error is the two-sided Hausdorff distance between the computed material
boundary and the exact one. The exact boundary is the blank minus the union of
exact swept disks, capsules and polygons. Distance was measured by an
8-direction march with exact line and arc membership. "Before N6" is the same
case run on the integration branch at `1610b2e`. `inf` means a feature was lost
entirely (a rib with no column centre on it), so the error is unbounded.

| case | worst error (um) | computed→true / true→computed | columns | apply (ms) | before N6 (um) |
|---|---|---|---|---|---|
| rib 13 um, offset 0/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 4.9 | inf · rib lost |
| rib 13 um, offset 1/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 1.9 | inf · rib lost |
| rib 13 um, offset 2/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 13 um, offset 3/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 1.9 | 32 · rib kept |
| rib 13 um, offset 4/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | 32 · rib kept |
| rib 13 um, offset 5/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 13 um, offset 6/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 3 um, offset 0/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 3 um, offset 1/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 3 um, offset 2/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 3 um, offset 3/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 3 um, offset 4/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 1.9 | inf · rib lost |
| rib 3 um, offset 5/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 2 | inf · rib lost |
| rib 3 um, offset 6/7 col | 0.44 · rib kept | 0.44 / 0.22 | 77 | 1.9 | inf · rib lost |
| taper slope 0.001 | 0.46 | 0.46 / 0.24 | 31 | 3.5 | 26 |
| taper slope 0.01 | 0.46 | 0.46 / 0.24 | 31 | 3.5 | 26 |
| taper slope 0.1 | 0.46 | 0.46 / 0.24 | 32 | 3.5 | 26 |
| taper slope 1 | 0.46 | 0.46 / 0.24 | 41 | 1.6 | 26 |
| taper slope 5 | 0.02 | 0.02 / 0.02 | 5 | 1.3 | inf |
| arc R0.5 G2 fillet | 0.46 | 0.46 / 0.24 | 132 | 95.2 | 26 |
| arc R0.5 G3 round | 0.46 | 0.46 / 0.24 | 132 | 88.1 | 26 |
| arc R3 G2 fillet | 0.48 | 0.22 / 0.48 | 174 | 56 | 30 |
| arc R3 G3 round | 0.46 | 0.46 / 0.24 | 259 | 92.6 | 30 |
| arc R25 G2 fillet | 0.46 | 0.46 / 0.24 | 141 | 18.5 | 24 |
| arc R25 G3 round | 0.46 | 0.46 / 0.24 | 141 | 18.7 | 24 |
| roughing + finish (chamfer, taper, fillet) | 0.46 | 0.46 / 0.24 | 117 | 77.8 | inf |

Notes:
* Ribs 13 µm and 3 µm wide were placed at seven offsets within a 0.05 mm column.
  Before N6, 12 of the 14 were lost. All are kept now.
* Taper slope 5 has an error of 0.02 µm because the cut is almost radial, which
  makes it a straight line in the new representation.
* The worst error is **0.48 µm** (R3 fillet), against the 1 µm limit and the
  0.6 µm proven bound.

## 3. Predicted distance to first contact (grazing study)

A tool nose approaches a material wall along a straight path at angle θ to the
wall. The analytic contact distance is compared with:
* `measured`: the nominal contact the planner computes.
* `available`: `measured − u`, the value the entry checks use.

Here u = `uncertainty(sec)` = `error_bound + chord_tol` = **0.8 µm**. A
negative "available − analytic" means the check is conservative.

| surface | angle (deg) | analytic (mm) | measured error (um) | available − analytic (um) | angle-aware bound − analytic (um) | u/sin θ (um) | before N6: measured error (um) |
|---|---|---|---|---|---|---|---|
| straight boundary | 90 | 0.5000 | 0.002 | -0.798 | -0.798 | 0.8 | 0.1 |
| straight boundary | 30 | 1.0000 | 0.003 | -0.797 | -1.597 | 1.6 | 0.2 |
| straight boundary | 10 | 2.8794 | 0.007 | -0.793 | -4.601 | 4.607 | 0.576 |
| straight boundary | 3 | 9.5537 | 0.02 | -0.78 | -15.266 | 15.286 | 1.911 |
| straight boundary | 1 | 10.0000 | 0.058 | -0.742 | -45.781 | 45.839 | 5.73 |
| straight boundary | 0.3 | 10.0000 | 0.192 | -0.608 | -152.598 | 152.789 | 19.099 |
| chorded arc boundary | 90 | 0.2000 | -0.106 | -0.906 | -0.906 | 0.8 | -4.225 |
| chorded arc boundary | 30 | 0.3664 | -0.322 | -1.122 | -1.685 | 1.6 | -13.053 |
| chorded arc boundary | 10 | 0.6955 | -0.077 | -0.877 | -2.17 | 4.607 | -24.347 |
| chorded arc boundary | 3 | 0.9404 | -0.306 | -1.106 | -2.488 | 15.286 | -39.778 |
| chorded arc boundary | 1 | 1.0293 | -0.346 | -1.146 | -2.535 | 45.839 | -34.739 |
| chorded arc boundary | 0.3 | 1.0625 | -0.424 | -1.224 | -2.675 | 152.789 | -29.947 |

* **Straight boundaries:** the measured error is ≤ 0.19 µm down to 0.3°.
  `available` is always below the truth, by 0.6–0.8 µm.
* **Chorded arc boundary (a fillet the tool itself cut):** the measured error
  is −0.08 to −0.42 µm. Contact is found early because chords are moved out,
  which is conservative. `available` stays below the truth by 0.9–1.2 µm.
* **`CONTACT_EPS` went from 1e-4 to 1e-6 mm.** A touch threshold of ε shifts
  contact along the path by ε / sin θ. At 0.3° the old value alone was 19 µm,
  which shows up in the "before N6" column.
* `inflate()` / `conservative_contact()` (tool grown by u, the "angle-aware
  bound" column) are **study-only** and do not drive decisions. A tool that
  rides tangent along a face it has just cut would count as contact at
  distance 0. That broke legitimate bead-contour entries.

## 4. Long part (300 mm)

| 300 mm part | worst error (um) | columns | apply (s) | peak memory (MB) |
|---|---|---|---|---|
| N6 | 0.46 | 189 | 6.027 | 20.45 |
| before N6 | 26 | 6300 | 2.457 | 15.96 |

* Accuracy is the same as on short parts, which shows the error does not grow
  with length.
* The apply time is higher here because this synthetic part has a long tapered
  and arced profile. Real examples are mostly faster (§5).

## 5. Examples: regeneration time, memory, changed decisions

Plan + checks, with timings from runs without tracemalloc on the same
container and an idle CPU:

| example | plan + checks, N6 (s) | before N6 (s) |
|---|---|---|
| bead-contour.json | 2.98 | 2.02 |
| bead-recess.json | 2.14 | 2.57 |
| drilling.json | 0.02 | 0.1 |
| events-custom.json | 0.84 | 0.39 |
| face-groove.json | 0.11 | 0.54 |
| groove-id.json | 0.15 | 0.53 |
| groove-od.json | 0.17 | 0.63 |
| groove-trapezoid.json | 0.43 | 0.84 |
| journal-metric.json | 0.86 | 0.34 |
| npt-half-inch.json | 0.45 | 0.35 |
| part-off.json | 0.34 | 0.53 |
| profile-id.json | 0.74 | 1.18 |
| profile-od-early-face.json | 1.13 | 2.37 |
| profile-od.json | 2.16 | 3.19 |
| profile-ranges.json | 1.22 | 2.7 |
| quick-moves.json | 0.33 | 0.33 |
| sleeve-solid.json | 1.12 | 2.21 |
| sleeve-tube.json | 0.99 | 1.91 |
| thread-custom.json | 0.34 | 0.28 |
| thread-id.json | 0.13 | 0.19 |
| two-start.json | 3.39 | 2.8 |
| **total** | **20.0** | **26.0** |

Memory, columns and changed motion, measured under tracemalloc. Bracketed
values are before N6, and timings in this table are inflated by tracing:

| example | plan + checks (s) | peak memory (MB) | columns | moves changed | findings changed |
|---|---|---|---|---|---|
| bead-contour.json | 29.13 (18.38) | 4.1 (4.3) | 300 (2100) | 7, up to 30.2 um (op) | none |
| bead-recess.json | 20.49 (24.34) | 2.8 (3.3) | 304 (2100) | 16, up to 2639.1 um (op) | none |
| drilling.json | 0.19 (0.75) | 0.7 (2) | 5 (1700) | none | none |
| events-custom.json | 6.73 (3.64) | 1.3 (2.2) | 53 (940) | none | none |
| face-groove.json | 0.71 (4.51) | 0.5 (1.3) | 28 (1500) | 2, up to 29.2 um (op) | none |
| groove-id.json | 1.05 (4.55) | 0.6 (1.3) | 48 (1500) | 5, up to 29.1 um (op) | none |
| groove-od.json | 1.33 (5.47) | 0.6 (1.5) | 48 (1700) | 5, up to 29.1 um (op) | none |
| groove-trapezoid.json | 3.96 (7.74) | 0.8 (1.5) | 250 (1700) | 6, up to 29.1 um (op) | none |
| journal-metric.json | 6.73 (3.42) | 1.3 (1.8) | 53 (940) | none | none |
| npt-half-inch.json | 3.71 (2.85) | 7.4 (5.2) | 129 (1008) | none | none |
| part-off.json | 2.06 (4.1) | 0.6 (1.4) | 5 (1700) | 1, up to 29.1 um (op) | none |
| profile-id.json | 11.13 (14.25) | 1.6 (2.5) | 33 (1300) | 4, up to 29.2 um (face_rough, rough) | none |
| profile-od-early-face.json | 10.75 (23.11) | 2.4 (3.4) | 97 (1700) | -1 moves (op_87fb85ce86#face_finish, op_87fb85ce86#face_rough, op_87fb85ce86#finish, op_87fb85ce86#rough) | none |
| profile-od.json | 27.63 (38.3) | 3.8 (4.9) | 98 (1700) | 11, up to 82.4 um (face_rough, rough) | none |
| profile-ranges.json | 10.92 (24.26) | 1.8 (3.1) | 98 (1700) | 13, up to 76.6 um (face_rough, rough) | none |
| quick-moves.json | 2.18 (2.37) | 1.1 (1.2) | 42 (500) | none | none |
| sleeve-solid.json | 10.39 (20.07) | 2.6 (4.3) | 105 (1700) | 16, up to 76.6 um (op) | none |
| sleeve-tube.json | 9.32 (17.63) | 2.9 (3.9) | 104 (1700) | 8, up to 76.6 um (op) | none |
| thread-custom.json | 2.71 (2.17) | 5 (3.7) | 95 (980) | none | none |
| thread-id.json | 1.12 (1.44) | 2.4 (2.6) | 13 (1300) | none | none |
| two-start.json | 27.07 (21.68) | 36.4 (24.6) | 58 (1008) | none | none |

### Changed motion decisions, explained

* **~29 µm, every covered entry (rough, face, groove, part-off).** The last
  rapid now stops 29.2 µm closer to the stock. The entry keeps the requested
  feed approach, but the conservative band is now u = 0.8 µm instead of the old
  grid band of about 30 µm. On sloped approaches the old band was larger
  (u / sin θ), giving shifts of 76–82 µm on sleeve and profile roughing.
  The feed approach is never shorter than requested.
* **bead-recess: 2 entries now feed 1.17 mm further.** At Z−37.22 the rapid
  used to be tightened down along a wall that the same tool had just cut at the
  same Z, a tangent face ride. N3's posted-rounding shifts (`_SHIFTS`) move
  that path sideways by up to the posted resolution, which touches the wall in
  the exact model. Before N6, the 0.05 mm grid hid the wall. Now the rapid
  stops above it and the entry feeds. This is **safer**; the cost is 1.17 mm more feed travel
  on each of those entries.
* **profile-od-early-face finish: 1 move fewer.** Before N6, the radial rapid
  at Z1.0 was extended by a 17 µm feed because of the coarse band near the
  faced front. It now rapids straight to X24.8 (Ø) and the 1 mm Z feed
  approach is the entry.
* **Findings are unchanged on every example.**
* **Overcut evidence (bead-contour, edge limit off):** still two regions,
  Z−33.95..−31.8 and Z−23.0..−17.75, with 4.71 / 4.02 mm radial depth. The area
  is 19.50 mm² against 18.60 mm² before. Each 0.05 mm piece now reports its
  deepest overlap rather than the overlap at its centre, which is conservative.

## 6. Envelopes, compensated paths and output rounding

These are covered by other workstreams and summarised here for completeness.

* **Intermediate finish envelopes (N2, PR 61).** `planners/envelope_check.py`
  proves in closed form that each intermediate finish cut keeps the next cut's
  stock box, for the planned path and for posted mm (3 dp) and inch (4 dp)
  output. The worst proven clearance is **+3.2 µm**. The envelope is built on
  a 5 µm grid with a deliberate **8.1 µm margin**: that margin is a designed
  offset, not computational error. N2 reads the incoming stock from the exact
  N6 columns (`finish.measure_incoming`). N6 changed that measure to cut exact
  columns into ≤ dz pieces with their envelope. It also counts the Z
  allowance by real column distances and judges "flat" by slope, because a
  1 µm-wide column on a flank otherwise looked flat.
* **Compensated paths** are analytic offsets of lines and arcs. Plan vs rs274
  replay (N2): worst **0.76 µm in mm** output. The **3.6 µm in inch** output is
  output rounding (0.0001″ = 2.54 µm), not computational error.
* **Output rounding is reported separately (N1).** The G83 peck words are
  checked by running the controller loop: residual 0.99 µm metric, 2.53 µm
  inch. Rounded output is checked by `check_posted` and
  `POST_DRILL_NOT_EQUIVALENT`, never by loosening the planner's tolerances.
* **Machine accuracy and stock uncertainty** (scale resolution 5 µm, real
  stock size) are outside this computational budget and are not folded into
  `u`.

## 7. Unresolved or flagged

1. **Along-path bound on curved boundaries at grazing angles.** The
   normal-direction bound is proven (0.6 µm stored, 0.8 µm with path chords).
   Along an approach path at angle θ, a normal error e moves contact by up to
   e / sin θ. Measured errors are ≤ 0.42 µm down to 0.3°, and on chorded arcs
   they fall on the safe side, because chords are moved out. The general bound
   for an arbitrary curved surface at grazing incidence is **not proven**,
   only measured. Decisions use `measured − u`, as agreed, not the inflated
   tool.
2. **Holder ordering pass** (W1-Q2: cut, then judge the holder in sub-steps)
   still decides on a scratch copy at the nominal 0.05 mm grid, sampled at
   column centres, as before N6. It decides only *whether* a holder contact is
   reported. It never changes stored material or toolpaths. A sub-grid holder
   graze could be missed or over-reported.
3. **Overcut and residual validation** (`_OvercutCheck`, viewer target
   columns) still runs on the nominal 0.05 mm grid with `OVERCUT_CHECK_TOL`
   25 µm. It is evidence for warnings and refusals, not motion geometry, but it
   is not held to 1 µm.
4. **N3's local re-measure** (`refine_posted_entry`) no longer adds accuracy.
   The default section is already within 0.8 µm at any `dz`. It is kept as the
   path for any coarser model, and its test now models a coarse section
   explicitly. The fine section's chord tolerance is now never coarser than
   the default.
5. **Speed.** bead-contour (+1.0 s), journal-metric / events-custom (+0.5 s),
   two-start (+0.6 s) and the synthetic 300 mm part are slower. Most examples
   are faster, and the total is 20.0 s vs 26.0 s. two-start peak memory is
   36 MB, up from 25 MB.
