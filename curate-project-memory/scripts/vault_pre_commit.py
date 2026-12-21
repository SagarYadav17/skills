#!/usr/bin/env python3
"""Git pre-commit check for a vault: block a commit when a staged file looks like it holds a secret.

Install it as the vault's .git/hooks/pre-commit (see references/git-sync.md). It reads the staged
content, not the working copy, and prints only file names and line numbers, never values.
"""

from __future__ import annotations

import subprocess
import sys

from check_vault_health import SECRET_PATTERNS


def git(*arguments: str) -> bytes:
    return subprocess.run(["git", *arguments], capture_output=True, check=True).stdout


def findings() -> list[str]:
    found = []
    names = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").split(b"\0")
    for name in (item.decode("utf-8", "surrogateescape") for item in names if item):
        if name.startswith(".obsidian/"):
            continue  # App settings and plugin code, not notes; minified plugins match the patterns.
        text = git("show", ":" + name).decode("utf-8", "replace")
        for number, line in enumerate(text.splitlines(), 1):
            if any(pattern.search(line) for pattern in SECRET_PATTERNS):
                found.append(f"{name}:{number}")
    return found


def main() -> int:
    found = findings()
    if not found:
        return 0
    print("Commit blocked: possible secrets in staged files (values not shown):", file=sys.stderr)
    for item in found:
        print("  " + item, file=sys.stderr)
    print("Move each value to a password manager and use a placeholder such as <in password manager>.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
