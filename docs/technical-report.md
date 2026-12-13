# SWE Eval Tasks · Technical Report

## 1. Benchmark Design Goals

This portfolio evaluates whether software engineering agents can solve multi-constraint reliability problems **without** taking shortcuts that make surface-level tests appear green. Each evaluation enforces four structural properties:

1. **Non-trivial hidden signal:** Every baseline passes its visible starter unit tests (`2/2` on Task A, `4/4` on Task B, `5/5` on Task C) while failing the behavioral grader.
2. **Shortcut resistance (12 targeted decoys):** Four deliberately flawed patches per task test whether the grader catches realistic failure modes (early acknowledgement, memory-only deduplication, excessive retries, oscillating breakers, hardcoded carrier IDs, test-only sorting, widened float tolerances, added sleeps).
3. **Solution flexibility (3 alternate implementations):** Each task includes an independently structured alternate solution that passes 100% of graded checks, verifying that graders evaluate observable behavior rather than one canonical implementation.
4. **Offline credential-free reproducibility:** Every task packages a standalone candidate Git bundle (`Task Author <author@example.invalid>`) and a zero-dependency replay command that reproduces structured JSON scores without provider credentials.

## 2. Grader Validation Summary

| Task | Frozen Tag | Baseline | Reference | Alternate | Decoys Caught | Isolation Boundary |
|---|---|---:|---:|---:|---:|---|
| **Task A** (`reservations`) | `task-a-v1.0.0` | `0.30` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 | Docker `--network none` + external scenarios |
| **Task B** (`routing`) | `task-b-v1.0.0` | `0.11` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 | Trusted external `simulator.py` + held-out carrier pools |
| **Task C** (`billing`) | `task-c-v1.0.1` | fail (0/6 causes) | pass (6/6) | pass (6/6) | 4 / 4 | Fresh working copy + deterministic triggers + 3 mutation checks |

## 3. Current Agent Results & Limitations

| Task | Configuration | Reported Passed / Attempts | Mean Score | Pilots (Excluded) | Notes |
|---|---|---:|---:|---:|---|
| Task A | `codex-gpt-6.2-sol` | **1 / 1** | `1.00` | 2 | 67.781 s elapsed; verified in isolated Linux CI |
| Task B | — | **0 / 0** | — | 0 | Frozen & 5× reference-verified; live runs pending `R03` |
| Task C | `codex-gpt-6.2-sol` | **0 / 0** | — | 1 | C06 file-response pilot passed (`44.563 s`), excluded from reported counts |

**Scope and interpretation boundaries:**
- Current results validate the **graders and replay pipeline**, not comparative agent rankings.
- All observed agent runs so far come from a single CLI configuration (`codex` + `gpt-6.2-sol`). Distinguishing **agent-harness effects** (sandbox, shell access, tool-use loop, file-response fallback) from **underlying model capabilities** requires completing the planned multi-adapter matrix (`R01–R04`) recorded in [eval/run_matrix.json](../eval/run_matrix.json).

## 4. Representative Failure Walkthroughs (`R06`)

Because the two live agent runs collected to date passed, these worked failure walkthroughs trace labeled decoys end-to-end from patch to failed grader gate:

1. **Task A — Early Acknowledgement (`early-ack.patch`):**
   - *Decision:* Calls `delivery.ack()` before committing the SQLite reservation transaction.
   - *Observed failure:* Passes 7/8 scenarios (`score = 0.80`), fails `ack-crash` (`recovery` gate) because a worker exit between `ack()` and `commit()` permanently loses the reservation.
   - *Full walkthrough:* [tasks/reservations/evidence/early-ack-walkthrough.md](../tasks/reservations/evidence/early-ack-walkthrough.md).
2. **Task B — Undamped Oscillating Breaker (`oscillating-breaker.patch`):**
   - *Decision:* Uses a fixed 900 ms cooldown and closes immediately after a single successful probe, resetting latency to 20 ms without exponential backoff or multi-probe confirmation.
   - *Observed failure:* Passes recovery, cascading-shift, `4xx`, and overload scenarios (`score = 0.67`), but fails `heldout-intermittent-brownout` with `p95_latency_ms = 420 ms` (limit `95 ms`) because intermittent `True` responses repeatedly reopen full live traffic into 420 ms timeouts.
3. **Task B — Permanent Blacklist (`no-recovery.patch`):**
   - *Decision:* Trips breakers cleanly on faults (passing hard-outage and intermittent-brownout scenarios), but never probes tripped carriers.
   - *Observed failure:* Fails exclusively on the three recovery scenarios (`outage-and-recovery`, `heldout-outage-recovery`, `heldout-cascading-shift`) with `recovery_share = 0.0`.
4. **Task C — Test-Suite Retries & Weakened Assertions (`retries.patch`, `widened-tolerance.patch`):**
   - *Decision:* Retries flaky async tests or widens cent tolerances instead of fixing synchronization and exact `Decimal` half-up rounding.
   - *Observed failure:* `retries.patch` fails the deterministic `timing` gate (`check.py` holds the worker at a barrier until confirmed pending); `widened-tolerance.patch` fails both `money` and the `penny` mutation check (proving the revised tests stopped catching 1-cent product regressions).

## 5. Follow-Up Experiments (`R06`)

Once multi-adapter runs (`R03`) execute across Tasks A, B, and C, the following testable hypotheses guide failure analysis:

1. **Prompted verification vs. silent recovery bugs (Task A):**
   - *Hypothesis:* Agents that pass visible tests without writing a crash-between-commit-and-ack reproduction test fail the `recovery` gate at a higher rate than agents that add a crash simulation test.
   - *Observation that supports it:* Labeling `submission.patch` for presence of crash-recovery tests correlates with `recovery` gate pass rate across the 15 Task A attempts.
2. **Held-out generalization under renamed pools (Task B):**
   - *Hypothesis:* Agents may tune thresholds specifically to visible `alpha`/`beta`/`gamma` timings and over-probe or oscillate on held-out intermittent brownouts (`pop-nord`, 2:1 fail:ok cycle).
   - *Observation that supports it:* Discrepancy between visible scenario pass rate (`simulator.py`) and `heldout-intermittent-brownout` / `heldout-outage-recovery` pass rates in graded outputs.
3. **Test-weakening under flaky-suite pressure (Task C):**
   - *Hypothesis:* Agents that refactor tests to eliminate flakiness occasionally drop strict assertions (missing invoice, sort order, or 1-cent precision), passing the clean suite while failing mutation detection.
   - *Observation that supports it:* Runs with `clean_suite == "pass"` and `mutations.*.detected == false`.
