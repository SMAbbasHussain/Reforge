"""Target chassis hard boundary (ADR 0005, docs 12).

Extracted or generated modules must not drag a second ORM, HTTP framework,
styling system or validation library into the application. Conflicting
dependencies are detected deterministically and either rejected or adapted to
the Target Chassis; runtime adapters between incompatible frameworks are not an
accepted composition strategy.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from reforge_blueprint_schema import TargetChassis

ORM_CONFLICTS: dict[str, frozenset[str]] = {
    "drizzle": frozenset(
        {
            "prisma",
            "@prisma/client",
            "typeorm",
            "sequelize",
            "mongoose",
            "knex",
            "mikro-orm",
            "@mikro-orm/core",
            "objection",
            "drizzle-orm",  # the chassis ORM itself is allowed, see _allowed below
        }
    )
}

HTTP_CONFLICTS: dict[str, frozenset[str]] = {
    "nextjs-app-router": frozenset(
        {"express", "fastify", "koa", "@hapi/hapi", "hapi", "@nestjs/core", "restify"}
    ),
    "next": frozenset({"express", "fastify", "koa", "@hapi/hapi", "hapi"}),
}

CSS_CONFLICTS: dict[str, frozenset[str]] = {
    "tailwind": frozenset(
        {
            "styled-components",
            "@emotion/react",
            "@emotion/styled",
            "@mui/material",
            "@mui/styled-engine",
            "antd",
            "@chakra-ui/react",
            "sass",
            "node-sass",
            "less",
        }
    )
}

VALIDATION_CONFLICTS: dict[str, frozenset[str]] = {
    "zod": frozenset({"yup", "joi", "@hapi/joi", "class-validator", "valibot", "arktype", "superstruct"})
}

# Packages that are part of the chassis itself and must never be flagged.
CHASSIS_PACKAGES = frozenset({"drizzle-orm", "zod", "tailwindcss", "next", "react", "react-dom"})


@dataclass(frozen=True)
class ChassisConflict:
    kind: str
    package: str
    allowed: str
    message: str
    requires_approval: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "package": self.package,
            "allowed": self.allowed,
            "message": self.message,
            "requires_approval": self.requires_approval,
        }


def _chassis_value(chassis: TargetChassis | Mapping[str, Any] | None, key: str, default: str) -> str:
    if chassis is None:
        return default
    if isinstance(chassis, TargetChassis):
        value = getattr(chassis, key, default)
    else:
        value = chassis.get(key, default)
    return str(value or default)


def manifest_packages(manifest: Mapping[str, Any]) -> list[str]:
    packages: list[str] = []
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        dependencies = manifest.get(key) or {}
        if isinstance(dependencies, Mapping):
            packages.extend(str(name) for name in dependencies)
    return sorted(set(packages))


def _allowed(chassis: TargetChassis | Mapping[str, Any] | None, key: str) -> set[str]:
    if chassis is None:
        return set()
    value = getattr(chassis, key, None) if isinstance(chassis, TargetChassis) else chassis.get(key)
    if not isinstance(value, (list, tuple, set, frozenset)):
        return set()
    return {str(item) for item in value}


def detect_chassis_conflicts(
    packages: Iterable[str],
    chassis: TargetChassis | Mapping[str, Any] | None = None,
) -> list[ChassisConflict]:
    """Return every package that would introduce a competing chassis layer."""
    def _package_name(package: str) -> str:
        # Keep scoped names intact while dropping a trailing version.
        if package.startswith("@"):
            return package.rsplit("@", 1)[0] if package.count("@") > 1 else package
        return package.split("@")[0]

    normalized = {_package_name(str(package).strip()) for package in packages if str(package).strip()}
    conflicts: list[ChassisConflict] = []

    def check(
        kind: str,
        target: str,
        rules: Mapping[str, frozenset[str]],
        label: str,
        allowed_key: str,
    ) -> None:
        explicitly_allowed = _allowed(chassis, allowed_key)
        for package in rules.get(target, frozenset()):
            if package in CHASSIS_PACKAGES or package in explicitly_allowed:
                continue
            if package in normalized:
                conflicts.append(
                    ChassisConflict(
                        kind=kind,
                        package=package,
                        allowed=target,
                        message=(
                            f"{package} conflicts with the {label} boundary; "
                            f"the module must use {target} or be adapted to it"
                        ),
                    )
                )

    check(
        "orm",
        _chassis_value(chassis, "orm", "drizzle"),
        ORM_CONFLICTS,
        "ORM",
        "allowed_orms",
    )
    check(
        "http",
        _chassis_value(chassis, "framework", "nextjs-app-router"),
        HTTP_CONFLICTS,
        "HTTP",
        "allowed_http_frameworks",
    )
    check(
        "css",
        _chassis_value(chassis, "styling", "tailwind"),
        CSS_CONFLICTS,
        "styling",
        "allowed_css_frameworks",
    )
    check(
        "validation",
        _chassis_value(chassis, "validation", "zod"),
        VALIDATION_CONFLICTS,
        "validation",
        "allowed_validation_libraries",
    )
    return conflicts


def chassis_alignment_score(
    packages: Iterable[str], chassis: TargetChassis | Mapping[str, Any] | None = None
) -> float:
    """1.0 for a clean fit; each competing layer removes 0.25."""
    conflicts = detect_chassis_conflicts(packages, chassis)
    return round(max(0.0, 1.0 - 0.25 * len(conflicts)), 4)


def is_chassis_package(package: str) -> bool:
    return package in CHASSIS_PACKAGES
