"""Visible ordinary-path tests for the failover router."""
import unittest

from router import FailoverRouter
from simulator import (
    CarrierSpec,
    CarrierWindow,
    Scenario,
    Thresholds,
    nearest_rank_p95,
    run_scenario,
    visible_scenarios,
)


class RouterOrdinaryTests(unittest.TestCase):
    def test_steady_healthy_passes(self) -> None:
        steady = visible_scenarios()[0]
        result = run_scenario(steady, FailoverRouter)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["illegal_retries"], 0)

    def test_client_4xx_never_retried(self) -> None:
        scenario = Scenario(
            name="client-4xx-only",
            seed=7,
            ticks=40,
            carriers=(
                CarrierSpec("c1", base_latency_ms=25),
                CarrierSpec("c2", base_latency_ms=35),
            ),
            non_idempotent_rate=0.0,
            client_4xx_rate=0.25,
            thresholds=Thresholds(
                min_success_rate=0.60,
                max_p95_latency_ms=60,
                max_upstream_load_ratio=1.05,
            ),
        )
        result = run_scenario(scenario, FailoverRouter)
        self.assertEqual(result["illegal_retries"], 0)
        self.assertLessEqual(result["upstream_load_ratio"], 1.05)

    def test_non_idempotent_never_retried(self) -> None:
        scenario = Scenario(
            name="non-idempotent-fault",
            seed=11,
            ticks=30,
            carriers=(
                CarrierSpec(
                    "c1",
                    base_latency_ms=25,
                    windows=(CarrierWindow(start_tick=5, end_tick=15, latency_ms=200, error_rate=1.0, error_kind="timeout"),),
                ),
                CarrierSpec("c2", base_latency_ms=30),
            ),
            non_idempotent_rate=1.0,
            thresholds=Thresholds(
                min_success_rate=0.0,
                max_p95_latency_ms=500,
                max_upstream_load_ratio=1.20,
            ),
        )
        result = run_scenario(scenario, FailoverRouter)
        self.assertEqual(result["illegal_retries"], 0)

    def test_nearest_rank_p95_worked_example(self) -> None:
        latencies = [30] * 18 + [55, 340]
        self.assertEqual(nearest_rank_p95(latencies), 55)


if __name__ == "__main__":
    unittest.main()
