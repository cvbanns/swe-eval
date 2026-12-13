"""Baseline failover router.

Always prefers the first carrier returned by the pool without tracking
upstream failures, latency degradation, or recovery state.
"""
from __future__ import annotations

from simulator import RETRYABLE_ERRORS, Request, RouteResult, UpstreamPool


class FailoverRouter:
    """Naive baseline router that retries once on retryable idempotent faults."""

    def handle(self, request: Request, pool: UpstreamPool, now_ms: int) -> RouteResult:
        carriers = pool.carrier_ids()
        if not carriers:
            return RouteResult(ok=False, error="no_carriers")

        primary = carriers[0]
        resp = pool.send(primary, request)
        if resp.ok:
            return RouteResult(ok=True, carrier_id=primary)

        if request.idempotent and resp.error in RETRYABLE_ERRORS and len(carriers) > 1:
            backup = carriers[1]
            second = pool.send(backup, request)
            if second.ok:
                return RouteResult(ok=True, carrier_id=backup)
            return RouteResult(ok=False, carrier_id=backup, error=second.error)

        return RouteResult(ok=False, carrier_id=primary, error=resp.error)
