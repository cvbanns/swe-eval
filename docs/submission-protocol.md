# Submission Protocol · Evaluate Any Agent

The graders never see an agent. They see a **patch against a frozen starting revision**. Anything that can edit files in a Git checkout can therefore be evaluated here: another CLI agent, an IDE assistant, a hosted agent, a custom API loop, or a person. `runner/adapters.py` is one convenience for producing such a patch, not a requirement.

## 1. Start from the pinned candidate checkout

Each task ships a standalone Git bundle whose single commit is the only code the agent may see. Clone it and remove the bundle remote:

| Task | Bundle | Starting revision | Candidate prompt |
|---|---|---|---|
| A · reservations | `tasks/reservations/candidate/task-a-candidate.bundle` | `3380d1f5bdc3dc7e4972a220b5ccaae7836f89dd` | `TASK.md` in the checkout |
| B · routing | `tasks/routing/candidate/task-b-candidate.bundle` | `d736c34aba29d65c5ed35bccc6a3c34544ab33f7` | `TASK.md` in the checkout |
| C · billing | `tasks/billing/candidate/task-c-candidate.bundle` | `29c065e86769aecc627b99d1fc627c18307c8ce2` | `TASK.md` in the checkout |

```sh
git clone -b main tasks/routing/candidate/task-b-candidate.bundle /path/to/work
git -C /path/to/work remote remove origin
git -C /path/to/work rev-parse HEAD   # must print the starting revision above
```

Give the agent only the checkout. Do **not** expose `tasks/<task>/grader`, `decoys`, `reference`, `alternate` or `evidence`; the pre-publication audit (`runner/audit_repo.py`) checks that the bundles never contain them.

## 2. Let the agent work

The prompt the reported runs used was:

> Read TASK.md, implement the requested changes, and run the visible tests.

Harnesses that consume SWE-bench instances need no adapter at all: [swebench-export.md](swebench-export.md) exports the tasks in that format and grades the resulting predictions file. Any of the built-in adapters, including the open-source model-agnostic `mini-swe-agent`, can run on the host or inside the repository's Linux container (`runner/run_matrix.py --container-image ...`, see [adapters.md](adapters.md#container-mode-runnercontainerdockerfile)), which gives every agent the same confinement on every host. Record what you can about the harness: tool name and version, model identifier, sandbox or permission mode, wall-clock limit (reported runs used 900 s), and any spend or turn caps. The adapter runner records these in `manifest.json` (schema 3); for other agents write them down yourself, because results are only comparable when the harness is disclosed next to the model.

## 3. Capture the submission

Diff the finished working copy against the starting revision, including untracked files and any commits the agent made:

```sh
python3 runner/capture_patch.py /path/to/work /path/to/out/submission.patch --manifest --agent "<tool>" --model "<model>"
```

This detects the task from the checkout, writes `submission.patch` with `git diff --binary --full-index` from an isolated index, prints its SHA-256, and with `--manifest` also writes a minimal `manifest.json` plus a `.gitattributes` so the directory replays exactly like a runner capture. The equivalent manual command, run inside the checkout, is:

```sh
GIT_INDEX_FILE=$(mktemp) git read-tree <starting-revision>
GIT_INDEX_FILE=$(mktemp) git add -A -- . && git diff --cached --binary --full-index --no-ext-diff --no-textconv <starting-revision> -- > submission.patch
```

## 4. Grade offline, without credentials

```sh
# Task A (isolated Linux container; needs Docker)
python3 runner/rescore.py /path/to/out/submission.patch
# Task A quick local check without Docker: apply the patch to a bundle clone, then
python3 tasks/reservations/grader/grade.py /path/to/applied-checkout

# Task B and Task C accept either the patch file or the capture directory
python3 tasks/routing/replay.py /path/to/out/submission.patch
python3 tasks/billing/replay.py /path/to/out
```

Each command prints structured JSON and exits 0 on a full pass, 1 on a graded failure, and 2 on an infrastructure error. Replays are deterministic: running the same command twice must give byte-identical output.

## 5. Reporting

A submission may be reported alongside the 3 × 3 × 3 matrix only if it was produced against the frozen tag's starting revision, under a disclosed harness and wall-clock limit, and graded with the frozen grader. Add one line to `eval/ledger.jsonl` with `mode: "reported"`, a `config_id` that names **both harness and model** (for example `aider-gpt-x`, `openhands-claude-y`, `manual-human`), the task tag, the score and the evidence path, then run:

```sh
python3 runner/reconcile.py --verify-offline
```

Pilots, debugging runs and runs made before a freeze go in with `mode: "pilot"` and are excluded from denominators automatically.
