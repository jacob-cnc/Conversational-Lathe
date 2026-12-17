# Conversational Lathe | Phased implementation plan 0.2

**Proposed sequence for review · Current phase P0 · 17 December 2026**

[Architecture](architecture.md) · [Capability matrix](operation-capability-matrix.md) · [Claude review](claude-review.md)

Only research and documentation have been performed. All tests, releases and engineering work below are future proposals. Jacob authorizes implementation separately. P2 demonstrates the application, P6 assesses release readiness. A successful demonstration does not qualify a machine.

## P0 · Architecture review

Read the Q1–Q24 [decision record](decisions.md) and inspect the source revisions named in the review brief. Check for contradictions between approved scope and proposed mechanisms. Walk through a journal, the tube and solid versions of a sleeve, and the blind-bore and bead counterexamples. Classify findings by the first affected phase.

**0.2 status.** [Claude’s review](https://github.com/jacob-cnc/Conversational-Lathe/pull/1) received. Owner dispositions are in the [decision record](decisions.md). B1 and B2 now have target policies and P1d tests. Installation, capability proof and phase authorization remain outstanding. Exit P0 only on explicit authorization.

## P1 · Prove the difficult boundaries

P1a establishes the minimum shared records. P1b–P1e can progress independently against those fixtures. Record exact dependency versions, licensing, platform artifacts and target assumptions. The mill implementation is not a prerequisite.

| Track | Proposed work | Evidence needed to proceed |
|---|---|---|
| P1a · Document and units | Headless job lifecycle, stable references, uncertainty, revision keys, undo, generation identity and source mapping | Save an untitled incomplete draft, reopen it and migrate a supported earlier native record. Preserve an unknown payload. A diameter, arc and feed survive unit toggles without accumulating rounding error |
| P1b · Planning | Compare Industry, LibLathe and independent simple geometry on T01–T07. Evaluate Cavalier Contours only for a demonstrated offset gap | Report supported cases, dropped branches, maximum physical discrepancy, unsupported tool orientations, link coverage and adaptation cost. Expose each move including park. Distinguish empty success from unsupported ID |
| P1c · Material | Compare the planar sweep with analytic sections, including thin land, chamber, blind pilot and annular groove | A 0.003 in sliver survives in raw results alone and beside a thick hit despite a 0.004 in display threshold. Missing outlines leave rapids unchecked. Record sampling and rounding uncertainty |
| P1d · Controller semantics | Capture the intended LinuxCNC interpreter, profile, tool convention, offsets, feedback assumptions and remaps. Compare C/L/Off, cycles, G33 and G76 in isolated SIM | Demonstrate the actual edge on a taper and a radius, mode handoff and tool change. Verify the proposed NPT axial lead test and multiple-start coverage. Keep unsupported paths unavailable and record the gap |
| P1e · Contracts and packaging | Exercise headless imports, Windows/Linux environment boundaries, versioned exchange, library transactions and unit conversion using fixtures | Neither Qt nor LinuxCNC is required to open a draft. A read-only peer rejects library writes. No offset or wear field is accepted. A unit-ambiguous macro survives as a draft without mismatched generation |

### Early evidence required

* **P1b / M03–M04.** Compare every emitted movement with the planned pose, frame and active tool. Reject candidates that add post-only startup, retract or park motion. Include an empty boundary followed by a Z traverse and G49 before an unverified first offset. Demonstrate Computer versus Off with the physical edge, even when both emit G40.
* **P1d / B1–B2.** Before target claims capture package versions, INI, HAL, remaps, tool convention and configuration digests. Verify manual speed, encoder, direction and actual at-speed logic. Exercise M12 in isolated SIM. Record which faults the controller detects, including any gaps. No hardware trial is implied.
* **P1d / C3–C5, G3.** For a 14 TPI, 1:16 diameter taper expect K ≈ 0.07146344 in/rev. Four-decimal 0.0715 misses the proposed 0.000001 in/rev axial budget. Compare the parsed posted value and spindle-correlated trajectory separately. Verify S06 phase and entry for all starts. Repeat G76 I/J/K under G7 and G8 and distinguish G18 radial I. Exercise delayed compensation followed by comments, G4 and M0 with metric and inch source mapping.
* **P1e / J3, C6.** Compare controller-side identity storage options through save, reload, renumber and external editing. Prove preservation of values and wear split. Keep the portable contract free of offsets. Define structured comment fixtures with and without metadata.

### Runtime and build matrix

| Environment | Evidence required before claiming support |
|---|---|
| Windows, Python 3.13 | Inventory interpreter and build tools. Use isolated runtime, test and packaging locks. Verify clean install, dependency checks, headless geometry and post suites, UI smoke tests, setup sheet and packaged offline launch |
| Debian 13, Python 3.13, LinuxCNC 2.9.10 | Primary migration target. Preserve a rollback image and existing lock first. Verify system linuxcnc and hal imports, fonts, layout, build, SIM replay and controller integration on the actual package set |
| Debian 12, Python 3.11, LinuxCNC 2.9.6 | Separate fallback. Compare common fixtures and rerun target-dependent tests. Record unsupported combinations and limit unqualified environments to offline use |

The Windows inventory saw only Python 3.11 in the launcher and pip plus setuptools in its default environment. Other environments remain unverified. Reassess dependencies individually. Repeat affected tests after runtime or configuration changes.

**Selection rule.** Disqualify a strategy for a particular operation if it silently changes the drawing, drops a required movement, asserts unproven clearance or cannot explain unsupported cases. On a practical tie retain Industry. Compare packaging and maintenance costs alongside geometric results. Record retained upstream version and a replacement test for every adopted component. Do not require every experimental candidate to ship.

**Exit.** Approve the contract, reference fixtures and achievable P2 subset. Identify missing data for later operations separately. An unresolved qualification blocks that claim, without holding unrelated offline work hostage.

## P2 · First complete offline job

**Matrix coverage** — T01, T02, T04, straight T12, simple H02, M01, M03, M04 and mock M08–M11. See [shop trials 1–3 and 6](shop-trials.md).

1. Launch from the desktop on both platforms. Enter Ø32 to Ø28, Z0 to −22 mm from the section. Keep unknown adjacent material visible. Preview the journal while an unrelated row is incomplete. Replay this metric job on the inch-configured target intentionally.
2. Program a sleeve from tube. Face, rough OD, finish with a second tool and bore. Repeat from solid with an earlier drill. A declared opening and a drilled one should agree only over the actual common extent.
3. Change the shared shoulder, suppress the drill and undo. The solid version loses the bore prerequisite. A sufficient tube opening remains available. Make the affected regions inspectable in one grouped finding.
4. Check T1/T1/T2/T1 adjacency with a work-coordinate override. Inspect every approach, retract, transfer, park and resulting tool state. Suppress the T2 path and verify there are zero intermediate tool changes. Verify physical first-tool setup and offset activation separately.
5. Save a self-contained JSON and generate readable NGC explicitly. Reopen, switch units, replay the exact output, inspect line mapping and offer it to a mock Edit receiver. Preserve unsaved Edit content. Partial preview and recovery must never overwrite output.
6. Print a setup sheet. Test the M09–M10 discrepancies, stripped metadata, a stale comment referencing an unused tool and handwritten NGC. Ensure no matching metadata is needed for ordinary use. Round-trip an offline catalog and incoming proposal without contacting a live controller.
7. Compare idle and background regeneration on a representative controller host in SIM. Measure latency, CPU, memory, cancellation, responsiveness and communication errors. Record affinity and investigate regressions before scaling workloads. Repeat in P6.

**Exit.** Retain both jobs, expected sections, approved exceptions, output and native SIM comparison for supported cases. Report operator steps, unexpected prompts, time to first preview, edit latency and desktop fit. No production controller connection is needed.

## P3 · Profile editing, strategies and reuse

**Matrix coverage** — T03, T05–T11, profile T12, H01, H02 pecking and complete M01–M03.

* Implement the [roughing trials](roughing.md) as future regression cases. Preserve arc identity, T tangency, quadrant behavior, bulk breaks and undo. Compare candidate paths on the same material snapshot.
* Complete axial and radial roughing, contour and compatible plunge behavior, independent allowances, depth schedules, local profile follow, cleanup and rest. A conservative P1c result is required before automatic pass skipping.
* Extend graphical transitions and Quick Moves. Detach a generated span, change the parent pass count, suppress a provider and restore. Require explicit resolution if a link or replaced span becomes ambiguous.
* Exercise mixed shared and independent geometry, selective JSON append, seven template families, tool reconciliation and grouped undo. Test renumbering with a simulated library. Restore older files to drafts without disturbing later saves.

**Exit.** The bead case produces two candidate intervals at Ø38 before tool and allowance adjustments. The ID axis switch preserves Ø29.60 and Z−17.90 in the agreed example. Editing the design never silently removes a manual override. Compare equivalent stock through planned routes and supported replay.

## P4 · Complete machining and manual programming

**Matrix coverage** — T13, H03–H04, G01–G07, S01–S07 and M05–M06.

* Exercise simple grooves, tapered floors, OD/ID/face and relief work with plunge-only and lateral-capable tools. Test finished-face retention across blade width changes, blind-bore cutoff, partial web and default separation stop. Verify the separation pause adds no spindle intervention workflow.
* Use independently checked thread fixtures for every offered family. Preserve simple inputs. Test actual lead on a taper, index-dependent motion, pullout clearance, starts and unit changes. Hold any unsupported target combination in draft. Do not reinstate the earlier advanced threading catalog. Include both 0°/180° and 0°/120°/240° at the same datum. Vary approach independently. Exercise diagnostic coverage for each supported synchronized operation.
* Compare qualified native and explicit drilling where equivalent. Record tapping support only for verified targets. Keep roughing cycles G70/G71/G72 deferred.
* Validate all event placements, grouping barriers, sequence state and visible modal restoration. Include an ambiguous expression, a block that changes tools, a pure comment and a converted dimensional move. Never silently substitute incompatible native semantics.

**Exit.** Every required matrix row has a reviewed positive case or an explicit unresolved gap, plus a negative case with the correct operator response. A gap in required coverage remains a release issue. Record exact target limitations separately from product omissions.

## P5 · Playback, review and resilience

Basic validation, replay and coverage start in P1–P2. P5 completes the experience across all families.

* Compare planned and posted motions with synchronized tree, section and line navigation. Test compensation lookahead and many-to-one mapping. Scrub forward and backward across tool changes and material separation. Verify measurement uncertainty and covered components.
* Complete deviation analysis, direct cleanup, estimated time breakdown and before/after regeneration comparison. Label manual intervention estimates separately. Measure memory and latency with long jobs and on the shop display.
* Test grouped findings, exact-scope acknowledgment persistence, changed inputs and bulk acceptance boundaries. Inject cancellation and late results during rapid edits. Separate valid paths, stale replay, stale file and unfinished drafts.
* Simulate interrupted saves, missing dependencies and manual edits. Exercise ten-revision retention and independent crash recovery. Test on both operating systems and after monitor removal and scaling changes.

**Exit.** No stale result is represented as current in the test set. A fresh load, undo and recovery preserve authored geometry and program identity. Release notes identify unsupported checks. Optional 3D playback remains deferred.

## P6 · Controller integration and release review

**Matrix coverage** — M07–M12 on the intended controller configuration in SIM, followed by the cross-family release audit.

1. Verify both launch paths and Return to Lathe. Exercise connected, offline, disconnected, wrong target and incompatible protocol states. Compare controller responsiveness under idle and loaded CAM conditions. Agree on measured limits before connected release.
2. Exercise add and renumber with occupied numbers, stale snapshots, active tools, concurrent edits and lost responses. Confirm library identity and tool offset and wear preservation. Inspect dependent documents, literal custom calls and old posted files. No stale write replay. Compare values after reload. Check same-PC desktop access without a second confirmation, incoming conflicts, manual publication and no automatic write after reconnect.
3. Import external and CAM files in matching and opposite unit modes. Include comments containing misleading unit codes, no declaration, a mixed-unit program and a changed file after review. Test accept, cancel and review-only. Verify controller and display states independently. Confirm no comment gates execution. Test valid zero versus genuinely undefined required offsets, stale metadata after manual edits and restart. Compare controller and printed setup summaries.
4. Demonstrate exact-revision Edit handoff without automatic loading, starting or replacing unsaved work. Recheck the selected configuration and tool identity after any delay. Verify Windows offline and Linux packages independently of the mill.
5. Audit all capability rows, review unresolved findings, license obligations and install/rollback documentation. Record unverified machine combinations and a separate proposal for any physical prove-out.

**Exit.** Submit a release-readiness report to Jacob. Equipment testing and release require separate authorization. A matching SIM result is evidence about interpretation and modeled motion only.

## Evidence to retain

Each future result needs a case ID, target and component revisions, initial facts, action, expected outcome, observed result, numerical tolerance and its basis, coverage limits, artifact identities and verdict. Record the replay interpreter build and inputs. Review tolerances per quantity before testing. A display rounding preference cannot set a clearance tolerance.

**Explicit exclusions.** No legacy importer, dedicated OP2 wizard, automatic turret or gang-tool product path in this baseline. Keep advanced threading controls, parameterized routines, native roughing qualification and the optional 3D view out of the first delivery sequence. A separate shared repository requires demonstrated reuse.
