"""Container-mode conformance: the same adapter guarantees when the agent runs in Docker.

Opt-in because it needs Docker and a built image: set SWE_EVAL_CONTAINER_IMAGE to the
image built from runner/container/Dockerfile. The suite runs the generic ``command``
adapter through the fake CLI inside the container, checks the mount, environment
forwarding, patch capture, wall-clock kill of the container and the infrastructure
classification of docker failures, and finally runs the real mini-swe-agent with its
deterministic test model, so the open-source agent is exercised end to end with no
model credentials and its result graded with the Task B replay.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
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

IMAGE = os.environ.get("SWE_EVAL_CONTAINER_IMAGE", "")
FAKE_CLI = Path(__file__).resolve().with_name("fake_cli.py")
REFERENCE_PATCH = adapters.ROOT / "tasks/routing/reference/reference.patch"
TEST_MOUNT = "/opt/swe-eval-test"
FAKE_ENV_KEYS = ("FAKE_CLI_SLEEP", "FAKE_CLI_PATCH", "FAKE_CLI_TOUCH", "FAKE_CLI_STDERR", "FAKE_CLI_EXIT")

DETERMINISTIC_CONFIG = f"""\
model:
  model_class: deterministic
  model_name: deterministic
  cost_per_call: 0.0
  outputs:
    - role: assistant
      content: Apply the prepared change.
      extra:
        cost: 0.0
        actions:
          - command: git apply {TEST_MOUNT}/reference.patch && git status --short
    - role: assistant
      content: Submit.
      extra:
        cost: 0.0
        actions:
          - command: echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT
