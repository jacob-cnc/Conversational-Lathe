# Capability qualification (policy approved by Jacob, PR 2 follow-up)

Code: `convlathe/qualification.py`, `MachineProfile.level()`.

| Level | Meaning | How it is reached |
|---|---|---|
| available | Development and explicit inspection | Controller dialect has it (profile `available`) |
| verified | The claimed behaviour matches on a specific build/configuration | Evidence record, level `verified`: reproducible target-specific comparisons incl. negative cases. An offline model alone does not establish native execution. |
| qualified | Automatic machine-ready output within the record's scope | Evidence record, level `qualified`: explicit acceptance of passing evidence. Hardware-dependent claims (e.g. spindle tracking) need separately authorised machine evidence. Unsupported combinations stay outside `scope`. |

A record is a plain JSON dict stored under
`profile.capabilities[cap]["evidence"]` (no signatures): capability, level,
scope, controller_build, profile_digest, code_digest, planner_post_revision,
fixtures, expected_vs_observed, traces, limitations, reviewer, date,
machine_evidence.

**Invalidation.** A record counts only while `profile_digest` (units, G7/G8,
travel, velocity/acceleration, spindle facts of the profile) and
`code_digest` (source of the modules listed for that capability in
`qualification.DEPENDENCIES`) still match. A change to an unrelated module
leaves other capabilities' evidence intact. Copied or imported profiles
start with no evidence.

**Current state (2026-12-17).** No records exist; every capability is
`available` only. G76 stays unqualified (Jacob). Offline checks so far:
Jacob's 64-program / 96-block G76 matrix and this repo's
`tests/post/test_g76_native.py` (OD/ID, 1/2 starts, G7/G8, 0°/29.5°, mm/in,
plus reversed-I and changed-Q negative cases). Native rs274 traces on the
Debian target are still needed before any `verified` record.

**Trace-capture kit (2026-12-17).** `python3 -m convlathe.qualify run` on the
target build traces 104 fixture programs (G76, G81, G83, G73, negative cases
included) through the installed `rs274` and writes `verified` records for
the cycles whose traces match the plan. Checklist and details:
[trace-capture.md](trace-capture.md). It writes no `qualified` records.

