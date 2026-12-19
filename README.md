# Conversational Lathe

**Architecture review 0.2 · 17 December 2026 · P0, research and planning**

A standalone two-axis turning application for Windows and Linux. The first target is the Industry ZX LinuxCNC lathe. Start with a journal in four dimensions and keep the same geometry as the job grows into a multi-tool sleeve.

## Implementation 0.3 (in progress)

Jacob authorized implementation on 17 December 2026. The code lives in `convlathe/`.

To install on the lathe PC or a Windows desktop, follow [docs/install.md](docs/install.md). For development:

```bash
python -m pip install -e .[gui,test]
python -m convlathe journal 28 0 -22 --stock 32 --finish-tool 2 -o journal.json   # one OD Profile, same as Quick Turning
python -m convlathe plan journal.json        # findings and move counts
python -m convlathe post journal.json        # readable NGC next to the job
python -m convlathe.gui.app journal.json     # desktop workspace
```

The core imports only the standard library. Build contracts and workstreams are in [docs/build](docs/build/contracts.md). Nothing is machine-verified.

## Design package

| Document | What to review |
|---|---|
| [Architecture specification](docs/architecture.md) | A1–A12 cover the operator workflow, headless core, turning geometry, planning, stock, verification, controller and shared components |
| [Phased implementation plan](docs/implementation-plan.md) | P0–P6 distinguish the first offline demonstration, complete operation coverage and connected release evidence |
| [Operation capability matrix](docs/operation-capability-matrix.md) | 43 cases with required inputs, candidate strategies, acceptance tests and proposed phases |
| [Original 0.1 brief for Claude](docs/claude-review.md) | Independent review request, pinned sources, twelve challenges and requested findings format |


**0.2 review outcome.** [Review 1](https://github.com/jacob-cnc/Conversational-Lathe/pull/1) informed the [owner amendments](docs/decisions.md#02-owner-amendments). Use direct T numbers, optional structured NGC comments and advisory geometry checks. Handwritten files need no CAM metadata. Include setup sheets and operator-managed library exchange. Target Debian 13 / Python 3.13 / LinuxCNC 2.9.10 with separate fallback qualification. Migration and machine testing remain pending.
**Decision authority.** The [Q1–Q24 owner record](docs/decisions.md) governs scope. The specification consolidates those decisions. The delivery sequence, exact interfaces and engine choices are proposals for review. This repository contains documentation only. Implementation, physical trials and release remain separate decisions.

## Decisions that affect the design most

* Start from editable geometry. A local cut needs only its relevant limits. Preserve quick corner breaks, smart arcs and shared or independent spans across planner changes.
* Use a planar material section for playback, validation and stock-aware planning. Unknown space stays unknown. Support both Z and X roughing on OD and ID.
* Offer simple threading for inch and metric, ACME, metric trapezoidal, tapered NPT, multiple starts and custom dimensions. Keep the broader thread editor deferred.
* Save editable JSON separately from NGC. Use Save As for another setup. There is no dedicated OP2 workflow or legacy Industry CAM importer.
* Convert dimensional values inside editable custom blocks. At controller import, prompt to match external program units in either direction. Preserve the imported file.
* Launch from the desktop or controller. CAM can add and renumber library tools. The controller owns geometry and wear offsets, machine actions, Load and Start.
* Keep [Conversational Mill](https://github.com/jacob-cnc/Conversational-Mill) and Lathe independently installable. Share proven components through reviewed versions. No new shared repository is required at P0.

## Research record

The [source review](docs/source-review.md) compares the existing [Industry CAM Engine](https://github.com/jacob-cnc/Industry-CAM-Engine) with other planning, geometry and simulation projects. The [six shop trials](docs/shop-trials.md) and [roughing study](docs/roughing.md) supply worked examples. They are design exercises. No planner selection, benchmark or machine qualification is implied.
