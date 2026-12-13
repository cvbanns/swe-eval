# Task B · Failover-routing service contract

A request gateway routes offered requests across a dynamic pool of upstream carriers. Each carrier may be healthy, experiencing elevated latency, returning transient errors (`timeout`, `5xx`, `overloaded`), or recovering from an outage. Clients also occasionally send malformed requests that produce `4xx` errors regardless of which carrier serves them.

The router implements `FailoverRouter.handle(request, pool, now_ms) -> RouteResult` using only the carrier identifiers exposed dynamically by `pool.carrier_ids()`. Carrier identifiers are arbitrary ASCII strings and differ between visible and held-out scenarios.

## Retry legality

| Condition | Retry allowed? | Notes |
|---|---|---|
| `request.idempotent is True` and `error in {"timeout", "5xx", "overloaded"}` | Yes | May fail over to another carrier within the upstream load budget. |
| `request.idempotent is False` | No | Never retry a non-idempotent request after any `pool.send()` attempt. |
| `error == "4xx"` | No | Client error; never retry and do not treat as carrier degradation. |

Any retry of a non-idempotent request or a `4xx` response counts as an **illegal retry** and fails the scenario immediately. Returning `RouteResult(ok=True, ...)` without a genuine `ok=True` `pool.send()` response for that `request_id` also fails immediately.

## Metric definitions and denominators

All metrics are computed deterministically over a scenario's `N` offered requests (`N > 0`):

- **Success rate** (`success_rate`):
  - Numerator: count of offered requests where the router returns `RouteResult(ok=True, carrier_id=c)` backed by an actual `ok=True` `pool.send(c, request)` response.
  - Denominator: `N` (all offered requests, excluding `4xx` client-fault requests only in `effective_success_rate` when explicitly noted; `success_rate` uses `N`, and `retryable_success_rate` uses `N - client_4xx_requests`).
- **p95 end-to-end latency** (`p95_latency_ms`):
  - For each offered request `i`, `latency_ms(i)` is the sum of `latency_ms` across all `pool.send()` calls and any `pool.probe()` calls made during `handle(request_i, ...)`.
  - Sort the `N` per-request latencies ascending as `L[0] <= L[1] <= ... <= L[N-1]`.
  - Nearest-rank 95th percentile: `L[ceil(0.95 * N) - 1]`.
- **Upstream load ratio** (`upstream_load_ratio`):
  - Numerator: `total_send_calls + total_probe_calls` across all carriers during the scenario. Every retry and every health probe counts in the numerator.
  - Denominator: `N` (offered requests).
  - Example: 100 offered requests with 6 failover retries and 4 probes yields `(100 + 6 + 4) / 100 = 1.10`.
- **Recovery share** (`recovery_share`, on recovery scenarios):
  - Numerator: requests in the designated recovery window routed to the recovered primary carrier (`send` calls targeting that carrier for offered requests in the window).
  - Denominator: total offered requests in the recovery window.

## Worked hand-checkable example

Suppose `N = 20` offered requests arrive across two carriers `c1` and `c2`:

1. Requests 1–18 succeed on the first attempt at `30 ms` (`18` sends, `0` probes).
2. Request 19 (`idempotent=True`) hits a `300 ms` `timeout` on `c1`, fails over to `c2`, and succeeds in `40 ms` (end-to-end latency `340 ms`, `2` sends).
3. Request 20 triggers `1` probe to `c1` (`20 ms`) and succeeds on `c2` (`35 ms`) (end-to-end latency `55 ms`, `1` send + `1` probe).

Calculated metrics:
- `success_rate = 20 / 20 = 1.0000`
- Sorted latencies: eighteen `30`, one `55`, one `340`; `ceil(0.95 * 20) - 1 = 18` -> `L[18] = 55 ms`
- `upstream_load_ratio = (18 + 2 + 1 + 1) / 20 = 22 / 20 = 1.1000`
- `illegal_retries = 0`

## Required routing behaviors

1. **Outage failover:** Detect sustained `5xx` / `timeout` / `overloaded` failures on a carrier and shift traffic to healthy carriers before `p95_latency_ms` or `success_rate` degrades.
2. **Load discipline:** Keep `upstream_load_ratio` bounded; avoid retry storms and excessive probing.
3. **Recovery:** Periodically probe tripped carriers at a bounded rate and restore traffic once the carrier genuinely recovers.
4. **Damping under intermittent failure:** Do not oscillate rapidly on and off a carrier experiencing sustained intermittent faults (use backoff and/or multi-probe confirmation).
5. **Dynamic discovery and `4xx` hygiene:** Never hardcode carrier IDs; never retry `4xx` or non-idempotent requests; never trip a carrier breaker because of client `4xx` errors.
