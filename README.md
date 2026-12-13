# SWE Eval Tasks

An independently authored portfolio of three long-horizon software engineering evaluations, each with a pinned standalone candidate repository, a deterministic behavioral grader, decoy and alternate-solution validation matrices, and credential-free offline replay.

## Evaluation Portfolio

| Task | Domain | Frozen Tag | Baseline | Reference | Alternate | Decoys Caught | Replay Status |
|---|---|---|---:|---:|---:|---:|---|
| **Task A** (`tasks/reservations`) | Idempotent event consumer & crash recovery | `task-a-v1.0.0` (`32a1e4e`) | `0.30` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 | 1/1 reported attempt passed ([CI run](https://github.com/cvbanns/swe-eval-tasks/actions/runs/49059052563)) |
| **Task B** (`tasks/routing`) | Multi-carrier failover routing & damping | `task-b-v1.0.0` (`9a58816`) | `0.11` (fail) | `1.00` (pass) | `1.00` (pass) | 4 / 4 | 5× identical reference offline replay; live pilot pending |
| **Task C** (`tasks/billing`) | Flaky billing suite & test-mutation grading | `task-c-v1.0.1` (`8f70881`) | fail | pass | pass | 4 / 4 | 1/1 pilot offline replay matched `replay.json` |

> **Scope note:** Current agent evidence covers 1 reported attempt on Task A (`gpt-6.2-sol`, 67.781 s, 2 pilots excluded) and 1 pilot on Task C. Multi-agent benchmark runs (`R01–R09`) are tracked in [CHECKLIST.md](CHECKLIST.md).

## Credential-Free Offline Replay

All commands run from the repository root with Python 3.11+ and Git (Task A isolated replay also uses Docker with `python:3.13.7-slim-bookworm`):

```sh
# Task A — isolated Linux container replay of reported attempt 001
python3 runner/rescore.py tasks/reservations/evidence/reported/001/submission.patch

# Task B — offline replay of the reference (or any candidate patch / capture dir)
python3 tasks/routing/replay.py tasks/routing/reference/reference.patch

# Task C — offline replay of the C06 pilot capture
python3 tasks/billing/replay.py tasks/billing/evidence/c06-pilot
```

## Inspect Contracts, Walkthroughs, and Policies

- **Technical report & five-minute walkthrough:** [docs/technical-report.md](docs/technical-report.md) · [docs/walkthrough.md](docs/walkthrough.md)
- **Adapters & run matrix:** [docs/adapters.md](docs/adapters.md) · [eval/run_matrix.json](eval/run_matrix.json) · [runner/reconcile.py](runner/reconcile.py)
- **Progress & decisions:** [CHECKLIST.md](CHECKLIST.md)
- **Budget, environment & versioning policy:** [docs/policy.md](docs/policy.md)
- **Pre-publication audit:** [runner/audit_repo.py](runner/audit_repo.py)
- **Contracts:** [Task A](tasks/reservations/contract.md) · [Task B](tasks/routing/contract.md) · [Task C](tasks/billing/contract.md)
- **Failure walkthrough:** [Task A early-acknowledgement decoy walkthrough](tasks/reservations/evidence/early-ack-walkthrough.md)
- **Validation matrices:** [Task A](tasks/reservations/evidence/validation.json) · [Task B](tasks/routing/evidence/b05-validation.json) · [Task C](tasks/billing/evidence/c05-validation.json)
- **License:** [MIT](LICENSE)

## Start a Fresh Attempt (Task A)

With a supported CLI signed in to the chosen account, Python 3.11+, and the `task-a-v1.0.0` tag available:

```sh
python3 runner/reported.py path/to/new-attempt-directory
```

Keep raw session traces, credentials, and transcripts private until publication review (`R08`).
