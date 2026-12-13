# Stabilize the monthly billing report

The billing team's tests sometimes pass in isolation and fail when run together or under load. Fix the product and its tests so that a customer receives a correct, repeatable USD statement. Preserve the public interfaces of Charge, Report.export, monthly_report and submit_report, including their return types and the existing CSV header.

Select only the requested account's invoices whose posting instants fall in the requested UTC month, including its start and excluding the next month's start. Order rows by posting instant, breaking ties by ascending ASCII invoice ID. Export in that order. For each invoice, multiply the positive integer quantity by the nonnegative decimal unit price, then round to cents using round-half-up. Sum the rounded line amounts exactly. An empty report has zero rows and a total of 0.00.

For example, a charge posted at 00:30 on March 1 at offset +01:00 belongs to February. Two one-unit invoices priced at 0.005 each total 0.02. Invoice IDs are unique, timestamps are timezone-aware, and prices are supplied as decimal strings.

Keep tests independent across orders and workers. A slow asynchronous report must be checked after completion. Concurrent export tests must be able to write, read and clean up their own outputs under the same temporary parent. You may refactor tests and fixtures. Keep assertions capable of detecting missing invoices, incorrect ordering and one-cent regressions. The suite must pass on its first run under controlled scheduling.

Run `python -m unittest discover -s tests -v` from this directory. Submit the product and test changes with a short explanation of the causes and the checks you ran.
