# What is worth reusing?

[Overview](../README.md) · [Shop trials](shop-trials.md) · [Decisions](decisions.md)

**Round 2 · Source inspection only.** Links pin the files examined. No builds, benchmarks or machine tests were performed. A test file establishes what its author intended to test. It does not establish compatibility with this lathe.

The best starting points are the existing pass records and material sweep. The closest outside conversational comparison is LatheEasyStep. The strongest new offset contender is Cavalier Contours. Each answers a different question.

## Shop code

### Industry CAM Engine

The [pipeline](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/pipeline/pipeline.py) combines zones, contour queries, planners, transitions and staged validation. The [result model](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/models/results.py) already distinguishes approach, cut, retract and compensation contour. Pass levels are diameters. The [writer](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/outputs/gcode_writer.py) still calculates some park transfers and emits tool-change sequences.

**Keep the planner family together.** Ask it for an ordered pass list with unsupported cases identified. Compare that list to replay through an intermediate tool change and final return. Move only missing route decisions upstream. Extracting the staircase planner alone would require reproducing zone, cleanup and link assumptions. The existing approach and exit records make a blanket transition rewrite difficult to justify.

[Material sweep](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/validation/material_sweep.py) calculates the sweep of a fixed convex insert along straight segments from endpoint hulls. It distinguishes cutting and noncutting edges and retains successive sections. Arcs arrive segmented. [Rapid collision](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/validation/rapid_collision.py) describes a different wedge approximation excluding the rest of the holder.

