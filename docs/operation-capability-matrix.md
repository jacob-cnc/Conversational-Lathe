# Conversational Lathe | Operation capability matrix 0.1

[Specification](architecture.md) · [Phase exits](implementation-plan.md) · [Review questions](claude-review.md)

**Planning status.** No row has passed qualification here. A phase identifies the proposed first demonstration, not general availability. A successful OD case gives no automatic ID coverage. Repeat relevant cases in inch and metric, on the supported tool orientations and against the target used for output.

**Reading the matrix.** C means CAM computes reference geometry with controller radius compensation off. L means controller compensation with planned leads. S means an explicit operator choice of Computer, Control or Off. O means a proposed direct reference path with no turning compensation. The Q12 defaults apply where specified. Other defaults and phase assignments require review. X denotes radial travel, regardless of diameter entry. Z denotes axial travel.

## 1 · Turning, holes and stock

| ID · family | Input or precondition | Candidate and default output | Acceptance case | Phase |
|---|---|---|---|---|
| T01 · Face | Face limits, radial range, center or bore condition | Industry face vs simple reference, C explicit | Face tube and solid separately. Leave the opening intact and maintain Z datum | P2 |
| T02 · Straight OD and shoulder | Diameter limits, selected Z span, DOC, leave | Industry staircase vs LibLathe, C explicit Z | Journal from four values. Preserve original corner and local bounds when length changes | P2 |
| T03 · OD profile | Lines, slopes, arcs, breaks, edge access | Industry staircase with interval checks, C | Flip R5 recess to bead. Never traverse the protected interval at Ø38 | P3 |
| T04 · Straight ID | Pilot extent, bar reach, assigned span | Compare Industry and LibLathe internal, C explicit Z | Bore from tube and drilled solid. Suppress drill and show difference. Check withdrawal | P2 |
| T05 · ID profiles and back boring | Mouth, shaft, floor, tool direction | Internal access strategy to qualify, C | Reject trapped shank despite clear tip. Exit through mouth. Preserve untouched floor | P3 |
| T06 · Radial OD and ID | Selected region, supported direction, axial step | Explicit X layers, C | Switch ID from Z to X. Match rough wall and floor without reusing a diameter DOC as an axial step | P3 |
| T07 · Contour-parallel | Protected offsets, region bounds, insert shape | Existing OD offset vs alternative. Independent ID study, C | Split and collapsed offsets retain provenance. Report unsupported ID rather than an empty success | P3 |
| T08 · Plunge roughing | Eligible tool, width, reach, target | Compare groove family and dedicated layers, C | Preserve adjacent shoulders. Never add an unsupported lateral cut | P3 |
| T09 · Profile follow | Slopes, reachable exit, verified incoming section | Explicit local continuation, C | Follow a reachable ramp, stop before lost access and show residual | P3 |
| T10 · Rest roughing | Prior removal within verified coverage | Compatible selected strategy restricted to remaining excess, C | Change rougher, suppress it and insert a Quick Move. Protect finish allowance in all cases | P3 |
| T11 · Cleanup | Excess above leave, tool reach, allowed engagement | Industry cleanup, L explicit by default | Remove reachable excess only. Split a heavy pass or explain the limitation | P3 |
| T12 · Finish and semi-finish | Shared or independent span, cut count, tool and leads | Industry finish, L explicit by default | Split finish to a new tool. Compare physical edge under C and L. Show Off discrepancy | P2 straight, P3 profiles |
| T13 · Form tool | Confirmed custom profile, reference and access | Dedicated shape-aware strategy, C | Nonstandard width and regrind survive save. Test noncutting edge and holder interference | P4 |
| H01 · Spot and center drill | Tool point, axial target, approach | Candidate explicit axis moves, O | Distinguish tip from achieved opening diameter. Keep blind bottom protected | P3 |
| H02 · Drill and peck | Diameter, point, depth convention, returns | Qualified native when equivalent, explicit fallback, O | Compare blind, through, chip-break and full-retract behavior including final pose | P2 simple, P3 peck |
| H03 · Ream | Prepared bore, reach, tool, axial limits | Explicit axial candidate, O | Confirm preparation, entry, floor and withdrawal. Flag missing pre-bore | P4 |
| H04 · Supported tapping | Tool, lead, target synchronization and reversal capability | Qualified native preferred, O | Missing reversal or synchronization keeps operation unqualified. No ordinary feed substitution | P4, target dependent |

The [roughing study](roughing.md) defines quantitative fixtures. Compare maximum-first, equalized and balanced-final-two schedules, optional minimum, separate axial/radial leave and all four combinations of local follow and cleanup. Compare the candidates on identical incoming material, including cases where each is expected to perform well. A faster incomplete result cannot win.

## 2 · Grooving, relief and parting

