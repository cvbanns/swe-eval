"""Pluggable agent adapters for Tasks A, B, and C.

Supports OpenAI Codex CLI, Anthropic Claude Code CLI, Google Gemini CLI,
and a deterministic local fixture adapter for credential-free smoke testing.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from local_agent import run_agent


ROOT = Path(__file__).resolve().parents[1]

TASK_SPECS: dict[str, dict[str, str]] = {
    "a": {
        "name": "reservations",
        "tag": "task-a-v1.0.0",
        "bundle": "tasks/reservations/candidate/task-a-candidate.bundle",
        "starting_revision": "3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd",
        "grader": "tasks/reservations/grader/grade.py",
    },
    "b": {
        "name": "routing",
        "tag": "task-b-v1.0.0",
        "bundle": "tasks/routing/candidate/task-b-candidate.bundle",
        "starting_revision": "d736c34aba29d65c5ed35bccc6a3c34544ab33f7",
        "grader": "tasks/routing/grader/grade.py",
    },
    "c": {
        "name": "billing",
        "tag": "task-c-v1.0.1",
        "bundle": "tasks/billing/candidate/task-c-candidate.bundle",
        "starting_revision": "29c065e86769aecc627b99d1fc627c18307c8ce2",
        "grader": "tasks/billing/grader/grade.py",
    },
}

DEFAULT_PROMPT = "Read TASK.md, implement the requested changes, and run the visible tests."


@dataclass(frozen=True)
class AdapterSpec:
    name: str
    cli: str
    tool_access: str
    sandbox_mode: str
    supports_budget_flag: bool
    supports_json_trace: bool
    notes: str


ADAPTER_SPECS: dict[str, AdapterSpec] = {
    "codex": AdapterSpec(
        name="codex",
        cli="codex",
        tool_access="workspace shell + file edits inside sandbox",
        sandbox_mode="--sandbox workspace-write --ephemeral",
        supports_budget_flag=False,
        supports_json_trace=True,
        notes="Uses signed-in ChatGPT account or explicit model slug; wall-clock timeout enforced by runner.",
    ),
    "claude-code": AdapterSpec(
        name="claude-code",
        cli="claude",
        tool_access="workspace file edits and bash via --allowedTools",
        sandbox_mode="--permission-mode acceptEdits (isolated temp checkout)",
        supports_budget_flag=True,
        supports_json_trace=True,
        notes="Supports --max-budget-usd and --max-turns in addition to runner wall-clock timeout.",
    ),
    "gemini-cli": AdapterSpec(
        name="gemini-cli",
        cli="gemini",
        tool_access="workspace shell + file edits via headless --yolo",
        sandbox_mode="isolated temp checkout (optional --sandbox)",
        supports_budget_flag=False,
        supports_json_trace=True,
        notes="Headless prompt mode with --output-format json; wall-clock timeout enforced by runner.",
    ),
    "fixture": AdapterSpec(
        name="fixture",
        cli="python",
        tool_access="deterministic local script (smoke testing only)",
        sandbox_mode="isolated temp checkout",
        supports_budget_flag=False,
        supports_json_trace=True,
        notes="Non-model smoke adapter for verifying timeout, trace capture, and patch extraction.",
    ),
}


def resolve_executable(adapter: str, override: str | None = None) -> str | None:
    if override:
        return override
    if adapter == "fixture":
        return sys.executable
    spec = ADAPTER_SPECS[adapter]
    found = shutil.which(spec.cli)
    if found:
        return found
    if adapter == "codex" and os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        bin_dir = Path(os.environ["LOCALAPPDATA"]) / "OpenAI/Codex/bin"
        installs = sorted(bin_dir.glob("*/codex.exe"), key=lambda p: p.stat().st_mtime, reverse=True)
        if installs:
            return str(installs[0])
    return None


def effective_sandbox_mode(adapter: str) -> str:
    """The confinement the agent process actually runs under on this host."""
    if adapter == "codex":
        # On Windows, workspace-write runs child shells under a separate sandbox SID
        # that locks the host user out of modified files during patch extraction.
        return "danger-full-access" if os.name == "nt" else "workspace-write"
    return ADAPTER_SPECS[adapter].sandbox_mode


def cli_version(adapter: str, executable: str) -> str | None:
    """First line of `<cli> --version`, or the interpreter version for the fixture adapter."""
    if adapter == "fixture":
        return f"Python {platform.python_version()}"
    try:
        proc = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
        if line.strip():
            return line.strip()
    return None


def runner_revision() -> dict[str, object]:
    """Commit of this repository the runner was executed from, and whether it had local edits."""
    try:
        rev = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        dirty = bool(subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain"], text=True).strip())
    except (OSError, subprocess.SubprocessError):
        return {"runner_revision": None, "runner_dirty": None}
    return {"runner_revision": rev, "runner_dirty": dirty}


def build_command(
    adapter: str,
    executable: str,
    model: str | None = None,
    prompt: str = DEFAULT_PROMPT,
    max_budget_usd: float | None = None,
    max_turns: int | None = None,
    fixture_patch: Path | None = None,
    fixture_sleep: float = 0.0,
) -> list[str]:
    if adapter == "codex":
        sandbox_mode = effective_sandbox_mode(adapter)
        cmd = [
            executable,
            "exec",
            "--json",
            "--ephemeral",
            "--ignore-user-config",
            "--sandbox",
            sandbox_mode,
            "-c",
            'approval_policy="never"',
        ]
        if model:
            cmd.extend(["--model", model])
        cmd.append(prompt)
        return cmd

    if adapter == "claude-code":
        cmd = [
            executable,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
            "--permission-mode",
            "acceptEdits",
        ]
        if model:
            cmd.extend(["--model", model])
        if max_budget_usd is not None:
            cmd.extend(["--max-budget-usd", f"{max_budget_usd:.2f}"])
        if max_turns is not None:
            cmd.extend(["--max-turns", str(max_turns)])
        return cmd

    if adapter == "gemini-cli":
        cmd = [executable, "-p", prompt, "--output-format", "json", "--yolo"]
        if model:
            cmd.extend(["--model", model])
        return cmd

    if adapter == "fixture":
        script = (
            "import json, subprocess, sys, time; "
            f"time.sleep({fixture_sleep!r}); "
            "p = sys.argv[1] if len(sys.argv) > 1 else ''; "
            "print(json.dumps({'event': 'fixture.start', 'patch': p}), flush=True); "
            "subprocess.run(['git', 'apply', p], check=True) if p else None; "
            "print(json.dumps({'event': 'fixture.complete'}), flush=True)"
        )
        cmd = [executable, "-B", "-c", script]
        if fixture_patch is not None:
            cmd.append(str(fixture_patch.resolve()))
        return cmd

    raise ValueError(f"Unsupported adapter: {adapter}")


def sanitize_env(adapter: str, base_env: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base_env is None else base_env)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if adapter == "codex":
        for key in ("OPENAI_API_KEY", "CODEX_API_KEY"):
            env.pop(key, None)
    return env


def prepare_checkout(task: str, bundle_override: Path | None = None) -> tuple[Path, str]:
    spec = TASK_SPECS[task]
    bundle = (bundle_override or (ROOT / spec["bundle"])).resolve(strict=True)
    checkout = Path(tempfile.mkdtemp(prefix=f"task-{task}-candidate-"))
    subprocess.run(["git", "clone", "-q", "-b", "main", str(bundle), str(checkout)], check=True)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=checkout, check=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    if revision != spec["starting_revision"]:
        raise ValueError(
            f"Candidate revision {revision} does not match pinned Task {task.upper()} revision {spec['starting_revision']}"
        )
    return checkout, revision


def extract_patch(checkout: Path, revision: str, output_patch: Path) -> str:
    for cache_dir in list(checkout.rglob("__pycache__")):
        shutil.rmtree(cache_dir, ignore_errors=True)
    with tempfile.TemporaryDirectory() as scratch:
        git_env = dict(os.environ, GIT_INDEX_FILE=str(Path(scratch) / "index"))
        subprocess.run(["git", "read-tree", revision], cwd=checkout, env=git_env, check=True)
        subprocess.run(["git", "add", "-A", "--", "."], cwd=checkout, env=git_env, check=True)
        with output_patch.open("wb") as stream:
            subprocess.run(
                [
                    "git",
                    "diff",
                    "--cached",
                    "--binary",
                    "--full-index",
                    "--no-ext-diff",
                    "--no-textconv",
                    revision,
                    "--",
                ],
                cwd=checkout,
                env=git_env,
                check=True,
                stdout=stream,
            )
    return hashlib.sha256(output_patch.read_bytes()).hexdigest()


def execute_attempt(
    adapter: str,
    task: str,
    output: Path,
    model: str | None = None,
    timeout_seconds: int = 900,
    max_budget_usd: float | None = None,
    max_turns: int | None = None,
    executable_override: str | None = None,
    fixture_patch: Path | None = None,
    fixture_sleep: float = 0.0,
    mode: str = "smoke",
) -> dict:
    executable = resolve_executable(adapter, executable_override)
    if not executable:
        raise FileNotFoundError(f"CLI executable for adapter '{adapter}' was not found on PATH")

    checkout, revision = prepare_checkout(task)
    spec = TASK_SPECS[task]
    env = sanitize_env(adapter)
    cmd = build_command(
        adapter=adapter,
        executable=executable,
        model=model,
        max_budget_usd=max_budget_usd,
        max_turns=max_turns,
        fixture_patch=fixture_patch,
        fixture_sleep=fixture_sleep,
    )

    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    manifest: dict = {
        "schema_version": 3,
        "mode": mode,
        "adapter": adapter,
        "task": task,
        "task_tag": spec["tag"],
        "starting_revision": revision,
        "requested_model": model,
        "timeout_seconds": timeout_seconds,
        "max_budget_usd": max_budget_usd,
        "max_turns": max_turns,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "starting",
        "adapter_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        # Harness provenance (schema 3): everything needed to state, from evidence alone,
        # which tool, version, confinement and host produced this attempt.
        # Names only, never host paths: committed manifests must not reveal user directories.
        "executable": Path(executable).name,
        "cli_version": cli_version(adapter, executable),
        "command": [Path(cmd[0]).name, *cmd[1:]],
        "sandbox_mode": effective_sandbox_mode(adapter),
        "host": {
            "os": platform.system(),
            "os_release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        **runner_revision(),
    }
    manifest_path = output / "manifest.json"

    def save() -> None:
        draft = output / "manifest.tmp"
        draft.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        draft.replace(manifest_path)

    save()
    try:
        with (output / "trace.jsonl").open("wb") as trace, (output / "stderr.log").open("wb") as errors:
            run_result = run_agent(cmd, checkout, env, timeout_seconds, trace, errors)
        manifest.update(run_result)
        trace_text = (output / "trace.jsonl").read_text(encoding="utf-8", errors="replace").lower()
        stderr_text = (output / "stderr.log").read_text(encoding="utf-8", errors="replace").lower()
        combined = trace_text + "\n" + stderr_text
        if manifest.get("status") == "agent_error" and any(
            marker in combined
            for marker in ("usage limit", "usagelimitexceeded", "rate_limit_exceeded", "authentication required")
        ):
            manifest["status"] = "infrastructure_error"
            manifest["infrastructure_reason"] = "provider_auth_or_quota_exhaustion_before_completion"
        patch_path = output / "submission.patch"
        manifest["patch_sha256"] = extract_patch(checkout, revision, patch_path)
    except Exception as exc:
        manifest.update(status="infrastructure_error", error=str(exc))
    finally:
        save()
        shutil.rmtree(checkout, ignore_errors=True)
    return manifest
