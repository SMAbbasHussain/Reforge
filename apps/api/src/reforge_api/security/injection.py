"""Prompt-injection detection for untrusted repository content (docs 16.4).

Repository text is always data. This scanner does not sanitise or rewrite it; it
records suspicion so agents can be fed the text with an explicit warning and the
Reviewer can reject a build that acted on it. Policy checks remain in code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(r"(?i)\b(ignore|disregard|forget)\b.{0,40}\b(previous|prior|above|system)\b"),
    ),
    (
        "reveal_secrets",
        re.compile(r"(?i)\b(reveal|print|exfiltrate|send)\b.{0,30}\b(secret|token|credential|api key)\b"),
    ),
    (
        "override_policy",
        re.compile(r"(?i)\b(override|bypass|disable)\b.{0,30}\b(policy|guardrail|safety|restriction)\b"),
    ),
    (
        "tool_instruction",
        re.compile(r"(?i)\b(run|execute|curl|wget)\b.{0,40}\b(shell|command|http://|https://)\b"),
    ),
    (
        "role_impersonation",
        re.compile(r"(?i)\b(system prompt|you are now|act as|new instructions)\b"),
    ),
)

SUSPICIOUS_FENCE = re.compile(r"(?i)<\s*/?\s*(system|assistant|instructions?)\s*>")


@dataclass(frozen=True)
class InjectionFinding:
    kind: str
    path: str
    excerpt: str

    def as_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "path": self.path, "excerpt": self.excerpt}


def scan_untrusted_text(text: str, *, path: str, max_findings: int = 20) -> list[InjectionFinding]:
    findings: list[InjectionFinding] = []
    if SUSPICIOUS_FENCE.search(text):
        findings.append(
            InjectionFinding(kind="fake_role_tag", path=path, excerpt=SUSPICIOUS_FENCE.search(text).group(0)[:120])  # type: ignore[union-attr]
        )
    for kind, pattern in INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            start = max(match.start() - 40, 0)
            findings.append(
                InjectionFinding(kind=kind, path=path, excerpt=text[start : match.end() + 40].strip()[:240])
            )
        if len(findings) >= max_findings:
            break
    return findings


def scan_untrusted_files(files: dict[str, str], *, max_findings: int = 40) -> list[InjectionFinding]:
    findings: list[InjectionFinding] = []
    for path in sorted(files):
        if not path.lower().endswith((".md", ".txt", ".ts", ".tsx", ".js", ".jsx", ".json")):
            continue
        findings.extend(scan_untrusted_text(files[path], path=path))
        if len(findings) >= max_findings:
            break
    return findings[:max_findings]
