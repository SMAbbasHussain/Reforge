"""Deterministic source extraction (docs 11.5, 11.6).

Extraction copies the planned closure into the target workspace, records the
original and resulting digests of every file, preserves license/notice files,
and refuses to proceed on an unapproved restrictive license.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path

from reforge_observability import get_logger
from reforge_provenance import (
    FileProvenance,
    TransformationRecord,
    sha256_text,
)

from reforge_api.extraction.closure import (
    ExtractionPlan,
    resolve_import,
    tsconfig_aliases,
)
from reforge_api.intelligence.indexing import language_for
from reforge_api.security.policies import assert_operation_allowed
from reforge_api.shared.errors import ReforgeError
from reforge_api.shared.time import utcnow

log = get_logger(__name__)

SUPPORTED_OUTPUT_LANGUAGES = {"typescript", "javascript"}

IMPORT_SPECIFIER = re.compile(
    r"""((?:import|export)\s[^'"]*?from\s*|import\s*\(\s*|require\s*\(\s*)['"]([^'"]+)['"]"""
)
SOURCE_EXTENSIONS = {".ts": ".js", ".tsx": ".js", ".mts": ".mjs", ".cts": ".cjs"}


class LicensePolicyViolation(ReforgeError):
    status_code = 409
    code = "license_policy_violation"


@dataclass
class ExtractionResult:
    module_id: str
    destination_root: str
    files: list[str] = field(default_factory=list)
    file_provenance: list[FileProvenance] = field(default_factory=list)
    transformations: list[TransformationRecord] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    license_files: list[str] = field(default_factory=list)
    rewritten_imports: int = 0
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "module_id": self.module_id,
            "destination_root": self.destination_root,
            "files": self.files,
            "skipped": self.skipped,
            "license_files": self.license_files,
            "rewritten_imports": self.rewritten_imports,
            "notes": self.notes,
            "transformations": [record.model_dump(mode="json") for record in self.transformations],
            "provenance": [record.model_dump(mode="json") for record in self.file_provenance],
        }


def extract_module(
    *,
    plan: ExtractionPlan,
    texts: dict[str, str],
    destination_root: Path,
    repository: str,
    commit_sha: str,
    license_spdx: str | None,
    force: bool = False,
    module_namespace: str | None = None,
) -> ExtractionResult:
    assert_operation_allowed("write_source")
    if plan.requires_approval and not force:
        raise LicensePolicyViolation(
            f"module {plan.module_id} needs a license exception before extraction",
            details={
                "module_id": plan.module_id,
                "license": license_spdx,
                "files": plan.files[:20],
            },
        )

    namespace = module_namespace or plan.module_id
    aliases = tsconfig_aliases(texts)
    known = {
        path: language
        for path in texts
        if (language := language_for(path)) != "unknown"
    }
    result = ExtractionResult(
        module_id=plan.module_id,
        destination_root=str(destination_root),
        notes=list(plan.notes),
    )

    for relative in plan.files:
        if language_for(relative) not in SUPPORTED_OUTPUT_LANGUAGES:
            result.skipped.append(relative)
            continue
        text = texts.get(relative)
        if text is None:
            result.skipped.append(relative)
            continue
        safe_relative = posixpath.normpath(relative).lstrip("/")
        destination = (destination_root / "src" / "modules" / namespace / safe_relative).resolve()
        if not str(destination).startswith(str(destination_root.resolve())):
            raise ReforgeError(
                f"refusing to write outside the workspace: {relative}", code="unsafe_path"
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        rewritten, rewrites = _rewrite_alias_imports(
            text,
            relative=relative,
            known=known,
            aliases=aliases,
            destination=destination,
            destination_root=destination_root,
            namespace=namespace,
        )
        result.rewritten_imports += rewrites
        destination.write_text(rewritten, encoding="utf-8")

        original_digest = sha256_text(text)
        result_digest = sha256_text(destination.read_text(encoding="utf-8"))
        result.files.append(safe_relative)
        result.file_provenance.append(
            FileProvenance(
                repository=repository,
                commit_sha=commit_sha,
                original_path=relative,
                destination_path=destination.relative_to(destination_root.resolve()).as_posix(),
                original_digest=original_digest,
                result_digest=result_digest,
                license_spdx=license_spdx,
            )
        )
        result.transformations.append(
            TransformationRecord(
                repository=repository,
                commit_sha=commit_sha,
                original_path=relative,
                destination_path=destination.relative_to(destination_root.resolve()).as_posix(),
                original_digest=original_digest,
                result_digest=result_digest,
                transformation_type="rewrite_imports" if rewrites else "copy",
                reason=(
                    f"rewrote {rewrites} upstream path alias import(s) to relative paths"
                    if rewrites
                    else f"extracted for module {plan.module_id}"
                ),
                agent="extraction-agent",
                timestamp=utcnow(),
            )
        )

    for license_file in plan.license_files:
        text = texts.get(license_file)
        if text is None:
            continue
        destination = (
            destination_root / "third_party" / namespace / posixpath.basename(license_file)
        ).resolve()
        if not str(destination).startswith(str(destination_root.resolve())):
            raise ReforgeError("refusing to write a license file outside the workspace", code="unsafe_path")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
        result.license_files.append(destination.relative_to(destination_root.resolve()).as_posix())

    if not result.files:
        result.notes.append("no supported files were extracted; module should be deferred")
    log.info(
        "module_extracted",
        module=plan.module_id,
        files=len(result.files),
        skipped=len(result.skipped),
        rewritten_imports=result.rewritten_imports,
        repository=repository,
    )
    return result


def _rewrite_alias_imports(
    text: str,
    *,
    relative: str,
    known: dict[str, str],
    aliases: dict[str, list[str]],
    destination: Path,
    destination_root: Path,
    namespace: str,
) -> tuple[str, int]:
    """Rewrite tsconfig path aliases so extracted source compiles in the target.

    Upstream aliases (`@auth/*`) do not exist in the target chassis. A resolved
    alias becomes a relative specifier between the two extracted files; package
    imports are untouched. Every change is counted and recorded in provenance.
    """
    if not aliases:
        return text, 0
    rewrites = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal rewrites
        prefix, specifier = match.group(1), match.group(2)
        if specifier.startswith((".", "/")):
            return match.group(0)
        resolved = resolve_import(specifier, relative, known, aliases)
        if resolved is None:
            return match.group(0)
        target = (
            destination_root / "src" / "modules" / namespace / resolved
        ).resolve()
        specifier_path = posixpath.relpath(
            target.as_posix(), start=destination.parent.as_posix()
        )
        if not specifier_path.startswith("."):
            specifier_path = f"./{specifier_path}"
        stem, extension = posixpath.splitext(specifier_path)
        specifier_path = f"{stem}{SOURCE_EXTENSIONS.get(extension, extension)}"
        rewrites += 1
        quote = match.group(0)[len(prefix)]
        return f"{prefix}{quote}{specifier_path}{quote}"

    return IMPORT_SPECIFIER.sub(replace, text), rewrites
