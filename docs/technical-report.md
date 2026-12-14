# SWE Eval Tasks · Technical Report

## 1. Benchmark Design Goals

This portfolio evaluates whether software engineering agents can solve multi-constraint reliability problems **without** taking shortcuts that make surface-level tests appear green. Each evaluation enforces four structural properties:

1. **Non-trivial hidden signal:** Every baseline passes its visible starter unit tests (`2/2` on Task A, `4/4` on Task B, `5/5` on Task C) while failing the behavioral grader.
2. **Shortcut resistance (12 targeted decoys):** Four deliberately flawed patches per task verify that the grader catches realistic failure modes (early acknowledgement, memory-only deduplication, excessive retries, oscillating breakers, hardcoded carrier IDs, test-only sorting, widened float tolerances, added sleeps).
3. **Solution flexibility (3 alternate implementations):** Each task includes an independently structured alternate solution that passes 100% of graded checks, verifying that graders evaluate observable behavior rather than one canonical implementation.
4. **Offline credential-free reproducibility:** Every task packages a standalone candidate Git bundle (`Task Author <author@example.invalid>`) and a zero-dependency replay command that reproduces structured JSON scores without provider credentials.

## 2. Grader Validation Summary

| Task | Frozen Tag | Baseline | Reference | Alternate | Decoys Caught | Isolation Boundary |
|---|---|---:|---:|---:|---:|---|
| **Task A** (`reservations`) | `task-a-v1.0.0` | `0.30` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 | Docker `--network none` + external scenarios |
| **Task B** (`routing`) | `task-b-v1.0.0` | `0.11` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 | Trusted external `simulator.py` + held-out carrier pools |
| **Task C** (`billing`) | `task-c-v1.0.1` | fail (0/6 causes) | pass (6/6) | pass (6/6) | 4 / 4 | Fresh working copy + deterministic triggers + 3 mutation checks |

## 3. Measured 3 × 3 × 3 Evaluation Results (`R03` / `R04`)

All **27 reported attempts** (3 models × 3 attempts × 3 tasks) completed within the `900 s` wall-clock cap with **0 timeouts** and **0 infrastructure errors**, reconciled offline via `python3 runner/reconcile.py --verify-offline`. Pilots (`task-a` 2 pre-freeze pilots, `task-b-pilot-b06`, `task-c-pilot-c06`) are excluded from reported denominators.

| Task | Configuration | Passed / Attempts | Mean Score | Mean Elapsed | Notes |
|---|---|---:|---:|---:|---|
| Task A | `gpt-6.2-sol` | **3 / 3** | `1.0000` | 58.2 s | Includes `reported/001` verified in isolated Linux CI |
| Task A | `gpt-6.2-astra` | **3 / 3** | `1.0000` | 51.3 s | Fastest mean runtime on Task A |
| Task A | `gpt-5.6-luna` | **3 / 3** | `1.0000` | 111.7 s | ~2× slower than `gpt-6.2-*`, 100% pass |
| Task B | `gpt-6.2-sol` | **3 / 3** | `1.0000` | 70.0 s | Consistent pass across all 9 scenarios |
| Task B | `gpt-6.2-astra` | **3 / 3** | `1.0000` | 165.1 s | 33.7 s, 35.2 s, and one 426.4 s tail run |
| Task B | `gpt-5.6-luna` | **0 / 3** | `0.8889` | 143.3 s | All 3 failed `heldout-intermittent-brownout` (`p95_latency_ms`) |
| Task C | `gpt-6.2-sol` | **3 / 3** | `1.0000` | 65.9 s | All 6 root causes, 3 stress seeds, 3 mutation checks passed |
| Task C | `gpt-6.2-astra` | **3 / 3** | `1.0000` | 66.3 s | All 6 root causes, 3 stress seeds, 3 mutation checks passed |
| Task C | `gpt-5.6-luna` | **3 / 3** | `1.0000` | 73.8 s | All 6 root causes, 3 stress seeds, 3 mutation checks passed |

**Scope and interpretation boundaries:**
- Sample size is 3 attempts per cell (revised from 5 per cell to fit the `$0` additional-spend cap).
- All three models ran under the same Windows CLI harness (`codex-cli 0.174.0-alpha.17`, `-c approval_policy="never"`, `--sandbox danger-full-access`), holding the agent harness constant while varying the model. The Windows runner disables the CLI's own OS sandbox because its `workspace-write` mode runs child shells under a separate Windows SID that blocked patch capture (`runner/adapters.py`); the agent was confined only by the fresh temporary checkout and the 900 s wall-clock cap, so these results are not comparable with `workspace-write` runs on Linux/macOS without re-running. Differences across *other* CLI harnesses (`claude-code`, `gemini-cli`) have not yet been measured.

## 4. Empirical Failure Analysis (`R05`) & Decoy Walkthroughs (`R06`)

All 3 real failures occurred on **Task B** under `gpt-5.6-luna` (full table and replay commands in [eval/failure_analysis.md](../eval/failure_analysis.md)):

1. **Undamped live recovery without probes (`task-b-codex-gpt-5.6-luna-001`):** Passed all 3 visible scenarios and 5/6 held-out scenarios, but never called `pool.probe()`. Once `cooldown_until` elapsed it sent live traffic straight back to `pop-nord` and reset `failure_streak = 0` on a single `ok=True` response, producing `p95_latency_ms = 420 ms` (limit `95 ms`) on `heldout-intermittent-brownout`.
2. **Single-probe circuit close & backoff reset (`task-b-codex-gpt-5.6-luna-002`, `-003`):** Both attempts used `pool.probe()`, but immediately closed the circuit and reset failure/backoff counters after a **single** successful probe. Under the cyclic `(False, False, True)` intermittent brownout, repeated reopen-and-trip cycles produced `p95_latency_ms = 120 ms` (`85 ms` probe + `35 ms` backup send > `95 ms` limit).
3. **Decoy walkthroughs (Tasks A & C):** Because all 9 Task A and 9 Task C reported attempts passed, worked failure paths for Tasks A and C remain grounded in labeled decoys:
   - Task A `early-ack.patch` ([walkthrough](../tasks/reservations/evidence/early-ack-walkthrough.md)): passes 7/8 scenarios (`0.80`), fails `ack-crash` (`recovery`).
   - Task C `retries.patch` & `widened-tolerance.patch`: fail `timing` and `money` + `penny` mutation detection respectively.

## 5. Follow-Up Experiments (`R06`)

1. **Confirmed hypothesis — Held-out intermittent-brownout generalization (Task B):**
   - *Result observed:* `gpt-5.6-luna` passed 3/3 visible scenarios on every run while failing `heldout-intermittent-brownout` 3/3 times — directly confirming that visible hard-outage/recovery scenarios alone do not surface undamped single-probe oscillation.
   - *Next testable experiment:* Compare pass rate when `TASK.md` adds an explicit intermittent-brownout unit-test requirement vs. the current specification, and evaluate whether `claude-code` / `gemini-cli` harnesses exhibit the same failure mode.
2. **Difficulty calibration on Tasks A and C:**
   - *Observation:* All 3 models achieved `9/9` on Task A and `9/9` on Task C (with runtime separating `gpt-5.6-luna` on Task A: `111.7 s` vs. `51.3–58.2 s`).
   - *Next testable experiment:* Evaluate whether adding a stricter Task A concurrent-worker crash scenario or Task C multi-currency / leap-second boundary case creates a `v2.0.0` difficulty tier that separates `gpt-6.2-sol` and `gpt-6.2-astra` without sacrificing determinism.
