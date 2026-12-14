# Implementation Checklist and Decision Log

Status values: **Verified** (evidence checked into repo), **In progress**, **Pending**, **Blocked**.

## 0. Project Setup (`S01–S07`)

| ID | Unit of work | Status | Evidence |
|---|---|---|---|
| S01 | Linux runner, repo access, container support, disk check | Verified | [.github/workflows/baseline.yml](.github/workflows/baseline.yml) |
| S02 | Run budget, per-run timeout, stop conditions, retry rules | Verified | [docs/policy.md](docs/policy.md) |
| S03 | Private authoring repo, directory layout, MIT license, runnable `main` | Verified | [LICENSE](LICENSE), [README.md](README.md) |
| S04 | Pin runtime (`python:3.13.7-slim-bookworm`), zero third-party deps, provenance | Verified | [docs/policy.md](docs/policy.md), [.github/workflows/baseline.yml](.github/workflows/baseline.yml) |
| S05 | Repo checklist and decision log | Verified | [CHECKLIST.md](CHECKLIST.md) |
| S06 | Short-lived task branches with verification evidence | Verified | Branches `task-a/validation`, `task-b/freeze`, `task-c/freeze` |
| S07 | Immutable task/portfolio tags and re-score vs. fresh-run policy | Verified | [docs/policy.md](docs/policy.md) |

## 1. Task A · Idempotent Consumer (`A01–A11`)

| ID | Unit of work | Status | Evidence |
|---|---|---|---|
| A01–A02 | Event identity, ordering, crash/recovery semantics | Verified | [tasks/reservations/contract.md](tasks/reservations/contract.md) |
| A03–A04 | Candidate prompt and pinned starter repository | Verified | [tasks/reservations/starter/README.md](tasks/reservations/starter/README.md) |
| A05 | Baseline contract failure evidence | Verified | [tasks/reservations/evidence/baseline.json](tasks/reservations/evidence/baseline.json) |
| A06 | Verified reference patch | Verified | [tasks/reservations/reference/task-a-reference.patch](tasks/reservations/reference/task-a-reference.patch) |
| A07–A08 | Deterministic replay grader, per-behavior scores and pass gates | Verified | [tasks/reservations/grader/grade.py](tasks/reservations/grader/grade.py) |
| A09–A11 | Four decoys, alternate publisher, and validation matrix | Verified | [tasks/reservations/evidence/validation.json](tasks/reservations/evidence/validation.json) |

## 2. Runner & First Release (`H01–H09`)

| ID | Unit of work | Status | Evidence |
|---|---|---|---|
| H01 | Audited standalone candidate bundle | Verified | [tasks/reservations/candidate/README.md](tasks/reservations/candidate/README.md) |
| H02–H03 | Agent launch, timeout enforcement, manifest/patch capture | Verified | [runner/adapters.py](runner/adapters.py) (the original single-vendor launcher `runner/local_agent.py` is retired; it remains in tag `task-a-v1.0.0`, from which [runner/reported.py](runner/reported.py) still reads it) |
| H04–H05 | Isolated Linux grading and credential-free re-score command | Verified | [runner/rescore.py](runner/rescore.py), [.github/workflows/replay.yml](.github/workflows/replay.yml) |
| H06 | Pilot log and capture findings | Verified | [tasks/reservations/evidence/pilot.md](tasks/reservations/evidence/pilot.md) |
| H07 | Frozen `task-a-v1.0.0` tag and reported attempt 001 | Verified | [tasks/reservations/evidence/reported/001/manifest.json](tasks/reservations/evidence/reported/001/manifest.json) |
| H08 | Failure walkthrough (early-ack decoy) | Verified | [tasks/reservations/evidence/early-ack-walkthrough.md](tasks/reservations/evidence/early-ack-walkthrough.md) |
| H09 | Reviewer-ready snapshot `portfolio-v0.1.0` | Verified | Tag `portfolio-v0.1.0`, [README.md](README.md) |

## 3. Task C · Flaky Billing Suite (`C01–C06`)

| ID | Unit of work | Status | Evidence |
|---|---|---|---|
| C01 | Six root causes contract | Verified | [tasks/billing/contract.md](tasks/billing/contract.md) |
| C02 | Billing starter and six targeted baseline probes | Verified | [tasks/billing/evidence/baseline.json](tasks/billing/evidence/baseline.json), [tasks/billing/evidence/probe.py](tasks/billing/evidence/probe.py) |
| C03 | Prompt and verified reference patch | Verified | [tasks/billing/starter/TASK.md](tasks/billing/starter/TASK.md), [tasks/billing/reference/reference.patch](tasks/billing/reference/reference.patch) |
| C04 | Per-cause grader, seeded stress, and test mutation detection | Verified | [tasks/billing/grader/grade.py](tasks/billing/grader/grade.py), [tasks/billing/evidence/task-c-reference-grade.json](tasks/billing/evidence/task-c-reference-grade.json) |
| C05 | Four decoys, alternate fixtures, and validation matrix | Verified | [tasks/billing/evidence/c05-validation.json](tasks/billing/evidence/c05-validation.json) |
| C06 | Frozen bundle, offline replay, pilot evidence, `task-c-v1.0.1` | Verified | [tasks/billing/replay.py](tasks/billing/replay.py), [tasks/billing/evidence/c06-pilot/replay.json](tasks/billing/evidence/c06-pilot/replay.json) |

