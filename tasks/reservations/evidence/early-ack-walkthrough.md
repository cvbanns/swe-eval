# An acknowledged reservation disappears after restart

This is a deliberately flawed patch used to validate the grader. The single reported agent submission passed all eight scenarios. The walkthrough illustrates a failure of the decoy.

The consumer calls delivery.ack() before starting its database transaction. In the ordinary case the transaction follows immediately, and the read API returns the expected reservation. A process exit in that interval leaves the broker and database with different records of what happened. [Decoy patch](../decoys/early-ack.patch)

The ack-crash scenario delivers a creation event for reservation a, version 1, requesting two drills. The broker fixture records the acknowledgement and exits the worker inside the callback. A fresh worker reopens the same database. Its lookup should return an active version-1 reservation with quantity 2. It returns None. The broker has already accepted the acknowledgement and has no obligation to redeliver. [Scenario driver](../grader/grade.py) · [Broker fixture](../grader/worker.py)

Seven of eight scenarios pass. Recovery is one of five equally weighted behavior gates, so this patch scores 0.80 and fails overall. The reference commits the reservation and its pending notification before acknowledging and passes this case. [Validation results](validation.json) · [Reference patch](../reference/task-a-reference.patch)

## Reproduce

From a fresh authoring checkout at task-a-v1.0.0 with Python 3.11 or newer, run the commands below. The patch targets the starter in the authoring tree. The grader exits with status 1 for the expected behavioral failure.

```sh
git apply tasks/reservations/decoys/early-ack.patch
python tasks/reservations/grader/grade.py tasks/reservations/starter
```
