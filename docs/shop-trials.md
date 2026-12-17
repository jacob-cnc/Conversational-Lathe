# Six shop trials on paper

[Overview](../README.md) · [Source evidence](source-review.md) · [Architectural questions](decisions.md)

These are proposed interactions and acceptance cases. All dimensions are illustrative. The examples prescribe no operating settings. The point is to expose a bad assumption by changing one fact while leaving the rest of the drawing alone.

## 1 · A journal becomes a two-tool shoulder

A machinist has Ø32 stock and needs Ø28 from Z0 to Z−22 mm. The selected profile and tool already exist.

| Operator action | What should happen | What should stay out of the way |
|---|---|---|
| Select Journal in the section | Focus finished Ø. Show the two axial limits and draw the span as values arrive. | No project wizard or drawing manager |
| Enter 28, 0, −22 and choose Turn OD inline | Keep the journal selected. Enter starting Ø32 only if unknown. Show cutting defaults, mark the local stock span and preview the cut. Draw unknown surroundings differently from air. Ask only for a missing boundary used by the approach. | No mandatory full bar or fixture model |
| Select the shoulder and add a 1 × 45° break | Show a 1 mm axial leg and 2 mm change in displayed diameter. Highlight what will be trimmed. | No conversion to an unrelated sketch |
| Split finish and select another tool | Retain the same shoulder reference. Insert a transfer and identify required physical intervention. Show the first unverified changeover in context. | No duplicate definition of the finished part |
| Change Z−22 to Z−24 | Show rough and finish overlays before committing. Flag the extra 2 mm if the local stock claim ended at −22. | No silent extension of the known blank |

**Alternative.** When a complete DXF is already available, start on the profile and click a span to add the same operation. Editing a span from either view must produce identical dimensions and an identical undo history for that edit. This is one document with two entry points.

**Measure later.** Record typed dimensions, prompts, view changes, time to first understandable preview and time to perform the last edit. Compare an embedded wizard and a standalone workspace on the actual shop screen. Include time to return to the control.

## 2 · One sleeve drawing, three material histories

Start with a Ø3.500 inch blank, target Ø3.400, finish leave 0.0025 radial and max rough DOC 0.025 radial. Under full-first roughing, target rough diameter is 3.405. The passes end at 3.450 and 3.405. Changing finished diameter to 3.390 adds a third pass. This is a calculation fixture, independent of any preferred cutting strategy.

Now add an ID finish, keeping all OD dimensions constant.

| Starting condition | Bore evidence | Suppress the drilling operation |
|---|---|---|
| Tube with a measured opening over the required length | Setup supplies the opening | Bore stays valid if the actual route fits without that operation |
| Solid with an earlier drill | Drill supplies the opening | Bore becomes unresolved. Keep OD work available. Offer Restore drill or Define actual pre-bore. |
| Preform with only a mouth diameter | Depth and shape are missing | Ask for usable depth or section at the point where the route needs it. Do not infer a through hole. |

**Important twist.** The drill may be redundant for the bore yet required for cutoff if the through opening changes where separation occurs. Track consumers of the material change independently. An operator should see “Bore unaffected · cutoff needs review” before deleting that row.

**Compare edits.** Change only a tool description. Then change its nose radius. The first updates presentation. The second reopens compensation, material and affected transfers. Neither should erase an independent setup measurement.

## 3 · Blind pilot and trapped bar

A 12 mm drill with ideal 118° point reaches a tip depth of 25 mm. The cylindrical opening ends at 25 − 6/tan(59°) = 21.395 mm. At depth 23 the local opening is about 6.657 mm. The displayed difference between tip depth and full diameter should be visible while entering the drill operation.

Try to move a centered Ø8 gauge to depth 23. The tip depth field alone would suggest success. Mark the intersection on the section. A boring tool may cut its way forward where a gauge cannot pass. Distinguish cutting entry from positioning, then evaluate the bar behind its edge.

