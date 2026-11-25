"""Launch one fresh Task A attempt using the exact launcher and bundle in the release tag."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

TAG = "task-a-v1.0.0"
ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", "-c", "safe.directory=" + ROOT.as_posix(),
                                    "-C", str(ROOT), *args])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for this attempt")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    commit = git("rev-parse", TAG + "^{commit}").decode().strip()
    frozen = dict(task_tag=TAG, task_commit=commit, grader_revision=commit,
                  runner_revision=commit, model="gpt-6.2-sol", timeout_seconds=900)
    if git("show", commit + ":runner/reported.py") != Path(__file__).read_bytes().replace(b"\r\n", b"\n"):
        sys.exit("Run the reporting wrapper from the tagged revision.")
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    frozen["mode"] = "preflight" if args.check_only else "reported"
    (directory / "protocol.json").write_text(json.dumps(frozen, indent=2), encoding="utf-8")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        for src, name in [("runner/local_agent.py", "local_agent.py"),
                          ("tasks/reservations/candidate/task-a-candidate.bundle", "task-a-candidate.bundle")]:
            (folder / name).write_bytes(git("show", commit + ":" + src))
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
        command = [sys.executable, "-B", str(folder / "local_agent.py")]
        if not args.check_only:
            command.extend(["--run", "--model", frozen["model"], "--timeout-seconds", "900",
                            "--output", str(directory / "capture")])
        result = subprocess.run(command, env=env)
    path = directory / "capture/manifest.json"
    if path.exists():
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest.update(frozen)
        path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    sys.exit(result.returncode)
