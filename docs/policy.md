# Repository Policy · Budgets, Environment, and Versioning

## 1. Runtime, Container Base, and Provenance (`S04`)

- **Language runtime:** Python 3.11+ (CI pinned to `python:3.13.7-slim-bookworm` on `ubuntu-24.04`).
- **Third-party Python dependencies:** None. All three tasks (`tasks/reservations`, `tasks/routing`, `tasks/billing`), their graders, and offline replay scripts use only the Python standard library and Git.
- **Provenance:** All tasks, starters, simulators, graders, reference solutions, decoys, and alternate implementations in this repository were authored independently from scratch under the MIT License ([LICENSE](../LICENSE)).

## 2. Run Budget, Limits, and Stop Conditions (`S02`)

- **Target full matrix:** 3 agent configurations × 3 reported attempts × 3 tasks = 27 reported attempts (`target_attempts_per_cell = 3` in `eval/run_matrix.json`). The original plan of 3 × 5 × 3 = 45 was revised before the batch ran, to stay at $0 additional spend; see the README scope note. Pilot attempts are tracked separately and excluded from reported denominators.
- **Per-run wall-clock timeout:** 900 seconds (`timeout_seconds = 900`), enforced by OS process-group / Windows job termination in `runner/adapters.py` (`run_agent`); in container mode the runner also removes the container.
- **Spend and quota controls:**
  - Before starting a paid or quota-limited batch, confirm the per-batch cap and eligible model identifier.
  - Stop a batch immediately on authentication expiry, usage-limit exhaustion, or two consecutive infrastructure errors.
- **Infrastructure retry accounting:**
  - Infrastructure failures (container setup error, network outage, provider quota/5xx before agent completion) are recorded in the ledger separately from behavioral failures (`status = "infrastructure_error"`).
  - Any billed tokens from aborted or replaced infrastructure runs count toward total spend and are disclosed alongside replacement attempts.

## 3. Immutable Tag and Versioning Policy (`S07`)

Each evaluation is frozen under an immutable semantic tag before reported attempts are run:

- Task A (Equipment reservations): `task-a-v1.0.0` (`32a1e4ec1ea6a339f68dcff4bced595ddb8b52cf`)
- Task B (Failover routing): `task-b-v1.0.0` (`9a5881646895e3ec9a777c31fc0a95f7faaaffa8`)
- Task C (Billing report flaky suite): `task-c-v1.0.1` (`8f7088101d22f4ea3844cfba533939d4c46ce489`)
  - `task-c-v1.0.2` (`50e0d19e63987f2ffac457d4a98e2873c0556581`): replay-packaging patch tag, `tasks/billing/replay.py` also accepts a bare patch file. Prompt, starter, visible tests and grading semantics are unchanged; the 27 reported attempts remain scored under `task-c-v1.0.1` and re-score identically under `task-c-v1.0.2`.
- Portfolio release: `portfolio-v1.0.0` (bundles all three frozen task tags, runner revision `92806d2354d3e0f210bb5989c4313b0ea24340a5`, 27 reported runs, and failure analysis)

**When to bump version and when to re-score vs. re-run:**

| Change | Version action | Existing submissions |
|---|---|---|
| Bug fix in offline replay packaging or line-ending preservation that does not alter candidate prompt, starter code, or grading semantics | Patch tag (e.g. `v1.0.0` → `v1.0.1`) | Existing saved patches remain valid and can be re-scored; record both original and re-scored grader tags. |
| Added/tightened grader cases or changed scoring rules with unchanged candidate starter and prompt | Minor tag (e.g. `v1.0.x` → `v1.1.0`) | Keep original score records intact; label re-scored outputs explicitly with the revised grader version. |
| Any change to candidate prompt (`TASK.md`), starter code, visible tests, or public interfaces | Major tag (e.g. `v1.x.x` → `v2.0.0`) | Do not mix old attempts into new denominators; run fresh agent attempts against the new pinned starter commit. |
