"""Execute pending reported attempts from eval/run_matrix.json with stop-on-quota safety (R03)."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

RUNNER_DIR = Path(__file__).resolve().parent
if str(RUNNER_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_DIR))

import adapters  # noqa: E402


ROOT = RUNNER_DIR.parent


def grade_captured(task: str, capture_dir: Path) -> tuple[bool, float, dict]:
    patch = capture_dir / "submission.patch"
    if not patch.is_file() or patch.stat().st_size == 0:
        return False, 0.0, {"passed": False, "score": 0.0, "detail": "empty_patch"}

    if task == "a":
        bundle = ROOT / "tasks/reservations/candidate/task-a-candidate.bundle"
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td) / "cand"
            subprocess.run(["git", "clone", "-q", "-b", "main", str(bundle), str(cdir)], check=True)
            ap = subprocess.run(["git", "-C", str(cdir), "apply", "--binary", str(patch)], capture_output=True, text=True)
            if ap.returncode != 0:
                return False, 0.0, {"passed": False, "score": 0.0, "detail": ap.stderr[-400:]}
            proc = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tasks/reservations/grader/grade.py"), str(cdir)],
                capture_output=True,
                text=True,
            )
            data = json.loads(proc.stdout)
            return bool(data.get("passed")), float(data.get("score", 0.0)), data

    if task == "b":
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tasks/routing/replay.py"), str(capture_dir)],
            capture_output=True,
            text=True,
        )
        data = json.loads(proc.stdout)
        return bool(data.get("passed")), float(data.get("score", 0.0)), data

    if task == "c":
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tasks/billing/replay.py"), str(capture_dir)],
            capture_output=True,
            text=True,
        )
        data = json.loads(proc.stdout)
        causes = data.get("per_cause_scores", {})
        score = round(sum(causes.values()) / len(causes), 4) if causes else (1.0 if data.get("passed") else 0.0)
        return bool(data.get("passed")), score, data

    raise ValueError(f"Unknown task: {task}")


def load_ledger(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_ledger(path: Path, entry: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as fp:
        fp.write(json.dumps(entry) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", type=Path, default=ROOT / "eval/run_matrix.json")
    parser.add_argument("--ledger", type=Path, default=ROOT / "eval/ledger.jsonl")
    parser.add_argument("--artifacts-root", type=Path, default=ROOT / "eval/runs")
    parser.add_argument("--private-traces-root", type=Path, help="optional directory outside repo for trace.jsonl and stderr.log")
    parser.add_argument("--task", choices=("a", "b", "c"), help="run only pending attempts for one task")
    parser.add_argument("--executable", help="program to run for configurations whose adapter has no CLI on PATH (e.g. the generic 'command' adapter)")
    parser.add_argument("--container-image", help="run every agent inside this Linux image (see runner/container/Dockerfile) instead of on the host; a configuration may also carry 'container_image'")
    parser.add_argument("--container-network", default="bridge", choices=("bridge", "none"), help="container network; agents need 'bridge' to reach a model API (default)")
    parser.add_argument("--container-env", action="append", default=[], metavar="NAME", help="forward this host variable into the container by name, in addition to the adapter spec's list (repeatable)")
    parser.add_argument("--container-memory", help="docker --memory limit, e.g. 4g")
    parser.add_argument("--container-cpus", help="docker --cpus limit, e.g. 2")
    parser.add_argument("--max-runs", type=int, default=30)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    entries = load_ledger(args.ledger)

    completed_counts: Counter[tuple[str, str]] = Counter()
    for e in entries:
        if e.get("mode") == "reported" and e.get("status") != "infrastructure_error":
            completed_counts[(e["task"], e["config_id"])] += 1

    target = int(matrix["target_attempts_per_cell"])
    timeout = int(matrix["per_run_timeout_seconds"])
    tasks = (args.task,) if args.task else ("a", "b", "c")

    planned: list[tuple[str, dict, int]] = []
    for task in tasks:
        for cfg in matrix["configurations"]:
            if cfg.get("status") != "active":
                continue
            done = completed_counts[(task, cfg["config_id"])]
            for num in range(done + 1, target + 1):
                planned.append((task, cfg, num))

    if args.dry_run:
        print(json.dumps({"pending_runs": len(planned), "plan": [(t, c["config_id"], n) for t, c, n in planned]}, indent=2))
        return 0

    executed = 0
    consecutive_infra = 0
    for task, cfg, num in planned:
        if executed >= args.max_runs:
            break
        attempt_id = f"task-{task}-{cfg['config_id']}-{num:03d}"
        out_dir = args.artifacts_root / attempt_id
        if out_dir.exists():
            shutil.rmtree(out_dir)

        image = cfg.get("container_image") or args.container_image
        container = adapters.ContainerConfig(
            image=image,
            network=args.container_network,
            extra_env=tuple(args.container_env),
            memory=args.container_memory,
            cpus=args.container_cpus,
        ) if image else None
        print(f"=== Running {attempt_id} ({cfg['adapter']} / {cfg['model']}{' in ' + image if image else ''}) ===", flush=True)
        manifest = adapters.execute_attempt(
            adapter=cfg["adapter"],
            task=task,
            output=out_dir,
            model=cfg["model"],
            timeout_seconds=timeout,
            executable_override=cfg.get("executable") or args.executable,
            mode="reported",
            container=container,
        )
        executed += 1

        # Move raw traces/stderr (and anything the agent wrote for the harness, such as a
        # trajectory) out of the committed evidence directory if private-traces-root is given.
        if args.private_traces_root is not None:
            trace_dst = args.private_traces_root / attempt_id
            trace_dst.mkdir(parents=True, exist_ok=True)
            for priv in ("trace.jsonl", "stderr.log", "agent-output"):
                src_f = out_dir / priv
                if src_f.exists():
                    shutil.move(str(src_f), str(trace_dst / priv))

        if manifest["status"] == "infrastructure_error":
            consecutive_infra += 1
            print(f"STOP/INFRA on {attempt_id}: {manifest.get('infrastructure_reason') or manifest.get('error')}", flush=True)
            shutil.rmtree(out_dir, ignore_errors=True)
            if manifest.get("infrastructure_reason") == "provider_auth_or_quota_exhaustion_before_completion" or consecutive_infra >= 2:
                print("Halting batch per S02 stop condition.", flush=True)
                return 2
            continue

        consecutive_infra = 0
        (out_dir / ".gitattributes").write_text("submission.patch -text\n", encoding="utf-8", newline="\n")
        passed, score, grade_data = grade_captured(task, out_dir)
        (out_dir / "score.json").write_text(json.dumps(grade_data, indent=2) + "\n", encoding="utf-8", newline="\n")

        rel_evidence = out_dir.resolve().relative_to(ROOT.resolve()).as_posix()
        record = {
            "attempt_id": attempt_id,
            "task": task,
            "task_tag": matrix["tasks"][task]["frozen_tag"],
            "config_id": cfg["config_id"],
            "mode": "reported",
            "status": manifest["status"],
            "passed": passed,
            "score": score,
            "elapsed_seconds": manifest.get("elapsed_seconds"),
            "evidence_path": rel_evidence,
        }
        append_ledger(args.ledger, record)
        print(f"RESULT {attempt_id}: status={manifest['status']} passed={passed} score={score} elapsed={manifest.get('elapsed_seconds')}s", flush=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
