"""Prepare a Task A checkout. Add --run to start the installed Codex agent."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="use existing ChatGPT access")
    parser.add_argument("--bundle", type=Path, help="override the candidate bundle location")
    args = parser.parse_args()
    bundled = Path(__file__).resolve().with_name("task-a-candidate.bundle")
    if not bundled.exists():
        bundled = Path(__file__).resolve().parents[1] / "tasks/reservations/candidate/task-a-candidate.bundle"
    bundle = (args.bundle or bundled).resolve(strict=True)
    codex = shutil.which("codex")
    if not codex:
        parser.exit(1, "Codex CLI is required.\n")
    env = os.environ.copy()
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY"):
        env.pop(key, None)
    if args.run:
        status = subprocess.run([codex, "login", "status"], capture_output=True, text=True, env=env)
        if status.returncode or "chatgpt" not in (status.stdout + status.stderr).lower():
            parser.exit(1, "An active Codex ChatGPT sign-in is required.\n")
    checkout = Path(tempfile.mkdtemp(prefix="task-a-candidate-"))
    subprocess.run(["git", "clone", "-q", "-b", "main", str(bundle), str(checkout)], check=True)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=checkout, check=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if revision != "3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd":
        parser.exit(1, "Candidate revision does not match the Task A package.\n")
    print(f"Candidate checkout: {checkout}\nRevision: {revision}", flush=True)
    if args.run:
        return subprocess.run([
            codex, "exec", "--ephemeral", "--sandbox", "workspace-write",
            "Read TASK.md, implement the requested changes, and run the visible tests.",
        ], cwd=checkout, env=env).returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
