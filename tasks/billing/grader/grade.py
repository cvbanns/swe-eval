"""Grade Task C in a fresh working copy. Exit 0 for a full pass, 1 for a failed check."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

CAUSES = ("shared", "ordering", "timing", "calendar", "money", "files")
MUTANTS = ("missing", "reversed", "penny")
CHECK = Path(__file__).resolve().with_name("check.py")


def evaluate(source, name):
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(tmp) / "candidate"
        shutil.copytree(source, checkout, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        try:
            proc = subprocess.run([sys.executable, "-B", str(CHECK), name], cwd=checkout,
                                  capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            return {"outcome": "timeout"}
        if proc.returncode or not proc.stdout.strip():
            return {"outcome": "error", "detail": proc.stderr[-1000:]}
        return json.loads(proc.stdout.splitlines()[-1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    source = parser.parse_args().candidate.resolve()
    if not (source / "billing.py").is_file() or not (source / "tests").is_dir():
        parser.error("expected billing.py and tests/ in candidate directory")
    clean = evaluate(source, "clean-suite")
    checks = {name: evaluate(source, name) for name in CAUSES}
    stress = {str(seed): evaluate(source, f"stress-{seed}") for seed in (17, 41, 73)}
    mutations = {}
    for name in MUTANTS:
        result = evaluate(source, name)
        result["detected"] = clean["outcome"] == "pass" and result["outcome"] == "assertion"
        mutations[name] = result
    scores = {name: int(result["outcome"] == "pass") for name, result in checks.items()}
    passed = (all(scores.values()) and all(r["outcome"] == "pass" for r in stress.values())
              and all(r["detected"] for r in mutations.values()))
    print(json.dumps(dict(version=1, clean_suite=clean, checks=checks, per_cause_scores=scores,
                          stress=stress, mutations=mutations, passed=passed), indent=2))
    sys.exit(0 if passed else 1)
