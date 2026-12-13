"""Prepare a pinned candidate checkout. Add --run to start the installed Codex agent."""
import argparse
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import json
import hashlib
from datetime import datetime, timezone


def run_agent(command, checkout, env, seconds, stdout=None, stderr=None):
    started = time.monotonic()
    with subprocess.Popen(command, cwd=checkout, env=env, stdin=subprocess.DEVNULL,
                          stdout=stdout, stderr=stderr,
                          start_new_session=os.name != "nt") as process:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateJobObjectW.restype = wintypes.HANDLE
            kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            job = kernel.CreateJobObjectW(None, None)
            if not job or not kernel.AssignProcessToJobObject(job, int(process._handle)):
                error = ctypes.get_last_error()
                process.kill()
                if job:
                    kernel.CloseHandle(job)
                raise ctypes.WinError(error)
        try:
            code = process.wait(timeout=seconds)
            status = "completed" if code == 0 else "agent_error"
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                if not kernel.TerminateJobObject(job, 124):
                    raise ctypes.WinError(ctypes.get_last_error())
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=10)
            code, status = 124, "timeout"
        finally:
            if os.name == "nt":
                kernel.CloseHandle(job)
    result = dict(status=status, exit_code=code, timeout_seconds=seconds,
                  elapsed_seconds=round(time.monotonic() - started, 3))
    print(json.dumps(result), flush=True)
    return result


