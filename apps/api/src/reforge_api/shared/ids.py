"""Opaque identifiers with a stable type prefix."""

from __future__ import annotations

import uuid


def new_id(prefix: str) -> str:
    """Create a prefixed identifier such as ``prj_1f0c...``."""
    return f"{prefix}_{uuid.uuid4().hex}"
