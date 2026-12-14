"""Capture a submission patch from any agent's working copy of a pinned candidate checkout.

Use this when an agent was run outside runner/adapters.py (another CLI, an IDE
agent, a hosted agent, or a person). The checkout must come from one of the
standalone candidate bundles. Tracked edits, staged changes, candidate commits
and untracked files are all diffed against the frozen starting revision, exactly
as the adapter runner does, so the result can be graded with the task's replay
command and compared with the reported runs.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

RUNNER_DIR = Path(__file__).resolve().parent
if str(RUNNER_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_DIR))

import adapters  # noqa: E402

REPLAY_COMMANDS = {
    "a": "python3 runner/rescore.py {patch}",
    "b": "python3 tasks/routing/replay.py {patch}",
    "c": "python3 tasks/billing/replay.py {patch}",
}


def detect_task(checkout: Path) -> str | None:
    for task, spec in adapters.TASK_SPECS.items():
        probe = subprocess.run(
            ["git", "-C", str(checkout), "cat-file", "-e", spec["starting_revision"] + "^{commit}"],
            capture_output=True,
        )
        if probe.returncode == 0:
            return task
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("checkout", type=Path, help="working copy cloned from a candidate bundle")
    parser.add_argument("output", type=Path, help="where to write submission.patch")
    parser.add_argument("--task", choices=sorted(adapters.TASK_SPECS), help="override task detection")
    parser.add_argument("--manifest", action="store_true",
                        help="also write manifest.json next to the patch so the directory replays like a runner capture")
    parser.add_argument("--agent", default="external", help="free-text label for the agent that produced the edits")
    parser.add_argument("--model", help="free-text model identifier, if known")
    args = parser.parse_args()

    checkout = args.checkout.resolve()
    if not (checkout / ".git").exists():
        parser.error(f"{checkout} is not a Git checkout")
    task = args.task or detect_task(checkout)
    if task is None:
        parser.error("checkout does not contain any pinned candidate starting revision; pass --task")
    revision = adapters.TASK_SPECS[task]["starting_revision"]

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    digest = adapters.extract_patch(checkout, revision, output)
    size = output.stat().st_size
    result = {
        "task": task,
        "task_tag": adapters.TASK_SPECS[task]["tag"],
        "starting_revision": revision,
        "patch": str(output),
        "patch_bytes": size,
        "patch_sha256": digest,
        "replay_command": REPLAY_COMMANDS[task].format(patch=output.parent if args.manifest else output),
    }
    if args.manifest:
        manifest = {
            "schema_version": 3,
            "mode": "external",
            "adapter": args.agent,
            "task": task,
            "task_tag": result["task_tag"],
            "starting_revision": revision,
            "requested_model": args.model,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "status": "completed" if size else "agent_error",
            "patch_sha256": digest,
        }
        (output.parent / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        (output.parent / ".gitattributes").write_text("submission.patch -text\n", encoding="utf-8", newline="\n")
        result["manifest"] = str(output.parent / "manifest.json")
    print(json.dumps(result, indent=2))
    return 0 if size else 1


if __name__ == "__main__":
    sys.exit(main())
