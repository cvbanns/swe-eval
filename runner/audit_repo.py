"""Automated pre-publication audit for history, tags, bundles, secrets, and local paths (R08).

Attribution is checked by form, not by vendor name: every commit and annotated tag must
be authored and committed by the one expected identity, and no commit, tag or bundle
message may carry a co-author, generated-by or similar tool-attribution trailer or
phrase. Tool and agent names may appear freely in messages and files, since the
repository evaluates such tools.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_IDENTITY = "Caleb Olusegun Aregbesola <calebaregbesola@gmail.com>"
EXPECTED_BUNDLE_AUTHOR = "Task Author <author@example.invalid>"

SECRET_PATTERNS = [
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("github_pat", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

LOCAL_PATH_PATTERNS = [
    ("windows_user_path", re.compile(r"[A-Za-z]:\\Users\\[^\s\"']+")),
    ("windows_user_fwd", re.compile(r"[A-Za-z]:/Users/[^\s\"']+")),
    ("macos_user_path", re.compile(r"(?<![A-Za-z0-9_])/Users/[A-Za-z0-9._-]+/")),
]

FORBIDDEN_BUNDLE_SEGMENTS = {"grader", "decoys", "reference", "evidence", "alternate"}

# Any trailer that names a second author or a generating tool, in any casing, and the
# free-text forms assistants append to commits they write.
ATTRIBUTION_TRAILER = re.compile(
    r"^\s*(co-authored-by|generated-by|assisted-by|ai-generated|generated-with|commit-generated-by)\s*:", re.I | re.M
)
ATTRIBUTION_PHRASE = re.compile(r"\bgenerated (with|by|using) \[?[A-Za-z]", re.I)


def attribution_findings(message: str) -> list[str]:
    """Why a commit, tag or bundle message fails the attribution rule; empty if it passes."""
    reasons = []
    if ATTRIBUTION_TRAILER.search(message):
        reasons.append("co-author or tool-attribution trailer")
    if ATTRIBUTION_PHRASE.search(message):
        reasons.append("'generated with/by' attribution phrase")
    return reasons


def git(*args: str, cwd: Path = ROOT, binary: bool = False):
    out = subprocess.check_output(["git", "-C", str(cwd), *args])
    return out if binary else out.decode("utf-8", errors="replace")


def run_audit() -> dict:
    findings: list[str] = []

    # 1. License present
    license_path = ROOT / "LICENSE"
    if not license_path.is_file() or "MIT License" not in license_path.read_text(encoding="utf-8"):
        findings.append("Missing or invalid MIT LICENSE file")

    # 2. Commit history attribution and co-author check
    commits = git("rev-list", "HEAD").strip().splitlines()
    for sha in commits:
        raw = git("cat-file", "-p", sha)
        headers, msg = raw.split("\n\n", 1)
        if f"author {EXPECTED_IDENTITY}" not in headers:
            findings.append(f"Commit {sha[:10]} author does not match {EXPECTED_IDENTITY}")
        if f"committer {EXPECTED_IDENTITY}" not in headers:
            findings.append(f"Commit {sha[:10]} committer does not match {EXPECTED_IDENTITY}")
        for reason in attribution_findings(msg):
            findings.append(f"Commit {sha[:10]} message contains a {reason}")

    # 3. Annotated tags check
    tag_lines = git("for-each-ref", "--format=%(refname) %(objecttype) %(objectname)", "refs/tags").strip().splitlines()
    for line in tag_lines:
        if not line:
            continue
        ref, otype, oid = line.split()
        if otype == "tag":
            raw = git("cat-file", "-p", oid)
            if f"tagger {EXPECTED_IDENTITY}" not in raw:
                findings.append(f"Annotated tag {ref} has unexpected tagger")
            for reason in attribution_findings(raw.split("\n\n", 1)[-1]):
                findings.append(f"Annotated tag {ref} message contains a {reason}")

    # 4. Standalone candidate bundles hygiene
    tracked_files = git("ls-files").strip().splitlines()
    bundles = [f for f in tracked_files if f.endswith(".bundle")]
    for b in bundles:
        with tempfile.TemporaryDirectory() as td:
            cd = Path(td) / "cand"
            subprocess.run(["git", "clone", "-q", "-b", "main", str(ROOT / b), str(cd)], check=True)
            b_commits = git("rev-list", "--all", cwd=cd).strip().splitlines()
            for bc in b_commits:
                raw = git("cat-file", "-p", bc, cwd=cd)
                if f"author {EXPECTED_BUNDLE_AUTHOR}" not in raw:
                    findings.append(f"Bundle {b} commit {bc[:10]} has unexpected author")
                for reason in attribution_findings(raw.split("\n\n", 1)[-1]):
                    findings.append(f"Bundle {b} commit {bc[:10]} message contains a {reason}")
            b_files = git("ls-files", cwd=cd).strip().splitlines()
            for bf in b_files:
                parts = set(Path(bf).parts)
                if parts & FORBIDDEN_BUNDLE_SEGMENTS:
                    findings.append(f"Bundle {b} leaks restricted path {bf}")

    # 5. Tracked text files: secrets and local paths
    for rel in tracked_files:
        if rel.endswith(".bundle") or rel == "runner/audit_repo.py":
            continue
        p = ROOT / rel
        if not p.is_file():
            continue
        content = p.read_text(encoding="utf-8", errors="replace")
        for label, pat in SECRET_PATTERNS:
            if pat.search(content):
                findings.append(f"{rel}: matched secret pattern '{label}'")
        for label, pat in LOCAL_PATH_PATTERNS:
            if pat.search(content):
                findings.append(f"{rel}: matched local path pattern '{label}'")

    return {
        "commits_checked": len(commits),
        "tags_checked": len([l for l in tag_lines if l]),
        "bundles_checked": len(bundles),
        "tracked_files_checked": len(tracked_files),
        "findings": findings,
        "passed": len(findings) == 0,
    }


def main() -> int:
    result = run_audit()
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
