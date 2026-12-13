"""Replay a Task B patch or capture directory using only local files and Python."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="Path to a .patch file or a capture directory")
    target = parser.parse_args().target.resolve()
    task = Path(__file__).resolve().parent
    bundle = task / "candidate/task-b-candidate.bundle"

    expected_rev: str | None = None
    if target.is_dir():
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        patch = target / "submission.patch"
        if manifest["status"] != "completed" or not patch.stat().st_size:
            parser.error("expected a completed run with a nonempty submission")
        if hashlib.sha256(patch.read_bytes()).hexdigest() != manifest["patch_sha256"]:
            parser.error("submission patch digest differs from manifest")
        expected_rev = manifest["starting_revision"]
    elif target.is_file():
        patch = target
    else:
        parser.error(f"target not found: {target}")

    with tempfile.TemporaryDirectory() as directory:
        checkout = Path(directory) / "candidate"
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC"}
        }
        env.update(
            HOME=directory,
            USERPROFILE=directory,
            TEMP=directory,
            TMP=directory,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            GIT_ALLOW_PROTOCOL="file",
        )
        subprocess.run(["git", "clone", "-q", "-b", "main", str(bundle), str(checkout)], env=env, check=True)
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, env=env, text=True).strip()
        if expected_rev is not None and revision != expected_rev:
            parser.error("capture revision differs from frozen starter")
        subprocess.run(["git", "remote", "remove", "origin"], cwd=checkout, env=env, check=True)
        if patch.stat().st_size:
            subprocess.run(["git", "apply", "--binary", str(patch)], cwd=checkout, env=env, check=True)
        return subprocess.run(
            [sys.executable, "-B", str(task / "grader/grade.py"), str(checkout)],
            cwd=checkout,
            env=env,
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
