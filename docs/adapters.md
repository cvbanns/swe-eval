# Agent Adapters & Configuration Comparison (`R01`)

`runner/adapters.py` provides a unified execution and artifact-capture interface across all three tasks (`a`, `b`, `c`). Each adapter is a **declarative JSON spec** in [`runner/adapter-specs/`](../runner/adapter-specs/): three real agent CLIs, a deterministic local smoke-test `fixture`, and a generic `command` adapter for any program not listed. The Python module only renders specs, prepares the pinned checkout, enforces the wall-clock cap and captures the patch and manifest; adding an agent means adding a spec file, and the conformance suite (below) covers it automatically.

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

- `argv` is rendered in order. A string item has placeholders substituted; an object `{"when": <option>, "args": [...]}` is emitted only when that option was supplied. Placeholders: `{executable}`, `{prompt}`, `{model}`, `{sandbox_mode}`, `{max_budget_usd}` (two decimals), `{max_turns}`, `{fixture_patch}`, `{fixture_sleep}`. Other braces are left untouched.
- `sandbox_mode_by_os` is optional; when present the `nt` or `posix` value is what `effective_sandbox_mode()` returns and what the manifest records as `sandbox_mode`.
- `version_probe` is the argument list appended to the executable to obtain `cli_version`, or `"interpreter"` to record the Python version. `resolve: "interpreter"` makes the executable `sys.executable`.
- `cli: null` means the adapter cannot be found on `PATH`; pass `--executable` (`run_matrix.py`) or `executable_override` (`execute_attempt`).

### Generic `command` adapter

`command.json` runs **any program** in the candidate checkout with the prompt as its single argument: `{executable} "{prompt}"`. Point it at an IDE agent's CLI, a wrapper script around an API loop, or a shell script that drives a hosted agent. Whatever the program prints becomes `trace.jsonl`; the runner still enforces the wall-clock cap, strips nothing from the environment unless the spec says so, and captures the patch identically. In `eval/run_matrix.json` a configuration may carry an `"executable"` field, or pass `--executable` on the `run_matrix.py` command line.

## Adapter Comparison

| Adapter | CLI | Tool Access | Sandbox / Isolation | Native Spend/Turn Caps | Trace Format | Timeout Enforcement |
|---|---|---|---|---|---|---|
| `codex` | `codex` | Workspace shell + file edits | `--sandbox workspace-write --ephemeral` in fresh temp clone on Linux/macOS; **`--sandbox danger-full-access --ephemeral` on Windows** (all 27 reported runs), because `workspace-write` runs child shells under a separate Windows SID that locks the host user out of edited files during patch capture | None (account quota / wall-clock) | JSONL (`--json`) | Runner OS job/process-group kill (`900s`) |
| `claude-code` | `claude` | Workspace shell + file edits | `--permission-mode acceptEdits` in fresh temp clone | `--max-budget-usd`, `--max-turns` | Stream JSON (`--output-format stream-json`) | Runner OS job/process-group kill (`900s`) |
| `gemini-cli` | `gemini` | Workspace shell + file edits | Headless `--yolo` in fresh temp clone | None (account/API quota / wall-clock) | JSON (`--output-format json`) | Runner OS job/process-group kill (`900s`) |
| `fixture` | `python` | Deterministic patch script (smoke tests only) | Fresh temp clone | N/A | JSONL | Runner OS job/process-group kill |

## Conformance Suite (`runner/tests/test_adapter_conformance.py`)

Every spec file is executed for real through a fake CLI (`runner/tests/fake_cli.py`, wrapped in a `.cmd` or `sh` launcher so it stands where a vendor binary would). For each adapter the suite checks: the executable is rendered first and the prompt exactly once; a completed run captures `trace.jsonl`, `stderr.log` and a `submission.patch` that includes tracked edits and untracked files but no `__pycache__`, with a matching SHA-256 and a schema-3 manifest free of host paths; a 1 s wall-clock cap kills the launcher **and** its child (status `timeout`, exit 124); a non-zero exit is `agent_error`; quota text on stderr is reclassified as `infrastructure_error`; and the environment is sanitised exactly as the spec declares. Run it with the rest of the runner tests:

```sh
python3 -B -m unittest discover -s runner/tests -v
```

## Normalization Guarantees Across Adapters

Every adapter shares the exact same boundary guarantees implemented in `runner/adapters.py` and verified by the conformance suite:

1. **Clean candidate clone:** Clones only the pinned standalone bundle (`task-a-candidate.bundle`, `task-b-candidate.bundle`, or `task-c-candidate.bundle`), verifies `HEAD` matches the frozen `starting_revision`, and removes `origin`.
2. **Hard wall-clock timeout:** Enforced externally via Windows Job Object or POSIX process group (`SIGKILL`) so runaway subprocesses cannot outlive the cap. The conformance suite checks that a grandchild of the agent dies with the cap. Note: Microsoft Store builds of Python launched through their app-execution alias are created by the Windows app model outside any job and are the one known escape; vendor CLIs and the shells they spawn are covered.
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

The 27 reported attempts under `eval/runs/` were captured with schema 2 and therefore lack these fields; their harness is documented in the technical report instead. Submissions produced outside the runner should carry the same information, see [submission-protocol.md](submission-protocol.md).
