# Preview architecture for Claude · mounted tools, continuous motion and thread sections

**Design proposal for implementation and review** · Baseline 476aa3b including PR 37. Claude owns application changes. Codex reviews the geometry, workflow and evidence. This is a preview feature. It must leave motion, posted text, offsets, qualification status and validation outcomes unchanged.

## Operator experience

Open a job to the existing full silhouette and path overview. Select a path, step, scrub or press Play to see the mounted tool at actual scale. A bright cutting edge and solid insert travel along the path. The holder is subdued. The tip stays visible against the stock. Pause anywhere to inspect contact, Z, X as diameter, T number, operation and pass. Keep the tool visible while paused. Return to overview to clear it.

A threaded part shows a recognizable axial cross-section, including recesses between crests. Zooming in reveals the root, flats, radii and runout to the extent defined by the job. Keep the same dark theme, +X down by default, faint opposite half and direct entry workflow. No new required fields. Keep the old center, tip and contact markers in Ctrl+F12 diagnostics. Preserve F12/Shift+F12 and append any new inspection codes.

## Architecture and ownership

| Input | Resolve once per revision | Reuse in the UI |
|---|---|---|
| Job, machine start, Plan.moves, move-to-line map | Ordered motion spans and event boundaries with source IDs | Static paths, stepping, scrub, timing, G-code selection |
| Tool definition, mounted convention, move reference | Local tool outline, named anchors, physical pose and confidence | Editor, moving scene item, debug overlay |
| Feature, enabled operations, effective threading tips | Finished thread section and per-pass context | Silhouette, thread detail and readout |
| Elapsed preview time or explicit seek | One cursor with span, fraction and event state | Tool transform, path progress, readout and selection |

Build plain Python geometry and playback data independent of Qt. Let the existing QGraphicsView own painting and input. Do not add a second CAM planner, physics engine, 3D scene or G-code interpreter. Proposed module names below describe responsibilities and can follow existing conventions.

### 1. One execution sequence

Today [move_segments](../../convlathe/gui/section_view.py) drops the first approach by seeding from its endpoint. Both that function and [the playback slider](../../convlathe/gui/main_window.py) filter on is_motion(), which excludes native cycle parents. The marker rescans earlier segments and recreates a circle and crosshair at the endpoint. Fix the shared data before adding animation.

- Build a read-only preview sequence from the job revision and plan identity. Seed from the same resolved start pose as [job_planner](../../convlathe/plan/job_planner.py), including the machine default. Preserve the initial tool setup and final park. Unknown start means a discontinuity, never an invented line from zero.
- Each span carries start/end, exact line or arc, reference kind, tool identity and effective geometry key, operation, pass, purpose, parent move ID, optional cycle child ordinal, and timing inputs. Inherit missing parent metadata without mutating moves. Index both directions between spans and parent IDs. Keep the posted line map authoritative.
- Reuse the expansion rule behind swept_moves, preserving events and parent IDs that a motion-only list discards. Expand G76 and G83 exactly once using Move.expand. Highlight the parent NGC line while stepping its predicted children. Show pass/peck and indicate predicted cycle motion. When the expansion lacks dwell details, preserve any known parent events. A missing expansion gets an explicit gap. Never connect across it.
- Track the active tool from first_tool and tool_change. Park with the outgoing tool, swap at the event, then approach with the incoming tool. Keep the tool through anonymous transfers and final park. A repeated T number creates no extra change. Pause on manual changes and required stops. Process dwell and nonmotion events in order. Unknown custom motion breaks continuity until a known pose resumes.
- Store a single cursor (sequence revision, span index, fraction, event position). Selecting a G-code line seeks to its first mapped span, including index zero. Selecting a path seeks to that span. Step buttons pause and visit exact motion boundaries, including cycle children. From overview, first Step Forward lands at the first endpoint and Play begins at the start. From mid-span, Back goes to its start and Forward to its end. Scrub and resume from the displayed position. Clear stale playback on replan.

### 2. Resolve one mounted shape and place it by its actual anchor

