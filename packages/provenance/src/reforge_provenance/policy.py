"""Deterministic SPDX license policy engine (ADR 0010, docs 16.6).

Legal compatibility is decided here by a matrix, never by a model. The engine is
default-deny: missing, ``NOASSERTION``, unknown and copyleft-incompatible inputs
never become automatically reusable. ``allowed`` means "compose without a human
decision"; ``requires_approval`` means a recorded exception may unblock it.

The matrix is intentionally conservative and covers the licenses in the MVP
fixtures. It is not legal advice; every exception is recorded as an approval.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from reforge_provenance.licenses import (
    ALLOWED_LICENSES,
    DENIED_LICENSES,
    NEEDS_REVIEW_LICENSES,
    normalize_spdx,
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LicenseConflict(_Model):
    license: str
    severity: str = "review"
    reason: str
    path: str | None = None


class LicenseDecision(_Model):
    allowed: bool
    requires_approval: bool
    reason: str
    conflicts: list[LicenseConflict] = Field(default_factory=list)
    strategy: str = "extract"
    target_license: str = "PROPRIETARY"
    candidate_licenses: list[str] = Field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class FileLicenseFinding(_Model):
    """File-level note from a ScanCode/ClearlyDefined style scanner hook."""

    path: str
    license: str | None = None
    confidence: float = 0.0


class LicenseCategory(StrEnum):
    PERMISSIVE = "permissive"
    WEAK_COPYLEFT = "weak_copyleft"
    STRONG_COPYLEFT = "strong_copyleft"
    NETWORK_COPYLEFT = "network_copyleft"
    SOURCE_AVAILABLE = "source_available"
    PUBLIC_DOMAIN = "public_domain"
    PROPRIETARY = "proprietary"
    UNKNOWN = "unknown"


PERMISSIVE: frozenset[str] = frozenset(ALLOWED_LICENSES)
WEAK_COPYLEFT: frozenset[str] = frozenset(NEEDS_REVIEW_LICENSES)
STRONG_COPYLEFT: frozenset[str] = frozenset(
    {
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
    }
)
NETWORK_COPYLEFT: frozenset[str] = frozenset({"AGPL-3.0-only", "AGPL-3.0-or-later"})
SOURCE_AVAILABLE: frozenset[str] = frozenset({"SSPL-1.0", "BUSL-1.1"}) | frozenset(
    license for license in DENIED_LICENSES if license.startswith("BUSL")
)
PUBLIC_DOMAIN: frozenset[str] = frozenset({"Unlicense", "CC0-1.0", "0BSD", "MIT-0"})
PROPRIETARY_IDS = frozenset({"PROPRIETARY", "LicenseRef-Proprietary"})
UNKNOWN_IDS = frozenset({"", "NOASSERTION", "UNKNOWN", "NONE"})

GPL_FAMILY: frozenset[str] = STRONG_COPYLEFT | NETWORK_COPYLEFT


def categorize(spdx: str | None) -> LicenseCategory:
    normalized = normalize_spdx(spdx)
    if normalized is None or normalized.upper() in UNKNOWN_IDS:
        return LicenseCategory.UNKNOWN
    if normalized.upper() in PROPRIETARY_IDS:
        return LicenseCategory.PROPRIETARY
    if normalized in PUBLIC_DOMAIN:
        return LicenseCategory.PUBLIC_DOMAIN
    if normalized in PERMISSIVE:
        return LicenseCategory.PERMISSIVE
    if normalized in WEAK_COPYLEFT:
        return LicenseCategory.WEAK_COPYLEFT
    if normalized in STRONG_COPYLEFT:
        return LicenseCategory.STRONG_COPYLEFT
    if normalized in NETWORK_COPYLEFT:
        return LicenseCategory.NETWORK_COPYLEFT
    if normalized in SOURCE_AVAILABLE:
        return LicenseCategory.SOURCE_AVAILABLE
    return LicenseCategory.UNKNOWN


def _is_gpl3_target(target: str) -> bool:
    return target in {"GPL-3.0-only", "GPL-3.0-or-later", "AGPL-3.0-only", "AGPL-3.0-or-later"}


def _is_gpl2_target(target: str) -> bool:
    return target in {"GPL-2.0-only", "GPL-2.0-or-later"}


def _is_agpl_target(target: str) -> bool:
    return target in {"AGPL-3.0-only", "AGPL-3.0-or-later"}


def _conflict(license: str, reason: str, *, severity: str = "review", path: str | None = None) -> LicenseConflict:
    return LicenseConflict(license=license, reason=reason, severity=severity, path=path)


def evaluate_license_policy(
    target_license: str,
    candidate_licenses: Iterable[str | None],
    composition_strategy: str = "extract",
    *,
    file_findings: Iterable[FileLicenseFinding | dict[str, Any]] | None = None,
) -> LicenseDecision:
    """Evaluate whether candidates may be composed into the target.

    Args:
        target_license: SPDX identifier or ``PROPRIETARY``.
        candidate_licenses: Declared licenses for every candidate/file involved.
        composition_strategy: ``package``, ``extract``, ``adapt_pattern`` or
            ``generate``. ``package`` treats the candidate as an external
            dependency; ``extract`` copies source into the target.
        file_findings: Optional file-level scanner notes; a missing file license
            is default-deny unless the repository license covers it explicitly.

    Returns:
        A deterministic decision. ``allowed`` is False for every conflict.
    """

    target = (target_license or "").strip()
    target_normalized = "PROPRIETARY" if target.upper() in PROPRIETARY_IDS else normalize_spdx(target)
    strategy = composition_strategy or "extract"
    candidates = [license for license in candidate_licenses]
    conflicts: list[LicenseConflict] = []

    if strategy not in {"package", "extract", "adapt_pattern", "generate"}:
        return LicenseDecision(
            allowed=False,
            requires_approval=True,
            reason=f"unknown composition strategy '{strategy}'",
            conflicts=[_conflict("", f"unknown composition strategy '{strategy}'", severity="blocking")],
            strategy=strategy,
            target_license=target_normalized or target,
            candidate_licenses=[license or "NOASSERTION" for license in candidates],
        )

    if target_normalized is None or (target_normalized.upper() in UNKNOWN_IDS):
        conflicts.append(
            _conflict(
                target or "NOASSERTION",
                "target license is missing or NOASSERTION; declare a concrete SPDX target license",
                severity="blocking",
            )
        )
        target_normalized = target or "NOASSERTION"

    if not candidates:
        conflicts.append(
            _conflict("NOASSERTION", "candidate has no declared license", severity="blocking")
        )

    for raw in candidates:
        normalized = normalize_spdx(raw)
        category = categorize(normalized)
        label = normalized or "NOASSERTION"
        if category is LicenseCategory.UNKNOWN:
            conflicts.append(
                _conflict(label, f"license {label} is missing, unknown or NOASSERTION", severity="blocking")
            )
        elif category is LicenseCategory.PROPRIETARY:
            if target_normalized.upper() not in PROPRIETARY_IDS:
                conflicts.append(
                    _conflict(label, f"proprietary source cannot be composed into a {target_normalized} target")
                )
            # A proprietary target still needs written permission per repository.
            elif strategy == "extract":
                conflicts.append(
                    _conflict(label, "proprietary source extraction requires a recorded license exception")
                )
        elif category in {LicenseCategory.PERMISSIVE, LicenseCategory.PUBLIC_DOMAIN}:
            if label == "Apache-2.0" and _is_gpl2_target(target_normalized):
                conflicts.append(
                    _conflict(label, "Apache-2.0 is incompatible with a GPL-2.0-only target")
                )
        elif category is LicenseCategory.WEAK_COPYLEFT:
            if strategy == "extract" and normalized != target_normalized:
                conflicts.append(
                    _conflict(
                        label,
                        f"weak-copyleft source extracted into {target_normalized} needs a recorded exception",
                    )
                )
            elif strategy == "package" and target_normalized.upper() in PROPRIETARY_IDS:
                # LGPL/MPL dependencies are usable if relinking/notice obligations
                # are met; the package strategy keeps them separate.
                continue
        elif category is LicenseCategory.STRONG_COPYLEFT:
            candidate_id = normalized or ""
            if not (_is_gpl3_target(target_normalized) and candidate_id.startswith("GPL-3.0")):
                if not (_is_gpl2_target(target_normalized) and candidate_id.startswith("GPL-2.0")):
                    conflicts.append(
                        _conflict(
                            label,
                            f"{label} is strong copyleft and cannot be automatically composed into "
                            f"{target_normalized} as {strategy}",
                        )
                    )
        elif category is LicenseCategory.NETWORK_COPYLEFT:
            if not _is_agpl_target(target_normalized):
                conflicts.append(
                    _conflict(
                        label,
                        f"{label} network copyleft is incompatible with {target_normalized}; "
                        "a recorded legal exception is required",
                    )
                )
        elif category is LicenseCategory.SOURCE_AVAILABLE:
            conflicts.append(
                _conflict(label, f"{label} is source-available, not open source; default deny")
            )

    for finding in file_findings or []:
        if isinstance(finding, FileLicenseFinding):
            path, license_value, confidence = finding.path, finding.license, finding.confidence
        else:
            path = str(finding.get("path") or "")
            license_value = finding.get("license")
            confidence = float(finding.get("confidence") or 0.0)
        normalized_file = normalize_spdx(str(license_value) if license_value else None)
        if normalized_file is None:
            conflicts.append(
                _conflict(
                    "NOASSERTION",
                    "file has no detectable license; repository notice must be verified",
                    path=path,
                )
            )
        elif confidence and confidence < 0.8:
            conflicts.append(
                _conflict(
                    normalized_file,
                    f"file license confidence {confidence:.2f} is below 0.80",
                    path=path,
                )
            )

    seen: set[tuple[str, str | None]] = set()
    unique: list[LicenseConflict] = []
    for conflict in conflicts:
        key = (conflict.reason, conflict.path)
        if key in seen:
            continue
        seen.add(key)
        unique.append(conflict)

    requires_approval = bool(unique)
    allowed = not unique
    if allowed:
        reason = (
            f"{target_normalized} target may compose {', '.join(sorted({c or 'NOASSERTION' for c in candidates})) or 'no sources'} "
            f"via {strategy} without a license exception"
        )
    else:
        reason = "; ".join(conflict.reason for conflict in unique[:4])
    return LicenseDecision(
        allowed=allowed,
        requires_approval=requires_approval,
        reason=reason,
        conflicts=unique,
        strategy=strategy,
        target_license=target_normalized or target,
        candidate_licenses=[normalize_spdx(license) or "NOASSERTION" for license in candidates],
    )


def policy_allows(
    target_license: str,
    candidate_licenses: Iterable[str | None],
    composition_strategy: str = "extract",
) -> bool:
    return evaluate_license_policy(target_license, candidate_licenses, composition_strategy).allowed
