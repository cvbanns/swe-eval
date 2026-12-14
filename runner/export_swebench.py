"""Export the three tasks as SWE-bench-format instances, and grade SWE-bench-format predictions.

    python3 runner/export_swebench.py export OUT [--image-base IMAGE] [--build-images]
    python3 runner/export_swebench.py grade PREDS OUT

``export`` writes one instance per task to OUT/dataset/test.jsonl using the SWE-bench field
names (instance_id, repo, base_commit, patch, test_patch, problem_statement, hints_text,
created_at, version, FAIL_TO_PASS, PASS_TO_PASS, environment_setup_commit) plus
``image_name`` and a ``swe_eval`` object with the task letter, frozen tag, bundle and
replay command. The pinned candidate checkout is cloned to OUT/repos/<instance_id>/,
and OUT/images/<instance_id>/Dockerfile puts it at /testbed on top of the agent image
from runner/container/Dockerfile; --build-images builds them. Harnesses that consume
SWE-bench instances (mini-swe-agent's benchmark runner loads the directory with
``--subset OUT/dataset --split test`` and starts ``image_name``) can then run any model on
the tasks unchanged. OUT/dataset holds nothing but the instances, because such loaders
read every data file in the directory they are given.

Grading stays behavioural and offline: FAIL_TO_PASS is empty on purpose, because the
hidden graders are not repository tests. ``grade`` takes the harness's predictions
(a SWE-bench preds.json mapping instance_id to {model_patch, model_name_or_path}, or a
.jsonl of such records), writes each model_patch as a capture directory and scores it
with the frozen graders, exactly as a runner capture is scored.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

RUNNER_DIR = Path(__file__).resolve().parent
if str(RUNNER_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_DIR))

import adapters  # noqa: E402
import run_matrix  # noqa: E402

ROOT = adapters.ROOT
REPO_OWNER = "swe-eval-tasks"
REFERENCE_PATCHES = {
    "a": "tasks/reservations/reference/task-a-reference.patch",
    "b": "tasks/routing/reference/reference.patch",
    "c": "tasks/billing/reference/reference.patch",
}
REPLAY_COMMANDS = {
    "a": "python3 runner/rescore.py <patch>",
    "b": "python3 tasks/routing/replay.py <capture_or_patch>",
    "c": "python3 tasks/billing/replay.py <capture_or_patch>",
}
VISIBLE_TESTS_COMMAND = "python -m unittest discover -s tests -v"


def git(*args: str, cwd: Path) -> str:
    return subprocess.check_output(["git", "-C", str(cwd), *args], text=True)


def instance_id(task: str) -> str:
    return f"{REPO_OWNER}__{adapters.TASK_SPECS[task]['name']}-{task}"


def clone_candidate(task: str, destination: Path) -> str:
    """Fresh clone of the task's bundle at ``destination``; an earlier export's clone there is replaced."""
    spec = adapters.TASK_SPECS[task]
    if destination.exists():
        shutil.rmtree(destination, onexc=lambda fn, path, exc: (os.chmod(path, stat.S_IWRITE), fn(path)))
    subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false", "-b", "main",
                    str(ROOT / spec["bundle"]), str(destination)], check=True)
    subprocess.run(["git", "-C", str(destination), "remote", "remove", "origin"], check=True)
    revision = git("rev-parse", "HEAD", cwd=destination).strip()
    if revision != spec["starting_revision"]:
        raise ValueError(f"bundle for task {task} is at {revision}, expected {spec['starting_revision']}")
    return revision


def gold_patches(task: str) -> tuple[str, str]:
    """The reference solution as a diff rooted at the checkout: (code patch, tests patch).

    Reference patches are stored with the authoring repository's paths, so they are applied
    with whichever strip depth fits and re-diffed from the candidate checkout itself.
    """
    reference = (ROOT / REFERENCE_PATCHES[task]).resolve()
    with tempfile.TemporaryDirectory() as td:
        checkout = Path(td) / "gold"
        clone_candidate(task, checkout)
        for depth in ("1", "4"):
            if subprocess.run(["git", "-C", str(checkout), "apply", "--check", f"-p{depth}", str(reference)],
                              capture_output=True).returncode == 0:
                subprocess.run(["git", "-C", str(checkout), "apply", f"-p{depth}", str(reference)], check=True)
                break
        else:
            raise RuntimeError(f"{reference} does not apply to the task {task} candidate at any known depth")
        subprocess.run(["git", "-C", str(checkout), "add", "-A"], check=True)
        common = ["diff", "--cached", "--no-ext-diff", "--no-textconv", "--full-index"]
        code = git(*common, "--", ".", ":!tests", cwd=checkout)
        tests = git(*common, "--", "tests", cwd=checkout)
    return code, tests


def visible_test_ids(checkout: Path) -> list[str]:
    """unittest ids as `python -m unittest discover -s tests` names them: module.Class.test."""
    ids = []
    for path in sorted((checkout / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name.startswith("test"):
                        ids.append(f"{path.stem}.{node.name}.{item.name}")
    return ids


def build_instance(task: str, repos_dir: Path, image_base: str, image_prefix: str) -> dict:
    spec = adapters.TASK_SPECS[task]
    iid = instance_id(task)
    checkout = repos_dir / iid
    revision = clone_candidate(task, checkout)
    code, tests = gold_patches(task)
    created_at = git("log", "-1", "--format=%cI", f"{spec['tag']}^{{commit}}", cwd=ROOT).strip()
    return {
        "instance_id": iid,
        "repo": f"{REPO_OWNER}/{spec['name']}",
        "base_commit": revision,
        "patch": code,
        "test_patch": tests,
        "problem_statement": (checkout / "TASK.md").read_text(encoding="utf-8"),
        "hints_text": "",
        "created_at": created_at,
        "version": spec["tag"],
        "FAIL_TO_PASS": "[]",
        "PASS_TO_PASS": json.dumps(visible_test_ids(checkout)),
        "environment_setup_commit": revision,
        "image_name": f"{image_prefix}/{spec['name']}:{spec['tag']}",
        "swe_eval": {
            "task": task,
            "task_tag": spec["tag"],
            "bundle": spec["bundle"],
            "starting_revision": revision,
            "repo_dir": f"repos/{iid}",
            "image_base": image_base,
            "visible_tests_command": VISIBLE_TESTS_COMMAND,
            "replay_command": REPLAY_COMMANDS[task],
            "grading": "behavioural graders run offline on the submitted patch (replay_command); "
                       "FAIL_TO_PASS is empty because the hidden graders are not repository tests",
        },
    }


def write_dockerfile(instance: dict, images_dir: Path) -> Path:
    path = images_dir / instance["instance_id"] / "Dockerfile"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"# {instance['instance_id']} at {instance['base_commit']} on the agent image; build context is the repo clone.\n"
        f"FROM {instance['swe_eval']['image_base']}\n"
        "USER root\n"
        "RUN git config --system --add safe.directory /testbed\n"
        "COPY . /testbed/\n"
        "WORKDIR /testbed\n",
        encoding="utf-8", newline="\n",
    )
    return path


def export(out: Path, image_base: str, image_prefix: str, build_images: bool) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    repos_dir, images_dir = out / "repos", out / "images"
    instances = []
    for task in sorted(adapters.TASK_SPECS):
        instance = build_instance(task, repos_dir, image_base, image_prefix)
        dockerfile = write_dockerfile(instance, images_dir)
        if build_images:
            subprocess.run(["docker", "build", "-q", "-f", str(dockerfile), "-t", instance["image_name"],
                            str(repos_dir / instance["instance_id"])], check=True)
        instances.append(instance)
    (out / "dataset").mkdir(exist_ok=True)
    with (out / "dataset" / "test.jsonl").open("w", encoding="utf-8", newline="\n") as fp:
        for instance in instances:
            fp.write(json.dumps(instance) + "\n")
    return instances


def load_predictions(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    return list(data.values()) if isinstance(data, dict) else list(data)


def grade(predictions: Path, out: Path) -> list[dict]:
    instances = {row["instance_id"]: row for row in load_predictions(out / "dataset" / "test.jsonl")}
    grades_dir = out / "grades"
    results = []
    for pred in load_predictions(predictions):
        iid = pred["instance_id"]
        instance = instances.get(iid)
        if instance is None:
            results.append({"instance_id": iid, "status": "unknown_instance"})
            continue
        task = instance["swe_eval"]["task"]
        capture = grades_dir / iid
        if capture.exists():
            for child in capture.iterdir():
                child.unlink()
        capture.mkdir(parents=True, exist_ok=True)
        patch_text = (pred.get("model_patch") or "").replace("\r\n", "\n")
        if patch_text and not patch_text.endswith("\n"):
            patch_text += "\n"
        patch_bytes = patch_text.encode("utf-8")
        (capture / "submission.patch").write_bytes(patch_bytes)
        (capture / ".gitattributes").write_text("submission.patch -text\n", encoding="utf-8", newline="\n")
        manifest = {
            "schema_version": 3,
            "mode": "swebench-export",
            "adapter": "swebench-predictions",
            "task": task,
            "task_tag": instance["version"],
            "starting_revision": instance["base_commit"],
            "instance_id": iid,
            "requested_model": pred.get("model_name_or_path"),
            "predictions_file": predictions.name,
            "patch_sha256": hashlib.sha256(patch_bytes).hexdigest(),
            "status": "completed" if patch_bytes else "empty_patch",
        }
        (capture / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        passed, score, data = run_matrix.grade_captured(task, capture)
        (capture / "score.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
        results.append({"instance_id": iid, "task": task, "task_tag": instance["version"],
                        "model_name_or_path": pred.get("model_name_or_path"), "passed": passed, "score": score,
                        "patch_sha256": manifest["patch_sha256"], "capture": f"grades/{iid}"})
    (grades_dir / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export", help="write SWE-bench-format instances, repo clones and Dockerfiles")
    exp.add_argument("out", type=Path)
    exp.add_argument("--image-base", default="swe-eval-agent:local", help="agent image the instance images build on")
    exp.add_argument("--image-prefix", default=REPO_OWNER, help="image repository prefix for instance images")
    exp.add_argument("--build-images", action="store_true", help="docker build each instance image")
    grd = sub.add_parser("grade", help="grade SWE-bench-format predictions with the frozen graders")
    grd.add_argument("predictions", type=Path, help="preds.json (instance_id -> {model_patch, ...}) or .jsonl")
    grd.add_argument("out", type=Path, help="the export directory (reads dataset/test.jsonl, writes grades/)")
    args = parser.parse_args()

    if args.command == "export":
        instances = export(args.out, args.image_base, args.image_prefix, args.build_images)
        print(json.dumps({"instances": [{k: i[k] for k in ("instance_id", "base_commit", "version", "image_name")}
                                        for i in instances], "dataset": str(args.out / "dataset" / "test.jsonl")}, indent=2))
        return 0
    results = grade(args.predictions, args.out)
    print(json.dumps(results, indent=2))
    return 0 if all("passed" in r for r in results) else 2


if __name__ == "__main__":
    sys.exit(main())
