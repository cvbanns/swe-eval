"""Isolated worker that loads candidate router.py against trusted scenarios."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys


def load_candidate_router(candidate_dir: Path):
    router_path = candidate_dir / "router.py"
    spec = importlib.util.spec_from_file_location("candidate_router", router_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {router_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if not hasattr(module, "FailoverRouter"):
        raise RuntimeError("router.py does not define FailoverRouter")
    return module.FailoverRouter


def main() -> int:
    candidate_dir = Path(sys.argv[1]).resolve()
    grader_dir = Path(__file__).resolve().parent
    starter_dir = grader_dir.parent / "starter"

    # Put trusted starter/simulator.py first on sys.path so candidate cannot tamper with simulator.
    sys.path.insert(0, str(starter_dir))
    sys.path.insert(1, str(grader_dir))

    import simulator  # noqa: E402
    import scenarios  # noqa: E402

    router_cls = load_candidate_router(candidate_dir)
    all_scenarios = list(simulator.visible_scenarios()) + list(scenarios.heldout_scenarios())
    results = {}
    failed_constraints = {}
    for sc in all_scenarios:
        res = simulator.run_scenario(sc, router_cls)
        results[sc.name] = res
        failed = [k for k, ok in res["checks"].items() if not ok]
        if failed:
            failed_constraints[sc.name] = failed

    passed_count = sum(1 for r in results.values() if r["passed"])
    payload = {
        "scenarios": results,
        "failed_constraints": failed_constraints,
        "passed_scenarios": passed_count,
        "total_scenarios": len(results),
        "score": round(passed_count / len(results), 4) if results else 0.0,
        "scenarios_passed": passed_count == len(results),
    }
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    sys.exit(main())
