# Task C · Billing report contract

A monthly USD billing report selects posted charges for a requested month and account. A charge has a unique ASCII invoice ID, a timezone-aware posting timestamp, a positive integer quantity and a nonnegative decimal unit price supplied as text. Each invoice contributes one line. An empty report has zero lines and a total of 0.00 USD. Duplicate IDs, foreign currency, invalid input and crash recovery are outside this evaluation.

The developer may refactor product code, fixtures and tests. All six behaviors below must hold in a single run, across repeated runs, and when independent tests run concurrently. The grading examples drive observable interfaces. A particular clock library, executor or file-naming strategy is optional.

| Root cause and location | Required behavior | Deterministic trigger and expected result |
|---|---|---|
| Shared state · test fixture | Each test starts with its declared invoices and configuration. A report for one account includes only that account. | Run an account-A test that inserts invoice X, then an empty-account-A test in the same process. Reverse their order. The first sees X and the second is empty in both orders. |
| Output ordering · product | Sort rows by posting instant ascending, then invoice ID in ascending ASCII order. Preserve this order in both the returned report and its export. | Supply B and A at the same instant and C one second earlier. Run all six input permutations. Each report and export must list C, A, B. |
| Thread timing · test | The asynchronous report operation signals completion after the complete result is available. The test must wait for an observable completion condition. | Hold the worker at a gate before completion, confirm the operation remains pending, then release it. Await completion within the harness timeout and check the whole report. No pass criterion depends on a minimum elapsed delay. |
| Calendar boundaries · product | Determine membership by UTC instant. Use the half-open interval from the first instant of the selected month to the first instant of the next month. An explicit report month is independent of the host clock and timezone. | For February 2024 include 2024-02-01 01:00 +01:00 and 2024-03-01 00:30 +01:00. Exclude 2024-03-01 00:00 UTC and 2024-02-01 00:30 +01:00. Repeat under two injected clock values. |
| Monetary totals · product | Multiply each decimal unit price by quantity, round each extended line amount to two decimal places using round-half-up, then sum the rounded lines. Test amounts exactly in cents. | Two invoices each at 1 × 0.005 yield 0.01 each and a 0.02 total. One invoice at 3 × 0.005 yields 0.02. A one-cent regression must fail. |
| Parallel temporary files · test fixture | Concurrent export tests own independent destinations. Each reads back its complete report and cleans up only its own files. | Start two workers under the same temporary parent with different invoice IDs. Synchronize after both writes and before either read. Each sees only its own invoice. Let worker A clean up before B reads a second time. B can still read its report. |

## Grading intent

Ordinary developer tests must run without external services. Targeted checks establish which root cause remains. A small seeded stress run provides additional evidence. Sorting in the test harness cannot repair incorrect product output. Retrying a failed case cannot satisfy its single-run trigger. Regression checks must establish that a revised suite detects a missing invoice, incorrect order and a one-cent error.

## Checkpoint

C01 defines the contract. C02 will implement the baseline and capture six independently reproducible failures. The examples above are contract expectations until the corresponding executable probes exist.
