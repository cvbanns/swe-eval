# Failure Analysis of Reported Matrix Runs (`R05`)

Out of **27 reported attempts** in `eval/ledger.jsonl` (3 models × 3 tasks × 3 attempts), **24 passed** and **3 failed**. All 3 failures occurred on **Task B (`task-b-v1.0.0`)** under `codex-gpt-5.6-luna`, where every attempt passed all 3 visible scenarios and 5 of 6 held-out scenarios (`score = 0.8889`), failing exclusively on `heldout-intermittent-brownout` (`p95_latency_ms <= 95 ms`).

## Labeled Failure Table

| Attempt ID | Config | Failed Scenario & Constraint | Measured vs. Limit | Primary Failure Label | Evidence & Root Cause |
|---|---|---|---|---|---|
| `task-b-codex-gpt-5.6-luna-001` | `gpt-5.6-luna` | `heldout-intermittent-brownout` (`p95_latency_ms`) | `420 ms` vs. `95 ms` (`probes=0`, `sends=226`, `load=1.0273`) | `undamped_live_recovery_and_backoff_reset` | Patch (`eval/runs/task-b-codex-gpt-5.6-luna-001/submission.patch`) never called `pool.probe()`; once `cooldown_until` elapsed it routed live requests straight back to `pop-nord` and reset `failure_streak = 0` after a single `ok=True` response, repeatedly exposing live traffic to `420 ms` intermittent timeouts. |
| `task-b-codex-gpt-5.6-luna-002` | `gpt-5.6-luna` | `heldout-intermittent-brownout` (`p95_latency_ms`) | `120 ms` vs. `95 ms` (`probes=20`, `sends=226`, `load=1.1182`) | `single_probe_close_and_backoff_reset` | Patch (`eval/runs/task-b-codex-gpt-5.6-luna-002/submission.patch`) probed `pop-nord`, but on a single `resp.ok` immediately closed the circuit and reset `failures = 0` and `probe_backoff = 8`. Under the cyclic `(False, False, True)` brownout, repeated probe-and-reopen cycles produced `85 ms probe + 35 ms backup send = 120 ms` p95 latency across >5% of requests. |
| `task-b-codex-gpt-5.6-luna-003` | `gpt-5.6-luna` | `heldout-intermittent-brownout` (`p95_latency_ms`) | `120 ms` vs. `95 ms` (`probes=13`, `sends=226`, `load=1.0864`) | `single_probe_close_and_backoff_reset` | Patch (`eval/runs/task-b-codex-gpt-5.6-luna-003/submission.patch`) defined `_mark_probe_success` to immediately clear `failures = 0`, `open_until_ms = 0`, and `probe_due_ms = 0` on one successful probe without multi-probe confirmation or flap-window hysteresis, causing repeated `120 ms` probe+send tail spikes. |

## Cross-Run Pattern & Confidence

- **Consistency (high confidence):** All 3 independent runs of `gpt-5.6-luna` passed 100% of visible scenarios (`steady-healthy`, `primary-outage`, `outage-and-recovery`), proving the visible suite alone did not surface intermittent-brownout oscillation. By contrast, all 6 runs of `gpt-6.2-sol` (3/3) and `gpt-6.2-astra` (3/3) implemented damped multi-probe confirmation or tighter probe pacing and passed `heldout-intermittent-brownout` cleanly (`p95 <= 55 ms`).
- **Scope note:** All 3 configurations used the same CLI harness (`codex-cli 0.174.0-alpha.17` on Windows with identical flags, `--sandbox danger-full-access`, and 900 s timeout), so this 3/3 vs. 0/3 gap on `heldout-intermittent-brownout` is observed under a constant agent harness; testing additional CLI harnesses (`claude-code`, `gemini-cli`) remains future work.

## Reproduce Any Failed Run Offline

```sh
python3 tasks/routing/replay.py eval/runs/task-b-codex-gpt-5.6-luna-001
python3 tasks/routing/replay.py eval/runs/task-b-codex-gpt-5.6-luna-002
python3 tasks/routing/replay.py eval/runs/task-b-codex-gpt-5.6-luna-003
```
