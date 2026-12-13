"""Replay a shared-runner Task C capture using only local files and Python."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    capture = parser.parse_args().capture.resolve()
    task = Path(__file__).resolve().parent
    manifest = json.loads((capture / "manifest.json").read_text(encoding="utf-8"))
    patch = capture / "submission.patch"
    if manifest["status"] != "completed" or not patch.stat().st_size:
        parser.error("expected a completed run with a nonempty submission")
    if hashlib.sha256(patch.read_bytes()).hexdigest() != manifest["patch_sha256"]:
        parser.error("submission patch digest differs from manifest")
    with tempfile.TemporaryDirectory() as directory:
        checkout = Path(directory) / "candidate"
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC"}}
        env.update(HOME=directory, USERPROFILE=directory, TEMP=directory, TMP=directory,
                   GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="file")
        bundle = task / "candidate/task-c-candidate.bundle"
        subprocess.run(["git", "clone", "-q", "-b", "main", str(bundle), str(checkout)],
                       env=env, check=True)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout,
                                           env=env, text=True).strip()
        if revision != manifest["starting_revision"]:
            parser.error("capture revision differs from frozen starter")
        subprocess.run(["git", "remote", "remove", "origin"], cwd=checkout, env=env, check=True)
        subprocess.run(["git", "apply", "--binary", str(patch)], cwd=checkout, env=env, check=True)
        return subprocess.run([sys.executable, "-B", str(task / "grader/grade.py"),
                               str(checkout)], cwd=checkout, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
