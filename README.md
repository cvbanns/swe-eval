# SWE Eval Tasks · private reviewer snapshot

Portfolio v0.1.0 includes Task A v1.0.0 (32a1e4e), the equipment reservation consumer. Codex CLI with gpt-6.2-sol passed 1 of 1 reported attempts, scoring 1.00 across eight scenarios and five required behavior gates. Two pilots are excluded. The agent ran for 67.781 seconds. This sample supports a result for this submission only.

## Replay the reported result

From the repository root on a Linux machine with Git, Python 3.11+ and Docker, run:

    python3 runner/rescore.py tasks/reservations/evidence/reported/001/submission.patch

The Docker image must be installed or retrievable. Grading requires no model account. The [recorded score](tasks/reservations/evidence/reported/001/local-score.json) matched the [isolated Linux run](https://github.com/cvbanns/swe-eval-tasks/actions/runs/49059052563).

## Inspect the evaluation

Read the [contract](tasks/reservations/contract.md), [submission](tasks/reservations/evidence/reported/001/submission.patch), and [early-acknowledgement walkthrough](tasks/reservations/evidence/early-ack-walkthrough.md). The walkthrough uses a deliberately flawed patch because the reported submission passed.

To reproduce the validation matrix locally, use separate fresh checkouts of this snapshot for the baseline, reference and each decoy. Use Python 3.11 or newer. For the baseline run the command below directly. For a variant, first apply its authoring-tree patch with git apply, for example:

    git apply tasks/reservations/reference/task-a-reference.patch
    python3 tasks/reservations/grader/grade.py tasks/reservations/starter

The same command grades the patches under tasks/reservations/decoys and tasks/reservations/alternate. Exit 1 signals a behavioral failure. [Validation matrix](tasks/reservations/evidence/validation.json)

## Start a fresh attempt

With a supported Codex CLI signed in to the chosen ChatGPT account, Python 3.11+, and the task-a-v1.0.0 tag available, run:

    python3 runner/reported.py path/to/new-attempt-directory

The configured model is gpt-6.2-sol and the time limit is 900 seconds. This command uses account quota. Keep new run bundles private. The private reviewer snapshot includes the reported patch, manifest and score. Raw session traces, account credentials and transcripts are excluded. Publication rights for any additional material require review before a public release.
