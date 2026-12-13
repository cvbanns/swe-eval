# Five-Minute Reviewer Walkthrough (`R07`)

This path lets a reviewer verify all three evaluations from a clean checkout without API keys or provider accounts.

## 1. Inspect the contracts and prompts (1 minute)
- **Task A (Idempotent consumer):** [tasks/reservations/contract.md](../tasks/reservations/contract.md)
- **Task B (Failover routing):** [tasks/routing/starter/TASK.md](../tasks/routing/starter/TASK.md)
- **Task C (Flaky billing suite):** [tasks/billing/starter/TASK.md](../tasks/billing/starter/TASK.md)

## 2. Run offline credential-free replays (2 minutes)
From the repository root (Python 3.11+ and Git; Task A also uses Docker):

```sh
# Task A: replay saved reported submission 001 in an isolated Linux container
python3 runner/rescore.py tasks/reservations/evidence/reported/001/submission.patch

# Task B: replay the reference policy against the frozen standalone candidate bundle
python3 tasks/routing/replay.py tasks/routing/reference/reference.patch

# Task C: replay the C06 pilot capture and verify against tasks/billing/evidence/c06-pilot/replay.json
python3 tasks/billing/replay.py tasks/billing/evidence/c06-pilot
```

## 3. Confirm a realistic shortcut fails for the right reason (1 minute)

```sh
# Task B oscillating breaker fails heldout-intermittent-brownout (p95 = 420 ms, exit 1)
python3 tasks/routing/replay.py tasks/routing/decoys/oscillating-breaker.patch
```

Or read the worked Task A early-ack failure trace in [tasks/reservations/evidence/early-ack-walkthrough.md](../tasks/reservations/evidence/early-ack-walkthrough.md).

## 4. Reconcile the ledger and audit repository hygiene (1 minute)

```sh
# Reconcile reported denominators vs. excluded pilots (re-scores offline)
python3 runner/reconcile.py --verify-offline

# Audit git history, tags, candidate bundles, and tracked files for leaks/attribution
python3 runner/audit_repo.py
```
