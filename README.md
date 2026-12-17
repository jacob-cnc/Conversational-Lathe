# Conversational Lathe

**Research and architecture · Round 2 · No implementation**

A proposed conversational turning application for the Industry ZX LinuxCNC lathe, with room for additional machines and controllers. The first usability test is a simple journal entered from four drawing dimensions. The harder test is turning that job into a two-tool sleeve without redrawing it or overlooking a lost bore opening.

## Review guide

| Read | Purpose |
|---|---|
| [Roughing strategy study](docs/roughing.md) | Compare roughing strategies on one editable profile. Review the eight agreed roughing decisions, including radial ID roughing. |
| [24 architectural questions and proposed answers](docs/decisions.md) | Follow the decision tree. Start with local stock, tool handling, compensation and planner ownership. |
| [Six shop trials on paper](docs/shop-trials.md) | Follow edits through a journal, sleeve, blind bore, thread, face groove, cutoff and machine change. |
| [Source review and reuse recommendations](docs/source-review.md) | Inspect pinned source evidence, candidate boundaries and reasons to decline a dependency. |

## Owner decisions · Q1–Q15, initial Q16 scope and Q17–Q23

Cover comprehensive two-axis turning. Start with geometry, with a direct dimensional shortcut for simple work. Allow operations to share all, some or none of a profile. Require only the stock facts the chosen cut needs and enough target information to generate machine-specific LinuxCNC programs.

Material conditions can come from operator input, prior operations or simulated remaining material. Show the source and allow explicit overrides. Use a 2D planar section for visualization, validation and stock-aware planning. Require adequate evidence before material predictions change motion. See the [decisions and their implications](docs/decisions.md#root-decisions). Selected generated moves can become independent, editable Quick Move sequences. Use [Quick Moves, custom blocks and program events](docs/decisions.md#quick-moves-custom-blocks-and-events) for short sequences and reusable routines.

The controller maintains one authoritative LinuxCNC tool table. CAM can add library tools and renumber them. Only the controller can adjust offsets or wear. Insert designations populate editable fields. Support fully custom profiles and unassigned offline tools. Ask only for tool data needed by the selected operation or check.

Manual tool changes occur only between adjacent toolpaths with different tool numbers. Use work coordinates, a machine-profile default and individual change-position overrides. Plan material-aware transfers with optional waypoints and independent program start and end positions.

Validation distinguishes information, warnings, required acknowledgment and hard refusals. Highlight inaccessible material and let the operator assign cleanup directly from the finding. Preserve acknowledgments until relevant inputs change.

Planners are replaceable by operation family. They share geometry, tooling, material and validation. Preserve quick corner breaks and smart arc definitions regardless of planner choice.

Roughing defaults to longitudinal cuts along Z for conventional OD and ID work. Offer radial cuts along X directly for both, including bore work where chip evacuation drives the choice. See the [eight roughing decisions](docs/roughing.md#agreed-roughing-decisions).

Choose Computer, Control or Off per operation. Machine profiles supply strategy-specific defaults. Include compensation entry and exit in planning, simulation and validation, and warn when a tool-table change invalidates generated output.

Plan and validate every transition before posting. Default to minimum retract where the material model supports it. Allow graphical edits and preserve valid overrides through regeneration.

One controller-independent plan carries movements, events and cycle intent. Trace geometry through operations and passes to posted G-code. Compare interactive preview with independent replay of the actual output.

Default to explicit turning moves. Prefer qualified native cycles for conventional drilling, threading and tapping when equivalent. Machine profiles set the preference and individual operations can override it. G70/G71/G72 qualification is deferred.

Start with [simple threading](docs/decisions.md#thread-definition) for inch and metric threads, ACME, metric trapezoidal, tapered NPT and user-defined threads. Support multiple starts in the same form. Advanced thread controls are deferred.

Support external, internal and face grooving, undercuts and reliefs, and parting. Define a rectangular or trapezoidal groove with optional corner breaks, or select an arbitrary profile. Default to finished-face positioning and a mandatory stop after complete separation. See the [approved grooving and parting strategies](docs/decisions.md#grooving-and-parting).

Use one 2D viewport for [geometry, paths, removal and verification](docs/decisions.md#preview-and-verification). Offer lightweight preview while editing and compare the plan with replay of the posted file. Defer the optional revolved 3D view.

Use [hybrid regeneration](docs/decisions.md#editing-and-regeneration) by default. Keep geometry responsive, recalculate affected work in the background and preserve manual edits. Track toolpath, simulation and verification status separately.

Use [continuous validation and contextual review](docs/decisions.md#validation-and-operator-review). Group related findings, show coverage explicitly and preserve applicable acknowledgments. Incomplete projects remain saveable.

Keep [editable JSON and generated NGC](docs/decisions.md#project-files-and-portability) separate. Use ordinary Save As for another setup. Legacy Industry CAM projects will be reprogrammed manually.

Handwritten block dimensions follow the active CAM units. When an imported program and controller use different units, the controller must flag the mismatch and prompt to switch to the program units in either direction. See [unit handling](docs/decisions.md#unit-handling).

[Launch and integration](docs/decisions.md#application-and-controller-integration) support direct desktop launch on Windows or Linux and launch from the lathe GUI. CAM can work offline. Send to Edit opens a controller review with separate Load and Start actions.

## Working recommendation

Keep the geometry fast to enter and easy to revise. Each operation identifies what must already be true, what it removes and what it leaves. Changing the order should reveal consequences before the operator commits.

Keep the existing turning planner as the first candidate. Evaluate the material sweep separately. Compare LibLathe for complete operations and Cavalier Contours for difficult offsets. Adopt an outside component only when it solves a demonstrated problem without creating another owner of geometry, motion or machine state.

**What changed since the first study?** Existing pass records cover more transitions than the initial review established. Test the gaps before proposing a rewrite. Use the existing controller-compensated contours as a reference when qualifying Q12. Try the existing planar sweep before introducing another stock engine. Treat the machine's tool acknowledgment and physical intervention as separate facts.

## Relationship to the mill

The [mill architecture](https://github.com/jacob-cnc/Conversational-Mill/blob/e751f98775e7b502d20f2ece8071810449340e06/docs/architecture.md) and [review decisions](https://github.com/jacob-cnc/Conversational-Mill/blob/e751f98775e7b502d20f2ece8071810449340e06/docs/review-decisions.md) supply priorities including quick dimensional entry, operator control, readable output, offline use and machine-owned execution. Turning adds its own questions about entry through existing openings, diameter conventions, compensation, spindle synchronization and separation of the workpiece.

The [existing lathe engine](https://github.com/jacob-cnc/Industry-CAM-Engine) remains a separate project. This repository contains proposals, not approved machine behavior. No source code, controller changes, executable examples or machine qualification are included.

## Next research review

Compare the choices against a representative shop program, a tool change and a wear correction. Record which values the operator actually changes, which assumptions come from configuration and which can only be confirmed at the machine. Keep implementation and any future machine trials separate decisions.
