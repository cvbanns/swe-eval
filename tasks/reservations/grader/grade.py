"""Run scenario set v1. Each operation reopens the same per-case database."""
import argparse
from contextlib import nullcontext
from isolate import isolated_worker
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def history(key):
    return [
        dict(event_id=f"{key}-{v}", reservation_id=key, version=v, **fields)
        for v, fields in enumerate([
            dict(kind="created", equipment_id=f"tool-{key}", quantity=2),
            dict(kind="quantity_changed", quantity=4),
            dict(kind="quantity_changed", quantity=4),
            dict(kind="cancelled"),
        ], 1)
    ]


def expected(events):
    # Derive the contiguous prefix from the set of all delivered versions.
    versions = {}
    for event in events:
        versions.setdefault(event["reservation_id"], {})[event["version"]] = event
    states, notices = {}, {}
    for key, stream in versions.items():
        for version in range(1, max(stream) + 1):
            if version not in stream:
                break
            event = stream[version]
            previous = states.get(key, {})
            state = dict(reservation_id=key, equipment_id=stream[1]["equipment_id"],
                         quantity=event.get("quantity", previous.get("quantity")),
                         status="cancelled" if event["kind"] == "cancelled" else "active",
                         version=version)
            states[key] = state
            notices[event["event_id"]] = dict(event_id=event["event_id"], reservation_id=key,
                                               version=version, state=state)
    return states, notices


def scenarios():
    a, b = history("a"), history("b")
    def deliveries(events):
        return [("deliver", e) for e in events]
    yield "ordinary", deliveries(a)
    yield "stale-replay", deliveries(a + [a[0], a[2]])
    yield "buffer-and-drain", deliveries([a[2], a[2], b[0], a[1], a[0]])
    yield "ack-crash", [("crash_ack", a[0])]
    yield "publish-retry", deliveries(a[:1]) + [("unavailable", None)]
    yield "accepted-before-crash", deliveries(a[:1]) + [("crash_send", None)]
    for seed in (17, 41):
        bag = a + b + [a[0], b[2], a[3]]
        random.Random(seed).shuffle(bag)
        yield f"mixed-seed-{seed}", deliveries(bag)


def run_case(candidate, db, actions, worker=None):
    delivered, observed = [], {}
    def call(op, arg=None):
        command = worker or [sys.executable, "-B", str(HERE / "worker.py"), str(candidate), str(db)]
        result = subprocess.run(command + [json.dumps([op, arg])], capture_output=True,
                                text=True, timeout=10)
        wanted = {"crash_ack": 73, "crash_send": 74}.get(op, 0)
        if result.returncode != wanted:
            raise ValueError(f"{op}: expected exit {wanted}, got {result.returncode}: {result.stderr[-500:]}")
        return [json.loads(line) for line in result.stdout.splitlines()]

    for step, (op, arg) in enumerate(actions + [("publish", None)], 1):
        output = call(op, arg)
        if op in ("deliver", "crash_ack"):
            if output != [["ack", arg["event_id"]]]:
                raise ValueError(f"step {step}: unexpected acknowledgement {output}")
            delivered.append(arg)
        states, notices = expected(delivered)
        if op not in ("deliver", "crash_ack"):
            for kind, notice in output:
                if kind != "sent" or notice != notices.get(notice["event_id"]):
                    raise ValueError(f"step {step}: unexpected notification {notice}")
                observed[notice["event_id"]] = notice
        for key in sorted({e["reservation_id"] for e in delivered}):
            actual = call("read", key)
            wanted = [["read", states.get(key)]]
            if actual != wanted:
                raise ValueError(f"step {step} read {key}: expected {wanted}, observed {actual}")
    if observed != notices:
        raise ValueError(f"missing notifications: {sorted(notices.keys() - observed.keys())}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--docker-image", help="run each scenario in a fresh Linux container")
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    if not (candidate / "reservations.py").is_file():
        parser.error("candidate directory must contain reservations.py")
    results = {}
    with tempfile.TemporaryDirectory() as temp:
        for name, actions in scenarios():
            context = isolated_worker(candidate, args.docker_image) if args.docker_image else nullcontext()
            with context as worker:
                try:
                    run_case(candidate, Path(temp) / name, actions, worker)
                except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
                    results[name] = {"pass": False, "detail": str(exc)}
                else:
                    results[name] = {"pass": True}
    groups = {
        "compatibility": ["ordinary"],
        "duplicates": ["stale-replay"],
        "ordering": ["buffer-and-drain", "mixed-seed-17", "mixed-seed-41"],
        "recovery": ["ack-crash"],
        "side_effects": ["publish-retry", "accepted-before-crash"],
    }
    gates = {}
    for behavior, names in groups.items():
        passed = sum(results[name]["pass"] for name in names)
        gates[behavior] = dict(passed=passed, total=len(names), score=passed / len(names),
                               gate=passed == len(names))
    score = sum(gate["score"] for gate in gates.values()) / len(gates)
    print(json.dumps(dict(schema_version=1, scenario_version=1, cases=results, behaviors=gates,
                          score=score, passed=all(g["gate"] for g in gates.values())), indent=2))
    sys.exit(int(any(not result["pass"] for result in results.values())))
