# SWE-bench Export · Run Existing Harnesses on the Tasks

`runner/export_swebench.py` emits the three tasks in the **SWE-bench instance format**, so harnesses that already consume SWE-bench (SWE-agent, OpenHands, mini-swe-agent's benchmark runner, and others) can run any model on them without a task-specific adapter. Grading stays here, behavioural and offline: the same script scores the harness's predictions file with the frozen graders.

## Export

```sh
python3 runner/export_swebench.py export OUT [--image-base swe-eval-agent:local] [--build-images]
```

| Path | Content |
|---|---|
| `OUT/dataset/test.jsonl` | One instance per task: `instance_id` (`swe-eval-tasks__routing-b`), `repo`, `base_commit` (the pinned starting revision), `patch` (reference solution, rooted at the checkout), `test_patch`, `problem_statement` (the candidate's `TASK.md`, verbatim), `hints_text`, `created_at` (the frozen tag's date), `version` (the frozen tag), `FAIL_TO_PASS`, `PASS_TO_PASS` (the visible tests), `environment_setup_commit`, plus `image_name` and a `swe_eval` object (task letter, tag, bundle, replay command). The directory holds nothing else, because dataset loaders read every data file they find. |
| `OUT/repos/<instance_id>/` | A fresh clone of the task's candidate bundle at `base_commit`; replaced on every export. |
| `OUT/images/<instance_id>/Dockerfile` | Puts that clone at `/testbed` on top of the agent image from [`runner/container/Dockerfile`](../runner/container/Dockerfile); `--build-images` builds `image_name` (`swe-eval-tasks/<task>:<tag>`). |

`FAIL_TO_PASS` is empty **on purpose**: the hidden graders are behavioural (replay scripts), not repository tests, so SWE-bench's own evaluation harness cannot score these instances. `PASS_TO_PASS` lists the visible tests that must keep passing. Reference patches are stored with the authoring repository's paths; the export re-applies them to a candidate clone and re-diffs, so `patch` applies with `git apply` from `/testbed`.

## Run a harness

mini-swe-agent's benchmark runner, for example, loads the directory as a dataset and starts each instance's `image_name` (`mini-swe-agent` is installed by `pip install mini-swe-agent`; it needs the `datasets` package for this command):

```sh
docker build -f runner/container/Dockerfile -t swe-eval-agent:local .
python3 runner/export_swebench.py export OUT --build-images
mini-extra swebench --subset OUT/dataset --split test -o RUN -m openai/<model> -w 1
```

The runner writes `RUN/preds.json` (`instance_id` → `model_name_or_path`, `model_patch`) and one trajectory per instance. It leaves its instance containers running until they time out; remove them with `docker ps -a --filter name=minisweagent-` if you stop early.

## Grade the predictions

```sh
python3 runner/export_swebench.py grade RUN/preds.json OUT
```

For each prediction (a `preds.json` mapping, or a `.jsonl` of such records) this writes `OUT/grades/<instance_id>/` with `submission.patch`, `.gitattributes`, a `manifest.json` (`mode: swebench-export`, task tag, starting revision, model name, patch SHA-256) and `score.json`, exactly the shape of a runner capture, and scores it with the task's frozen grader through the same path `runner/run_matrix.py` uses. `OUT/grades/results.json` summarises `passed` and `score` per instance; an empty `model_patch` is a graded failure, not an error.

## Comparability

An exported run presents the task as a SWE-bench problem statement under the harness's own system prompt, scaffolding and submit protocol, not under the matrix prompt ("Read TASK.md, implement the requested changes, and run the visible tests"). Report such results next to the matrix only with a `config_id` that names the harness and model (see [submission-protocol.md](submission-protocol.md) §5), and never pooled with it.

## Verified round trip

The repository's own tests export, check that the reference patches apply to the clones, grade the reference patches as predictions (all pass) and an empty prediction (fails). On the author's machine, mini-swe-agent 2.4.6's `mini-extra swebench` loaded the exported dataset, started the three instance images, ran a deterministic test model that edited `README.md` in `/testbed` and submitted its diff, and `grade` scored all three predictions as the expected failures.
