"""Grade Task B in a fresh working copy. Exit 0 for a full pass, 1 for a failed check."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


WORKER = Path(__file__).resolve().with_name("worker.py")


def run_visible_tests(checkout: Path) -> dict:
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=checkout,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except subprocess.TimeoutExpired:
        return {"passed": False, "outcome": "timeout"}
    return {
        "passed": proc.returncode == 0,
        "outcome": "pass" if proc.returncode == 0 else "fail",
        "exit_code": proc.returncode,
    }


def grade(source: Path) -> tuple[dict, int]:
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(tmp) / "candidate"
        shutil.copytree(source, checkout, ignore=shutil.ignore_patterns(".git", "__pycache__"))

        visible = run_visible_tests(checkout)
        try:
            proc = subprocess.run(
                [sys.executable, "-B", str(WORKER), str(checkout)],
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            return {"version": 1, "visible_tests": visible, "passed": False, "error": "timeout"}, 2

        if proc.returncode != 0 or not proc.stdout.strip():
            return {
                "version": 1,
                "visible_tests": visible,
                "passed": False,
                "error": proc.stderr[-1200:] or "worker produced no output",
            }, 2

        worker_data = json.loads(proc.stdout.splitlines()[-1])
        overall_passed = bool(visible["passed"] and worker_data["scenarios_passed"])
        report = {
            "version": 1,
            "visible_tests": visible,
            "scenarios": worker_data["scenarios"],
            "failed_constraints": worker_data["failed_constraints"],
            "passed_scenarios": worker_data["passed_scenarios"],
            "total_scenarios": worker_data["total_scenarios"],
            "score": worker_data["score"] if visible["passed"] else 0.0,
            "passed": overall_passed,
        }
        return report, (0 if overall_passed else 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    source = parser.parse_args().candidate.resolve()
    if not (source / "router.py").is_file() or not (source / "tests").is_dir():
        parser.error("expected router.py and tests/ in candidate directory")
    report, code = grade(source)
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