| ID · family | Required distinction | Strategy and output | Acceptance case | Phase |
|---|---|---|---|---|
| G01 · External groove | Blade width, edge datum, wall and floor targets | Industry plunge baseline, C explicit | 3 mm blade, 8 mm slot. Check wall placement, overlap, ribs and retraction | P4 |
| G02 · Internal groove | Opening, insert and bar clearances | Radial outward strategies, C explicit | Same width inside a bore. Prove approach and withdrawal and check opposite wall | P4 |
| G03 · Face groove | Tool first-cut range, curvature, depth, lateral direction | Axial plunges and radial indexing, C explicit | Reproduce two material bands at depth 2 and one at depth 4 in trial 5 | P4 |
| G04 · Relief and undercut | Selected profile, tool access, feature dependency | C explicit. Optional independent finishing | Move a required relief after threading. Reveal broken dependency. Preserve inaccessible stock | P4 |
| G05 · Profile groove | Trapezoid, arcs, breaks or arbitrary chain | Plunge turning or profile follow only when capable, C | Reject a 3 mm flat blade reaching a 2 mm floor. Offer reachable partial work and another tool | P4 |
| G06 · Partial parting | Datum, retained side, kerf, local ID, web or stop diameter | Industry vs LibLathe part-off, C explicit | Preserve radial web. No automatic separation or separation stop | P4 |
| G07 · Full parting | Same plus actual topology and grip | C explicit, default mandatory separation stop | Through tube vs blind bore. Retain finished face on width change. Distinguish detached and held bodies | P4 |

Test all five groove strategies, including progressive and staggered plunges. Compare distance, percentage, overlap and plunge-count inputs. Test continuous, chip-break and full withdrawal. Verify independent wall and floor allowances plus none, walls, floor, continuous, split and separate-operation finishing. Check both edge datums, center and finished face. Include edge preparation, feed reduction and optional CSS transition. See [Q17](decisions.md#grooving-and-parting).

## 3 · Initial threading scope

All thread rows enter P4 after the P1 feasibility review. Use the short Q16 form. Test OD and ID where supported. Compare actual lead, individual synchronized entries, exits and usable thread length. Ordinary feed is never an equivalent substitute. The section view can inspect an envelope without certifying phase or fit.

| ID · family | Preset or input | Candidate output | Required evidence | Phase |
|---|---|---|---|---|
| S01 · Inch | Unified coarse and fine proposed first, pitch in TPI | Qualified G76 for straight equivalents | Validate unit conversion, prepared diameter and lead. Repeat in metric output | P4 |
| S02 · Metric | Coarse and fine proposed first | Qualified G76 for straight equivalents | Pitch survives inch job and output rounding. Verify actual pass count | P4 |
| S03 · ACME | General-purpose starting subset | Compare supported cycle to synchronized passes | Verify form-specific tool and depth. Never assume a V-thread infeed | P4 |
| S04 · Metric trapezoidal | Tr preset | Same comparison as S03 | Independent dimensional fixture and root geometry | P4 |
| S05 · Tapered NPT | Nominal pipe size and reference plane | Explicit synchronized candidate | Verify taper, gauge reference, axial lead and vector distance per revolution. Entry taper alone cannot describe a tapered thread body | P4 |
| S06 · Multiple starts | Start count applied to a compatible definition | Qualified repeated cycles or explicit synchronized passes | Pitch 2 mm × 3 gives 6 mm/rev axial lead. Verify phase spacing and common usable span, including first and last starts | P4 |
| S07 · User-defined | Simple diameter, depth, pitch and angle parameters | Only a qualified supported form | Mark modified standards, reject incompatible insert geometry and preserve draft | P4 |

Industry's [thread data](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050/models/thread_data.py) is a candidate source. Verify each offered preset separately. Exact sizes, handedness combinations, pass defaults, relief and pullout qualification are review items. The earlier expanded Q16 catalog and advanced scheduling controls are outside this baseline.

## 4 · Manual and cross-operation behavior

| ID · event | Representation | Acceptance case | Phase |
|---|---|---|---|
| M01 · Quick Moves | S, rapid, feed, arc, retract, dwell | Inherited axes and feed, T/Q arcs, absolute, resolved and linked increments. Rapid removes no material | P2 simple, P3 full |
| M02 · Detached moves | Independent sequence with origin and state boundaries | Detach last pass. Edit shoulder. Retain override once or report ambiguous remap. Protect synchronized spans | P3 |
| M03 · Transitions | Explicit pose and state before and after each link | Check full, minimum and stay-engaged links. Test diagonal, axis order, waypoint and manual override after reorder | P2 basic, P3 full |
| M04 · Manual change | Adjacent different T numbers, work coordinates only | T1/T1/T2/T1 produces two changes. Suppress T2 and inspect orphaned override. Verify park in replay | P2 |
| M05 · Structured events | Stops, inspection, dwell, spindle, coolant, comments, retract, work offset | Confirm occurrence counts on reorder, barrier behavior, CSS limits and independent intervention time | P4 |
| M06 · Custom blocks and routines | Named authored text with unit context and resolved effects | Convert known quantities. Preserve RPM. Flag ambiguous macros, unknown stock and outgoing tool. Never auto-execute imports | P1 unit study, P4 full |
| M07 · Tool-library requests | Explicit add and renumber only | T3 to T8 collision, stale table, disconnect, wear preservation and stale references in posted files | P1 contract, P6 connected |
| M08 · Controller review | External or CAM file, exact revision, target and current units | Both unit mismatch directions, cancellation, mixed file, unsaved Edit and changed bytes. No automatic Load or Start | P2 mock, P6 connected |

## 5 · Qualification rule

For every supported row record the job and target revision, inputs, selected method, machine limits used, expected physical result, exceptions, exact output, replay evidence and observed differences. Report **unimplemented**, **unsupported on target**, **missing input**, **qualified within stated scope** and **regression** distinctly. No approval carries across unverified targets. No phase includes live cutting authorization.