Extract the Qt-independent primitives behind [tool_geometry](../../convlathe/gui/tool_preview.py). Separate physical contours from dimension lines, labels and the editor's arrows. Reuse [effective fields](../../convlathe/tools/kinds.py), [mounting](../../convlathe/tools/mounting.py), [usable edge](../../convlathe/tools/edges.py), [face blade](../../convlathe/tools/face_blade.py) and [effective thread tip](../../convlathe/threads/pd_target.py). Compare with [cutter components](../../convlathe/material/cutter.py) at the working edge. Infinite contact strips and conservative holder envelopes are unsuitable as visible tool bodies.

Work in (Z, radial X) millimetres. For a local point p, place it at **sampled reference + (p − local anchor)**. Transform to scene coordinates once. Scale X by two only for diameter readout. Resolve each endpoint into a common physical frame before interpolating across changes of reference. For an arc, translate its center consistently. If a transition cannot be resolved, flag the break. No artificial connector or extra tip compensation.

| Situation | Placement rule |
|---|---|
| Turning, boring, contour | Align the local nose center to a center-referenced path. Computer, Control and Off already have a planned path. Never reapply G41/G42. Use Q only to relate named center and controlled point. |
| Quick Moves | For a tip reference align the controlled point. Resolve the actual move reference, even on transfers. |
| OD/ID grooving, parting and form | Use the measured corner, handedness and actual nose geometry. Use supplied custom profiles. Distinguish an estimated blade from a known form. |
| Face groove | Use FaceBlade.blade_at at the planned point. Inner, center and outer references with unequal radii must superimpose. |
| Threading | Align the form center at cutting depth to the planned tip. Use the resolved round or flat insert geometry and flank direction. A generic turning Q shift or decorative triangle would place the edge incorrectly. |
| Drilling | Anchor at the physical point on the spindle axis. Check actual drill move defaults and expanded pecks against the planner and cutter. Draw one full drill section. |

Keep orientation fixed during feed, retract and arc motion. A lathe insert does not rotate to follow path tangent. Draw one tool on the active side only. Never mirror a second tool with the workpiece. Preserve angle provenance per TE-1. Verify the known Q3 Industry I95/J175 and AXIS I275/J355 equivalence. No raw I/J rewrite. Unknown angles and dimensions remain provisional.

Use a cached item group with filled insert, high-contrast cutting edge and optional translucent simple holder. Limit guessed geometry to a dashed outline marked estimated. If only the nose is known, show the known edge and an unobtrusive “Tool outline unavailable” cue. Avoid false scale, arbitrary default noses and invented holder detail. Offer a holder toggle. Keep paths pickable beneath the noninteractive tool. Preserve zoom and pan during playback. Avoid refitting to holder extents. Show the current tool at first known approach on operation inspection without adding clicks to programming.

### 3. Continuous playback