| Source detail | Implication |
|---|---|
| Radius/Z sweep and diameter pass levels | Convert once. Compare physical sections including the reference-point shift. |
| A move without an outline keeps the section unchanged and returns no cut record | Preserve lost coverage. A later bore cannot claim that a drill opened the hole. |
| A 0.004 inch grazing criterion filters intersections by inward buffering | About 0.1016 mm. A long thin overlap can disappear from reports. Preserve raw intersections and separate reporting severity from clearance evidence. |
| Snap rounding and segmented curves | Account for both errors. [Shapely documents narrow feature collapse](https://shapely.readthedocs.io/en/2.1.0/reference/shapely.set_precision.html). Compare topology around thin lands. |
| Thread motion contributes to a section | Limit the claim to the envelope. A rotational section cannot certify helical flanks or phase. |

Use this planar sweep as the first **reference candidate**. Add accelerated playback only if needed. Review [sweep](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tests/unit/test_material_sweep.py), [rapid](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tests/unit/test_rapid_collision_model.py) and [thread](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/tests/unit/test_g76_threading.py) tests against separately dimensioned cases.

### First machine

The [INI](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/industry-cam.ini) describes XZ, inch machine units, G7/G18 startup and spindle-on tool-change support. The [HAL file](https://github.com/jacob-cnc/Industry-CAM-Engine/blob/ff97050f57cd532e6461fd790b5679ba55b200d2/industry-cam.hal) routes spindle revolutions, velocity, index enable and at-speed signals. It connects tool prepare and change requests directly back to acknowledgments. The writer includes an explicit stop for a change to a finish tool. These facts describe the repository revision. The installation and physical procedure remain unverified.

Separate selection, physical intervention, offset activation and readiness. [LinuxCNC M6](https://linuxcnc.org/docs/2.9/html/gcode/m-code.html#mcode:m6) does not itself activate a new length offset. A software acknowledgment cannot prove someone changed a tool.

## Conversational programs and planners

### LatheEasyStep

* [Machine binding](https://github.com/peter-pan08/LatheEasyStep/blob/3cdd89ac3778efdeceeb4d28f9711b68656abd78/lathe_easystep/machine_project.py) distinguishes missing, changed, different and offline targets using a reference and fingerprint. Adopt these distinctions. Retain consumed values separately for historical review.
* [Tool geometry gate](https://github.com/peter-pan08/LatheEasyStep/blob/3cdd89ac3778efdeceeb4d28f9711b68656abd78/lathe_easystep/tool_geometry_gate.py) groups warnings outside Qt for a program revision. Borrow the consolidated review. Narrow acceptance to the affected inputs. Some tool conflicts eligible for confirmation here would require separate interference review in our design.
* [Jaw limit](https://github.com/peter-pan08/LatheEasyStep/blob/3cdd89ac3778efdeceeb4d28f9711b68656abd78/lathe_easystep/jaw_limit.py) makes a simple axial boundary useful. Its zero-as-unset convention can conflate a real coordinate with missing data. Use explicit unknown. Evaluate the assembly even for an internal tool.
* [Edit tracking](https://github.com/peter-pan08/LatheEasyStep/blob/3cdd89ac3778efdeceeb4d28f9711b68656abd78/lathe_easystep/dirty_state.py) documents row-index drift after edits. Give operations permanent IDs. Distinguish unsaved work, obsolete plans and expired review.
* [G76 motion](https://github.com/peter-pan08/LatheEasyStep/blob/3cdd89ac3778efdeceeb4d28f9711b68656abd78/lathe_easystep/g76_motion.py) exposes labeled pass segments and converts diameter inputs to radial values. Compare against the intended interpreter in that mode. Never promote the approximation to controller authority.

Borrow interaction patterns and numerical comparisons. Bringing in its UI, persistence and machine reader would create duplicate owners. [GPLv3 license text](https://github.com/peter-pan08/LatheEasyStep/blob/3cdd89ac3778efdeceeb4d28f9711b68656abd78/LICENSE).

### TurnLab

[Project](https://github.com/Cryptric/TurnLab/blob/9a710bac285ea224eb99e49550f2734af7332b92/src/model/Project.h) groups geometry, stock and ordered [operations](https://github.com/Cryptric/TurnLab/blob/9a710bac285ea224eb99e49550f2734af7332b92/src/model/operation/OperationConfiguration.h). Its [post integration](https://github.com/Cryptric/TurnLab/blob/9a710bac285ea224eb99e49550f2734af7332b92/src/utils/postprocessor/PythonPostProcessor.cpp) loads Python modules inside C++. This offers flexibility with packaging and trust costs. Keep the document separate from target configuration. Defer executable post loading. No clear top-level reuse license found in this tree. Reading reference only.

### LibLathe

[Base operation](https://github.com/dubstar-04/LibLathe/blob/532502712bb0b5ca967b1954ddcf570813a4b47d/liblathe/op/base.py) handles tool-side signs, ID containment, routing and rapid optimization. [Roughing](https://github.com/dubstar-04/LibLathe/blob/532502712bb0b5ca967b1954ddcf570813a4b47d/liblathe/op/rough.py) depends on a [sampled reach limit](https://github.com/dubstar-04/LibLathe/blob/532502712bb0b5ca967b1954ddcf570813a4b47d/liblathe/op/reachable_profile.py). [Internal tests](https://github.com/dubstar-04/LibLathe/blob/532502712bb0b5ca967b1954ddcf570813a4b47d/tests/op/test_internal_mode.py) address the return through the mouth.

Compare a complete operation. Raw tool paths can omit routing, while final commands may have combined motion. Require an account of each approach, reversal and exit. Decline adoption if pass identity must be reconstructed from output text. Do not combine one engine's cut with another's automatic link without matching exit and entry conditions. [GPLv2 license text](https://github.com/dubstar-04/LibLathe/blob/532502712bb0b5ca967b1954ddcf570813a4b47d/LICENSE).

### NativeCAM and LinuxCNC Profile Editor

[NativeCAM turning](https://github.com/FernV/NativeCAM/blob/2ba64e655385fbaf534c4edc479ca1ca3c4c0df6/cfg/lathe/turning.cfg) gets straight to dimensions. The [profile editor](https://github.com/opw-nl/linuxcnc-profile-editor/blob/ff62a9cddec093e002d0228552c4fbbeff7fd629/profiler.py) separates corner, contour and cycle checks. Borrow a short form that expands to a segment table. A cycle limitation should not prevent entry of a valid contour. Treat the editor as a reading reference pending clear reuse terms. [NativeCAM license](https://github.com/FernV/NativeCAM/blob/2ba64e655385fbaf534c4edc479ca1ca3c4c0df6/LICENSE).

## Smaller components

| Candidate | Useful boundary | Cost or rejection condition |
|---|---|---|
| [ezdxf EdgeSmith](https://github.com/mozman/ezdxf/blob/aa64a27b38efce32af0a696d817efce61eb3e516/src/ezdxf/edgesmith.py) and [EdgeMiner](https://github.com/mozman/ezdxf/blob/aa64a27b38efce32af0a696d817efce61eb3e516/src/ezdxf/edgeminer.py) | Entity conversion, open chains and adjacency. [MIT](https://github.com/mozman/ezdxf/blob/aa64a27b38efce32af0a696d817efce61eb3e516/LICENSE). | Never let projection hide nonplanarity or a junction choose the spindle side. Require an explicit approximation report. |
| [DXF-Tooling joinseg](https://github.com/jacob-cnc/DXF-Tooling/blob/c779a7fc98977a3d62bb87fba28b7e8066f0e7b2/dxfclean/joinseg.py) | Pure line/arc ordering, reversal and bulges for a selected chain | Default 0.001 drawing-unit tolerance differs physically in inches and mm. Normalize first. Avoid automatic longest-chain selection. |
| [Cavalier Contours offset tests](https://github.com/jbuckmccready/cavalier_contours/blob/5268bea41b6877ffbffca0de1e71506f470c8d44/cavalier_contours/tests/test_pline_parallel_offset.rs) and [foreign interface](https://github.com/jbuckmccready/cavalier_contours/blob/5268bea41b6877ffbffca0de1e71506f470c8d44/cavalier_contours_ffi/src/lib.rs) | Arc-preserving offsets with tolerances and potentially several results. Challenge the existing kernel on open, reversed and collapsed corners. [MIT](https://github.com/jbuckmccready/cavalier_contours/blob/5268bea41b6877ffbffca0de1e71506f470c8d44/LICENSE-MIT) and [Apache](https://github.com/jbuckmccready/cavalier_contours/blob/5268bea41b6877ffbffca0de1e71506f470c8d44/LICENSE-APACHE) files. | Does not establish tool reach. Decline if splits lose feature identity, branches vanish or native library packaging outweighs measured gains. |
| [FreeCAD TurningAddon](https://github.com/dubstar-04/TurningAddon/blob/73a9cc0be94cef727d4aff6c2da1b38a90155214/PathTurnSimulation/engines/turning_profile_engine.py) | Multiple radial bands per Z station and revolved mesh for playback | Keep thin-feature clearance and threading separate. The [rough operation](https://github.com/dubstar-04/TurningAddon/blob/73a9cc0be94cef727d4aff6c2da1b38a90155214/PathTurnScripts/PathTurnRough.py) uses LibLathe, so agreement is not independent evidence. [License](https://github.com/dubstar-04/TurningAddon/blob/73a9cc0be94cef727d4aff6c2da1b38a90155214/LICENSE). |
| [cnc-simulator cycles](https://github.com/ismael-figueiredo/cnc-simulator/blob/0c30eca35b4b492fc6e0a3ed63b16216d58d3fe0/src/core/interp/latheCycles.ts) and [removal](https://github.com/ismael-figueiredo/cnc-simulator/blob/0c30eca35b4b492fc6e0a3ed63b16216d58d3fe0/src/core/removal.ts) | Tagged rapid, feed and thread steps for playback | Avoid a second interpreter and TypeScript runtime. A single-radius bar cannot show the two bands of a face groove. [GPLv3 license text](https://github.com/ismael-figueiredo/cnc-simulator/blob/0c30eca35b4b492fc6e0a3ed63b16216d58d3fe0/LICENSE). |

## Integration rule

The document owns intent. One planner per operation proposes its passes. A job planner connects operations. One material service records evidence. One target adapter encodes the program. Independent replay challenges the result. The UI presents those decisions.

Prefer released dependencies for commodity work, upstream-owned modules for local expertise and comparison cases for ideas embedded in another product. Before adoption require a revision, file and dependency license review, distribution plan, numerical assumptions, failure behavior, update owner and replacement test. No third-party code is included here.
