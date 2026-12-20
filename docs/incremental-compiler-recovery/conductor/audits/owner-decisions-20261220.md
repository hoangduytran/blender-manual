# Owner decisions recorded 2026-12-20 (23:22–23:31 UTC)

Copy of the §Q addenda in tests/project_files/CONDUCTOR-RESUME-PROGRAM.md (owner's text verbatim for Q1–Q6 and 23:25).

### Owner addendum 2026-12-20 23:22 UTC: CP8 / M11 decisions Q1–Q6 (thread cmsg_01RX7f8DFeCHhStPSMragkTbEV975hZ2YxYU9vEY7TCTrU, Hoang's text verbatim)

Owner decisions — CP8 / M11 — 20 December 2026
Q1 — M7 logging latency: approve option 1
Adopt the outside-load measurement rule and complete LG-1.
The previous total-load rule was unsuitable because it counted legitimate benchmark processing as interference.
Conditions:

* Exclude the complete soak process tree, including renderer, compiler, Git and search subprocesses, from external-interference accounting.
* Freeze the sampling method, timed window, CPU threshold, runnable-process threshold, invalidation rule and statistical decision rule before the new counted runs.
* Define precisely how non-soak CPU exceeding 100% or more than three runnable processes invalidates a run, including sampling frequency and treatment of transient spikes.
* Preserve the counterbalanced paired comparisons, positive control, minimum valid-pair counts and previously agreed material-regression threshold.
* Do not retrospectively accept old runs unless sufficient contemporaneous process-tree evidence exists.
* Keep all original evidence and verdicts.
* Give M7 an exclusive measurement window. Do not interleave regression suites or other benchmarks between its measured rows.
* Do not modify macOS system services.

Avoid another prolonged period of waiting without useful progress. Report a genuine blocker promptly.
The native C3 latency remains a separate S4 performance issue. Do not interpret LG-1 acceptance as satisfying the native latency target.
Q2 — Unmanaged LiveHTML configuration: approve option 1
An explicitly enabled environment-Git switch outside managed mode must produce an actionable configuration error, exit code 2, identifying BF_MANAGED_BUILD=1 as the required setting.
Provide accurate per-switch diagnostics for the remaining options.
Do not silently ignore explicitly requested persistence.
Validate the configuration before creating resources, acquiring unnecessary locks or modifying build state.
Q3 — Architecture principle 6: approve revised wording
Amend the relevant private architecture rule to read:
"Cross-module dependencies must reflect clear responsibility and ownership. A helper used across modules should expose an intentional interface where appropriate, unless the owner has accepted it as a documented private exception in PRIVATE_BASELINE_DECIDED. Renaming a private symbol solely to satisfy an architectural checker is not consolidation."
Only this directly relevant private rule amendment is authorized. Keep .cursor private and git-ignored. Do not change unrelated rules or permissions.
Q4 — Acceptance criteria changes
Conditionally approve all seven corrections, subject to the following safeguards.

* C1: the native allow-list must describe legitimate documented native behaviour, not conceal unexpected fallback.
* C2: verify G1 through actual store commits, reachability, source identity and recovery.
* C4: prepared revisions count only where completed, durable and recoverable work is independently established.
* C6: G2 must be established through authoritative persistence evidence, not log signatures alone.
* C7: approve the M4p criterion appropriate to a non-partitioned workload.
* C9: re-anchoring must preserve original historical pins and exact recoverability.
* C11: require durable acknowledgement, the correct published ref and exact acknowledged snapshot tree identity. A stale commit cannot pass.

For every changed criterion:

1. Preserve the original criterion, evidence and verdict.
2. Record the reason, design citation and revised criterion.
3. Freeze the revised criterion and judge before further qualification.
4. Demonstrate with negative controls that a genuine defect still fails.
5. Obtain independent auditor acceptance.
6. Run a fresh targeted confirmation where existing evidence cannot independently establish the revised requirement.

No actual correctness, durability, recovery or security requirement may be weakened.
A vacuous check, missing witness or unexercised fault condition remains NOT TESTED, never PASS.
Q5 — Managed-root exclusivity: approved
Approve the three reported behaviour changes.
Managed serve retains root ownership while running, including when orphaned. Competing managed writers and search-index operations must be refused with actionable diagnostics.
Qualify normal shutdown, orphaned processes, SIGINT, SIGTERM, SIGKILL, failed startup, stale-lock recovery and concurrent attempts.
Do not automatically terminate another session. Release ownership when the last legitimate holder exits.
Q6 — Deferred owner-only items
MIHR-NAMING:

* Defer cosmetic naming changes.
* Do not rename repository paths, refs, persisted formats, classes or modules merely for diagnostic consistency.
* Correct misleading diagnostic wording later through the maintenance ledger.

Native LiveHTML + Git-on:

* Retain the qualified functionality.
* Do not introduce a prohibition.
* Document its persistence semantics and differences from authoritative MIHR.

Completion discipline
Record these decisions in §Q and continue autonomously.
Finish M7 and M11, close CP8, and proceed directly to CP6 Find JSON.
The scope freeze remains in force. Maintenance work must not delay project completion.
No Full Manual execution, production cutover, integration into main, historical pin deletion or unrelated architectural expansion is authorized.

Conductor note: the auditor's enforcement plan (`audits/owner-decisions-2321-q4-enforcement.md`, relayed 23:22) labels M7 as "option 2 folded in"; Hoang's text says option 1 = outside-load rule. Same content (outside-load rule with frozen sampling/thresholds); Hoang's wording governs.
### Owner addendum 2026-12-20 23:24 UTC: credit conservation and usable build server (thread cmsg_01RX7f8DFeCHhStPSMragkTbRqb8QCUR1fuo1H1gyzfQob; summary, Hoang's full text in the thread)

Priority change: 85% of credit used; conserve the remaining 15%. Suspend non-blocking maintenance agents and discretionary refactoring; stop unnecessary investigations, repeated reviews and long reports; reuse valid evidence; complete only work essential for safe, reliable build-server operation (correctness, source preservation, HTML generation, shared resources, shutdown, recovery). Do not wait for quiet-machine measurements; record M7 as outstanding. Do not weaken correctness or durability. Deliverable: the latest independently reviewed stable commit for the daily translation workflow, plus concise instructions (start, en+vi HTML, MIHR and Git persistence, environment variables, safe stop/restart, interrupted-build recovery, known limitations, rollback to conventional Sphinx). If CP8 cannot close, deliver a safe interim checkpoint; defer CP6 Find JSON and non-essential qualification; preserve designs, evidence and resume instructions. No Full Manual build or production service activation without explicit approval.

Conductor actions (23:25): cp8-m11 told to stop its F3 runner and write RESUME-M11.md; cp8-review-lane asked for a minimal F2s r3 verdict; lane agents already finished; M7 not restarted (outstanding, LG-1 not passed); instructions in docs/incremental-compiler-recovery/conductor/OPERATIONS-INTERIM.md.

Owner 23:25 (cmsg_01RX7f8DFeCHhStPSMragkTbEYwtkApf9jWSR1sPvcEN1E, verbatim): "I would postpone Find JSON if necessary. The existing Find implementation remains available, and its replacement is not essential for you to resume translation and HTML generation." → CP6 Find JSON postponed.

Owner 23:31: running the daily server via ~/bin/bman (liveall en,vi, MIHR + authoritative Git, build-managed) from $BLENDER_DOC_EN at b0ae8f1e3. Conductor must not fast-forward or otherwise change that checkout while it runs; push F2/F1 from worktrees with an explicit refspec.
