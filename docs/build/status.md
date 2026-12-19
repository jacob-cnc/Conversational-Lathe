# Build status · implementation 0.3 · 17 December 2026

Integration branch `claude/project-thread-nzq8j0` ([PR 2](https://github.com/jacob-cnc/Conversational-Lathe/pull/2)).
Testing is intentionally light (46 pytest cases). **Nothing here is
software-qualified against LinuxCNC or machine-verified.** "Implemented" means
the code plans, posts and self-replays the case; the matrix's qualification
evidence (SIM, P1d target capture) is still owed. Native rs274 replay
against a LinuxCNC 2.9.10 source build passes all 8 examples
([native-replay.md](native-replay.md)); a simulator is not qualification
evidence.
The trace-capture kit for G76/G81/G83/G73 is ready to run on the target
build ([trace-capture.md](trace-capture.md)); no target traces exist yet.

Status: **Implemented** · **Partial** (works with stated limits) · **Gap** (refuses or absent).

## Turning, holes and stock

| Row | Status | Notes |
|---|---|---|
| T01 Face | Implemented | Tube and solid; `examples/sleeve-*` |
| T02 Straight OD | Implemented | Quick journal from four values (`convlathe journal`) |
| T03 OD profile | Implemented | Lines, arcs, chamfers, fillets; protected intervals; `examples/bead-recess` |
| T04 Straight ID | Implemented | From tube or drilled solid; checks bar entry (`min_bore`) |
| T05 ID profiles, back boring | Partial | ID profiles plan; back boring and trapped-shank analysis not specific |
| T06 Radial X roughing | Implemented | `direction: "x"`, OD and ID |
| T07 Contour-parallel | Implemented (OD) | `rough_contour`: disk-dilation envelopes, never self-intersecting; ID reported unsupported; `examples/bead-contour` |
| T08 Plunge roughing | Partial | Via multi-plunge grooving only |
| T09 Profile follow | Partial | Cleanup pass along the leave envelope |
| T10 Rest roughing | Partial | Planners start from the incoming section, so prior removal is respected |
| T11 Cleanup | Implemented | `cleanup: true` default |
| T12 Finish | Implemented | Computer, Control (G41/G42 on the exact part profile) and Off |
| T13 Form tool | Retired | Form Plunge removed from scope (UX review 5.2 §6). Saved `form` operations load but refuse with `FORM_RETIRED`; never translated into grooves. Form/custom tools remain. |
| H01 Spot/centre | Partial | Through `drill` with a point angle |
| H02 Drill/peck | Implemented | Explicit pecks or native G81/G83/G73 with expected expansion |
| H03 Ream | Partial | Use `drill` with no peck |
| H04 Tapping | Gap | Profile has no spindle reversal; refused by capability |

## Grooving, parting, threading

| Row | Status | Notes |
|---|---|---|
| G01–G02 OD/ID groove | Implemented | Plunge, progressive, staggered, pecks, wall/floor leave, lateral finish, top-edge chamfers |
| G03 Face groove | Implemented | First-cut diameter range check (`extra["first_cut_d"]`) |
| G04 Relief/undercut | Partial | As grooves; dependency on a later thread not modelled |
| G05 Profile groove | Implemented | `profile` vertices (arcs, breaks, any chain) or trapezoid shorthand (`wall_angle`, `floor_corner`, `top_corner`). Exact blade-outline envelope; lateral-rated blades follow the profile, plunge-only blades go to size with stepped residual reported. Unreachable profile: reachable work planned with a residual warning by default (Jacob); `intent: complete` refuses |
| G06–G07 Parting | Implemented | Datums, web, separation event and pause, detached body tracking |
| S01–S04 Threads | Implemented | Vendored Industry thread data; G76 with pass-equivalence check |
| S05 Tapered NPT | Implemented | Explicit G33, K = lead·√(1+(Δr/Δz)²) at 6 decimals |
| S06 Multiple starts | Implemented | k × pitch displacement ahead of the work (L4 open) |
| S07 User-defined | Implemented | Form, pitch and major diameter |

## Manual programming and controller

| Row | Status | Notes |
|---|---|---|
| M01 Quick Moves | Implemented | Absolute, incremental, arcs by radius or centre, dwell, retract |
| M02 Detached moves | Partial | `api.detach_pass` converts a pass to Quick Moves and suppresses it in the source once; ambiguous remap after edits is not yet flagged |
| M03 Transitions | Implemented | Job planner transfers; minimum-retract links in planners |
| M04 Manual change | Implemented | First-tool setup separate; changes only between adjacent different T |
| M05 Events | Implemented | CSS refused on Industry ZX |
| M06 Custom blocks | Implemented | Unit conversion with ambiguity findings (`convlathe.blocks`) |
| M07 Library requests | Implemented (mock) | `integration.protocol.MockController`; real controller handler is lathe-GUI work |
| M08 Controller review | Partial | Unit analysis of external NGC (`review.units`); no controller UI |
| M09 Tool comments | Implemented | `CAM_TOOL_V1` write, parse, compare; advisory only |
| M10 Setup readiness | Implemented (library) | `convlathe.controller.readiness`: required tools from executable T/M6, M61, G43 H only; missing table entry or an `unset` setup record blocks, zero never does; restart checks the expected loaded tool. Not yet wired into the lathe GUI (M10-Q1) |
| M11 Setup sheet, catalog | Implemented | HTML sheet (`convlathe sheet`), offline catalog without offsets |
| M12 Spindle diagnostics | Partial | CAM-side warnings plus `convlathe.controller.spindle`: measured-RPM precheck per G33/G76 segment (limiting axis, highest usable RPM, short entry) and fault diagnosis (excess demand, tracking loss, missing index, stopped spindle, speed drop) with native errors kept. Signals and GUI wiring open (M12-Q1); SIM/P1d evidence owed |

## Cross-cutting

* Document service: transactions, undo/redo, Save/Save As with external-change
  detection, ten revisions, recovery drafts. Background regeneration with
  stale-result discard.
* Material: planar section with insert, end edge and holder envelope;
  unknown space; detached bodies; per-op incoming sections.
* Desktop: PyQt5 workspace (tree, section, forms, findings, NGC with line sync,
  playback, quick journal). Offscreen smoke tests only.
* Known limits: controller compensation falls back to computer with a
  warning at cusp-like corners; native `rs274` replay runs in a simulator
  build only (`docs/build/native-replay.md`, not qualification evidence);
  holder geometry assumed unless given.
