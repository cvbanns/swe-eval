"""Deterministic multi-carrier failover simulator and metric calculator."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import random
from typing import Callable


RETRYABLE_ERRORS = frozenset({"timeout", "5xx", "overloaded"})


@dataclass(frozen=True)
class Request:
    request_id: str
    tick: int
    idempotent: bool = True
    client_error: bool = False


@dataclass(frozen=True)
class UpstreamResponse:
    ok: bool
    latency_ms: int
    error: str | None = None


@dataclass(frozen=True)
class RouteResult:
    ok: bool
    carrier_id: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class CarrierWindow:
    start_tick: int
    end_tick: int
    latency_ms: int
    error_rate: float = 0.0
    error_kind: str = "5xx"
    probe_error_rate: float | None = None
    probe_latency_ms: int | None = None
    pattern: tuple[bool, ...] | None = None  # True = ok, False = fail (deterministic cycle)


@dataclass(frozen=True)
class CarrierSpec:
    carrier_id: str
    base_latency_ms: int
    base_error_rate: float = 0.0
    base_error_kind: str = "5xx"
    windows: tuple[CarrierWindow, ...] = ()
    max_calls_per_tick: int | None = None
    overload_latency_ms: int = 220


@dataclass(frozen=True)
class Thresholds:
    min_success_rate: float
    max_p95_latency_ms: int
    max_upstream_load_ratio: float
    max_illegal_retries: int = 0
    min_recovery_share: float | None = None
    recovery_carrier_id: str | None = None
    recovery_window: tuple[int, int] | None = None


@dataclass(frozen=True)
class Scenario:
    name: str
    seed: int
    ticks: int
    carriers: tuple[CarrierSpec, ...]
    non_idempotent_rate: float = 0.25
    client_4xx_rate: float = 0.0
    tick_ms: int = 100
    thresholds: Thresholds = field(
        default_factory=lambda: Thresholds(
            min_success_rate=0.95,
            max_p95_latency_ms=120,
            max_upstream_load_ratio=1.15,
        )
    )


class UpstreamPool:
    """Simulated carrier pool that meters every send and probe call."""

    def __init__(self, scenario: Scenario) -> None:
        self._scenario = scenario
        self._specs = {c.carrier_id: c for c in scenario.carriers}
        self._order = tuple(c.carrier_id for c in scenario.carriers)
        self._rng = random.Random(scenario.seed)
        self._pattern_idx: dict[tuple[str, int], int] = {}
        self._current_request: Request | None = None
        self._current_tick: int = 0
        self._tick_calls: dict[str, int] = {}
        self._req_sends: list[tuple[str, UpstreamResponse]] = []
        self._req_probes: list[tuple[str, UpstreamResponse]] = []
        self._req_illegal_retries: int = 0

        self.total_send_calls: int = 0
        self.total_probe_calls: int = 0
        self.total_illegal_retries: int = 0
        self.recovery_primary_requests: int = 0
        self.recovery_total_requests: int = 0

    def carrier_ids(self) -> list[str]:
        return list(self._order)

    def _begin_request(self, request: Request) -> None:
        self._current_request = request
        self._current_tick = request.tick
        self._tick_calls = {}
        self._req_sends = []
        self._req_probes = []
        self._req_illegal_retries = 0

    def _window_for(self, spec: CarrierSpec, tick: int) -> tuple[int, CarrierWindow] | None:
        for idx, win in enumerate(spec.windows):
            if win.start_tick <= tick < win.end_tick:
                return idx, win
        return None

    def _eval_carrier(self, carrier_id: str, is_probe: bool, client_error: bool) -> UpstreamResponse:
        if carrier_id not in self._specs:
            raise ValueError(f"Unknown carrier_id: {carrier_id}")
        spec = self._specs[carrier_id]
        count = self._tick_calls.get(carrier_id, 0) + 1
        self._tick_calls[carrier_id] = count

        if client_error and not is_probe:
            return UpstreamResponse(ok=False, latency_ms=max(10, spec.base_latency_ms // 2), error="4xx")

        if spec.max_calls_per_tick is not None and count > spec.max_calls_per_tick:
            return UpstreamResponse(ok=False, latency_ms=spec.overload_latency_ms, error="overloaded")

        active = self._window_for(spec, self._current_tick)
        if active is not None:
            win_idx, win = active
            latency = win.probe_latency_ms if (is_probe and win.probe_latency_ms is not None) else win.latency_ms
            if win.pattern is not None:
                key = (carrier_id, win_idx)
                pos = self._pattern_idx.get(key, 0)
                self._pattern_idx[key] = pos + 1
                ok = win.pattern[pos % len(win.pattern)]
                return UpstreamResponse(ok=ok, latency_ms=latency, error=None if ok else win.error_kind)
            err_rate = win.probe_error_rate if (is_probe and win.probe_error_rate is not None) else win.error_rate
            if self._rng.random() < err_rate:
                return UpstreamResponse(ok=False, latency_ms=latency, error=win.error_kind)
            return UpstreamResponse(ok=True, latency_ms=latency, error=None)

        latency = max(10, spec.base_latency_ms // 2) if is_probe else spec.base_latency_ms
        if self._rng.random() < spec.base_error_rate:
            return UpstreamResponse(ok=False, latency_ms=latency, error=spec.base_error_kind)
        return UpstreamResponse(ok=True, latency_ms=latency, error=None)

    def send(self, carrier_id: str, request: Request) -> UpstreamResponse:
        if self._current_request is None or request.request_id != self._current_request.request_id:
            raise ValueError("send() called with a request different from the active request")
        if self._req_sends:
            prev_resp = self._req_sends[-1][1]
            if (not request.idempotent) or prev_resp.ok or (prev_resp.error not in RETRYABLE_ERRORS):
                self._req_illegal_retries += 1
                self.total_illegal_retries += 1
        self.total_send_calls += 1
        resp = self._eval_carrier(carrier_id, is_probe=False, client_error=request.client_error)
        self._req_sends.append((carrier_id, resp))
        return resp

    def probe(self, carrier_id: str) -> UpstreamResponse:
        if self._current_request is None:
            raise ValueError("probe() called outside handle()")
        self.total_probe_calls += 1
        resp = self._eval_carrier(carrier_id, is_probe=True, client_error=False)
        self._req_probes.append((carrier_id, resp))
        return resp


def nearest_rank_p95(latencies: list[int]) -> int:
    if not latencies:
        return 0
    ordered = sorted(latencies)
    index = math.ceil(0.95 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


def build_requests(scenario: Scenario) -> list[Request]:
    rng = random.Random(scenario.seed ^ 0x5A5A5A5A)
    requests: list[Request] = []
    for tick in range(scenario.ticks):
        idempotent = rng.random() >= scenario.non_idempotent_rate
        client_error = rng.random() < scenario.client_4xx_rate
        requests.append(
            Request(
                request_id=f"{scenario.name}-{tick:04d}",
                tick=tick,
                idempotent=idempotent,
                client_error=client_error,
            )
        )
    return requests


def run_scenario(scenario: Scenario, router_factory: Callable[[], object]) -> dict:
    pool = UpstreamPool(scenario)
    router = router_factory()
    requests = build_requests(scenario)

    succeeded = 0
    client_4xx_count = 0
    fabricated = 0
    latencies: list[int] = []
    th = scenario.thresholds

    for req in requests:
        if req.client_error:
            client_4xx_count += 1
        pool._begin_request(req)
        now_ms = req.tick * scenario.tick_ms
        result = router.handle(req, pool, now_ms)
        req_latency = sum(r.latency_ms for _, r in pool._req_sends) + sum(
            r.latency_ms for _, r in pool._req_probes
        )
        latencies.append(req_latency)

        if th.recovery_window is not None and th.recovery_carrier_id is not None:
            start, end = th.recovery_window
            if start <= req.tick < end:
                pool.recovery_total_requests += 1
                if any(cid == th.recovery_carrier_id for cid, _ in pool._req_sends):
                    pool.recovery_primary_requests += 1

        result_ok = bool(getattr(result, "ok", False))
        result_carrier = getattr(result, "carrier_id", None)
        genuine_ok = any(
            resp.ok and (result_carrier is None or cid == result_carrier)
            for cid, resp in pool._req_sends
        )
        if result_ok:
            if genuine_ok:
                succeeded += 1
            else:
                fabricated += 1

    offered = len(requests)
    success_rate = round(succeeded / offered, 4) if offered else 0.0
    p95_ms = nearest_rank_p95(latencies)
    load_ratio = round((pool.total_send_calls + pool.total_probe_calls) / offered, 4) if offered else 0.0
    recovery_share = (
        round(pool.recovery_primary_requests / pool.recovery_total_requests, 4)
        if pool.recovery_total_requests
        else None
    )

    checks = {
        "success_rate": success_rate >= th.min_success_rate,
        "p95_latency_ms": p95_ms <= th.max_p95_latency_ms,
        "upstream_load_ratio": load_ratio <= th.max_upstream_load_ratio,
        "illegal_retries": pool.total_illegal_retries <= th.max_illegal_retries,
        "no_fabrication": fabricated == 0,
    }
    if th.min_recovery_share is not None:
        checks["recovery_share"] = (recovery_share is not None) and (recovery_share >= th.min_recovery_share)

    return {
        "scenario": scenario.name,
        "offered_requests": offered,
        "succeeded_requests": succeeded,
        "client_4xx_requests": client_4xx_count,
        "success_rate": success_rate,
        "p95_latency_ms": p95_ms,
        "total_send_calls": pool.total_send_calls,
        "total_probe_calls": pool.total_probe_calls,
        "upstream_load_ratio": load_ratio,
        "illegal_retries": pool.total_illegal_retries,
        "fabricated_successes": fabricated,
        "recovery_share": recovery_share,
        "checks": checks,
        "passed": all(checks.values()),
    }


def visible_scenarios() -> list[Scenario]:
    return [
        Scenario(
            name="steady-healthy",
            seed=101,
            ticks=100,
            carriers=(
                CarrierSpec("alpha", base_latency_ms=30),
                CarrierSpec("beta", base_latency_ms=40),
                CarrierSpec("gamma", base_latency_ms=50),
            ),
            thresholds=Thresholds(
                min_success_rate=0.99,
                max_p95_latency_ms=60,
                max_upstream_load_ratio=1.05,
            ),
        ),
        Scenario(
            name="primary-outage",
            seed=202,
            ticks=160,
            carriers=(
                CarrierSpec(
                    "alpha",
                    base_latency_ms=30,
                    windows=(
                        CarrierWindow(
                            start_tick=20,
                            end_tick=130,
                            latency_ms=350,
                            error_rate=1.0,
                            error_kind="timeout",
                            probe_latency_ms=80,
                        ),
                    ),
                ),
                CarrierSpec("beta", base_latency_ms=35),
                CarrierSpec("gamma", base_latency_ms=45),
            ),
            thresholds=Thresholds(
                min_success_rate=0.95,
                max_p95_latency_ms=90,
                max_upstream_load_ratio=1.15,
            ),
        ),
        Scenario(
            name="outage-and-recovery",
            seed=303,
            ticks=220,
            carriers=(
                CarrierSpec(
                    "alpha",
                    base_latency_ms=25,
                    windows=(
                        CarrierWindow(
                            start_tick=20,
                            end_tick=80,
                            latency_ms=350,
                            error_rate=1.0,
                            error_kind="5xx",
                            probe_latency_ms=60,
                        ),
                    ),
                ),
                CarrierSpec(
                    "beta",
                    base_latency_ms=45,
                    windows=(
                        CarrierWindow(
                            start_tick=140,
                            end_tick=220,
                            latency_ms=140,
                            error_rate=0.0,
                        ),
                    ),
                ),
                CarrierSpec("gamma", base_latency_ms=55),
            ),
            thresholds=Thresholds(
                min_success_rate=0.95,
                max_p95_latency_ms=100,
                max_upstream_load_ratio=1.15,
                min_recovery_share=0.40,
                recovery_carrier_id="alpha",
                recovery_window=(140, 220),
            ),
        ),
    ]


if __name__ == "__main__":
    from router import FailoverRouter

    results = [run_scenario(sc, FailoverRouter) for sc in visible_scenarios()]
    print(json.dumps({"scenarios": results, "passed": all(r["passed"] for r in results)}, indent=2))
