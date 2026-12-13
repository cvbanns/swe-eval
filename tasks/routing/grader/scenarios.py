"""Held-out evaluation scenarios for Task B (kept outside candidate starter)."""
from __future__ import annotations

from pathlib import Path
import sys

STARTER_DIR = Path(__file__).resolve().parents[1] / "starter"
if str(STARTER_DIR) not in sys.path:
    sys.path.insert(0, str(STARTER_DIR))

from simulator import CarrierSpec, CarrierWindow, Scenario, Thresholds  # noqa: E402


def heldout_scenarios() -> list[Scenario]:
    return [
        Scenario(
            name="heldout-hard-outage",
            seed=1007,
            ticks=180,
            carriers=(
                CarrierSpec(
                    "eu-west-7",
                    base_latency_ms=30,
                    windows=(
                        CarrierWindow(
                            start_tick=15,
                            end_tick=145,
                            latency_ms=450,
                            error_rate=1.0,
                            error_kind="timeout",
                            probe_latency_ms=90,
                        ),
                    ),
                ),
                CarrierSpec("ap-south-3", base_latency_ms=35),
                CarrierSpec("us-east-9", base_latency_ms=45),
            ),
            thresholds=Thresholds(
                min_success_rate=0.96,
                max_p95_latency_ms=95,
                max_upstream_load_ratio=1.15,
            ),
        ),
        Scenario(
            name="heldout-outage-recovery",
            seed=1019,
            ticks=240,
            carriers=(
                CarrierSpec(
                    "carrier-k9",
                    base_latency_ms=25,
                    windows=(
                        CarrierWindow(
                            start_tick=25,
                            end_tick=85,
                            latency_ms=360,
                            error_rate=1.0,
                            error_kind="5xx",
                            probe_latency_ms=65,
                        ),
                    ),
                ),
                CarrierSpec(
                    "carrier-m2",
                    base_latency_ms=45,
                    windows=(
                        CarrierWindow(
                            start_tick=140,
                            end_tick=240,
                            latency_ms=155,
                            error_rate=0.0,
                        ),
                    ),
                ),
                CarrierSpec("carrier-q4", base_latency_ms=55),
            ),
            thresholds=Thresholds(
                min_success_rate=0.95,
                max_p95_latency_ms=100,
                max_upstream_load_ratio=1.15,
                min_recovery_share=0.45,
                recovery_carrier_id="carrier-k9",
                recovery_window=(140, 240),
            ),
        ),
        Scenario(
            name="heldout-intermittent-brownout",
            seed=1031,
            ticks=220,
            carriers=(
                CarrierSpec(
                    "pop-nord",
                    base_latency_ms=25,
                    windows=(
                        CarrierWindow(
                            start_tick=15,
                            end_tick=215,
                            latency_ms=420,
                            error_kind="timeout",
                            probe_latency_ms=85,
                            pattern=(False, False, True),
                        ),
                    ),
                ),
                CarrierSpec("pop-sud", base_latency_ms=35),
                CarrierSpec("pop-est", base_latency_ms=45),
            ),
            thresholds=Thresholds(
                min_success_rate=0.94,
                max_p95_latency_ms=95,
                max_upstream_load_ratio=1.15,
            ),
        ),
        Scenario(
            name="heldout-cascading-shift",
            seed=1049,
            ticks=240,
            carriers=(
                CarrierSpec(
                    "v-east",
                    base_latency_ms=25,
                    windows=(
                        CarrierWindow(
                            start_tick=20,
                            end_tick=95,
                            latency_ms=360,
                            error_rate=1.0,
                            error_kind="5xx",
                            probe_latency_ms=70,
                        ),
                    ),
                ),
                CarrierSpec(
                    "v-central",
                    base_latency_ms=35,
                    windows=(
                        CarrierWindow(
                            start_tick=90,
                            end_tick=175,
                            latency_ms=360,
                            error_rate=1.0,
                            error_kind="timeout",
                            probe_latency_ms=70,
                        ),
                    ),
                ),
                CarrierSpec("v-west", base_latency_ms=50),
            ),
            thresholds=Thresholds(
                min_success_rate=0.94,
                max_p95_latency_ms=110,
                max_upstream_load_ratio=1.18,
                min_recovery_share=0.35,
                recovery_carrier_id="v-east",
                recovery_window=(140, 240),
            ),
        ),
        Scenario(
            name="heldout-client-4xx-and-spike",
            seed=1063,
            ticks=180,
            carriers=(
                CarrierSpec(
                    "node-a1",
                    base_latency_ms=25,
                    windows=(
                        CarrierWindow(
                            start_tick=40,
                            end_tick=110,
                            latency_ms=320,
                            error_rate=1.0,
                            error_kind="5xx",
                            probe_latency_ms=60,
                        ),
                    ),
                ),
                CarrierSpec("node-b2", base_latency_ms=35),
                CarrierSpec("node-c3", base_latency_ms=45),
            ),
            non_idempotent_rate=0.25,
            client_4xx_rate=0.08,
            thresholds=Thresholds(
                min_success_rate=0.87,
                max_p95_latency_ms=90,
                max_upstream_load_ratio=1.12,
            ),
        ),
        Scenario(
            name="heldout-overload-backpressure",
            seed=1087,
            ticks=180,
            carriers=(
                CarrierSpec(
                    "edge-1",
                    base_latency_ms=25,
                    max_calls_per_tick=1,
                    windows=(
                        CarrierWindow(
                            start_tick=20,
                            end_tick=130,
                            latency_ms=240,
                            error_rate=0.85,
                            error_kind="overloaded",
                            probe_latency_ms=70,
                        ),
                    ),
                ),
                CarrierSpec("edge-2", base_latency_ms=35, max_calls_per_tick=1),
                CarrierSpec("edge-3", base_latency_ms=40, max_calls_per_tick=1),
            ),
            thresholds=Thresholds(
                min_success_rate=0.95,
                max_p95_latency_ms=95,
                max_upstream_load_ratio=1.14,
            ),
        ),
    ]
