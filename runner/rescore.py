"""Replay a standalone candidate patch in fresh Linux containers."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", type=Path)
    args = parser.parse_args()
    task = Path(__file__).resolve().parents[1] / "tasks/reservations"
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        repo, candidate = root / "repo", root / "candidate"
        subprocess.run(["git", "clone", "-qb", "main", str(task / "candidate/task-a-candidate.bundle"),
                        str(repo)], check=True)
        revision = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        if revision != "3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd":
            raise ValueError("Unexpected baseline revision")
        if args.patch.stat().st_size:
            subprocess.run(["git", "-C", str(repo), "apply", "--index", str(args.patch.resolve())], check=True)
        tree = subprocess.check_output(["git", "-C", str(repo), "write-tree"], text=True).strip()
        archive = root / "source.zip"
        subprocess.run(["git", "-C", str(repo), "archive", "--format=zip", "-o", str(archive), tree], check=True)
        with zipfile.ZipFile(archive) as files:
            files.extractall(candidate)
        grade = subprocess.run([sys.executable, "-B", str(task / "grader/grade.py"), str(candidate),
                                "--docker-image", "python:3.13.7-slim-bookworm"], capture_output=True, text=True)
        if grade.returncode not in (0, 1) or not grade.stdout.strip():
            raise RuntimeError(grade.stderr.strip()[-1200:] or "grader produced no result")
        score = json.loads(grade.stdout)
        print(json.dumps(dict(status="graded", starting_revision=revision, result=score), indent=2))
        return grade.returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps(dict(status="infrastructure_error", detail=str(exc))))
        sys.exit(2)
