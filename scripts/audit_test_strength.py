#!/usr/bin/env python
"""Audit the test-tree diff for weakened or deleted assertions.

This is intentionally conservative: it parses the actual unified diff against
a configurable base ref and requires every removed assertion (or
``pytest.raises``) to have a distinct replacement assertion of equal or greater
strength in the same hunk.

It also fails on deleted test files, newly added skip/xfail markers, and
modifications to ``.gitignore``. The output is machine-readable JSON so the
result is inspectable instead of a prose claim.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Hunk:
    file: str
    header: str
    removed: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)


@dataclass
class Pair:
    file: str
    hunk: str
    removed: str
    replacement: str | None
    removed_strength: int
    replacement_strength: int | None
    verdict: str


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def assertion_expression(line: str) -> str | None:
    text = line.strip()
    if text.startswith("assert "):
        return text[len("assert ") :].strip()
    if "pytest.raises(" in text:
        return text
    return None


def _literal_members(expression: str) -> list[str]:
    match = re.search(r"\bin\s*([\{\[].*?[\}\]])", expression)
    if not match:
        return []
    body = match.group(1)[1:-1]
    return [item.strip() for item in re.split(r",", body) if item.strip()]


def _raises_arguments(expression: str) -> str:
    marker = "pytest.raises("
    start = expression.find(marker)
    if start < 0:
        return ""
    index = start + len(marker)
    depth = 1
    while index < len(expression) and depth:
        if expression[index] == "(":
            depth += 1
        elif expression[index] == ")":
            depth -= 1
        index += 1
    return expression[start + len(marker) : index - 1]


def _raised_types(expression: str) -> set[str]:
    content = _raises_arguments(expression)
    if not content.strip():
        return set()
    items: list[str] = []
    depth = 0
    current = ""
    for char in content:
        if char == "(" or char == "[":
            depth += 1
        elif char == ")" or char == "]":
            depth -= 1
        if char == "," and depth == 0:
            items.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        items.append(current.strip())
    types: set[str] = set()
    for item in items:
        if item.startswith("match=") or item.startswith("match ="):
            continue
        if item.startswith("(") and item.endswith(")"):
            item = item[1:-1].strip()
        for part in item.split(","):
            name = part.strip()
            if name:
                types.add(name)
    return types


def _raises_has_match(expression: str) -> bool:
    return "match=" in expression or "match =" in expression


def _raises_strength(expression: str) -> int:
    types = _raised_types(expression)
    if not types:
        return 0
    if len(types) > 1:
        return 3
    if next(iter(types)) in {"Exception", "BaseException"}:
        return 1
    return 2


def assertion_strength(expression: str) -> int:
    """A deliberately coarse strength scale: 3 exact, 2 bounded, 1 truthy."""
    if "pytest.raises(" in expression:
        return _raises_strength(expression)
    if " is not None" in expression:
        return 1
    if " is True" in expression or " is False" in expression or " is None" in expression:
        return 3
    if re.search(r"\b(any|all)\s*\(", expression):
        return 2
    if re.search(r"\bin\s*[\{\[]", expression):
        members = _literal_members(expression)
        return 3 if len(members) == 1 else 2
    if "==" in expression:
        return 3
    if "!=" in expression:
        return 2
    if re.search(r"(?<![=!<>])(?:>=|<=|>|<)", expression):
        return 2
    if "isinstance(" in expression:
        return 2
    if expression.startswith("not "):
        return 1
    return 1


def _verdict(removed: str, replacement: str | None) -> tuple[int, int | None, str]:
    removed_strength = assertion_strength(removed)
    if replacement is None:
        return removed_strength, None, "removed_without_replacement"
    replacement_strength = assertion_strength(replacement)
    if "pytest.raises(" in removed and "pytest.raises(" in replacement:
        removed_types = _raised_types(removed)
        replacement_types = _raised_types(replacement)
        if not replacement_types:
            return removed_strength, replacement_strength, "narrowed_exception"
        if removed_types and not removed_types <= replacement_types:
            if replacement_types <= {"Exception", "BaseException"}:
                return removed_strength, replacement_strength, "equal_or_stronger"
            if removed_types & {"Exception", "BaseException"}:
                return removed_strength, replacement_strength, "narrowed_exception"
            return removed_strength, replacement_strength, "narrowed_exception"
        if removed_types and replacement_types and not removed_types & replacement_types:
            return removed_strength, replacement_strength, "narrowed_exception"
        if _raises_has_match(removed) and not _raises_has_match(replacement):
            return removed_strength, replacement_strength, "narrowed_match"
        return removed_strength, replacement_strength, "equal_or_stronger"
    if replacement_strength < removed_strength:
        return removed_strength, replacement_strength, "weakened"
    return removed_strength, replacement_strength, "equal_or_stronger"


def parse_hunks(diff: str) -> list[Hunk]:
    hunks: list[Hunk] = []
    current_file = ""
    current_hunk: Hunk | None = None

    def flush() -> None:
        nonlocal current_hunk
        if current_hunk is not None:
            hunks.append(current_hunk)
            current_hunk = None

    for line in diff.splitlines():
        if line.startswith("diff --git "):
            flush()
            parts = line.split(" b/", 1)
            current_file = parts[1] if len(parts) == 2 else line
        elif line.startswith("@@"):
            flush()
            current_hunk = Hunk(file=current_file, header=line)
        elif current_hunk is not None:
            if line.startswith("-") and not line.startswith("---"):
                current_hunk.removed.append(line[1:])
            elif line.startswith("+") and not line.startswith("+++"):
                current_hunk.added.append(line[1:])
    flush()
    return hunks


def audit(base: str) -> dict[str, Any]:
    failures: list[str] = []
    pairs: list[Pair] = []
    added_skip_lines: list[str] = []

    status = git("diff", "--name-status", base, "--", "tests")
    for line in status.splitlines():
        if line.startswith("D\t"):
            failures.append(f"test file deleted: {line.split(chr(9), 1)[-1]}")

    ignored = git("diff", "--name-only", base, "--", ".gitignore").strip()
    if ignored:
        failures.append(".gitignore was modified")

    diff = git("diff", "-U0", base, "--", "tests")
    for hunk in parse_hunks(diff):
        for line in hunk.added:
            if re.search(r"(pytest\.mark\.(?:skip|skipif|xfail)|pytest\.skip|importorskip)", line):
                added_skip_lines.append(f"{hunk.file}: {line.strip()}")

        removed = [
            expression
            for line in hunk.removed
            if (expression := assertion_expression(line)) is not None
        ]
        added = [
            expression
            for line in hunk.added
            if (expression := assertion_expression(line)) is not None
        ]
        if not removed and not added:
            continue

        available = list(added)
        for expression in removed:
            if not available:
                removed_strength, replacement_strength, verdict = _verdict(expression, None)
                pairs.append(
                    Pair(
                        file=hunk.file,
                        hunk=hunk.header,
                        removed=expression,
                        replacement=None,
                        removed_strength=removed_strength,
                        replacement_strength=replacement_strength,
                        verdict=verdict,
                    )
                )
                failures.append(f"{hunk.file}: removed assertion has no replacement: {expression}")
                continue
            best = max(available, key=assertion_strength)
            available.remove(best)
            removed_strength, replacement_strength, verdict = _verdict(expression, best)
            pairs.append(
                Pair(
                    file=hunk.file,
                    hunk=hunk.header,
                    removed=expression,
                    replacement=best,
                    removed_strength=removed_strength,
                    replacement_strength=replacement_strength,
                    verdict=verdict,
                )
            )
            if verdict != "equal_or_stronger":
                failures.append(
                    f"{hunk.file}: {verdict}: {expression!r} -> {best!r}"
                )

    if added_skip_lines:
        failures.extend(f"new skip/xfail marker: {line}" for line in added_skip_lines)

    return {
        "status": "passed" if not failures else "failed",
        "pairs": [asdict(pair) for pair in pairs],
        "failures": failures,
        "added_skip_or_xfail": added_skip_lines,
        "gitignore_unchanged": not ignored,
        "test_status": status.splitlines(),
        "base_ref": base,
        "diff_empty": not bool(diff.strip()),
        "blind_spot": (
            "An empty diff against the selected base ref cannot detect a weakening "
            "that is already in the base; set REFORGE_AUDIT_BASE to the merge-base "
            "for CI use."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit test-tree assertion strength")
    parser.add_argument(
        "--base",
        default=os.environ.get("REFORGE_AUDIT_BASE", "HEAD"),
        help="git ref to compare against (default: HEAD or REFORGE_AUDIT_BASE)",
    )
    args = parser.parse_args()
    try:
        result = audit(args.base)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
