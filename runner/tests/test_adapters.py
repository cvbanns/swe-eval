"""Unit and smoke tests for multi-adapter runner (R01)."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

RUNNER_DIR = Path(__file__).resolve().parents[1]
if str(RUNNER_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_DIR))

import adapters  # noqa: E402


class AdapterTests(unittest.TestCase):
    def test_command_builders_preserve_adapter_settings(self) -> None:
        codex_cmd = adapters.build_command("codex", "codex", model="gpt-6.2-sol")
        self.assertIn("--sandbox", codex_cmd)
        self.assertIn("--ignore-user-config", codex_cmd)
        self.assertIn("gpt-6.2-sol", codex_cmd)

        claude_cmd = adapters.build_command(
            "claude-code", "claude", model="claude-sonnet-4-6", max_budget_usd=2.5, max_turns=25
        )
        self.assertIn("--output-format", claude_cmd)
        self.assertIn("stream-json", claude_cmd)
        self.assertIn("--max-budget-usd", claude_cmd)
        self.assertIn("2.50", claude_cmd)
        self.assertIn("--max-turns", claude_cmd)
        self.assertIn("25", claude_cmd)

        gemini_cmd = adapters.build_command("gemini-cli", "gemini", model="gemini-2.5-pro")
        self.assertIn("--output-format", gemini_cmd)
        self.assertIn("json", gemini_cmd)
        self.assertIn("--yolo", gemini_cmd)
        self.assertIn("gemini-2.5-pro", gemini_cmd)

    def test_fixture_smoke_capture_and_patch_extraction_task_b(self) -> None:
        ref_patch = adapters.ROOT / "tasks/routing/reference/reference.patch"
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "smoke-b"
            manifest = adapters.execute_attempt(
                adapter="fixture",
                task="b",
                output=out_dir,
                model="fixture-v1",
                timeout_seconds=30,
                fixture_patch=ref_patch,
                mode="smoke",
            )
            self.assertEqual(manifest["status"], "completed")
            self.assertEqual(manifest["exit_code"], 0)
            self.assertEqual(manifest["starting_revision"], adapters.TASK_SPECS["b"]["starting_revision"])
            self.assertTrue((out_dir / "submission.patch").stat().st_size > 0)
            self.assertTrue((out_dir / "trace.jsonl").stat().st_size > 0)
            # Schema 3 harness provenance
            self.assertEqual(manifest["schema_version"], 3)
            self.assertEqual(manifest["executable"], Path(sys.executable).name)
            self.assertEqual(manifest["command"][0], Path(sys.executable).name)
            self.assertTrue(manifest["cli_version"].startswith("Python "))
            self.assertEqual(manifest["sandbox_mode"], adapters.ADAPTER_SPECS["fixture"].sandbox_mode)
            self.assertIn(manifest["host"]["os"], {"Windows", "Linux", "Darwin"})
            self.assertIn("runner_revision", manifest)

    def test_effective_sandbox_mode_is_platform_dependent_for_codex(self) -> None:
        mode = adapters.effective_sandbox_mode("codex")
        self.assertEqual(mode, "danger-full-access" if sys.platform == "win32" else "workspace-write")
        self.assertIn(mode, adapters.build_command("codex", "codex"))

    def test_fixture_enforces_wall_clock_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "timeout-b"
            manifest = adapters.execute_attempt(
                adapter="fixture",
                task="b",
                output=out_dir,
                model="fixture-timeout",
                timeout_seconds=1,
                fixture_sleep=10.0,
                mode="smoke",
            )
            self.assertEqual(manifest["status"], "timeout")
            self.assertEqual(manifest["exit_code"], 124)


if __name__ == "__main__":
    unittest.main()
