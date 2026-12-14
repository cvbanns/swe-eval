"""Pluggable agent adapters for Tasks A, B, and C.

Every adapter is a declarative JSON spec in runner/adapter-specs/ describing how to
start one agent CLI: its argument template, the environment variables to strip,
how its sandbox is chosen per host OS, and how to probe its version. This module
renders those specs, prepares the pinned candidate checkout, enforces the
wall-clock cap through local_agent.run_agent, and captures the submission patch
and a schema-3 manifest. Adding an agent means adding a spec file, not code; the
generic ``command`` spec runs any program with the prompt as its only argument.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from local_agent import run_agent


ROOT = Path(__file__).resolve().parents[1]
SPEC_DIR = Path(__file__).resolve().with_name("adapter-specs")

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

# Placeholders an argv template may use. Anything else in braces is left untouched,
# so Python dict literals inside a fixture script survive rendering.
PLACEHOLDERS = (
    "executable", "prompt", "model", "sandbox_mode",
    "max_budget_usd", "max_turns", "fixture_patch", "fixture_sleep",
)
_PLACEHOLDER = re.compile(r"\{(" + "|".join(PLACEHOLDERS) + r")\}")


@dataclass(frozen=True)
class AdapterSpec:
    name: str
    cli: str | None
    tool_access: str
    sandbox_mode: str
    supports_budget_flag: bool
    supports_json_trace: bool
    notes: str
    argv: tuple = ()
    env_remove: tuple[str, ...] = ()
    sandbox_mode_by_os: dict[str, str] | None = None
    version_probe: object = ("--version",)
    resolve: str = "path"
    windows_fallback_glob: str | None = None
    trace_format: str = ""


def load_adapter_specs(directory: Path = SPEC_DIR) -> dict[str, AdapterSpec]:
    specs: dict[str, AdapterSpec] = {}
    for path in sorted(directory.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        argv = tuple(
            item if isinstance(item, str) else {"when": item["when"], "args": tuple(item["args"])}
            for item in raw["argv"]
        )
        probe = raw.get("version_probe", ["--version"])
        specs[raw["name"]] = AdapterSpec(
            name=raw["name"],
            cli=raw.get("cli"),
            tool_access=raw["tool_access"],
            sandbox_mode=raw["sandbox_mode"],
            supports_budget_flag=bool(raw.get("supports_budget_flag", False)),
            supports_json_trace=bool(raw.get("supports_json_trace", False)),
            notes=raw.get("notes", ""),
            argv=argv,
            env_remove=tuple(raw.get("env_remove", ())),
            sandbox_mode_by_os=raw.get("sandbox_mode_by_os"),
            version_probe=probe if isinstance(probe, str) else tuple(probe),
            resolve=raw.get("resolve", "path"),
            windows_fallback_glob=raw.get("windows_fallback_glob"),
            trace_format=raw.get("trace_format", ""),
        )
    if not specs:
        raise FileNotFoundError(f"No adapter specs found in {directory}")
    return specs


ADAPTER_SPECS: dict[str, AdapterSpec] = load_adapter_specs()


def spec_for(adapter: str) -> AdapterSpec:
    try:
        return ADAPTER_SPECS[adapter]
    except KeyError:
        raise ValueError(f"Unsupported adapter: {adapter} (known: {', '.join(sorted(ADAPTER_SPECS))})") from None


def resolve_executable(adapter: str, override: str | None = None) -> str | None:
    if override:
        return override
    spec = spec_for(adapter)
    if spec.resolve == "interpreter":
        return sys.executable
    if not spec.cli:
        return None
    found = shutil.which(spec.cli)
    if found:
        return found
    if spec.windows_fallback_glob and os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        installs = sorted(
            Path(os.environ["LOCALAPPDATA"]).glob(spec.windows_fallback_glob),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if installs:
            return str(installs[0])
    return None


def effective_sandbox_mode(adapter: str) -> str:
    """The confinement the agent process actually runs under on this host."""
    spec = spec_for(adapter)
    if spec.sandbox_mode_by_os:
        return spec.sandbox_mode_by_os["nt" if os.name == "nt" else "posix"]
    return spec.sandbox_mode


def _render(template: str, values: dict[str, str | None]) -> str:
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1)) or "", template)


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
    spec = spec_for(adapter)
    values: dict[str, str | None] = {
        "executable": executable,
        "prompt": prompt,
        "model": model,
        "sandbox_mode": effective_sandbox_mode(adapter),
        "max_budget_usd": None if max_budget_usd is None else f"{max_budget_usd:.2f}",
        "max_turns": None if max_turns is None else str(max_turns),
        "fixture_patch": None if fixture_patch is None else str(fixture_patch.resolve()),
        "fixture_sleep": repr(float(fixture_sleep)),
    }
    cmd: list[str] = []
    for item in spec.argv:
        if isinstance(item, str):
            cmd.append(_render(item, values))
        elif values.get(item["when"]) is not None:
            cmd.extend(_render(arg, values) for arg in item["args"])
    return cmd


def cli_version(adapter: str, executable: str) -> str | None:
    """First line of the spec's version probe, or the interpreter version."""
    spec = spec_for(adapter)
    if spec.version_probe == "interpreter":
        return f"Python {platform.python_version()}"
    try:
        proc = subprocess.run([executable, *spec.version_probe], capture_output=True, text=True, timeout=30)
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


def sanitize_env(adapter: str, base_env: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base_env is None else base_env)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for key in spec_for(adapter).env_remove:
        env.pop(key, None)
    return env


def prepare_checkout(task: str, bundle_override: Path | None = None) -> tuple[Path, str]:
    spec = TASK_SPECS[task]
    bundle = (bundle_override or (ROOT / spec["bundle"])).resolve(strict=True)
    checkout = Path(tempfile.mkdtemp(prefix=f"task-{task}-candidate-"))
    # The working tree keeps the bundle's own line endings on every host (a Windows
    # host would otherwise hand a Linux container CRLF files that its patches cannot
    # touch), and the setting is stored in the checkout so patch capture agrees with it.
    subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false", "-b", "main", str(bundle), str(checkout)], check=True)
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
    prompt: str = DEFAULT_PROMPT,
) -> dict:
    executable = resolve_executable(adapter, executable_override)
    if not executable:
        raise FileNotFoundError(
            f"CLI executable for adapter '{adapter}' was not found on PATH"
            + ("; pass --executable" if spec_for(adapter).cli is None else "")
        )

    checkout, revision = prepare_checkout(task)
    spec = TASK_SPECS[task]
    env = sanitize_env(adapter)
    cmd = build_command(
        adapter=adapter,
        executable=executable,
        model=model,
        prompt=prompt,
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
        "adapter_spec_sha256": hashlib.sha256((SPEC_DIR / f"{adapter}.json").read_bytes()).hexdigest(),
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
