# Agent Adapters & Configuration Comparison (`R01`)

`runner/adapters.py` provides a unified execution and artifact-capture interface across all three tasks (`a`, `b`, `c`) for three real agent CLIs plus a deterministic local smoke-test fixture adapter.

## Adapter Comparison

| Adapter | CLI | Tool Access | Sandbox / Isolation | Native Spend/Turn Caps | Trace Format | Timeout Enforcement |
|---|---|---|---|---|---|---|
| `codex` | `codex` | Workspace shell + file edits | `--sandbox workspace-write --ephemeral` in fresh temp clone on Linux/macOS; **`--sandbox danger-full-access --ephemeral` on Windows** (all 27 reported runs), because `workspace-write` runs child shells under a separate Windows SID that locks the host user out of edited files during patch capture | None (account quota / wall-clock) | JSONL (`--json`) | Runner OS job/process-group kill (`900s`) |
| `claude-code` | `claude` | Workspace shell + file edits | `--permission-mode acceptEdits` in fresh temp clone | `--max-budget-usd`, `--max-turns` | Stream JSON (`--output-format stream-json`) | Runner OS job/process-group kill (`900s`) |
| `gemini-cli` | `gemini` | Workspace shell + file edits | Headless `--yolo` in fresh temp clone | None (account/API quota / wall-clock) | JSON (`--output-format json`) | Runner OS job/process-group kill (`900s`) |
| `fixture` | `python` | Deterministic patch script (smoke tests only) | Fresh temp clone | N/A | JSONL | Runner OS job/process-group kill |

## Normalization Guarantees Across Adapters

Every adapter shares the exact same boundary guarantees implemented in `runner/adapters.py`:

1. **Clean candidate clone:** Clones only the pinned standalone bundle (`task-a-candidate.bundle`, `task-b-candidate.bundle`, or `task-c-candidate.bundle`), verifies `HEAD` matches the frozen `starting_revision`, and removes `origin`.
2. **Hard wall-clock timeout:** Enforced externally via Windows Job Object or POSIX process group (`SIGKILL`) so runaway subprocesses cannot outlive the cap.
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