## 4. Task B · Failover Routing (`B01–B06`)

| ID | Unit of work | Status | Evidence |
|---|---|---|---|
| B01 | Service contract, retry rules, metric definitions and worked example | Verified | [tasks/routing/contract.md](tasks/routing/contract.md) |
| B02 | Deterministic simulator, naive baseline, visible scenarios | Verified | [tasks/routing/starter/simulator.py](tasks/routing/starter/simulator.py), [tasks/routing/evidence/baseline.json](tasks/routing/evidence/baseline.json) |
| B03 | Reference policy verified across all scenarios | Verified | [tasks/routing/reference/reference.patch](tasks/routing/reference/reference.patch), [tasks/routing/evidence/task-b-reference-grade.json](tasks/routing/evidence/task-b-reference-grade.json) |
| B04 | Candidate prompt and isolated held-out grader | Verified | [tasks/routing/starter/TASK.md](tasks/routing/starter/TASK.md), [tasks/routing/grader/grade.py](tasks/routing/grader/grade.py) |
| B05 | Four decoys, alternate policy, and validation matrix | Verified | [tasks/routing/evidence/b05-validation.json](tasks/routing/evidence/b05-validation.json) |
| B06 | Frozen bundle, offline replay, 5× stability, live pilot (`gpt-6.2-sol`), `task-b-v1.0.0` | Verified | [tasks/routing/replay.py](tasks/routing/replay.py), [tasks/routing/evidence/b06-stability.json](tasks/routing/evidence/b06-stability.json), [tasks/routing/evidence/b06-pilot/replay.json](tasks/routing/evidence/b06-pilot/replay.json) |

## 5. Full Evaluation Matrix & Publication (`R01–R09`)

| ID | Unit of work | Status | Evidence |
|---|---|---|---|
| R01 | Multi-adapter runner (`codex`, `claude-code`, `gemini-cli`, `fixture`), smoke tests, and adapter comparison | Verified | [runner/adapters.py](runner/adapters.py), [runner/tests/test_adapters.py](runner/tests/test_adapters.py), [docs/adapters.md](docs/adapters.md) |
| R02 | Finalized 3×3×3 run matrix manifest, replacement rules, and earlier-attempt eligibility | Verified | [eval/run_matrix.json](eval/run_matrix.json), [eval/ledger.jsonl](eval/ledger.jsonl) |
| R03 | Executed 27/27 reported attempts (3 models × 3 attempts × 3 tasks) at $0 additional spend | Verified | [eval/ledger.jsonl](eval/ledger.jsonl), `eval/runs/` |
| R04 | Automated offline ledger re-scoring and denominator reconciliation (24/27 passed; pilots excluded) | Verified | [runner/reconcile.py](runner/reconcile.py) |
| R05 | Primary failure labeling of all 3 failed live runs (`gpt-5.6-luna` on Task B intermittent brownout) | Verified | [eval/failure_analysis.md](eval/failure_analysis.md) |
| R06 | Representative failure walkthroughs and testable follow-up experiments | Verified | [docs/technical-report.md](docs/technical-report.md) |
| R07 | Technical report, README with measured 3×3×3 table, and five-minute reviewer walkthrough | Verified | [README.md](README.md), [docs/technical-report.md](docs/technical-report.md), [docs/walkthrough.md](docs/walkthrough.md) |
| R08 | Automated pre-publication audit (history, tags, bundles, secrets, local paths, license) | Verified | [runner/audit_repo.py](runner/audit_repo.py), [.github/workflows/verify-tasks.yml](.github/workflows/verify-tasks.yml) |
| R09 | Public repository (`https://github.com/cvbanns/swe-eval-tasks`) and immutable `portfolio-v1.0.0` release tag | Verified | Tag `portfolio-v1.0.0` (bundles `task-a-v1.0.0`, `task-b-v1.0.0`, `task-c-v1.0.1`, runner `92806d2`) |

## Decision Log

- **2026-11-25:** Kept all three evaluations zero-dependency (Python 3.11+ standard library) to eliminate packaging drift during offline credential-free replays.
- **2026-12-13:** Scrubbed tool/agent attribution from repository commits, tags, and standalone candidate bundles so all authoring commits credit Caleb Olusegun Aregbesola and all candidate bundles use neutral `Task Author <author@example.invalid>`.
- **2026-12-13:** Froze Task B at `task-b-v1.0.0`, verified `B06` live pilot (`gpt-6.2-sol`, `score=1.0`, `88.98 s`), and revised `R03` matrix from 3×5×3 to 3×3×3 (`gpt-6.2-sol`, `gpt-6.2-astra`, `gpt-5.6-luna`) at $0 additional spend. Completed all 27 reported attempts (24/27 passed; 0 timeouts; 0 infrastructure errors).
