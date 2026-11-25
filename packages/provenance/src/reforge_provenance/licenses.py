"""Deterministic license classification (docs 15, 16.6).

Public visibility is not permission to copy: unknown or missing license
information is always flagged for review rather than treated as reusable.
"""

from __future__ import annotations

from enum import StrEnum

ALLOWED_LICENSES: frozenset[str] = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "0BSD",
        "Unlicense",
        "CC0-1.0",
        "MIT-0",
    }
)

NEEDS_REVIEW_LICENSES: frozenset[str] = frozenset(
    {
        "MPL-2.0",
        "EPL-2.0",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "CDDL-1.0",
        "Artistic-2.0",
    }
)

DENIED_LICENSES: frozenset[str] = frozenset(
    {
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "SSPL-1.0",
        "BUSL-1.1",
    }
)

_ALIASES = {
    "mit license": "MIT",
    "mit": "MIT",
    "apache license 2.0": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "bsd-2-clause": "BSD-2-Clause",
    "isc": "ISC",
    "isc license": "ISC",
    "mpl-2.0": "MPL-2.0",
    "mozilla public license 2.0": "MPL-2.0",
    "gpl-3.0": "GPL-3.0-only",
    "gplv3": "GPL-3.0-only",
    "gpl-2.0": "GPL-2.0-only",
    "agpl-3.0": "AGPL-3.0-only",
    "unlicense": "Unlicense",
    "cc0-1.0": "CC0-1.0",
    "the unlicense": "Unlicense",
}


class LicenseStatus(StrEnum):
    ALLOWED = "allowed"
    NEEDS_REVIEW = "needs_review"
    DENIED = "denied"
    UNKNOWN = "unknown"


def normalize_spdx(value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip()
    lowered = candidate.lower()
    if lowered in _ALIASES:
        return _ALIASES[lowered]
    for known in ALLOWED_LICENSES | NEEDS_REVIEW_LICENSES | DENIED_LICENSES:
        if lowered == known.lower():
            return known
    return candidate


def license_status(spdx: str | None) -> LicenseStatus:
    normalized = normalize_spdx(spdx)
    if not normalized:
        return LicenseStatus.UNKNOWN
    if normalized in ALLOWED_LICENSES:
        return LicenseStatus.ALLOWED
    if normalized in DENIED_LICENSES:
        return LicenseStatus.DENIED
    if normalized in NEEDS_REVIEW_LICENSES:
        return LicenseStatus.NEEDS_REVIEW
    return LicenseStatus.UNKNOWN


def reusable_without_approval(spdx: str | None) -> bool:
    return license_status(spdx) is LicenseStatus.ALLOWED


def detect_license_from_text(text: str) -> str | None:
    """Best-effort SPDX detection from LICENSE file content."""
    lowered = text.lower()
    if "apache license" in lowered and "2.0" in lowered:
        return "Apache-2.0"
    if "gnu affero general public license" in lowered:
        return "AGPL-3.0-only"
    if "gnu general public license" in lowered:
        return "GPL-3.0-only" if "version 3" in lowered else "GPL-2.0-only"
    if "mozilla public license" in lowered:
        return "MPL-2.0"
    if "permission is hereby granted, free of charge" in lowered:
        return "MIT"
    if "redistribution and use in source and binary forms" in lowered:
        if "neither the name" in lowered:
            return "BSD-3-Clause"
        return "BSD-2-Clause"
    if "isc license" in lowered or "permission to use, copy, modify" in lowered:
        return "ISC"
    if "this is free and unencumbered software released into the public domain" in lowered:
        return "Unlicense"
    return None
