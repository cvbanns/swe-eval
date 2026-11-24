"""Prepare a Task A checkout. Add --run to start the installed Codex agent."""
import argparse
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import json


def run_agent(command, checkout, env, seconds):
    started = time.monotonic()
    with subprocess.Popen(command, cwd=checkout, env=env,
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
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="use existing ChatGPT access")
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--bundle", type=Path, help="override the candidate bundle location")
    args = parser.parse_args()
    if args.timeout_seconds < 1:
        parser.error("--timeout-seconds must be positive")
    bundled = Path(__file__).resolve().with_name("task-a-candidate.bundle")
    if not bundled.exists():
        bundled = Path(__file__).resolve().parents[1] / "tasks/reservations/candidate/task-a-candidate.bundle"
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
    checkout = Path(tempfile.mkdtemp(prefix="task-a-candidate-"))
    subprocess.run(["git", "clone", "-q", "-b", "main", str(bundle), str(checkout)], check=True)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=checkout, check=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if revision != "3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd":
        parser.exit(1, "Candidate revision does not match the Task A package.\n")
    print(f"Candidate checkout: {checkout}\nRevision: {revision}", flush=True)
    if args.run:
        return run_agent([
            codex, "exec", "--ephemeral", "--sandbox", "workspace-write",
            "Read TASK.md, implement the requested changes, and run the visible tests.",
        ], checkout, env, args.timeout_seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

