# Task A contract review

Status: Approved at the A01–A03 checkpoint on 2026-11-23. The local starter implements the candidate-facing entry points. Remote repository and grader verification are pending.

## A01 · Event identity, ordering, and state

The service receives at-least-once deliveries of reservation events. Each event includes a globally unique `event_id`, a `reservation_id`, a positive integer `version`, a `kind`, and the payload required for that kind. A resend preserves the entire event. For any reservation and version, the producer emits exactly one event. Conflicting IDs or versions, malformed events, and invalid histories are outside the task's input guarantees.

Versions start at 1 and advance by one within a reservation. Delivery may reorder versions arbitrarily. A missing version may never arrive during a run. Reservations progress independently, and there is no ordering guarantee across reservations.

| Event | Prior state | Result |
|---|---|---|
| `created` | No reservation, version 1 | Active reservation with the supplied equipment ID and positive quantity |
| `quantity_changed` | Active | Active reservation with the new positive quantity and original equipment ID |
| `cancelled` | Active | Cancelled reservation retaining its equipment ID and last quantity |

Cancellation is terminal. Every applied event advances the version and produces one logical change notification, including a quantity change that repeats the current value.

The read API reflects the longest contiguous prefix committed for that reservation. Before creation is committed, the lookup returns the existing not-found response. After cancellation, the lookup returns the cancelled record. A future event must be stored durably before acknowledgement if a predecessor is missing. When a delivery closes a gap, the consumer must apply all now-contiguous buffered events before acknowledging that delivery. Duplicate deliveries, whether buffered or already applied, do not create an additional transition or logical notification.

| Delivery sequence | Expected behavior |
|---|---|
| Create v1 with quantity 2, change v2 to 4, cancel v3 | Reads show active v1 with 2, active v2 with 4, then cancelled v3 with 4. One logical notification per version. |
| Create v1, then replay v1 | The read stays at v1 and only one logical notification exists for v1. Both deliveries can be acknowledged. |
| Change v2 to 4, replay v2, then create v1 with quantity 2 | The read is not found until v1 arrives. After v1 is processed, the read shows active v2 with 4. There is one logical notification for each version. |
| Create v1, change v2 to 4, cancel v3, then replay v2 | The read remains cancelled at v3 with 4. The replay produces no new logical notification. |
| Receive v1 and v3 for reservation A, then v1 for reservation B | A remains at v1 with v3 buffered. B reaches v1 independently. |

## A02 · Acknowledgement, publication, and recovery

A delivery may be acknowledged only after the database has durably saved the event as pending, or durably applied it and saved the corresponding publication work, or confirmed it was already durably recorded. Before acknowledging, including on redelivery, finish applying any remaining contiguous buffered events for that reservation. Every committed transition must have its publication work committed atomically with it. An acknowledgement may precede publication once the work is durable.

A notification contains the source event ID, reservation ID, version, and the resulting committed state at that version. Use the source event ID as the stable notification ID. The publisher may emit the same notification more than once if it cannot determine whether an earlier send succeeded. Every repeat must use the same ID and payload. The sink deduplicates by notification ID. The grader checks logical notifications and payload consistency. It does not require a publication order.

After restart with the same database, the normal publisher entry point must resume unpublished work even if no further broker deliveries arrive. Running it until idle with a healthy sink must publish every committed logical notification. A transient sink failure must leave the notification eligible for retry. The durable database and the sink survive a consumer process crash.

| Interruption | Expected result after restart |
|---|---|
| Before a delivery's database commit | The delivery remains unacknowledged. Uncommitted writes are absent. Redelivery can complete the work. |
| After buffering a future event and acknowledging it | The buffered event survives without broker redelivery and applies when the gap closes. |
| After commit and before acknowledgement | Redelivery preserves the committed state without creating an extra logical notification. Any contiguous work left by a partial drain resumes. |
| After acknowledgement and before publication | The publisher can complete the send without any new delivery. |
| After the sink accepts a notification and before delivery is recorded in the database | The publisher can retry with the same ID and payload. The sink observes one logical notification. |

The candidate processes a reservation through one consumer instance at a time. The publisher may run while the consumer is active. Overlapping consumption of the same reservation, multiple concurrent publishers, and broker or database loss are outside the proposed grading scope.

## A03 · Task card

**Title** · Make the equipment reservation consumer safe to replay

**Starting point** · A runnable Python service with SQLite, an at-least-once broker fixture, a reservation read API, and a notification publisher. The baseline passes its ordinary-path tests. The candidate edits the service through its existing entry points.

**Success criteria** · Preserve ordinary behavior and public interfaces. Correctly buffer, apply, and acknowledge deliveries across duplicates, reordering, and restart. Deliver all committed logical notifications with correct per-version payloads.

### Candidate-facing prompt

Make the equipment reservation consumer correct under duplicate delivery, out-of-order delivery, process restart, and transient notification publication failure. Use the event, read, and recovery contract in A01 and A02. Those sections ship with this prompt.

Preserve the existing consumer, publisher, and read API entry points and their public input and response formats. You may change the persistence schema and internal implementation. When reopening a database created by your implementation, preserve committed reservations, buffered events, and outstanding notifications. The task starts from a clean database and does not require migration of databases written by the baseline.

Run `python -m unittest discover -s tests -v` from the candidate checkout. You may add tests. Include a brief summary of your changes and verification with the submission.

### Requirement traceability

| Grader behavior | Candidate-visible requirement |
|---|---|
| Duplicate handling | A01 specifies identity, buffered replay, applied replay, and their acknowledgement behavior. |
| Ordering and gap recovery | A01 specifies contiguous versions, durable buffering, and progress across independent reservations. |
| Crash recovery and acknowledgement | A02 specifies the durability boundary, partial drain recovery, and expected results at each crash point. |
| Notification correctness | A02 specifies the notification identity, payload, retry semantics, and recovery without new input. |
| Existing contract | The prompt requires public interface compatibility and points to the ordinary-path suite. |

### Decisions for checkpoint review

- Buffer unknown predecessors durably and acknowledge them once saved. A missing predecessor can leave a reservation pending indefinitely.
- Deduplicate notifications logically at the sink by event ID. Retries after an ambiguous send may repeat physical delivery.
- Use Python, SQLite, and the standard-library test runner for the proposed starter. Confirm concrete interface names and run the command when A04 exists.
- Test the publisher alongside a single consumer instance. Concurrent consumers for one reservation are outside the proposed first release.
