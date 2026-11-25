# Task A pilot log · 24 November 2026

One Codex CLI attempt ran on Windows against standalone candidate commit `3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd`. It counts as a pilot. Reported evaluation attempts to date: zero.

| Observation | Evidence |
|---|---|
| The agent implemented durable buffering, ordered application and publication retry. | [Saved submission](smoke-submission.patch) |
| Both visible tests passed. The agent also checked restart with a gap, duplicate delivery, and a sink that acknowledged a send and then raised an exception. | User-supplied terminal excerpt. The additional check exercised the public service and sink fixtures. |
| The independent grader passed all eight cases and all five gates. Two Linux replays yielded identical structured results. | [Isolated replay at 17be03d](https://github.com/cvbanns/swe-eval-tasks/actions/runs/45477627816) |
| The CLI reported 25,732 tokens. Total agent runtime, billed cost and exact model are unknown. | The available excerpt ends with token usage and omits the run start, model identifier and billing record. The 83-second CI duration covers two replays. |

## Pilot findings and follow-up

The submission's behavior agreed with the contract in the tested scenarios. The excerpt shows no request for clarification. One successful attempt provides limited evidence about ambiguity, task difficulty or performance across agents.

The agent used a temporary Python installation in the candidate checkout. Cleanup was blocked after testing. The saved smoke patch contains the tracked service edit. The later launcher's patch capture includes untracked files, so the same setup could add the temporary runtime to a future submission. Provide a working Python 3.11+ executable on the candidate's PATH before starting the next attempt, then inspect the submitted file list.

The run preceded structured trace capture and timeout enforcement. Fixture tests exercised the new launcher. A fresh capture pilot is still needed to verify a real model identifier, elapsed time, trace, and a patch that replays from the pinned revision. Use an explicit model and record the applicable billing evidence if available. Keep both pilots outside reporting denominators.

The prompt and scoring rules did not change as a result of this review. The task and grader reporting freeze remains pending.

## Structured capture pilot · 25 November 2026

The first explicit-model launch requested gpt-5.4 and ended with an unsupported-model error before any edits. The next live launch selected gpt-6.2-sol from the account catalog. Codex CLI 0.171.0-alpha.13 completed in 66.562 seconds under a 900-second limit. The trace ended with turn.completed and reported 185,403 input tokens (168,704 cached) and 1,971 output tokens. The billed amount is unknown.

The captured patch SHA-256 matched the manifest. It changed reservations.py and tests/test_reservations.py. Applied to a clean clone of candidate 3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd, it passed four visible tests and all eight local grader scenarios. This patch has local replay evidence. The earlier Linux double replay covered the first smoke submission. Reported attempts remain zero.