Next replace the pilot with a Ø16 chamber behind a Ø9 mouth. A rigid Ø10 gauge fits at the chosen endpoint but cannot enter. Try a tool with a small cutting end and a larger shank. Show which component meets the neck, at which position, on entry or withdrawal. If only an insert outline exists, label the missing bar check. If passage depends on its size, request the relevant diameter and projection.

**Design fork.** A local depth field is sufficient for a cylindrical opening. A taper, neck or counterbore should expand it into a section without losing the original reference. Never require the user to draw a complete finished solid to describe a pilot.

## 4 · A relief, a thread and two controller dialects

The drawing calls for a straight thread adjacent to a shoulder. The operator enters pitch or TPI, hand, start, end, crest and root, then chooses the exit condition. Highlight the usable length, run-in and exit independently. Show the relief as a provider only when the strategy actually depends on it.

1. Move the relief below the thread. If the chosen exit requires it, preview the broken dependency. Offer Cancel, Move together or Keep unresolved draft.
2. Change from a target with verified synchronization to an offline profile that has only a spindle speed signal. Preserve the thread definition. Withdraw target-qualified output for that operation, explaining which evidence is missing.
3. Compare a native cycle with a synchronized explicit-pass proposal. Inspect entry, retreat, pass count, final state and physical lead. Equivalent endpoints alone are insufficient.
4. Switch the output convention. Under LinuxCNC G7 the arc I offset is radial, while G76 I/J/K are diameter quantities. A 0.5 mm radial magnitude maps to 0.5 and 1.0 respectively before signs. Changing the view must not change either.

See [lathe arc conventions](https://linuxcnc.org/docs/2.9/html/lathe/lathe-user.html) and [LinuxCNC threading](https://linuxcnc.org/docs/2.9/html/gcode/g-code.html#gcode:g76). A different controller needs its own verified interpretation. A rotational preview cannot demonstrate thread phase.

## 5 · Face groove, parting and the second setup

A Ø40 tube has Ø10 ID. A face groove occupies radii 8–10 to depth 3 mm. At depth 2, material bands are [5,8] and [10,20]. At depth 4 there is one band [5,20]. A one-radius preview loses a wall. Add a land spanning depths 0.42–0.48. A sample grid spaced 0.10 mm apart starting at zero misses it completely.

**Fork A · partial parting.** A remaining web keeps the ring attached. Preserve the web and prevent the preview from removing the whole part. A change in bore depth may change that conclusion.

**Fork B · complete separation.** Identify the gripped remainder. Mark the detached piece as outside the current setup's authority. Stop presenting a subsequent finish operation on the loose ring as reachable. Never assume where it falls or that removal happened.

**Fork C · flip.** Save As for OP2. Select the new datum and held surface. Preview transformed features. Ask for the measured grip and relevant remaining dimensions. Keep the first program intact. An old simulated section can help explain the drawing but supplies no new clamping evidence.

## 6 · Manual changes in a revised program

Start with T1 face, T1 rough, T2 finish, T1 cleanup. The setup identifies T1 as the first required tool. Preview the following edits independently.

| Action | Expected result |
|---|---|
| Preview the original order | Two manual changes, T1 to T2 and T2 to T1. No change between face and rough. |
| Override only the first change position | The return to T1 still uses the machine-profile default. Both positions use work coordinates. |
| Suppress the T2 finish | The remaining T1 paths require no change. Flag the unused override. |
| Add an inspection pause between face and rough | Keep the pause without introducing a tool change. |
| Add a withdrawal waypoint inside a bore | Show and check each leg of the transfer, including the path through the mouth. |
| Edit the program end position | Preserve the start position and both tool-change positions. |

When an offline job reconnects and the station number matches but the insert changed, show the stored and current nose values side by side. Offer Rebind and replan or Stay offline. A return to Edit should report the reviewed file and target identity. If Edit contains unsaved changes, preserve both versions and ask at the receiving end.

## Product test

Ask a machinist to identify **what changed, which cut cares, and how to recover** using only the proposed screen. If the explanation requires reading a log or understanding the underlying geometry library, improve the interaction before adding another strategy.