**Recommended default: smooth inspection.** Preserve the latest 1–200% slider, saved playback_pct and 100% baseline from [PR 37](https://github.com/jacob-cnc/Conversational-Lathe/pull/37). The current 240 ms per move is a pacing reference, never the frame interval. Exact old durations and segmentation independence cannot both be preserved in a single mode.

- Proposed calibration at 100%: a 5 mm feed takes 240 ms, or 20.83 mm/s. Begin with rapids at twice that visual rate. Compare on real jobs before settling the rates. Use span length divided by the selected visual rate. Retain the old equal-time-per-move pace as an optional inspection setting if needed. Single-step already supports detailed move review. Keep these rates independent of zoom, units and machine commands.
- Use a monotonic elapsed clock and a GUI timer targeting roughly 60 frames/s. The timer requests a paint. Elapsed time times speed determines progress. Carry unspent time across short spans, process every crossed event, and stop at mandatory boundaries. No minimum duration per tiny segment. Freeze time on pause, seek or suspend. Rebase at a speed change so the tool stays put. After a long UI stall, pause or cap catch-up to avoid leaping across the cut.
- Evaluate [Line.point_at and Arc.point_at](../../convlathe/geometry/entities.py) at continuous distance fraction. Respect CW/CCW, long sweeps and full circles. Do not interpolate a chord through the stock or smooth a corner by altering its geometry. Keep the planned orientation and hit exact endpoints. A zero-length span consumes no travel time. Bound event processing per UI turn without dropping events.
- Precompute cumulative times for binary-search seeks. Advance an index during normal play. Update only the moving group, active stroke and readout each frame. Update the NGC highlight on parent changes and stage selection on operation changes. Block slider feedback during programmatic updates. Quantize only the slider, never the physical pose. Keep the full-path view and a subtly brighter travelled portion.
- **Optional feed-proportional mode after inspection works.** Use mm/min directly, mm/rev times available RPM, synchronized axial lead times RPM for axial travel and the planner's path lead for a tapered path. Never multiply starts twice. Use a profile rapid estimate and explicit dwell duration. Label assumed RPM, manual spindle, CSS, unknown speed and synchronization waits. Fall back visibly to inspection timing where unresolved. Do not claim machine cycle time.
- Keep current stage stock explicitly labelled “Before operation” or “After operation”. For progressive removal, start from a copy of Plan.incoming, checkpoint completed sweeps and replay the partial span into a disposable section. Use revision tokens and bounded caching like [refine.py](../../convlathe/gui/refine.py). Rewind from the nearest prior checkpoint. Never sweep backwards, mutate validation stock or recompute the full job on a frame. If refinement lags, keep movement responsive and label the stock state.

Timing references: [Qt timer overruns](https://doc.qt.io/qt-6/qtimer.html#accuracy-and-timer-resolution), [monotonic elapsed timers](https://doc.qt.io/qt-6/qelapsedtimer.html) and [LinuxCNC motion and cycle definitions](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html). Use the existing PyQt5 runtime.

### 4. Replace thread hatching with an axial section

**Render a section through a stationary angular plane.** The section shows the geometry cut through the thread axis. Show real valleys cut into the OD or recesses extending outward into the wall of an ID. Preserve the crest envelope as the overall diameter reference. Do not paint a zigzag over solid material.

1. **Resolve a thread once.** Share the form, pitch P, starts N, hand, datum, finished limits, taper, actual crest and root diameters, pitch diameter when available, tip form, truncation and confidence from [thread planning](../../convlathe/planners/thread.py) and T7. Coordinate with [PR 36](https://github.com/jacob-cnc/Conversational-Lathe/pull/36) for per-operation roots and final-operation selection. Keep the final target separate from the active cutting tool. Earlier overcut cannot be filled back in. Never read a stale saved root. Keep ID, direct-depth and NPT resolution independent of the OD-only pitch-diameter helper.
2. **Build one pitch as geometry.** Construct straight flanks at the resolved included angle, centered on the groove. For a symmetric straight thread, adjacent flank intersections bounding that groove at pitch diameter are P/2 apart. Clip to crest and root using the specified flats or tangent arcs. Respect actual tool flats and radii for the predicted pass. Use the specified design form for the target. Use the job's standard 60° inch/metric, 29° Acme, 30° Tr, tapered NPT and supported custom forms. Avoid assuming every 60° thread has a UNR root or that a partial-profile insert forms the crest. A missing crest or root detail gets a nominal profile with a visible qualification. If dimensions conflict, show only reliable bounds.
3. **Map to the workpiece.** OD runs from larger crest radius to smaller root, ID from smaller bore crest to larger root. Apply the planner's signed taper to the local diameter envelope at each Z, halving diameter change for radial drawing. Intersect flanks with the tapered bounds. Clip to the actual thread interval, shoulder, chamfer, relief and known partial runout. Exclude air approach and synchronization distance. Unknown runout remains visibly approximate.
4. **Respect the helix.** Lead L = N × P. At a fixed angular section, repeat the combined form every P. For start k use angular phase 2πk/N at the common datum. At viewing angle θ its axial displacement relative to that start is signed L × (θ − 2πk/N)/(2π), modulo L, with sign set by the planner's hand and axis convention. This phase representation and an index-relative planner offset describe the same effect. Apply it once. Opposite half at θ + π differs by half a lead modulo P. Thus a single-start has half-pitch stagger, two starts align, three stagger again. Do not just reflect teeth across the axis. Never change programmed Z extents per start. Mark unknown absolute clocking as illustrative.
5. **Compose the section.** Build the visible-period range plus one period at each end. Clip a copy of the display fill to the actual flank/crest/root boundary on each half. Mask only the thread-specific hatch using feature identity. Preserve warning overlays, unrelated hole/groove hatching and [part.py](../../convlathe/geometry/part.py) check envelopes. At less than about 3 pixels per pitch blend toward two clean crest/root outlines. Restore detail above 5 pixels to avoid flicker. Keep a small “Nominal thread” or “Phase illustrative” cue when warranted. No validation tolerance depends on zoom.
6. **Stage the animation honestly.** The finished target is a distinct outline. Until a threading pass cuts, incoming stock remains intact. Begin with a static finished section and labelled stage stock. Add pass-by-pass material detail only when phase and pass data are available. In a fixed axial section, intersect the cutter sweep at each spindle crossing using synchronized lead, actual pass depth, axial infeed shift, start phase, taper and entry/exit. Accumulate removed intervals across passes. A repeated spring pass at the same depth must not deepen the groove. Index waits, air travel and retracts cut nothing. Never use a continuous 2D drag of the tip along Z to represent a helix. If phase is unresolved, keep the nominal target and stage label. Avoid implying measured spindle position.

**Concrete checks.** A 2 mm pitch single-start repeats every 2 mm on either side with a 1 mm opposite-side shift. A two-start at the same pitch still repeats every 2 mm, has 4 mm lead and the opposite sides align. For a 1:16 diameter taper over 16 mm, the two diameters differ by 1 mm and radii by 0.5 mm. Reverse handedness and check phase using a quarter-turn sample because a half-turn alone cannot distinguish hand.

## Delivery sequence and review gates

| PR | Deliverable | Demonstrate before moving on |
|---|---|---|
| A · Motion and pose | Headless spans, cycle expansion, reference conversions and cursor. Keep existing viewer operable. | First approach, final park, two tools, repeated T, abrupt custom gap, zero-length span, G76/G83 parent mapping. Plan and NGC unchanged. |
| B · Visible tool | Shared true-scale tool primitives, persistent scene group and optional holder. | Compare editor, active tool and contact anchors for turning, ID bar, blade, form, drill, threading, custom and Quick Moves. |
| C · Smooth motion | Continuous inspection clock, exact path interpolation, seek, step and pause. | One line versus 100 collinear pieces, both arc senses, full circle, variable frame times, stop and resume, slider and NGC consistency. |
| D · Thread sections | Static OD and ID sections, opposite-side phase, taper, relief clipping and zoom fallback. Can proceed alongside B/C after resolving T7. | Dimensioned fixtures for all supported families and close-ups of real template jobs. No thread hatching obscures a resolved shape. |
| E · Progressive review | Checkpointed stock, pass-aware thread removal, optional feed pacing. | Rewind equals forward seek, no future removal, repeatable pause at contact, honest unknown-state fallback. |

### Evidence requested from Claude

- **Geometry.** Test in physical coordinates before scene transforms. Compare analytic anchors and endpoints to 0.000001 mm on synthetic fixtures. Compare tessellated display boundaries to within half a pixel at inspection zoom. These are software test targets, not machining tolerances. Repeat X-up/down and metric/inch view switches with no physical drift. Include unequal-radius face blade at Ø40/43/46, steep VNMG in bead-contour, RH/LH OD/ID, a flat Acme tip, a rounded tip override, and the same path across compensation modes where the planned geometry agrees.
- **Motion.** Use a fake clock. At 100%, splitting a 20 mm line into 100 pieces must produce the same position at the same time. Verify half-arc radius and endpoint, speed change without displacement, all event stops, no duplicate cycle, and exact step/seek alignment. Exercise a 10,000-span job. Report median and 95th-percentile frame times, longest UI stall and cache memory on the test hardware. Aim for 60 fps and a usable 30 fps on the lathe PC. If needed reduce optional detail first, retaining exact poses and events.
- **Threads.** Measure crest, root, pitch, flank angle, flat width and radius against independently dimensioned fixtures. Include ID, multi-start, tapered, incomplete custom data and tool replacement. Compare equivalent explicit G33 and expanded G76 sections. Verify stage stock cannot erase a confirmed overcut. Keep provisional tolerance data identified.
- **Review packet.** Provide before/after screenshots at matched zoom, a short uninterrupted playback capture through a tool change and thread pass, deterministic test output and any missing native checks. Recheck selection, Ctrl+F12, F12 codes, NGC links, revision cancellation and output identity. Separate desktop evidence from installed-machine performance.

### Scope boundaries

No new tool offsets, automatic table changes, inferred chuck model, extra thread standards, live machine control or mandatory 3D dependencies. Preserve the lightweight workflow. Surface missing physical dimensions where they matter without requiring an operator to finish a catalog record just to preview a simple move.

## Preview B · Measured tool geometry and acceptance fixtures

Measured the Python geometry returned by the [tool editor](../../convlathe/gui/tool_preview.py) and [material cutter](../../convlathe/material/cutter.py) on ea83a25. Measurements are in local (Z, radial X) millimetres before any view transform. These checks exercise data and geometry, not rendering performance or machine accuracy.

### Geometry worth reusing

- For turning and boring, the editor's trailing nose tangency minus its nose-center marker matched the resolved end-edge tangent to within 3 × 10⁻¹⁶ mm on Q1–4. Used the corresponding stock turning and boring inserts with the mounted versions of local 95°/175°. This checks internal consistency only. Keep TE-1 provenance and the installed-controller check.
- For the stock OD groove, ID groove and parting blades, all nine compatible back/front/center cases matched the cutter at both ends of the straight cutting edge after anchoring the editor's nose marker. Exercise Q1/2/6 externally and Q3/4/8 internally.
- For a 3 mm face blade touching a Z−3 floor between Ø40 and Ø46, with 0.2 mm inner and 0.4 mm outer radii, inner Q2, center Q7 and outer Q3 all gave the same straight edge from (−3, 20.2) to (−3, 22.6). Preserve this invariant through stepping, zoom and unit changes.

### Threading needs its own working end

Building all 70 job templates with [thread_templates](../../convlathe/thread_templates/__init__.py) exposed the same discrepancy on ea83a25 and PR 36 at b1f791c. Measure the included angle between the two editor edge rays pointing away from the nose. Compare it with the resolved flat or radius and angle, then check the cutter endpoints. This test concerns the **tool drawing**, not the correctness of any tolerance table.

| Template group | Count | Current editor geometry | Required working end |
|---|---:|---|---|
| Inch and metric 60° | 57 | Rounded 60°, generic Q marker | Round form centered on the programmed thread point, using the effective tip radius |
| Acme | 9 | Rounded 60° | 29° flanks meeting the resolved tip flat |
| Metric Tr | 4 | Rounded 60° | 30° flanks meeting the resolved tip flat |

The editor routes thread tools through the turning builder. A threading move's [tip reference](../../convlathe/planners/thread.py) is **the center of the cutting form at depth**. Placing the editor's generic Q tip there would shift the round contact in +Z by 0.05 mm in 39 templates, 0.15 mm in 17 and 0.04375 mm in one. This is a prospective anchoring error if that marker is reused. The old crosshair does not yet animate the editor shape.

**Contract for Claude.** Resolve a thread cutting profile once, with the same effective tip and confidence as T7. Give it an explicit thread-point anchor at (0, 0). For a flat F use endpoints (−F/2, 0) and (+F/2, 0). At radial distance h toward the holder, half-width is F/2 + h tan(α/2), with α the included angle. For a round tip of radius R, set its center at (0, sR) where s = +1 OD or −1 ID. The tangent points are (±R cos(α/2), sR[1 − sin(α/2)]). Extend each flank tangentially and clip to known insert limits. Reflect only the radial direction for ID. Preserve the machine Q for other references. Do not feed the display anchor back into the post.

- **Acme 3/4-6** template `acme/3-4-6-acme-3g` must touch at Z ±0.71886233 mm relative to the tip midpoint. **Tr20×4** template `tr/tr20x4-7e` must touch at Z ±0.665 mm. Use these as fixed expectations independent of drawing code.
- In `un/1-4-20-unc-3a`, change only `extra.tip_radius` from 0.05 to 0.17 mm. Today the cutter radius changes but the editor geometry stays identical. The editor and playback must both update. The contact midpoint stays fixed while the nose center moves 0.12 mm radially. Invalidate cached geometry even when T and generic nose radius stay unchanged.
- Compare the tip under a 60° OD and ID fixture at the same axial station. For R = 0.2 mm the two tangencies must be at Z ±0.17320508 mm and radial offset +0.1 mm OD or −0.1 mm ID. Show any generic Q marker separately in diagnostics only. Never imply the modeled flank beyond a round nose proves material removal where the cutter model lacks it.
- Leave the previous [drill reference finding](../../agent-sync/codex-lathe.md) independent of this rendering change. Compare generated text before and after the thread drawing change to confirm that only visualization changed.

## Preview C · Playback performance evidence and interaction checks

Measured on 4a4f9e4 using Windows x64, Python 3.11, PyQt5 offscreen with Segoe UI and Consolas explicitly registered, app dark theme, high-DPI flags and a requested 1400 × 900 window. Timings cover synchronous calls on this desktop. They exclude monitor presentation, native LinuxCNC and any claim about the lathe PC. No runtime change was committed.

### Two different stalls

**Operation boundaries.** Open [sleeve-solid](../../examples/sleeve-solid.json), process initial events and visit the first motion of each of its seven operations via MainWindow._slider. Repeat in program order. A profiler run attributed about 93% of warm boundary time to tracing zone loops. The current [_zones_cache](../../convlathe/gui/main_window.py) holds column data, but [set_zones](../../convlathe/gui/section_view.py) clears the scene and PartZones.loops reconstructs the polygons on each return. An isolated in-memory test supplied the identical precomputed loops to the existing painter. With full viewport rendering into an 878 × 531 ARGB image, all 35 image hashes matched their corresponding unmodified frames across five traversals.

| Measurement | Samples | Median ms | Maximum ms |
|---|---:|---:|---:|
| First boundary visits, update only | 7 | 185.96 | 270.68 |
| Repeat visits, update only | 7 | 121.23 | 182.55 |
| Repeat visits including full viewport render | 7 | 126.21 | 155.81 |
| Precomputed loops including full viewport render | 35 | 7.08 | 9.98 |

Precomputation moves work away from the transition. It does not eliminate the first computation. Prepare the current and next stages before the cursor needs them. Cache immutable physical loops with the existing stage key plus radial cap and refinement window/resolution. Keep base and refined outputs distinct. Limit retained data by size, discard stale worker results, and create Qt scene objects on the GUI thread. Change only stock layers on stage transitions. Keep path items, tool and cursor alive. If a stage is late, keep the previous stock explicitly labelled until the correct one arrives. Never advance the stock label ahead of its image.

**Large paths.** Separately, use N connected feed segments from Z0 to Z−20 with r = 6 + sin(6.28 i/N) mm for vertex i. Fit the entire curve. Measure 40 seeks near the end and full QGraphicsView renders at 727 × 531 with no material layers. Here the bottleneck is repainting thousands of individual paths, even without a stage change.

| Segments | Initial scene build ms | Median marker update ms | Full render median / p95 ms |
|---|---:|---:|---:|
| 100 | 2.3 | 0.05 | 0.88 / 1.01 |
| 1,000 | 16.9 | 0.15 | 2.17 / 2.35 |
| 10,000 | 177.0 | 1.31 | 17.95 / 18.92 |

One complete redraw at 10,000 spans already exceeds the 16.7 ms target for 60 fps here. A full image render is a stress test, not a measured live frame rate. Keep static path geometry separate from the active stroke. Batch adjacent spans with matching style into bounded chunks if necessary, retaining a spatial lookup back to individual move IDs for picking. Repaint the old and new tool bounds plus changed progress. Measure normal dirty-region playback and forced redraws separately. Compare frame times with the holder, refined stock and new thread contours enabled.

### Interaction regressions to cover with the same fixture

- In overview the slider already holds zero. Dispatching the first move ID through _ngc_line leaves playback_index unset because setValue(0) emits no change. The first _play_step advances directly to slider position 1. Explicit cursor seeks must work even when a widget value stays unchanged. Play must traverse the first approach.
- Calling _setup_playback with the play toggle active leaves the timer running. When the plan is replaced, stop the clock and reject queued ticks from the old revision. A findings-only update to the same plan should preserve playback.
- At 100 logical DPI the offscreen window requested at 1400 px expanded to 1506 px on the sleeve example. The single-line Findings hint and playback row contribute to minimum width. Check a real 1366 px desktop before adding labels. Allow hint wrapping or elision, preserve tool, diameter, Z and playback controls, and keep the full move ID available on demand. Recheck with actual installed fonts. Headless Qt without registered fonts exaggerated the minimum width and is unsuitable for layout acceptance.

## Preview D · Independent thread section checks

Desktop measurements at 7c77a77. Use the resolved planner geometry as the input to a display-only section. The existing [target columns](../../convlathe/geometry/part.py) do not carry enough data to reconstruct every thread. Keep their validation behavior separate from rendering changes.

| Case | Observation | Acceptance shape |
|---|---|---|
| [1/2 NPT](../../examples/npt-half-inch.json) | Designation-only feature yields no thread bounds. Supplying the resolved front diameter explicitly gives a cylinder in the current columns. | For this job's planned external taper, crest/root Ø20.715514/17.812657 at Z0 and Ø21.715514/18.812657 at Z−16. Show both sloping envelopes. Use axial pitch 1.814286 mm for spacing. Path K of 1.815171 mm is different. |
| [Two-start OD](../../examples/two-start.json) | A crest exists but the pitch-diameter-only root field is empty. | Ø25.4 crest, Ø21.504688 root, pitch 3.175, lead 6.35, phases 0°/180°. In the combined section the opposite sides align. Neither start changes the feature's axial limits. |
| [Internal test job](../../tests/post/test_g76_native.py), _job(side="id") | The planner recognizes feature.side, but the column builder checks only params.internal and assigns the Ø40 bound to OD. With internal true it assigns Ø40 to ID, which describes the root alone. | Both descriptions must show the same bore section. Crest Ø36.562961 and root Ø40. Recesses go outward. Avoid inventing an outside diameter. Resolve side once, with the planner's explicit flag precedence and side fallback. |

### Independent dimensional checks across the 70 straight OD job templates

From each template's chosen major diameter, pitch diameter, resolved root and effective tip, I intersected the two straight flanks with the pitch and crest cylinders. All 70 gave a half-groove width of P/4 at pitch diameter within 0.00000001 mm, with positive crest widths. This checks internal consistency for the modeled symmetric form. It does not verify standards tables, actual insert dimensions or thread fit.

For half-angle a, the axial crest width is P/2 − (major Ø − pitch Ø) tan(a). Use the following fixed checks against the rendered axial profile away from chamfers and reliefs. Measurements in mm.

| Job | Crest Ø | Pitch Ø | Root Ø | Axial crest width |
|---|---:|---:|---:|---:|
| 1/4-20 UNC 3A | 6.247130 | 5.488940 | 4.489088 | 0.197259 |
| 3/4-6 Acme 3G | 18.944590 | 16.699230 | 14.073956 | 1.535977 |
| Tr20×4 7e provisional | 19.950000 | 17.772500 | 15.272026 | 1.416541 |

The narrowest modeled crest was about 0.04683 mm on M3×0.35. Keep analytic flanks and tangent arcs available through zoom. A fixed 0.05 mm axial sampling grid can miss that entire crest. Test the section between grid points and across the zoom fallback. Verify the displayed shape separately from the pass-specific removal state.

## Preview E · Stock replay and cached inspection

**Baseline at 605b597.** For all eight example JSON jobs, compare every incoming and final section from plan_job(checks=False) to high_res_section using the same full bounds and column spacing. Seven matched exactly. The NPT final section differed in 49 columns by at most 3.56 × 10⁻¹⁵ mm with identical interval states. Compare states and interval counts exactly and allow roundoff on boundaries. This isolates replay from changes in sampling. Repeat separately at inspection spacing with aligned origins. See the [Quick Moves counterexample](../../agent-sync/codex-lathe.md#priority--quick-moves-can-rapid-to-the-first-cut-destination) before treating the examples as full coverage.

- [Section.apply](../../convlathe/material/section.py) uses the first motion only to initialize position when start is absent. [The refinement path](../../convlathe/gui/api.py) replays operation-local moves without that seed. Pass the physical pose immediately before the first swept motion into each replay or resumed checkpoint. Store the mounted effective tool and reference with that pose. Use execution order, including the outgoing park before the next tool event. Rapids update pose only. Check the incoming segment and arc extrema as well as tool extent before skipping a window.
- Test a single feed crossing a narrow window with both endpoints outside it. Compare forward play to direct seek at 25%, 75%, back to 25%, then completion. Check a native cycle child, manual stop and adjacent T change the same way. Compare against a fresh prefix replay at identical resolution. No future stock removal should appear. Verify that neither Plan.incoming nor the original validation result changes.

**Cached inspection reproduction.** In offscreen PyQt5, open sleeve-solid, whole-job setup/final, inspection at 0.001 mm. Hold the plan stable and disable the viewport debounce timer for this deterministic test. Prime the real Refiner cache by running _run for both snapped windows [−4.25, −2.75] and [−20.25, −18.75]. Call MainWindow._refine for visible windows [−4, −3], [−20, −19], then [−4, −3]. Each cache hit delivered synchronously with zero worker seconds. All three were discarded and the label stayed at refining with no refined layer. Normal event-loop retries can mask this.

[MainWindow](../../convlathe/gui/main_window.py) assigns the expected key after [Refiner.request](../../convlathe/gui/refine.py) returns. Publish the expected request identity before any callback can fire, or return hits directly and handle them after assignment. Supersede outstanding work on hits too. Include plan generation, stage, window, spacing and playback position for progressive layers. Invalidate immediately when leaving inspection or changing stage. Exercise cold A → cold B → cached A and slow B → cached A → late B. The first valid hit must show A immediately, clear the busy label and keep readout and painted stock on A after B finishes.

### Inspection latency and cancellation

At 9157261, replay the final section of [two-start.json](../../examples/two-start.json) over Z−4.25 to −2.75 mm with high_res_section after plan_job(checks=False). This is one operation with 150 expanded motions. In an isolated desktop probe I toggled only Section.check_holder for the disposable display sweep. Times are single wall-clock observations in seconds, excluding planning, rendering and posting.

| Spacing (mm) | Columns | Current replay | Display sweep without holder checks | Stock intervals |
|---|---:|---:|---:|---|
| 0.05 | 30 | 0.139 | 0.026 | Identical |
| 0.025 | 60 | 0.317 | 0.047 | Identical |
| 0.0125 | 120 | 0.956 | 0.093 | Identical |
| 0.001 | 1500 | 105.238 | 1.405 | Identical |

**First optimization.** The new section created by high_res_section defaults to holder checking even for an interactive plan. On potential holder contact, Section._sweep subdivides travel at column spacing and tests ordered contact. The display discards the returned contacts. Reuse the existing interactive setting on the private display section only. Retain mounted holder drawing, the cutting body, complete validation, F12 diagnostics and generation checks. Never toggle shared plan sections from a display worker. Test equal stock at aligned origins and independently assert that known holder findings still surface on the validation path. Recheck timings on target hardware.

**Bound stale work.** A cancellation callback set to stop on its second poll was called only once for this entire job at 0.025 mm. Check cancellation between expanded strokes and within expensive spans. Preserve the prior endpoint if replay is chunked. Coalesce pending requests to the newest cursor, discard partial results on cancellation and prevent an old worker from clearing a newer busy state. A 1.4 second result still belongs off the playback clock. Keep the last labelled stage visible while inspection catches up. Extend the [existing cache test](../../tests/gui/test_ux_core.py) beyond callback delivery to verify GUI acceptance, cancellation during one operation and unchanged validation findings.
