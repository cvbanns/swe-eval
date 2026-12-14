"""Conformance suite: every adapter spec must give the same runner guarantees.

Each spec in runner/adapter-specs/ is executed for real through a fake CLI, so the
checks cover the rendered argument vector, process start-up, wall-clock kill of
the whole process tree, trace and stderr capture, patch extraction (tracked edits
and untracked files, no __pycache__), status classification and the schema-3
manifest. A new adapter is covered automatically by dropping in its spec file.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

RUNNER_DIR = Path(__file__).resolve().parents[1]
if str(RUNNER_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_DIR))

import adapters  # noqa: E402

FAKE_CLI = Path(__file__).resolve().with_name("fake_cli.py")
REFERENCE_PATCH = adapters.ROOT / "tasks/routing/reference/reference.patch"
FAKE_ENV_KEYS = ("FAKE_CLI_SLEEP", "FAKE_CLI_PATCH", "FAKE_CLI_TOUCH", "FAKE_CLI_STDERR", "FAKE_CLI_EXIT")

# Microsoft Store builds of Python are launched through an app-execution alias; the
# Windows app model creates the process outside the caller's job object, so a kill
# of the job cannot reach it. Vendor CLIs and the shells they spawn are ordinary
# processes and are covered; only this interpreter is exempt from the grandchild check.
STORE_PYTHON = os.name == "nt" and "WindowsApps" in sys.executable


def make_fake_cli(directory: Path) -> str:
    """Wrap fake_cli.py in a platform launcher so it can stand where a real CLI binary would."""
    if os.name == "nt":
        wrapper = directory / "fake-cli.cmd"
        wrapper.write_text(f'@echo off\r\n"{sys.executable}" -B "{FAKE_CLI}" %*\r\n', encoding="ascii")
    else:
        wrapper = directory / "fake-cli"
        wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{FAKE_CLI}" "$@"\n', encoding="ascii")
        wrapper.chmod(0o755)
    return str(wrapper)


def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        listing = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in listing
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_dead(pid: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.2)
    return not pid_alive(pid)


def fake_env(**values: str) -> dict[str, str]:
    env = {key: "" for key in FAKE_ENV_KEYS}
    env.update(values)
    return env


class AdapterConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # A Store-Python grandchild that escaped the job may still hold stderr.log open
        # for a few seconds; do not let that mask the real assertions.
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.cli = make_fake_cli(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_adapter(self, adapter: str, label: str, timeout: int = 60, **env: str) -> tuple[dict, Path]:
        out_dir = Path(self.tmp.name) / f"{adapter}-{label}"
        with mock.patch.dict(os.environ, fake_env(**env)):
            manifest = adapters.execute_attempt(
                adapter=adapter,
                task="b",
                output=out_dir,
                model="conformance-model",
                timeout_seconds=timeout,
                executable_override=self.cli,
                mode="smoke",
            )
        return manifest, out_dir

    def test_every_spec_renders_executable_first_and_prompt_once(self) -> None:
        for adapter in adapters.ADAPTER_SPECS:
            with self.subTest(adapter=adapter):
                cmd = adapters.build_command(adapter, "AGENT", model="m", prompt="PROMPT-MARKER",
                                             max_budget_usd=1.0, max_turns=3, fixture_patch=REFERENCE_PATCH)
                self.assertEqual(cmd[0], "AGENT")
                self.assertTrue(all(isinstance(part, str) for part in cmd))
                self.assertNotIn("{", "".join(part for part in cmd if "import " not in part),
                                 f"unrendered placeholder in {cmd}")
                if adapter != "fixture":
                    self.assertEqual(cmd.count("PROMPT-MARKER"), 1)

    def test_completed_run_captures_trace_patch_and_manifest(self) -> None:
        for adapter in adapters.ADAPTER_SPECS:
            with self.subTest(adapter=adapter):
                manifest, out = self.run_adapter(adapter, "ok", FAKE_CLI_PATCH=str(REFERENCE_PATCH),
                                                 FAKE_CLI_TOUCH="agent-notes.txt")
                self.assertEqual(manifest["status"], "completed", manifest.get("error"))
                self.assertEqual(manifest["exit_code"], 0)
                trace = (out / "trace.jsonl").read_text(encoding="utf-8")
                self.assertIn("fake_cli.start", trace)
                self.assertIn("fake_cli.complete", trace)
                patch = (out / "submission.patch").read_bytes()
                self.assertTrue(patch)
                self.assertEqual(manifest["patch_sha256"], hashlib.sha256(patch).hexdigest())
                self.assertIn(b"router.py", patch)
                self.assertIn(b"agent-notes.txt", patch, "untracked files must be captured")
                self.assertNotIn(b"__pycache__", patch, "bytecode caches must not be captured")
                self.assertEqual(manifest["schema_version"], 3)
                self.assertEqual(manifest["adapter"], adapter)
                self.assertEqual(manifest["starting_revision"], adapters.TASK_SPECS["b"]["starting_revision"])
                self.assertEqual(manifest["executable"], Path(self.cli).name)
                self.assertEqual(manifest["command"][0], Path(self.cli).name)
                self.assertEqual(manifest["sandbox_mode"], adapters.effective_sandbox_mode(adapter))
                expected_version = ("Python " if adapters.ADAPTER_SPECS[adapter].version_probe == "interpreter"
                                    else "fake-cli 0.0.1")
                self.assertTrue(manifest["cli_version"].startswith(expected_version), manifest["cli_version"])
                self.assertNotIn(os.sep + "Users" + os.sep, json.dumps(manifest), "manifest must not leak host paths")
                self.assertTrue(manifest["adapter_spec_sha256"])

    def test_wall_clock_timeout_kills_the_whole_process_tree(self) -> None:
        for adapter in adapters.ADAPTER_SPECS:
            with self.subTest(adapter=adapter):
                started = time.monotonic()
                manifest, out = self.run_adapter(adapter, "timeout", timeout=1, FAKE_CLI_SLEEP="6")
                self.assertEqual(manifest["status"], "timeout")
                self.assertEqual(manifest["exit_code"], 124)
                self.assertLess(time.monotonic() - started, 15, "launcher wrapper and child were not killed promptly")
                trace = (out / "trace.jsonl").read_text(encoding="utf-8")
                self.assertIn("fake_cli.start", trace)
                self.assertNotIn("fake_cli.complete", trace)
                # The fake CLI runs as a grandchild behind its launcher wrapper, exactly like a
                # vendor CLI that spawns a shell: it must be dead too, not just the wrapper.
                grandchild = json.loads(trace.splitlines()[0])["pid"]
                if STORE_PYTHON:
                    self.skipTest("Store Python grandchild is created outside the job by the app model; "
                                  "run the suite with a non-Store interpreter to check tree termination")
                self.assertTrue(wait_dead(grandchild, 3.0),
                                f"grandchild {grandchild} survived the wall-clock kill (sleeping 6 s)")

    def test_nonzero_exit_is_agent_error_and_quota_text_is_infrastructure_error(self) -> None:
        for adapter in adapters.ADAPTER_SPECS:
            with self.subTest(adapter=adapter):
                manifest, _ = self.run_adapter(adapter, "agent-error", FAKE_CLI_EXIT="3")
                self.assertEqual(manifest["status"], "agent_error")
                self.assertEqual(manifest["exit_code"], 3)
                manifest, out = self.run_adapter(adapter, "quota", FAKE_CLI_EXIT="2",
                                                 FAKE_CLI_STDERR="Error: usage limit reached for this account")
                self.assertEqual(manifest["status"], "infrastructure_error")
                self.assertEqual(manifest["infrastructure_reason"], "provider_auth_or_quota_exhaustion_before_completion")
                self.assertIn("usage limit", (out / "stderr.log").read_text(encoding="utf-8"))

    def test_environment_is_sanitised_per_spec(self) -> None:
        base = {"PATH": os.environ.get("PATH", ""), "OPENAI_API_KEY": "x", "CODEX_API_KEY": "y", "KEEP": "1"}
        for adapter, spec in adapters.ADAPTER_SPECS.items():
            with self.subTest(adapter=adapter):
                env = adapters.sanitize_env(adapter, base)
                self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
                self.assertEqual(env["KEEP"], "1")
                for key in spec.env_remove:
                    self.assertNotIn(key, env)
                for key in ("OPENAI_API_KEY", "CODEX_API_KEY"):
                    if key not in spec.env_remove:
                        self.assertIn(key, env)


if __name__ == "__main__":
    unittest.main()