"""


def docker_available() -> bool:
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def containers_named(prefix: str) -> list[str]:
    out = subprocess.run(["docker", "ps", "-a", "--filter", f"name={prefix}", "--format", "{{.Names}}"],
                         capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if line.strip()]


@unittest.skipUnless(IMAGE, "set SWE_EVAL_CONTAINER_IMAGE to the image built from runner/container/Dockerfile")
class ContainerRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not docker_available():
            raise unittest.SkipTest("docker is not available")
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        mount = Path(cls.tmp.name) / "mount"
        mount.mkdir()
        shutil.copy(FAKE_CLI, mount / "fake_cli.py")
        shutil.copy(REFERENCE_PATCH, mount / "reference.patch")
        (mount / "fake-cli").write_text(f'#!/bin/sh\nexec python3 -B {TEST_MOUNT}/fake_cli.py "$@"\n', encoding="ascii", newline="\n")
        (mount / "mini-deterministic").write_text(f'#!/bin/sh\nexec mini "$@" -c {TEST_MOUNT}/deterministic.yaml\n',
                                                  encoding="ascii", newline="\n")
        (mount / "deterministic.yaml").write_text(DETERMINISTIC_CONFIG, encoding="ascii", newline="\n")
        for script in ("fake-cli", "mini-deterministic"):
            (mount / script).chmod(0o755)
        cls.mount = mount
        cls.container = adapters.ContainerConfig(image=IMAGE, network="none", extra_env=FAKE_ENV_KEYS,
                                                 mounts=((str(mount), TEST_MOUNT),))
        probe = subprocess.run(["docker", "run", "--rm", "--network", "none",
                                "--mount", f"type=bind,source={mount},target={TEST_MOUNT},readonly",
                                IMAGE, "sh", "-c", f"test -x {TEST_MOUNT}/fake-cli && git --version && mini --help"],
                               capture_output=True, text=True, timeout=300)
        if probe.returncode != 0:
            raise unittest.SkipTest(f"image {IMAGE} cannot run the test mount: {probe.stderr[-500:]}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_in_container(self, adapter: str, label: str, executable: str, timeout: int = 300,
                         container: adapters.ContainerConfig | None = None, **env: str) -> tuple[dict, Path]:
        out_dir = Path(self.tmp.name) / f"{adapter}-{label}"
        values = {key: "" for key in FAKE_ENV_KEYS}
        values.update(env)
        with mock.patch.dict(os.environ, values):
            manifest = adapters.execute_attempt(
                adapter=adapter,
                task="b",
                output=out_dir,
                model=None,
                timeout_seconds=timeout,
                max_turns=5,
                executable_override=executable,
                mode="smoke",
                container=container or self.container,
            )
        return manifest, out_dir

    def test_completed_run_is_confined_to_the_mounts_and_forwards_only_listed_env(self) -> None:
        manifest, out = self.run_in_container("command", "ok", f"{TEST_MOUNT}/fake-cli",
                                              FAKE_CLI_PATCH=f"{TEST_MOUNT}/reference.patch",
                                              FAKE_CLI_TOUCH="agent-notes.txt",
                                              HOST_ONLY_SECRET="must-not-cross")
        self.assertEqual(manifest["status"], "completed", manifest.get("error"))
        start = json.loads((out / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(start["cwd"], adapters.CONTAINER_WORKSPACE)
        self.assertIn("FAKE_CLI_PATCH", start["env_keys"])
        self.assertNotIn("HOST_ONLY_SECRET", start["env_keys"], "only listed variables may enter the container")
        self.assertNotIn("PATH_HOST_MARKER", start["env_keys"])
        patch = (out / "submission.patch").read_bytes()
        self.assertIn(b"router.py", patch)
        self.assertIn(b"agent-notes.txt", patch)
        self.assertNotIn(b"__pycache__", patch)
        self.assertEqual(manifest["container"]["image"], IMAGE)
        self.assertTrue(manifest["container"]["image_id"].startswith("sha256:"))
        self.assertEqual(manifest["container"]["network"], "none")
        self.assertEqual(manifest["container"]["forwarded_env"], sorted(FAKE_ENV_KEYS))
        self.assertTrue(manifest["sandbox_mode"].startswith(f"container:{IMAGE} network=none"))
        self.assertEqual(manifest["cli_version"], "fake-cli 0.0.1")
        self.assertNotIn(os.sep + "Users" + os.sep, json.dumps(manifest), "manifest must not leak host paths")
        self.assertEqual(containers_named("swe-eval-command-ok"), [], "container must be removed after a run")

    def test_wall_clock_timeout_stops_the_container(self) -> None:
        started = time.monotonic()
        manifest, out = self.run_in_container("command", "timeout", f"{TEST_MOUNT}/fake-cli", timeout=3,
                                              FAKE_CLI_SLEEP="60")
        self.assertEqual(manifest["status"], "timeout")
        self.assertEqual(manifest["exit_code"], 124)
        self.assertLess(time.monotonic() - started, 60)
        self.assertIn("fake_cli.start", (out / "trace.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(containers_named("swe-eval-command-timeout"), [],
                         "the container must be stopped and removed when the cap kills the docker client")

    def test_docker_failures_are_infrastructure_errors_not_agent_verdicts(self) -> None:
        missing = adapters.ContainerConfig(image="swe-eval-no-such-image:0", network="none")
        manifest, _ = self.run_in_container("command", "no-image", f"{TEST_MOUNT}/fake-cli", container=missing)
        self.assertEqual(manifest["status"], "infrastructure_error")
        self.assertIn("not available locally", manifest["error"])
        manifest, _ = self.run_in_container("command", "no-program", f"{TEST_MOUNT}/does-not-exist")
        self.assertEqual(manifest["status"], "infrastructure_error")
        self.assertEqual(manifest["infrastructure_reason"], "runner_container_or_clone_failure")
        self.assertIn(manifest["exit_code"], adapters.DOCKER_CLIENT_EXIT_CODES)

    def test_mini_swe_agent_solves_task_b_end_to_end_with_its_deterministic_model(self) -> None:
        manifest, out = self.run_in_container("mini-swe-agent", "e2e", f"{TEST_MOUNT}/mini-deterministic")
        self.assertEqual(manifest["status"], "completed", (out / "stderr.log").read_text(encoding="utf-8", errors="replace")[-2000:])
        self.assertTrue(manifest["cli_version"].startswith("This is mini-swe-agent version"), manifest["cli_version"])
        self.assertEqual(manifest["command"][1:5], ["-y", "--exit-immediately", "-c", "mini.yaml"])
        self.assertIn("agent.step_limit=5", manifest["command"])
        trajectory = json.loads((out / "agent-output" / "trajectory.json").read_text(encoding="utf-8"))
        self.assertEqual(trajectory["trajectory_format"], "mini-swe-agent-1.1")
        self.assertEqual(trajectory["info"]["exit_status"], "Submitted")
        self.assertIn(b"router.py", (out / "submission.patch").read_bytes())
        replay = subprocess.run([sys.executable, "-B", str(adapters.ROOT / "tasks/routing/replay.py"), str(out)],
                                capture_output=True, text=True)
        self.assertEqual(replay.returncode, 0, replay.stdout[-800:] + replay.stderr[-800:])
        self.assertTrue(json.loads(replay.stdout)["passed"])


if __name__ == "__main__":
    unittest.main()