def capture_run(command, checkout, env, seconds, output, revision, agent_version, model,
                file_response=False):
    output.mkdir(parents=True, exist_ok=False)
    manifest = dict(schema_version=1, started_at=datetime.now(timezone.utc).isoformat(),
                    agent_version=agent_version, requested_model=model,
                    command=command[1:-1] if file_response else command[1:],
                    interaction="file-response" if file_response else "workspace",
                    starting_revision=revision, timeout_seconds=seconds, status="starting",
                    launcher_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    manifest_path = output / "manifest.json"
    def save():
        draft = output / "manifest.tmp"
        draft.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        draft.replace(manifest_path)
    save()
    print(f"Run artifacts: {output}", flush=True)
    try:
        with (output / "trace.jsonl").open("wb") as trace, (output / "stderr.log").open("wb") as errors:
            manifest.update(run_agent(command, checkout, env, seconds, trace, errors))
        if file_response and manifest["exit_code"] == 0:
            files = json.loads((output / "response.json").read_text(encoding="utf-8"))
            for name in ("billing.py", "tests/test_billing.py"):
                (checkout / name).write_text(files[name], encoding="utf-8")
            import sys
            with (output / "visible-tests.log").open("wb") as log:
                suite = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover",
                                        "-s", "tests", "-v"], cwd=checkout, env=env,
                                       stdout=log, stderr=subprocess.STDOUT, timeout=60)
            manifest["visible_tests_exit_code"] = suite.returncode
        # Use a separate index so candidate commits, staged edits and untracked files
        # all contribute to the final working tree relative to the starting revision.
        with tempfile.TemporaryDirectory() as scratch:
            git_env = dict(os.environ, GIT_INDEX_FILE=str(Path(scratch) / "index"))
            def git(*args, **kwargs):
                return subprocess.run(["git", *args], cwd=checkout, env=git_env, check=True, **kwargs)
            git("read-tree", revision)
            git("add", "-A", "--", ".")
            patch = output / "submission.patch"
            with patch.open("wb") as stream:
                git("diff", "--cached", "--binary", "--full-index", "--no-ext-diff",
                    "--no-textconv", revision, "--", stdout=stream)
            manifest["patch_sha256"] = hashlib.sha256(patch.read_bytes()).hexdigest()
    except Exception as exc:
        manifest.update(status="infrastructure_error", error=str(exc))
        raise
    finally:
        save()
    return manifest["exit_code"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=("a", "c"), default="a")
    parser.add_argument("--file-response", action="store_true",
                        help="Task C pilot: supply starter files and capture structured edits")
    parser.add_argument("--run", action="store_true", help="use existing ChatGPT access")
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--model", help="explicit Codex model identifier")
    parser.add_argument("--catalog-model", action="store_true",
                        help="select a listed model from the signed-in CLI catalog")
    parser.add_argument("--output", type=Path, help="new directory for run artifacts")
    parser.add_argument("--bundle", type=Path, help="override the candidate bundle location")
    args = parser.parse_args()
    if args.file_response and (args.task != "c" or not args.run or not args.output):
        parser.error("--file-response requires --task c, --run and --output")
    if args.model and args.catalog_model:
        parser.error("choose either --model or --catalog-model")
    if args.timeout_seconds < 1:
        parser.error("--timeout-seconds must be positive")
    bundled = Path(__file__).resolve().with_name("task-a-candidate.bundle")
    if not bundled.exists():
        bundled = Path(__file__).resolve().parents[1] / "tasks/reservations/candidate/task-a-candidate.bundle"
    expected = "3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd"
    if args.task == "c":
        bundled = Path(__file__).resolve().parents[1] / "tasks/billing/candidate/task-c-candidate.bundle"
        expected = "29c065e86769aecc627b99d1fc627c18307c8ce2"
    bundle = (args.bundle or bundled).resolve(strict=True)
    codex = shutil.which("codex")
    if not codex and os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        bin_dir = Path(os.environ["LOCALAPPDATA"]) / "OpenAI/Codex/bin"
        installs = sorted(bin_dir.glob("*/codex.exe"), key=lambda path: path.stat().st_mtime,
                          reverse=True)
        if installs:
            codex = str(installs[0])
    if not codex:
        parser.exit(1, "Codex CLI is required.\n")
    env = os.environ.copy()
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY"):
        env.pop(key, None)
    if args.run:
        status = subprocess.run([codex, "login", "status"], capture_output=True, text=True, env=env)
        if status.returncode or "chatgpt" not in (status.stdout + status.stderr).lower():
            parser.exit(1, "An active Codex ChatGPT sign-in is required.\n")
        if args.catalog_model:
            catalog = subprocess.check_output([codex, "debug", "models"], env=env)
            data = json.loads(catalog)
            entries = data.get("models", []) if isinstance(data, dict) else data
            listed = [m for m in entries if m.get("visibility") == "list" and m.get("slug")]
            if not listed:
                parser.exit(1, "The signed-in CLI catalog returned no listed models.\n")
            args.model = min(listed, key=lambda m: m.get("priority", 9999))["slug"]
            print(f"Selected catalog model: {args.model}", flush=True)
    checkout = Path(tempfile.mkdtemp(prefix=f"task-{args.task}-candidate-"))
    subprocess.run(["git", "clone", "-q", "-b", "main", str(bundle), str(checkout)], check=True)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=checkout, check=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if revision != expected:
        parser.exit(1, f"Candidate revision does not match the Task {args.task.upper()} package.\n")
    print(f"Candidate checkout: {checkout}\nRevision: {revision}", flush=True)
    if args.run:
        command = [codex, "exec", "--json", "--ephemeral", "--sandbox", "workspace-write"]
        if args.model:
            command.extend(["--model", args.model])
        if args.file_response:
            names = ("TASK.md", "README.md", "billing.py", "tests/test_billing.py")
            starter = {name: (checkout / name).read_text(encoding="utf-8") for name in names}
            schema = Path(__file__).with_name("billing-response.schema.json")
            command.extend(["--output-schema", str(schema), "--output-last-message",
                            str(args.output.resolve() / "response.json")])
            command.append("Implement TASK.md using the starter files below. Return the full "
                           "updated Python files and a short explanation. The runner executes "
                           "the tests after applying your response. Use no tools.\n" +
                           json.dumps(starter, ensure_ascii=True))
        else:
            command.append("Read TASK.md, implement the requested changes, and run the visible tests.")
        version = subprocess.check_output([codex, "--version"], text=True, env=env).strip()
        output = args.output or checkout.with_name(checkout.name + "-run")
        return capture_run(command, checkout, env, args.timeout_seconds, output.resolve(),
                           revision, version, args.model, args.file_response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

