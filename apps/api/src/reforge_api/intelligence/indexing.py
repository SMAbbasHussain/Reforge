"""Deterministic source indexing (docs 8.2, 9.3).

Tree-sitter provides symbols and imports for TypeScript/JavaScript/Python. If a
grammar is unavailable the same interface degrades to pattern matching, so an
index never silently becomes empty.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from reforge_provenance import detect_license_from_text, normalize_spdx

EXCLUDED_PARTS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "out",
    "vendor",
    ".next",
    "__pycache__",
    ".venv",
    "venv",
    "coverage",
    ".turbo",
    ".cache",
    "target",
}

TEXT_TYPES = {
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".py": "python",
    ".json": "json",
    ".md": "markdown",
    ".css": "css",
    ".scss": "css",
    ".html": "html",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
}

LICENSE_FILES = {"license", "license.md", "license.txt", "copying", "notice", "notice.md"}

ENTRY_POINT_NAMES = {
    "src/index.ts",
    "src/index.tsx",
    "src/index.js",
    "index.ts",
    "index.js",
    "src/main.ts",
    "src/server.ts",
    "src/app.ts",
    "main.py",
    "app/main.py",
    "src/main.py",
    "server.js",
    "src/server.js",
}

MAX_INDEXED_BYTES = 400_000


@dataclass
class SourceFile:
    path: str
    language: str
    size: int
    text: str
    symbols: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)


@dataclass
class ParsedSymbols:
    symbols: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)


def language_for(path: str) -> str:
    return TEXT_TYPES.get(PurePosixPath(path).suffix.lower(), "unknown")


def _is_binary(data: bytes) -> bool:
    return b"\x00" in data[:2048]


def enumerate_source_files(
    files: dict[str, bytes], *, max_files: int = 4000
) -> list[SourceFile]:
    sources: list[SourceFile] = []
    for path in sorted(files):
        pure = PurePosixPath(path)
        if any(part in EXCLUDED_PARTS for part in pure.parts):
            continue
        data = files[path]
        language = language_for(path)
        if language == "unknown" or _is_binary(data) or len(data) > MAX_INDEXED_BYTES:
            continue
        text = data.decode("utf-8", errors="replace")
        parsed = extract_symbols(path, text, language)
        sources.append(
            SourceFile(
                path=path,
                language=language,
                size=len(data),
                text=text,
                symbols=parsed.symbols,
                imports=parsed.imports,
            )
        )
        if len(sources) >= max_files:
            break
    return sources


def parse_manifest(path: str, text: str) -> dict[str, object]:
    """Extract dependency and command information from a manifest file."""
    name = PurePosixPath(path).name
    if name == "package.json":
        try:
            manifest = json.loads(text)
        except json.JSONDecodeError:
            return {}
        scripts = manifest.get("scripts") or {}
        return {
            "kind": "npm",
            "name": manifest.get("name"),
            "license": normalize_spdx(manifest.get("license")),
            "dependencies": manifest.get("dependencies") or {},
            "dev_dependencies": manifest.get("devDependencies") or {},
            "scripts": scripts,
            "build_commands": [f"npm run {key}" for key in scripts if key in {"build", "compile"}],
            "test_commands": [f"npm run {key}" for key in scripts if "test" in key],
        }
    if name in {"pyproject.toml", "requirements.txt"}:
        dependencies: list[str] = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if name == "requirements.txt":
                dependencies.append(stripped.split("==")[0].split(">=")[0])
            elif re.match(r"^[\w.-]+\s*=", stripped):
                dependencies.append(stripped.split("=")[0].strip().strip('"'))
        return {
            "kind": "python",
            "dependencies": dependencies,
            "build_commands": [],
            "test_commands": ["pytest"] if name == "pyproject.toml" else [],
        }
    return {}


def _regex_symbols(text: str, language: str) -> ParsedSymbols:
    symbols: list[str] = []
    imports: list[str] = []
    if language in {"typescript", "javascript"}:
        for match in re.finditer(
            r"(?:export\s+)?(?:async\s+)?(?:function|class|interface|type|const|let)\s+([A-Za-z_$][\w$]*)",
            text,
        ):
            symbols.append(match.group(1))
        for match in re.finditer(
            r"""(?:import\s[^'"]*from\s*|import\s*\(\s*|require\s*\(\s*|export\s[^'"]*from\s*)['"]([^'"]+)['"]""", text
        ):
            imports.append(match.group(1))
    else:
        for match in re.finditer(r"^(?:async\s+)?def\s+([A-Za-z_]\w*)|^class\s+([A-Za-z_]\w*)", text, re.M):
            symbols.append(match.group(1) or match.group(2))
        for match in re.finditer(r"^(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))", text, re.M):
            imports.append(match.group(1) or match.group(2))
    return ParsedSymbols(symbols=sorted(set(symbols))[:200], imports=sorted(set(imports))[:200])


_SYMBOL_NODES = {
    "function_declaration",
    "function_definition",
    "class_declaration",
    "class_definition",
    "method_definition",
    "interface_declaration",
    "type_alias_declaration",
    "lexical_declaration",
    "variable_declarator",
}

_IMPORT_NODES = {
    "import_statement",
    "import_from_statement",
    "export_statement",
    "call_expression",
    "import_declaration",
}

_PARSER_NAMES = {"typescript": "typescript", "javascript": "javascript", "python": "python"}


def _walk(node: object) -> list[object]:
    nodes = [node]
    for child in getattr(node, "children", []) or []:
        nodes.extend(_walk(child))
    return nodes


def _tree_sitter_symbols(text: str, language: str) -> ParsedSymbols | None:
    grammar = _PARSER_NAMES.get(language)
    if grammar is None:
        return None
    try:
        from tree_sitter_language_pack import get_parser

        parser = get_parser(grammar)
        tree = parser.parse(text.encode("utf-8"))
    except Exception:
        return None

    symbols: list[str] = []
    imports: list[str] = []
    for node in _walk(tree.root_node):
        node_type = getattr(node, "type", "")
        if node_type in _SYMBOL_NODES:
            name_node = getattr(node, "child_by_field_name", lambda _field: None)("name")
            if name_node is not None:
                value = getattr(name_node, "text", b"").decode("utf-8", errors="replace")
                if value:
                    symbols.append(value)
        if node_type in _IMPORT_NODES:
            if node_type == "call_expression":
                function = getattr(node, "child_by_field_name", lambda _field: None)("function")
                called = (
                    getattr(function, "text", b"").decode("utf-8", errors="replace")
                    if function is not None
                    else ""
                )
                if called not in {"require", "import"}:
                    continue
            # Only the module specifier is an import. Scanning every descendant
            # string also captures type names (`string`) and template text.
            source = None
            for field in ("source", "module_name"):
                source = getattr(node, "child_by_field_name", lambda _field: None)(field)
                if source is not None:
                    break
            if source is not None:
                raw = getattr(source, "text", b"").decode("utf-8", errors="replace").strip("'\"")
                if raw:
                    imports.append(raw)
            elif node_type == "call_expression":
                arguments = getattr(node, "child_by_field_name", lambda _field: None)("arguments")
                if arguments is not None:
                    for child in getattr(arguments, "children", []) or []:
                        if getattr(child, "type", "") in {"string", "string_fragment"}:
                            raw = getattr(child, "text", b"").decode("utf-8", errors="replace").strip("'\"")
                            if raw:
                                imports.append(raw)
                            break
    if not symbols and not imports:
        return None
    return ParsedSymbols(symbols=sorted(set(symbols))[:200], imports=sorted(set(imports))[:200])


def extract_symbols(path: str, text: str, language: str) -> ParsedSymbols:
    parsed = _tree_sitter_symbols(text, language)
    if parsed is not None:
        return parsed
    return _regex_symbols(text, language)


def detect_license(files: dict[str, bytes]) -> dict[str, object]:
    """SPDX detection from LICENSE files and manifests (docs 16.6)."""
    findings: dict[str, object] = {
        "spdx": None,
        "license_files": [],
        "notice_files": [],
        "manifests": {},
        "ambiguous": False,
    }
    license_files: list[str] = []
    notice_files: list[str] = []
    for path, data in files.items():
        name = PurePosixPath(path).name.lower()
        if name in LICENSE_FILES:
            license_files.append(path)
            text = data.decode("utf-8", errors="replace")
            detected = detect_license_from_text(text)
            if detected and findings["spdx"] is None:
                findings["spdx"] = detected
            if name.startswith("notice"):
                notice_files.append(path)
    findings["license_files"] = sorted(license_files)
    findings["notice_files"] = sorted(notice_files)

    package_json = files.get("package.json")
    if package_json is not None:
        try:
            manifest = json.loads(package_json.decode("utf-8", errors="replace"))
            declared = normalize_spdx(manifest.get("license"))
            findings["manifests"] = {"package.json": declared}  # type: ignore[index]
            if declared:
                if findings["spdx"] and findings["spdx"] != declared:
                    findings["ambiguous"] = True
                findings["spdx"] = findings["spdx"] or declared
        except json.JSONDecodeError:
            pass

    if not findings["spdx"]:
        findings["ambiguous"] = True
    return findings


def detect_entry_points(sources: list[SourceFile]) -> list[str]:
    entries = [source.path for source in sources if source.path in ENTRY_POINT_NAMES]
    if entries:
        return entries
    candidates = [
        source.path
        for source in sources
        if source.language in {"typescript", "javascript"}
        and re.search(r"export\s+(?:default\s+)?(?:function|class|const)", source.text)
    ]
    return candidates[:5]


def collect_env_vars(sources: list[SourceFile]) -> list[str]:
    found: set[str] = set()
    for source in sources:
        for match in re.finditer(r"process\.env\.([A-Z0-9_]+)", source.text):
            found.add(match.group(1))
        for match in re.finditer(r"os\.environ(?:\.get)?\(\s*['\"]([A-Z0-9_]+)['\"]", source.text):
            found.add(match.group(1))
    return sorted(found)


def collect_imports(sources: list[SourceFile]) -> dict[str, list[str]]:
    return {source.path: list(source.imports) for source in sources if source.imports}
