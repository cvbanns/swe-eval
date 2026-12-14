"""Stand-in agent CLI for adapter conformance tests.

Behaviour is driven by environment variables (empty means unset) so one program can
impersonate any adapter's CLI:
  FAKE_CLI_SLEEP   seconds to sleep before finishing (timeout tests)
  FAKE_CLI_PATCH   patch to apply to the current checkout with git apply
  FAKE_CLI_TOUCH   untracked file to create in the checkout
  FAKE_CLI_STDERR  text to print to stderr
  FAKE_CLI_EXIT    exit status (default 0)
It prints one JSON line per event to stdout, like a real agent trace, and answers
--version or --help with a version line like a real CLI.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if sys.argv[1:] in (["--version"], ["--help"], ["-h"]):
    print("fake-cli 0.0.1")
    sys.exit(0)

# Environment variable names only (never values), so a trace can prove what was forwarded.
print(json.dumps({"event": "fake_cli.start", "pid": os.getpid(), "argv": sys.argv[1:], "cwd": os.getcwd(),
                  "env_keys": sorted(os.environ)}), flush=True)
time.sleep(float(os.environ.get("FAKE_CLI_SLEEP") or 0))
if os.environ.get("FAKE_CLI_PATCH"):
    subprocess.run(["git", "apply", os.environ["FAKE_CLI_PATCH"]], check=True)
if os.environ.get("FAKE_CLI_TOUCH"):
    Path(os.environ["FAKE_CLI_TOUCH"]).write_text("created by fake agent\n", encoding="utf-8")
    cache = Path("__pycache__")
    cache.mkdir(exist_ok=True)
    (cache / "junk.cpython-313.pyc").write_bytes(b"\x00")
if os.environ.get("FAKE_CLI_STDERR"):
    print(os.environ["FAKE_CLI_STDERR"], file=sys.stderr, flush=True)
print(json.dumps({"event": "fake_cli.complete"}), flush=True)
sys.exit(int(os.environ.get("FAKE_CLI_EXIT") or 0))
