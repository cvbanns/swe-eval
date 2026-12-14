# SWE Eval Tasks

An independently authored portfolio of three long-horizon software engineering evaluations, each with a pinned standalone candidate repository, a deterministic behavioral grader, decoy and alternate-solution validation matrices, and credential-free offline replay.

## Measured Evaluation Results (3 × 3 × 3 Matrix)

Executed across **27 reported attempts** (3 models × 3 attempts × 3 tasks; 0 timeouts, 0 infrastructure errors; pilots excluded from denominators) under a shared CLI harness (`900 s` wall-clock timeout, `$0` additional spend):

| Configuration | Task A (`task-a-v1.0.0`) | Task B (`task-b-v1.0.0`) | Task C (`task-c-v1.0.1`) | Overall Pass | Mean Elapsed |
|---|---:|---:|---:|---:|---:|
| `gpt-6.2-sol` | **3 / 3** (`1.00`, 58.2 s) | **3 / 3** (`1.00`, 70.0 s) | **3 / 3** (`1.00`, 65.9 s) | **9 / 9** (100%) | 64.7 s |
| `gpt-6.2-astra` | **3 / 3** (`1.00`, 51.3 s) | **3 / 3** (`1.00`, 165.1 s) | **3 / 3** (`1.00`, 66.3 s) | **9 / 9** (100%) | 94.2 s |
| `gpt-5.6-luna` | **3 / 3** (`1.00`, 111.7 s) | **0 / 3** (`0.89`, 143.3 s) | **3 / 3** (`1.00`, 73.8 s) | **6 / 9** (66.7%) | 109.6 s |

- **Key empirical finding:** On Task B (`tasks/routing`), all three `gpt-5.6-luna` attempts passed all 3 visible scenarios and 5/6 held-out scenarios, but consistently failed `heldout-intermittent-brownout` (`p95_latency_ms = 120–420 ms` vs. `95 ms` limit) due to resetting backoff or closing circuits after a single successful probe/response without multi-probe confirmation. See [eval/failure_analysis.md](eval/failure_analysis.md).
- **Scope note:** Revised from 3×5×3 (45 attempts) to 3×3×3 (27 attempts) per [docs/policy.md](docs/policy.md). All three configurations ran under the same CLI harness on Windows, where the runner passes `--sandbox danger-full-access` instead of the `workspace-write` mode used on Linux/macOS (see [docs/adapters.md](docs/adapters.md)); cross-harness comparisons (`claude-code`, `gemini-cli`) remain future work. Pilots (2 on Task A, 1 on Task B, 1 on Task C) are excluded from reported denominators.

## Grader Validation Portfolio

| Task | Domain | Frozen Tag | Baseline | Reference | Alternate | Decoys Caught |
|---|---|---|---:|---:|---:|---:|
| **Task A** (`tasks/reservations`) | Idempotent event consumer & crash recovery | `task-a-v1.0.0` (`32a1e4e`) | `0.30` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 |
| **Task B** (`tasks/routing`) | Multi-carrier failover routing & damping | `task-b-v1.0.0` (`9a58816`) | `0.11` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 |
| **Task C** (`tasks/billing`) | Flaky billing suite & test-mutation grading | `task-c-v1.0.1` (`8f70881`) | fail | pass | pass | 4 / 4 |

## Credential-Free Offline Replay

All commands run from the repository root with Python 3.11+ and Git (Task A isolated replay also uses Docker with `python:3.13.7-slim-bookworm`):

```sh
# Task A — isolated Linux container replay of reported attempt 001
python3 runner/rescore.py tasks/reservations/evidence/reported/001/submission.patch

# Task B — offline replay of a failed live run (p95 = 120 ms on heldout-intermittent-brownout)
python3 tasks/routing/replay.py eval/runs/task-b-codex-gpt-5.6-luna-002

# Task C — offline replay of a reported Task C run
python3 tasks/billing/replay.py eval/runs/task-c-codex-gpt-6.2-sol-001

# Reconcile all 27 reported attempts and excluded pilots offline
python3 runner/reconcile.py --verify-offline
```

## Inspect Reports, Walkthroughs, and Policies

- **Technical report & five-minute walkthrough:** [docs/technical-report.md](docs/technical-report.md) · [docs/walkthrough.md](docs/walkthrough.md)
- **Failure analysis (`R05`):** [eval/failure_analysis.md](eval/failure_analysis.md)
- **Evaluate any agent (submission protocol):** [docs/submission-protocol.md](docs/submission-protocol.md) · [runner/capture_patch.py](runner/capture_patch.py)
- **Adapters & run matrix:** [docs/adapters.md](docs/adapters.md) · [eval/run_matrix.json](eval/run_matrix.json) · [eval/ledger.jsonl](eval/ledger.jsonl)
- **Same confinement on every host, any model:** [runner/container/Dockerfile](runner/container/Dockerfile) (agent container) · [runner/adapter-specs/mini-swe-agent.json](runner/adapter-specs/mini-swe-agent.json) (open-source, model-agnostic agent)
- **Run SWE-agent, OpenHands or any SWE-bench harness on the tasks:** [docs/swebench-export.md](docs/swebench-export.md) · [runner/export_swebench.py](runner/export_swebench.py)
- **Progress & decisions:** [CHECKLIST.md](CHECKLIST.md)
- **Budget, environment & versioning policy:** [docs/policy.md](docs/policy.md)
- **Pre-publication audit:** [runner/audit_repo.py](runner/audit_repo.py)
- **Contracts:** [Task A](tasks/reservations/contract.md) · [Task B](tasks/routing/contract.md) · [Task C](tasks/billing/contract.md)
- **Validation matrices:** [Task A](tasks/reservations/evidence/validation.json) · [Task B](tasks/routing/evidence/b05-validation.json) · [Task C](tasks/billing/evidence/c05-validation.json)
- **License:** [MIT](LICENSE)
