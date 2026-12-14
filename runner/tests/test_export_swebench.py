"""The SWE-bench export round trip: instances carry the pinned tasks, and predictions grade."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

RUNNER_DIR = Path(__file__).resolve().parents[1]
if str(RUNNER_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_DIR))

import adapters  # noqa: E402
import export_swebench  # noqa: E402

SWEBENCH_FIELDS = ("instance_id", "repo", "base_commit", "patch", "test_patch", "problem_statement", "hints_text",
                   "created_at", "version", "FAIL_TO_PASS", "PASS_TO_PASS", "environment_setup_commit")


class SwebenchExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.out = Path(cls.tmp.name) / "export"
        cls.instances = export_swebench.export(cls.out, image_base="swe-eval-agent:test", image_prefix="swe-eval-tasks",
                                               build_images=False)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_one_instance_per_task_with_swebench_fields_and_pinned_revisions(self) -> None:
        self.assertEqual([p.name for p in (self.out / "dataset").iterdir()], ["test.jsonl"],
                         "dataset loaders read every file in the directory, so it must hold only the instances")
        rows = [json.loads(line) for line in (self.out / "dataset" / "test.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["swe_eval"]["task"] for r in rows], ["a", "b", "c"])
        for row in rows:
            task = row["swe_eval"]["task"]
            spec = adapters.TASK_SPECS[task]
            for field in SWEBENCH_FIELDS:
                self.assertIn(field, row)
            self.assertEqual(row["base_commit"], spec["starting_revision"])
            self.assertEqual(row["environment_setup_commit"], spec["starting_revision"])
            self.assertEqual(row["version"], spec["tag"])
            self.assertEqual(row["instance_id"], f"swe-eval-tasks__{spec['name']}-{task}")
            self.assertEqual(json.loads(row["FAIL_TO_PASS"]), [])
            self.assertTrue(json.loads(row["PASS_TO_PASS"]), "visible tests must be listed")
            self.assertTrue(row["problem_statement"].strip())
            self.assertTrue(row["patch"].startswith("diff --git a/"), "gold patch must be rooted at the checkout")
            self.assertNotIn("tasks/", row["patch"], "authoring-repository paths must be stripped")
            self.assertEqual(row["image_name"], f"swe-eval-tasks/{spec['name']}:{spec['tag']}")
            repo = self.out / "repos" / row["instance_id"]
            head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            self.assertEqual(head, spec["starting_revision"])
            self.assertTrue((repo / "TASK.md").is_file())
            self.assertFalse((repo / "grader").exists())
            dockerfile = (self.out / "images" / row["instance_id"] / "Dockerfile").read_text(encoding="utf-8")
            self.assertIn("FROM swe-eval-agent:test", dockerfile)
            self.assertIn("WORKDIR /testbed", dockerfile)

    def test_gold_patches_apply_to_the_repo_clones(self) -> None:
        for row in self.instances:
            with self.subTest(instance=row["instance_id"]):
                repo = self.out / "repos" / row["instance_id"]
                for text in (row["patch"], row["test_patch"]):
                    if text:
                        check = subprocess.run(["git", "-C", str(repo), "apply", "--check"], input=text.encode("utf-8"),
                                               capture_output=True)
                        self.assertEqual(check.returncode, 0, check.stderr.decode(errors="replace"))

    def test_gold_predictions_grade_as_passes_and_an_empty_prediction_fails(self) -> None:
        preds = {row["instance_id"]: {"instance_id": row["instance_id"], "model_name_or_path": "gold",
                                      "model_patch": row["patch"] + row["test_patch"]} for row in self.instances}
        preds["swe-eval-tasks__routing-b"]["model_patch"] = ""
        preds_path = self.out / "preds.json"
        preds_path.write_text(json.dumps(preds), encoding="utf-8")
        results = {r["instance_id"]: r for r in export_swebench.grade(preds_path, self.out)}
        self.assertTrue(results["swe-eval-tasks__reservations-a"]["passed"])
        self.assertEqual(results["swe-eval-tasks__reservations-a"]["score"], 1.0)
        self.assertTrue(results["swe-eval-tasks__billing-c"]["passed"])
        self.assertFalse(results["swe-eval-tasks__routing-b"]["passed"])
        capture = self.out / "grades" / "swe-eval-tasks__billing-c"
        for name in ("submission.patch", "manifest.json", "score.json", ".gitattributes"):
            self.assertTrue((capture / name).is_file(), name)
        manifest = json.loads((capture / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["task_tag"], adapters.TASK_SPECS["c"]["tag"])
        self.assertEqual(manifest["requested_model"], "gold")
        self.assertTrue((self.out / "grades" / "results.json").is_file())


if __name__ == "__main__":
    unittest.main()
