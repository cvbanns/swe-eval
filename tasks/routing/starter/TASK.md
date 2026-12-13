# Implement a resilient failover router

The gateway's naive router always sends traffic to the first carrier in the pool and retries blindly, causing high latency, dropped non-idempotent requests, and upstream retry storms whenever a carrier degrades. Replace the routing policy in `router.py` so it handles outages, intermittent brownouts, latency shifts, overload backpressure, and recovery across arbitrary carrier pools.

Preserve the public interface of `FailoverRouter.handle(request, pool, now_ms) -> RouteResult` in `router.py` and keep `simulator.py` unmodified. You may add unit tests under `tests/`.

## Rules and constraints

- **Dynamic carrier IDs:** Discover carriers exclusively via `pool.carrier_ids()`. Held-out scenarios use different carrier identifiers, timings, and seeds than the visible scenarios.
- **Retry legality:**
  - Only retry when `request.idempotent is True` and `resp.error in {"timeout", "5xx", "overloaded"}`.
  - Never retry `request.idempotent is False` or `resp.error == "4xx"`.
  - Do not treat client `4xx` responses as carrier outages.
- **Metrics (evaluated per scenario over `N` offered requests):**
  - `success_rate`: genuine `ok=True` routed requests divided by `N`.
  - `p95_latency_ms`: nearest-rank 95th percentile (`L[ceil(0.95 * N) - 1]`) of end-to-end latency per request (sum of all `pool.send()` and `pool.probe()` latencies during `handle()`).
  - `upstream_load_ratio`: `(total_send_calls + total_probe_calls) / N` (probes count toward upstream load).
  - `recovery_share` (on recovery scenarios): share of recovery-window requests routed back to the recovered primary carrier.
- **Behavioral requirements:**
  - Fail over promptly during outages, overload backpressure, and sustained latency spikes.
  - Keep `upstream_load_ratio` bounded (typically `<= 1.12–1.18` across scenarios) by capping retries and probe frequency.
  - Dampen oscillation under intermittent failures (e.g., backoff / confirmation probes) rather than rapidly flapping back onto a flaky carrier.
  - Recover traffic back to a faster primary carrier once it genuinely becomes healthy again.

## Local verification

From this directory (Python 3.11+, standard library only):

    python -m unittest discover -s tests -v
    python simulator.py

The visible unit tests and all visible scenarios in `simulator.py` must pass (`"passed": true`). Held-out grading runs `router.py` against additional scenarios with different carrier IDs, fault patterns, and seeds.
