# Agent Adapters & Configuration Comparison (`R01`)

`runner/adapters.py` provides a unified execution and artifact-capture interface across all three tasks (`a`, `b`, `c`). Each adapter is a **declarative JSON spec** in [`runner/adapter-specs/`](../runner/adapter-specs/): three vendor agent CLIs, the open-source model-agnostic `mini-swe-agent`, a deterministic local smoke-test `fixture`, and a generic `command` adapter for any program not listed. The Python module only renders specs, prepares the pinned checkout, enforces the wall-clock cap and captures the patch and manifest; adding an agent means adding a spec file, and the conformance suite (below) covers it automatically. Any adapter can run on the host or, with [container mode](#container-mode-runnercontainerdockerfile), inside one Linux container that is the same on every host.

## Adapter Spec Format

```json
{
  "name": "my-agent",
  "cli": "my-agent",
  "tool_access": "what the agent may do",
  "sandbox_mode": "human-readable confinement description",
  "sandbox_mode_by_os": {"nt": "mode-on-windows", "posix": "mode-elsewhere"},
  "argv": ["{executable}", "--prompt", "{prompt}", {"when": "model", "args": ["--model", "{model}"]}],
  "env_remove": ["SOME_API_KEY"],
  "version_probe": ["--version"],
  "windows_fallback_glob": "Vendor/Agent/bin/*/agent.exe"
}
```

- `argv` is rendered in order. A string item has placeholders substituted; an object `{"when": <option>, "args": [...]}` is emitted only when that option was supplied. Placeholders: `{executable}`, `{prompt}`, `{model}`, `{sandbox_mode}`, `{output_dir}`, `{max_budget_usd}` (two decimals), `{max_turns}`, `{fixture_patch}`, `{fixture_sleep}`. Other braces are left untouched. `{output_dir}` is the attempt's `agent-output/` directory (mounted at `/output` in container mode): files the agent is asked to write for the harness, such as a trajectory, go there and never into the patch.
- `env_set` is a map of fixed, non-secret variables the runner sets for the agent (host and container), for example to disable an interactive first-run setup.
- `sandbox_mode_by_os` is optional; when present the `nt` or `posix` value is what `effective_sandbox_mode()` returns and what the manifest records as `sandbox_mode`.
- `version_probe` is the argument list appended to the executable to obtain `cli_version`, or `"interpreter"` to record the Python version. `resolve: "interpreter"` makes the executable `sys.executable`.
- `cli: null` means the adapter cannot be found on `PATH`; pass `--executable` (`run_matrix.py`) or `executable_override` (`execute_attempt`).
- Container fields: `container_env_pass` lists the host variables forwarded **by name** into the container (credentials; nothing else crosses), `container_executable` overrides the program name resolved inside the image (default: `cli`, or `python3` for `resolve: "interpreter"`), and `container_sandbox_mode` is what `{sandbox_mode}` renders to inside the container.

### Generic `command` adapter

`command.json` runs **any program** in the candidate checkout with the prompt as its single argument: `{executable} "{prompt}"`. Point it at an IDE agent's CLI, a wrapper script around an API loop, or a shell script that drives a hosted agent. Whatever the program prints becomes `trace.jsonl`; the runner still enforces the wall-clock cap, strips nothing from the environment unless the spec says so, and captures the patch identically. In `eval/run_matrix.json` a configuration may carry an `"executable"` field, or pass `--executable` on the `run_matrix.py` command line.

### Open-source, model-agnostic `mini-swe-agent` adapter

`mini-swe-agent.json` drives [mini-swe-agent](https://mini-swe-agent.com) (MIT, from the SWE-agent authors), a bash-only agent in about a hundred lines whose model is a LiteLLM name: `openai/<model>`, `anthropic/<model>`, `gemini/<model>`, `openrouter/<model>`, `ollama/<model>`, `hosted_vllm/<model>` and so on. One adapter therefore covers every provider with the **same** scaffolding, which separates "the model" from "the vendor's agent" in a way the three vendor CLIs cannot. The spec runs `mini -y --exit-immediately -c mini.yaml -o {output_dir}/trajectory.json [-m model] [-l budget] [-c agent.step_limit=N] -t "<prompt>"`; the runner's budget and turn caps map onto the agent's own limits, and the structured trajectory (`mini-swe-agent-1.1` format) lands in `agent-output/trajectory.json` next to the console log in `trace.jsonl`. Credentials are the provider's usual variables (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, ...), which container mode forwards by name. The agent is installed in the container image below; on a host, `pip install mini-swe-agent` puts `mini` on `PATH`.

## Container Mode (`runner/container/Dockerfile`)

Container mode gives every agent one confinement that is identical on Windows, macOS and Linux, instead of trusting each vendor's sandbox (and instead of the `danger-full-access` compromise the reported Windows runs needed). The runner renders the adapter's command exactly as on the host and executes it as

```
docker run --rm --init --name swe-eval-<attempt> --network <bridge|none>
  --mount type=bind,source=<checkout>,target=/workspace
  --mount type=bind,source=<attempt>/agent-output,target=/output
  --workdir /workspace --cap-drop ALL --security-opt no-new-privileges --pids-limit 512
  [--user <uid>:<gid> -e HOME=/tmp/agent-home]   # POSIX hosts, so written files belong to the host user
  [--memory ..] [--cpus ..] -e PYTHONDONTWRITEBYTECODE=1 [-e <env_set>...] [-e <forwarded name>...]
  <image> <rendered agent command>
```

Only the checkout and the attempt's `agent-output/` are visible; only the variables the spec's `container_env_pass` (plus `--container-env NAME`) names are forwarded, by name, so no value appears on a command line or in a manifest. The wall-clock cap still kills the `docker` client through the job object or process group, and the runner then removes the named container, so the agent and everything it spawned stop with it. Docker's own exit statuses (125, 126, 127: no daemon, image or program) are classified `infrastructure_error` with reason `runner_container_or_clone_failure`, which `eval/run_matrix.json` already lists as replaceable. Patch capture happens on the host afterwards and is unchanged.

```sh
docker build -f runner/container/Dockerfile -t swe-eval-agent:local .        # git + Python 3.13 + mini-swe-agent, user "agent"
python3 runner/run_matrix.py --container-image swe-eval-agent:local --task b  # or "container_image" on a configuration
python3 runner/run_matrix.py --container-image my-vendor-image --container-network none --container-env MY_TOKEN ...
```

The manifest records a `container` object (`image`, `image_id`, `network`, `user`, `forwarded_env`, `extra_mounts`, limits, `docker_version`) and `sandbox_mode` becomes `container:<image> network=<net>; agent flag: <mode>`; `cli_version` is probed inside the image. Agents need `--network bridge` (the default) to reach a model API; `none` is for offline smoke runs. A vendor CLI is used in a container by layering it on the base image (`FROM swe-eval-agent:local`) and, for the `codex` spec, the CLI's own Linux sandbox is not relied upon: the container is the confinement and the spec requests `danger-full-access` inside it, which the manifest states.

## Adapter Comparison

| Adapter | CLI | Tool Access | Sandbox / Isolation | Native Spend/Turn Caps | Trace Format | Timeout Enforcement |
|---|---|---|---|---|---|---|
| `codex` | `codex` | Workspace shell + file edits | `--sandbox workspace-write --ephemeral` in fresh temp clone on Linux/macOS; **`--sandbox danger-full-access --ephemeral` on Windows** (all 27 reported runs), because `workspace-write` runs child shells under a separate Windows SID that locks the host user out of edited files during patch capture | None (account quota / wall-clock) | JSONL (`--json`) | Runner OS job/process-group kill (`900s`) |
| `claude-code` | `claude` | Workspace shell + file edits | `--permission-mode acceptEdits` in fresh temp clone | `--max-budget-usd`, `--max-turns` | Stream JSON (`--output-format stream-json`) | Runner OS job/process-group kill (`900s`) |
| `gemini-cli` | `gemini` | Workspace shell + file edits | Headless `--yolo` in fresh temp clone | None (account/API quota / wall-clock) | JSON (`--output-format json`) | Runner OS job/process-group kill (`900s`) |
| `mini-swe-agent` | `mini` | Bash commands in the checkout, one subshell per action | None of its own: fresh temp clone, or the runner's container | `-l` (cost) and `agent.step_limit` (turns) | Trajectory JSON (`-o`) + console log | Runner OS job/process-group kill (`900s`) |
| `fixture` | `python` | Deterministic patch script (smoke tests only) | Fresh temp clone | N/A | JSONL | Runner OS job/process-group kill |

Any row can also run in [container mode](#container-mode-runnercontainerdockerfile), where the isolation column becomes the container.

## Conformance Suite (`runner/tests/test_adapter_conformance.py`)

Every spec file is executed for real through a fake CLI (`runner/tests/fake_cli.py`, wrapped in a `.cmd` or `sh` launcher so it stands where a vendor binary would). For each adapter the suite checks: the executable is rendered first and the prompt exactly once; a completed run captures `trace.jsonl`, `stderr.log` and a `submission.patch` that includes tracked edits and untracked files but no `__pycache__`, with a matching SHA-256 and a schema-3 manifest free of host paths; a 1 s wall-clock cap kills the launcher **and** its child (status `timeout`, exit 124); a non-zero exit is `agent_error`; quota text on stderr is reclassified as `infrastructure_error`; and the environment is sanitised exactly as the spec declares. Run it with the rest of the runner tests:

```sh
python3 -B -m unittest discover -s runner/tests -v
```

`runner/tests/test_container_runner.py` repeats the guarantees in container mode and is opt-in because it needs Docker and a built image: it runs the generic `command` adapter through the fake CLI inside the container (working directory `/workspace`, only listed variables present, patch with untracked file captured, no host paths in the manifest, container removed afterwards), checks that a 3 s cap stops and removes the container, that a missing image or program is an `infrastructure_error`, and finally runs the real `mini-swe-agent` with its built-in deterministic test model, so the open agent applies a change end to end with **no model credentials** and the Task B replay grades the result as a pass.

```sh
docker build -f runner/container/Dockerfile -t swe-eval-agent:local .
SWE_EVAL_CONTAINER_IMAGE=swe-eval-agent:local python3 -B -m unittest discover -s runner/tests -p 'test_container_runner.py' -v
```

## Normalization Guarantees Across Adapters

Every adapter shares the exact same boundary guarantees implemented in `runner/adapters.py` and verified by the conformance suite:

1. **Clean candidate clone:** Clones only the pinned standalone bundle (`task-a-candidate.bundle`, `task-b-candidate.bundle`, or `task-c-candidate.bundle`) with `core.autocrlf=false`, so the working tree has the bundle's own line endings on every host, verifies `HEAD` matches the frozen `starting_revision`, and removes `origin`.
2. **Hard wall-clock timeout:** Enforced externally via Windows Job Object or POSIX process group (`SIGKILL`) so runaway subprocesses cannot outlive the cap. The conformance suite checks that a grandchild of the agent dies with the cap. Note: Microsoft Store builds of Python launched through their app-execution alias are created by the Windows app model outside any job and are the one known escape; vendor CLIs and the shells they spawn are covered. In container mode the runner additionally removes the named container after the kill, so nothing the agent started survives on any host.
3. **Uniform patch capture:** Uses an isolated `GIT_INDEX_FILE` to diff tracked edits, staged changes, and untracked files cleanly into `submission.patch` with SHA-256 verification.
4. **Separate grading boundary:** Scoring always happens offline after the agent exits, using `runner/rescore.py`, `tasks/routing/replay.py`, or `tasks/billing/replay.py` without model credentials.
5. **Explicit differences to disclose in reports:** The reported 3×3×3 matrix was executed on Windows with the CLI's OS sandbox disabled (`danger-full-access`); isolation came only from the fresh temporary checkout and the wall-clock cap. Native cost/turn caps (`claude-code` supports `--max-budget-usd` / `--max-turns`), sandbox mechanisms (`codex` OS sandbox vs. temporary checkout), and trace granularity differ across CLIs and must be reported alongside results rather than collapsed into model-only claims.

## Manifest Schema 3 · Harness Provenance

Every `manifest.json` written by `runner/adapters.py` now records, in addition to the schema-2 fields, what produced the attempt so that harness claims can be checked from evidence rather than prose:

| Field | Meaning |
|---|---|
| `executable` | File name of the agent CLI (or the Python interpreter for `fixture`); paths are deliberately omitted so manifests never reveal host directories. |
| `cli_version` | First line of `<cli> --version` at launch time. |
| `command` | The exact argument vector the runner executed, prompt included, with the executable reduced to its file name. |
| `sandbox_mode` | The confinement actually requested on this host (`danger-full-access` on Windows for `codex`, `workspace-write` elsewhere). |
| `host` | `os`, `os_release`, `machine` and `python` of the machine that ran the agent. |
| `runner_revision` / `runner_dirty` | Commit of this repository the runner ran from, and whether it had uncommitted edits. |
| `container` | `null` on the host; in container mode the image, its content id, network, user, forwarded variable names, extra mounts, limits and Docker version. |
| `adapter_spec_sha256` | SHA-256 of the adapter's JSON spec, so the exact command template is verifiable. |

The 27 reported attempts under `eval/runs/` were captured with schema 2 and therefore lack these fields; their harness is documented in the technical report instead. Submissions produced outside the runner should carry the same information, see [submission-protocol.md](submission-protocol.md).
