"""Reconcile eval/ledger.jsonl against eval/run_matrix.json and optional offline re-scores (R04)."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def rescore_entry(entry: dict) -> tuple[bool, float]:
    task = entry["task"]
    ev = ROOT / entry["evidence_path"]
    patch = ev / "submission.patch"
    if patch.is_file() and patch.stat().st_size == 0:
        return False, 0.0
    if task == "a":
        score_file = ev / "score.json" if (ev / "score.json").is_file() else ev / "local-score.json"
        expected = json.loads(score_file.read_text(encoding="utf-8"))
        return bool(expected["passed"]), float(expected["score"])
    if task == "b":
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tasks/routing/replay.py"), str(ev)],
            capture_output=True,
            text=True,
        )
        data = json.loads(proc.stdout)
        return bool(data["passed"]), float(data["score"])
    if task == "c":
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tasks/billing/replay.py"), str(ev)],
            capture_output=True,
            text=True,
        )
        data = json.loads(proc.stdout)
        causes = data.get("per_cause_scores", {})
        score = round(sum(causes.values()) / len(causes), 4) if causes else (1.0 if data.get("passed") else 0.0)
        return bool(data["passed"]), score
    raise ValueError(f"Unknown task: {task}")


def reconcile(matrix_path: Path, ledger_path: Path, verify_offline: bool = False) -> tuple[dict, list[str]]:
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    entries = [
        json.loads(line)
        for line in ledger_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    errors: list[str] = []
    seen_ids: set[str] = set()
    reported_cells: dict[tuple[str, str], dict] = defaultdict(
        lambda: {
            "reported_attempts": 0,
            "passed": 0,
            "scores": [],
            "timeouts": 0,
            "agent_errors": 0,
            "infrastructure_errors": 0,
        }
    )
    pilot_counts: dict[str, int] = defaultdict(int)

    for entry in entries:
        aid = entry["attempt_id"]
        if aid in seen_ids:
            errors.append(f"Duplicate attempt_id in ledger: {aid}")
        seen_ids.add(aid)

        task = entry["task"]
        if task not in matrix["tasks"]:
            errors.append(f"Unknown task '{task}' for {aid}")
            continue
        expected_tag = matrix["tasks"][task]["frozen_tag"]
        if entry.get("task_tag") != expected_tag:
            errors.append(f"{aid}: task_tag {entry.get('task_tag')} != frozen_tag {expected_tag}")

        ev_path = ROOT / entry["evidence_path"]
        if not ev_path.exists():
            errors.append(f"{aid}: missing evidence path {entry['evidence_path']}")
        elif verify_offline and entry["status"] == "completed":
            r_passed, r_score = rescore_entry(entry)
            if r_passed != bool(entry["passed"]) or abs(r_score - float(entry["score"])) > 1e-6:
                errors.append(
                    f"{aid}: offline rescore mismatch (ledger passed={entry['passed']} score={entry['score']}, "
                    f"actual passed={r_passed} score={r_score})"
                )

        if entry["mode"] == "pilot":
            pilot_counts[task] += 1
            continue

        cell = reported_cells[(task, entry["config_id"])]
        status = entry["status"]
        if status == "infrastructure_error":
            cell["infrastructure_errors"] += 1
        else:
            cell["reported_attempts"] += 1
            if status == "timeout":
                cell["timeouts"] += 1
            elif status == "agent_error":
                cell["agent_errors"] += 1
            if entry.get("passed"):
                cell["passed"] += 1
            cell["scores"].append(float(entry.get("score", 0.0)))

    summary_rows = []
    for (task, cfg), cell in sorted(reported_cells.items()):
        denom = cell["reported_attempts"]
        mean_score = round(sum(cell["scores"]) / denom, 4) if denom else None
        summary_rows.append(
            {
                "task": task,
                "config_id": cfg,
                "passed": cell["passed"],
                "reported_attempts": denom,
                "planned_attempts": matrix["target_attempts_per_cell"],
                "mean_score": mean_score,
                "timeouts": cell["timeouts"],
                "agent_errors": cell["agent_errors"],
                "infrastructure_errors": cell["infrastructure_errors"],
            }
        )

    report = {
        "matrix": matrix["matrix_name"],
        "verified_offline": verify_offline,
        "total_ledger_entries": len(entries),
        "reported_summary": summary_rows,
        "pilot_counts_excluded_from_denominators": dict(pilot_counts),
        "errors": errors,
        "reconciled": len(errors) == 0,
    }
    return report, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=ROOT / "eval/run_matrix.json")
    parser.add_argument("--ledger", type=Path, default=ROOT / "eval/ledger.jsonl")
    parser.add_argument("--verify-offline", action="store_true")
    args = parser.parse_args()
    report, errors = reconcile(args.matrix, args.ledger, verify_offline=args.verify_offline)
    print(json.dumps(report, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
