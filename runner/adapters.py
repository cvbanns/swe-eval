"""Pluggable agent adapters for Tasks A, B, and C.

Every adapter is a declarative JSON spec in runner/adapter-specs/ describing how to
start one agent CLI: its argument template, the environment variables to strip,
how its sandbox is chosen per host OS, and how to probe its version. This module
renders those specs, prepares the pinned candidate checkout, enforces the
wall-clock cap (run_agent: Windows Job Object or POSIX process group), and captures the submission patch
and a schema-3 manifest. Adding an agent means adding a spec file, not code; the
generic ``command`` spec runs any program with the prompt as its only argument.

Container mode (``ContainerConfig``) runs the same rendered command inside a Linux
container with the checkout bind-mounted at /workspace, so every agent gets the
same confinement on every host instead of whatever its vendor sandbox does.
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
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone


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
    "executable", "prompt", "model", "sandbox_mode", "output_dir",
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
    env_set: tuple[tuple[str, str], ...] = ()
    container_executable: str | None = None
    container_env_pass: tuple[str, ...] = ()
    container_sandbox_mode: str | None = None


@dataclass(frozen=True)
class ContainerConfig:
    """How to confine the agent in a Linux container instead of trusting its own sandbox.

    The candidate checkout is bind-mounted read-write at /workspace and the attempt's
    agent-output directory at /output; nothing else of the host is visible. Only the
    environment variables the adapter spec lists in ``container_env_pass`` (plus any in
    ``extra_env``) are forwarded, by name, so credentials never appear on a command line.
    """
    image: str
    network: str = "bridge"
    extra_env: tuple[str, ...] = ()
    mounts: tuple[tuple[str, str], ...] = ()
    memory: str | None = None
    cpus: str | None = None
    pids_limit: int = 512


CONTAINER_WORKSPACE = "/workspace"
CONTAINER_OUTPUT = "/output"
# Exit statuses the docker client reserves for its own failures and for a command that
# could not be started inside the container; these are never the agent's verdict.
DOCKER_CLIENT_EXIT_CODES = {125, 126, 127}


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
            env_set=tuple(sorted(raw.get("env_set", {}).items())),
            container_executable=raw.get("container_executable"),
            container_env_pass=tuple(raw.get("container_env_pass", ())),
            container_sandbox_mode=raw.get("container_sandbox_mode"),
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


def effective_sandbox_mode(adapter: str, container: ContainerConfig | None = None) -> str:
    """The confinement the agent process actually runs under on this host."""
    spec = spec_for(adapter)
    if container is not None:
        return spec.container_sandbox_mode or spec.sandbox_mode
    if spec.sandbox_mode_by_os:
        return spec.sandbox_mode_by_os["nt" if os.name == "nt" else "posix"]
    return spec.sandbox_mode


def container_executable(adapter: str, override: str | None = None) -> str | None:
    """Program name resolved by PATH inside the image, or an explicit path in the image."""
    if override:
        return override
    spec = spec_for(adapter)
    if spec.container_executable:
        return spec.container_executable
    if spec.resolve == "interpreter":
        return "python3"
    return spec.cli


def container_image_id(image: str) -> str:
    """Content identifier of a local image; raises if it is absent so the attempt is an infrastructure error."""
    proc = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", image],
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise FileNotFoundError(
            f"container image {image!r} is not available locally; build it with "
            f"'docker build -f runner/container/Dockerfile -t {image} .' or pull it"
        )
    return proc.stdout.strip()


def container_launch(
    container: ContainerConfig,
    adapter: str,
    name: str,
    checkout: Path,
    agent_output: Path,
    cmd: list[str],
    env: dict[str, str],
) -> tuple[list[str], dict[str, object]]:
    """The docker argv that runs ``cmd`` in the container, and what the manifest records about it."""
    spec = spec_for(adapter)
    forwarded = sorted(k for k in {*spec.container_env_pass, *container.extra_env} if k in env)
    launch = [
        "docker", "run", "--rm", "--init", "--name", name,
        "--network", container.network,
        "--mount", f"type=bind,source={checkout},target={CONTAINER_WORKSPACE}",
        "--mount", f"type=bind,source={agent_output},target={CONTAINER_OUTPUT}",
        "--workdir", CONTAINER_WORKSPACE,
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--pids-limit", str(container.pids_limit),
    ]
    user = None
    if os.name != "nt":
        # Files the agent writes must belong to the host user so the patch can be
        # extracted and the checkout removed; the mapped user may have no $HOME.
        user = f"{os.getuid()}:{os.getgid()}"
        launch += ["--user", user, "-e", "HOME=/tmp/agent-home"]
    if container.memory:
        launch += ["--memory", container.memory]
    if container.cpus:
        launch += ["--cpus", container.cpus]
    for host_path, target in container.mounts:
        launch += ["--mount", f"type=bind,source={Path(host_path).resolve()},target={target},readonly"]
    launch += ["-e", "PYTHONDONTWRITEBYTECODE=1"]
    for key, value in spec.env_set:
        launch += ["-e", f"{key}={value}"]
    for key in forwarded:
        launch += ["-e", key]          # by name: the value comes from the client environment
    launch += [container.image, *cmd]
    record = {
        "image": container.image,
        "image_id": container_image_id(container.image),
        "network": container.network,
        "user": user or "image default",
        "forwarded_env": forwarded,
        "extra_mounts": [target for _, target in container.mounts],
        "pids_limit": container.pids_limit,
        "memory": container.memory,
        "cpus": container.cpus,
        "docker_version": _docker_version(),
    }
    return launch, record


def _docker_version() -> str | None:
    try:
        proc = subprocess.run(["docker", "version", "--format", "{{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}"],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() or None


def run_agent(command, checkout, env, seconds, stdout=None, stderr=None) -> dict:
    """Run the agent command in the checkout under a hard wall-clock cap.

    The process and everything it spawns are killed together at the cap: on Windows the
    child is placed in a Job Object that TerminateJobObject ends, elsewhere it leads a
    new session whose process group receives SIGKILL. Exit status 124 marks a timeout.
    """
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
    output_dir: str = ".",
    container: ContainerConfig | None = None,
) -> list[str]:
    spec = spec_for(adapter)
    values: dict[str, str | None] = {
        "executable": executable,
        "prompt": prompt,
        "model": model,
        "sandbox_mode": effective_sandbox_mode(adapter, container),
        "output_dir": output_dir,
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


def cli_version(adapter: str, executable: str, container: ContainerConfig | None = None) -> str | None:
    """First line of the spec's version probe, or the interpreter version; probed inside the image in container mode."""
    spec = spec_for(adapter)
    if container is not None:
        probe = ["--version"] if spec.version_probe == "interpreter" else list(spec.version_probe)
        argv = ["docker", "run", "--rm", "--network", "none"]
        for host_path, target in container.mounts:   # a program supplied through a mount must be visible
            argv += ["--mount", f"type=bind,source={Path(host_path).resolve()},target={target},readonly"]
        argv += [container.image, executable, *probe]
    elif spec.version_probe == "interpreter":
        return f"Python {platform.python_version()}"
    else:
        argv = [executable, *spec.version_probe]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=120)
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
    spec = spec_for(adapter)
    for key in spec.env_remove:
        env.pop(key, None)
    for key, value in spec.env_set:
        env[key] = value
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
    container: ContainerConfig | None = None,
) -> dict:
    if container is not None:
        executable = container_executable(adapter, executable_override)
    else:
        executable = resolve_executable(adapter, executable_override)
    if not executable:
        raise FileNotFoundError(
            f"CLI executable for adapter '{adapter}' was not found on PATH"
            + ("; pass --executable" if spec_for(adapter).cli is None else "")
        )

    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    # Files the agent is told to write for the harness (trajectories, logs) go here, apart
    # from the checkout so they never enter the patch, and apart from manifest.json.
    agent_output = output / "agent-output"
    agent_output.mkdir()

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
        output_dir=CONTAINER_OUTPUT if container is not None else str(agent_output),
        container=container,
    )
    launch, container_name = cmd, None
    if container is not None:
        container_name = re.sub(r"[^a-z0-9_.-]", "-", f"swe-eval-{output.name}-{os.getpid()}".lower())[:63]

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
        "cli_version": None if container is not None else cli_version(adapter, executable),
        # The agent command as rendered; the attempt's own output directory is shown relative.
        "command": [Path(cmd[0]).name, *(part.replace(str(agent_output), "agent-output") for part in cmd[1:])],
        "sandbox_mode": (
            f"container:{container.image} network={container.network}; agent flag: {effective_sandbox_mode(adapter, container)}"
            if container is not None else effective_sandbox_mode(adapter)
        ),
        "container": None,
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
        if container is not None:
            # A missing image or daemon is an infrastructure error, never an agent verdict.
            launch, manifest["container"] = container_launch(container, adapter, container_name, checkout, agent_output, cmd, env)
            manifest["cli_version"] = cli_version(adapter, executable, container)
            save()
        with (output / "trace.jsonl").open("wb") as trace, (output / "stderr.log").open("wb") as errors:
            run_result = run_agent(launch, checkout, env, timeout_seconds, trace, errors)
        if container_name is not None:
            # The wall-clock kill stops the docker client; the container itself is stopped
            # here. After a normal exit --rm has already removed it and this is a no-op.
            subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, timeout=60)
            if run_result["status"] == "agent_error" and run_result["exit_code"] in DOCKER_CLIENT_EXIT_CODES:
                run_result["status"] = "infrastructure_error"
                run_result["infrastructure_reason"] = "runner_container_or_clone_failure"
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
