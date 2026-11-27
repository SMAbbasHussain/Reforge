"""Planning Agent: requirements, decomposition, architecture (docs 6.2, 11)."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from reforge_observability import get_logger

from reforge_api.providers.llm.base import LLMProvider, LLMProviderError

log = get_logger(__name__)

MAX_CLARIFICATION_QUESTIONS = 5

PACKAGE_HINTS: dict[str, list[str]] = {
    "database": ["drizzle-orm"],
    "orm": ["drizzle-orm"],
    "queue": ["bullmq"],
    "job": ["bullmq"],
    "websocket": ["ws"],
    "realtime": ["ws"],
    "cache": ["ioredis"],
    "validation": ["zod"],
    "email": ["nodemailer"],
    "storage": ["@aws-sdk/client-s3"],
    "payment": ["stripe"],
    "monitoring": ["@opentelemetry/api"],
    "logger": ["pino"],
}

NATIVE_FEATURE_HINTS = (
    "auth",
    "message",
    "chat",
    "notification",
    "file",
    "profile",
    "billing",
    "search",
    "feed",
    "comment",
    "dashboard",
    "calendar",
    "editor",
)


def infer_composition_strategy(module: dict[str, Any]) -> tuple[str, list[str]]:
    """Choose a tier from the four-strategy spectrum (ADR 0004).

    Infrastructure libraries are installed as packages with thin adapters;
    vertical feature slices are extracted; heavily coupled UI or application
    patterns are adapted into native code. Unknown modules start as ``extract``
    because extraction still records full provenance.
    """
    declared = str(module.get("composition_strategy") or "").strip()
    if declared in {"package", "extract", "adapt_pattern", "generate"}:
        packages = [
            str(value)
            for value in module.get("package_dependencies") or []
            if str(value).strip()
        ]
        return declared, packages

    text = " ".join(
        [
            str(module.get("id") or ""),
            str(module.get("name") or ""),
            str(module.get("purpose") or ""),
            *[str(value) for value in module.get("responsibilities") or []],
            *[str(value) for value in module.get("technology_constraints") or []],
        ]
    ).lower()
    for hint, packages in PACKAGE_HINTS.items():
        if hint in text:
            return "package", packages
    if any(hint in text for hint in ("ui", "frontend", "component", "design system")):
        return "adapt_pattern", []
    if any(hint in text for hint in NATIVE_FEATURE_HINTS):
        return "extract", []
    return "extract", []


def default_target_chassis(stack: dict[str, Any] | None = None) -> dict[str, Any]:
    from reforge_blueprint_schema import TargetChassis

    chassis = TargetChassis().model_dump(mode="json")
    for key in ("framework", "orm", "database", "validation", "styling", "package_manager"):
        value = (stack or {}).get(key)
        if value:
            chassis[key] = str(value)
    if chassis["framework"] not in chassis["allowed_http_frameworks"]:
        chassis["allowed_http_frameworks"] = [*chassis["allowed_http_frameworks"], chassis["framework"]]
    if chassis["orm"] not in chassis["allowed_orms"]:
        chassis["allowed_orms"] = [*chassis["allowed_orms"], chassis["orm"]]
    if chassis["styling"] not in chassis["allowed_css_frameworks"]:
        chassis["allowed_css_frameworks"] = [
            *chassis["allowed_css_frameworks"],
            chassis["styling"],
        ]
    return chassis


def default_canonical_schema(data_models: list[str] | None = None) -> dict[str, Any]:
    """Build one unified entity/port contract for the target application."""
    models = [str(model) for model in (data_models or []) if str(model).strip()]
    if not models:
        models = ["User", "AuditEvent"]
    entities: list[dict[str, Any]] = []
    ports: list[str] = []
    for model in dict.fromkeys(models):
        name = re.sub(r"[^A-Za-z0-9]+", "", model) or "Entity"
        table = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
        if name.lower() in {"user", "account"}:
            fields = [
                {"name": "id", "type": "string", "nullable": False},
                {"name": "email", "type": "string | null", "nullable": True},
                {"name": "displayName", "type": "string", "nullable": False},
                {"name": "createdAt", "type": "string", "nullable": False},
            ]
        else:
            fields = [
                {"name": "id", "type": "string", "nullable": False},
                {"name": "createdAt", "type": "string", "nullable": False},
                {"name": "updatedAt", "type": "string", "nullable": False},
            ]
        port = f"{name}Repository"
        entities.append(
            {
                "name": name,
                "table": table,
                "fields": fields,
                "repository_interface": port,
            }
        )
        ports.append(port)
    return {
        "database": "postgresql",
        "orm": "drizzle",
        "migration_strategy": "generated",
        "entities": entities,
        "repository_ports": ports,
    }


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "module"


_FILLER_PREFIX_RE = re.compile(
    r"^(?:"
    r"(?:hi|hello|hey|please|ok|okay|so|well)[,!\s]+|"
    r"(?:it'?s|its|this\s+is)\s+for\s+(?:me|us|my\s+\w+)[,.\s]*|"
    r"(?:i|we)\s+(?:want|would\s+like|need|'d\s+like)(?:\s+to)?\s+(?:build|make|create|have|develop|design)?\s*|"
    r"(?:please\s+)?(?:build|make|create|develop|design)\s+(?:me\s+|us\s+)?|"
    r"(?:a|an|the|some|simple|basic|small|quick|new)\s+"
    r")+",
    re.IGNORECASE,
)

_CLAUSE_SPLIT_RE = re.compile(
    r"\b(?:where|that\s+lets|that\s+allows|which|so\s+that|in\s+which|featuring)\b|[.!?\n;]",
    re.IGNORECASE,
)


def normalize_repository_urls(raw_urls: list[str] | None) -> list[str]:
    """Clean and deduplicate user-provided repository links (GitHub URLs, owner/repo, or fixture URLs)."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in raw_urls or []:
        value = str(raw or "").strip()
        if not value:
            continue
        # Normalize bare github.com/owner/repo -> https://github.com/owner/repo
        if re.match(r"^(?:www\.)?github\.com/", value, re.IGNORECASE):
            value = "https://" + value
        elif re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", value):
            value = f"https://github.com/{value}"
        # Strip trailing .git or slash
        value = re.sub(r"\.git/?$", "", value.rstrip("/"))
        key = value.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(value)
    return cleaned[:20]


def infer_project_name(idea: str) -> str:
    """Derive a clean, product-style title from a casual user prompt."""
    text = re.sub(r"\s+", " ", (idea or "").strip())
    stripped = _FILLER_PREFIX_RE.sub("", text).strip(" ,.-:")
    candidate = stripped or text
    # Stop before explanatory clauses like "where the snake moves..."
    head = _CLAUSE_SPLIT_RE.split(candidate, maxsplit=1)[0].strip(" ,.-:")
    if len(re.findall(r"[A-Za-z0-9]+", head)) >= 2:
        candidate = head
    words = re.findall(r"[A-Za-z0-9]+", candidate)
    if not words:
        return "Reforged Application"
    # Avoid leaving a dangling preposition/conjunction at the end
    stop_tail = {"with", "for", "and", "or", "using", "in", "on", "of", "to", "a", "an", "the"}
    chosen = words[:5]
    while len(chosen) > 2 and chosen[-1].lower() in stop_tail:
        chosen.pop()
    return " ".join(word.capitalize() for word in chosen)


def _summarize_idea(idea: str, title: str, modules: list[dict[str, Any]]) -> str:
    """Produce a polished, non-verbatim summary when the LLM is offline or unavailable."""
    cleaned = re.sub(r"\s+", " ", (idea or "").strip())
    core = _FILLER_PREFIX_RE.sub("", cleaned).strip(" ,.")
    if not core:
        core = title
    core_sentence = core[0].upper() + core[1:]
    if not core_sentence.endswith("."):
        core_sentence += "."
    module_names = [str(m.get("name") or "").strip() for m in modules if m.get("name")][:4]
    if module_names:
        joined = ", ".join(module_names[:-1]) + (
            f" and {module_names[-1]}" if len(module_names) > 1 else module_names[0]
        )
        return f"A {title} designed to deliver {core[0].lower() + core[1:].rstrip('.')}, structured around {joined}."
    return f"A {title} delivering: {core_sentence}"


def build_fallback_presentation(
    *,
    idea: str,
    requirements: list[dict[str, Any]],
    modules: list[dict[str, Any]],
) -> dict[str, str]:
    """Deterministic domain-adapted headings and subheadings for the Blueprint Review tab."""
    title = infer_project_name(idea)
    summary = _summarize_idea(idea, title, modules)
    req_count = len(requirements)
    mod_count = len(modules)
    module_names = [str(m.get("name") or "").strip() for m in modules if m.get("name")][:3]
    module_preview = ", ".join(module_names) if module_names else "modular components"
    return {
        "project_title": title,
        "project_summary": summary,
        "review_heading": f"{title} Blueprint",
        "review_subheading": (
            f"Structured plan covering {req_count} requirements across {mod_count} modules "
            f"({module_preview}) — review before approving the build."
            if req_count and mod_count
            else f"Structured plan for {title} — review the architecture and scope before building."
        ),
        "overview_heading": f"About {title}",
        "requirements_heading": f"{title} Requirements",
        "requirements_subheading": "Core behaviors, constraints, and acceptance criteria derived from your idea.",
        "modules_heading": f"{title} Architecture & Modules",
        "modules_subheading": "Independent building blocks and how each will be composed into the final app.",
        "questions_heading": f"Key Decisions for {title}",
        "risks_heading": f"Technical Considerations for {title}",
    }


def _fallback_requirements(idea: str) -> list[dict[str, Any]]:
    clauses = [
        clause.strip(" .")
        for clause in re.split(r"(?:,|;|\band\b|\.|\n)+", idea)
        if len(clause.strip(" .")) > 3
    ]
    if not clauses:
        clauses = [idea.strip() or "Build the requested application"]
    return [
        {
            "id": f"req-{index}",
            "type": "functional",
            "statement": clause[0].upper() + clause[1:],
            "priority": "must" if index <= 3 else "should",
            "acceptance_criteria": [{"id": f"ac-{index}-1", "statement": f"{clause} works end to end"}],
            "source": "user",
            "confidence": 0.7,
        }
        for index, clause in enumerate(clauses[:12], start=1)
    ]


def _fallback_decomposition(idea: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from reforge_api.providers.llm.fake import FakeLLMProvider

    payload = FakeLLMProvider()._decomposition(idea)
    modules = _normalize_modules(payload.get("modules"), idea)
    deps = _normalize_dependencies(
        payload.get("module_dependencies"), {module["id"] for module in modules}
    )
    return modules, deps


def _fallback_modules(idea: str) -> list[dict[str, Any]]:
    return [
        {
            "id": "core",
            "name": "Core",
            "purpose": idea.strip()[:400] or "Core application behaviour",
            "responsibilities": ["Core domain behaviour"],
            "functional_requirements": ["Implement the requested behaviour"],
            "non_functional_requirements": ["Typed interfaces"],
            "technology_constraints": ["typescript"],
            "provides": ["CoreService"],
            "requires": [],
            "composition_strategy": "generate",
            "package_dependencies": [],
        }
    ]


def _normalize_modules(raw: Any, idea: str) -> list[dict[str, Any]]:
    modules: list[dict[str, Any]] = []
    seen: set[str] = set()
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("id") or "").strip()
            if not name:
                continue
            module_id = slugify(str(item.get("id") or name))
            if not module_id or module_id in seen:
                continue
            seen.add(module_id)
            normalized = {
                "id": module_id,
                "name": name,
                "purpose": str(item.get("purpose") or ""),
                "responsibilities": [str(value) for value in item.get("responsibilities") or []],
                "functional_requirements": [
                    str(value) for value in item.get("functional_requirements") or []
                ],
                "non_functional_requirements": [
                    str(value) for value in item.get("non_functional_requirements") or []
                ],
                "technology_constraints": [
                    str(value) for value in item.get("technology_constraints") or []
                ],
                "provides": [str(value) for value in item.get("provides") or []],
                "requires": [str(value) for value in item.get("requires") or []],
                "composition_strategy": item.get("composition_strategy"),
                "package_dependencies": [
                    str(value) for value in item.get("package_dependencies") or []
                ],
                "status": "proposed",
            }
            strategy, packages = infer_composition_strategy(normalized)
            normalized["composition_strategy"] = strategy
            normalized["package_dependencies"] = packages
            modules.append(normalized)
    if not modules:
        modules = _fallback_modules(idea)
    return modules


def _normalize_dependencies(raw: Any, module_ids: set[str]) -> list[dict[str, Any]]:
    dependencies: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return dependencies
    seen: set[tuple[str, str]] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        source = slugify(str(item.get("source_module_id") or ""))
        target = slugify(str(item.get("target_module_id") or ""))
        if not source or not target or source == target:
            continue
        if source not in module_ids or target not in module_ids:
            continue
        if (source, target) in seen:
            continue
        seen.add((source, target))
        dependencies.append(
            {
                "source_module_id": source,
                "target_module_id": target,
                "dependency_type": str(item.get("dependency_type") or "runtime"),
                "reason": str(item.get("reason") or ""),
                "interface_reference": item.get("interface_reference"),
                "is_optional": bool(item.get("is_optional", False)),
            }
        )
    return dependencies


def derive_questions(idea: str, modules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Clarification questions that materially change architecture (docs 6.3)."""
    lowered = idea.lower()
    module_ids = {module["id"] for module in modules}
    questions: list[dict[str, Any]] = []
    if "realtime" in module_ids and not any(
        token in lowered for token in ("real-time", "realtime", "live", "websocket")
    ):
        questions.append(
            {
                "id": "oq-realtime",
                "question": "Should message delivery be real time, or is periodic refresh acceptable?",
                "blocking": False,
            }
        )
    if "authentication" in module_ids and not any(
        token in lowered for token in ("email", "oauth", "google", "github", "sso")
    ):
        questions.append(
            {
                "id": "oq-identity",
                "question": "Which sign-in methods are required (email/password, OAuth, SSO)?",
                "blocking": False,
            }
        )
    if not any(token in lowered for token in ("web", "mobile", "desktop", "ios", "android")):
        questions.append(
            {
                "id": "oq-targets",
                "question": "Which platforms must the first version target?",
                "blocking": False,
            }
        )
    if "billing" in module_ids:
        questions.append(
            {
                "id": "oq-billing-provider",
                "question": "Is a specific payment provider mandated?",
                "blocking": False,
            }
        )
    return questions[:MAX_CLARIFICATION_QUESTIONS]


class PlanningAgent:
    """Turns a natural-language idea into a validated blueprint document."""

    def __init__(self, llm: LLMProvider) -> None:
        self.llm = llm

    async def requirements(self, idea: str) -> list[dict[str, Any]]:
        prompt = (
            "Extract normalised requirements from the product idea. Include functional, "
            "non-functional and constraint requirements, each with acceptance criteria."
        )
        try:
            payload = await self.llm.complete_json(
                task="requirements",
                system=prompt,
                user=idea,
                schema_hint={"requirements": [{"id": "string", "statement": "string"}]},
            )
            requirements = payload.get("requirements")
            if isinstance(requirements, list) and requirements:
                normalised: list[dict[str, Any]] = []
                for index, item in enumerate(requirements[:24], start=1):
                    if not isinstance(item, dict) or not item.get("statement"):
                        continue
                    raw_statement = str(item["statement"]).strip()
                    raw_criteria = item.get("acceptance_criteria") or []
                    criteria = [
                        {
                            "id": slugify(str(criterion.get("id") or f"ac-{index}-{c_idx}")),
                            "statement": str(criterion.get("statement") or "Verified by an automated test"),
                        }
                        for c_idx, criterion in enumerate(raw_criteria, start=1)
                        if isinstance(criterion, dict) and criterion.get("statement")
                    ]
                    if not criteria and "acceptance criteria:" in raw_statement.lower():
                        parts = re.split(r"acceptance criteria:\s*", raw_statement, maxsplit=1, flags=re.IGNORECASE)
                        raw_statement = parts[0].strip(" .")
                        criteria = [
                            {"id": f"ac-{index}-{c_idx}", "statement": piece.strip(" .")}
                            for c_idx, piece in enumerate(re.split(r"[;\n]+", parts[1]), start=1)
                            if piece.strip(" .")
                        ]
                    normalised.append(
                        {
                            "id": slugify(str(item.get("id") or f"req-{index}")),
                            "type": item.get("type")
                            if item.get("type")
                            in {"functional", "non_functional", "constraint", "preference"}
                            else "functional",
                            "statement": raw_statement,
                            "priority": str(item.get("priority") or "should"),
                            "acceptance_criteria": criteria
                            or [
                                {
                                    "id": f"ac-{index}-1",
                                    "statement": f"{raw_statement} is verified by an automated test",
                                }
                            ],
                            "source": item.get("source")
                            if item.get("source") in {"user", "inferred", "agent_proposed"}
                            else "inferred",
                            "confidence": float(item.get("confidence") or 0.6),
                        }
                    )
                if normalised:
                    return normalised
        except (LLMProviderError, ValueError, TypeError) as exc:
            log.warning("requirements_llm_failed", error=str(exc))
        return _fallback_requirements(idea)

    async def decomposition(self, idea: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        try:
            payload = await self.llm.complete_json(
                task="decomposition",
                system=(
                    "Decompose the product into independent functional modules. Each module needs "
                    "purpose, responsibilities, provided and required interfaces."
                ),
                user=idea,
                schema_hint={"modules": [{"id": "string", "name": "string"}], "module_dependencies": []},
            )
        except (LLMProviderError, ValueError, TypeError) as exc:
            log.warning("decomposition_llm_failed", error=str(exc))
            return _fallback_decomposition(idea)

        if not payload.get("modules"):
            return _fallback_decomposition(idea)
        modules = _normalize_modules(payload.get("modules"), idea)
        dependencies = _normalize_dependencies(
            payload.get("module_dependencies"), {module["id"] for module in modules}
        )
        return modules, dependencies

    async def architecture(
        self, idea: str, modules: list[dict[str, Any]], constraints: dict[str, str]
    ) -> dict[str, Any]:
        try:
            payload = await self.llm.complete_json(
                task="architecture",
                system=(
                    "Propose the target technology stack, canonical data models, risks and "
                    "open questions for this application."
                ),
                user=f"{idea}\nModules: {', '.join(module['name'] for module in modules)}",
                schema_hint={"stack": {"language": "typescript"}, "risks": [], "open_questions": []},
            )
        except (LLMProviderError, ValueError, TypeError) as exc:
            log.warning("architecture_llm_failed", error=str(exc))
            payload = {}

        raw_stack = payload.get("stack")
        stack: dict[str, Any] = raw_stack if isinstance(raw_stack, dict) else {}
        merged_stack = {
            "language": "typescript",
            "runtime": "node",
            "package_manager": "npm",
            **{key: str(value) for key, value in stack.items()},
            **{
                key: str(value)
                for key, value in constraints.items()
                if key not in {"target_license", "target_chassis"}
            },
        }
        risks = [
            {
                "id": slugify(str(item.get("id") or f"risk-{index}")),
                "description": str(item.get("description")),
                "severity": item.get("severity")
                if item.get("severity") in {"low", "medium", "high", "critical"}
                else "medium",
                "mitigation": str(item.get("mitigation") or ""),
            }
            for index, item in enumerate(payload.get("risks") or [], start=1)
            if isinstance(item, dict) and item.get("description")
        ]
        open_questions = [
            {
                "id": slugify(str(item.get("id") or f"oq-{index}")),
                "question": str(item.get("question")),
                "blocking": bool(item.get("blocking", False)),
            }
            for index, item in enumerate(payload.get("open_questions") or [], start=1)
            if isinstance(item, dict) and item.get("question")
        ]
        data_models = [
            str(value) for value in payload.get("data_models") or ["User", "Session", "AuditEvent"]
        ]
        return {
            "stack": merged_stack,
            "data_models": data_models,
            "risks": risks,
            "open_questions": open_questions,
        }

    async def presentation(
        self,
        *,
        idea: str,
        requirements: list[dict[str, Any]],
        modules: list[dict[str, Any]],
    ) -> dict[str, str]:
        """Generate polished product title, summary, and Review-tab headings via AI."""
        fallback = build_fallback_presentation(
            idea=idea, requirements=requirements, modules=modules
        )
        if getattr(self.llm, "name", "fake") == "fake":
            return fallback
        try:
            req_preview = [str(r.get("statement") or "") for r in requirements[:8]]
            mod_preview = [
                {"name": m.get("name"), "purpose": m.get("purpose")} for m in modules[:8]
            ]
            payload = await asyncio.wait_for(
                self.llm.complete_json(
                    task="presentation",
                    system=(
                        "You are Reforge's Product Editor. Given a user's rough product idea, "
                        "requirements, and decomposed modules, write crisp, polished, product-grade "
                        "titles, summaries, and UI headings/subheadings tailored to the specific "
                        "domain. NEVER copy-paste the user's raw prompt or conversational filler "
                        "like 'its for me I want a...'. Return a JSON object with string fields: "
                        "project_title (2-5 words), project_summary (1-2 clean sentences), "
                        "review_heading, review_subheading, overview_heading, requirements_heading, "
                        "requirements_subheading, modules_heading, modules_subheading, "
                        "questions_heading, risks_heading."
                    ),
                    user=json.dumps(
                        {
                            "raw_user_idea": idea[:2000],
                            "requirements": req_preview,
                            "modules": mod_preview,
                        },
                        indent=2,
                    ),
                    schema_hint={key: "string" for key in fallback},
                    max_tokens=1024,
                ),
                timeout=45.0,
            )
            merged: dict[str, str] = {}
            for key, default_val in fallback.items():
                raw_val = str(payload.get(key) or "").strip()
                # Guard against echoing raw conversational prompt verbatim
                if raw_val and raw_val.lower() != idea.strip().lower():
                    merged[key] = raw_val[:260 if "summary" in key or "subheading" in key else 120]
                else:
                    merged[key] = default_val
            return merged
        except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
            log.warning("presentation_llm_failed", error=str(exc) or type(exc).__name__)
            return fallback

    def assemble(
        self,
        *,
        idea: str,
        constraints: dict[str, str],
        requirements: list[dict[str, Any]],
        modules: list[dict[str, Any]],
        dependencies: list[dict[str, Any]],
        architecture: dict[str, Any],
        questions: list[dict[str, Any]],
        presentation: dict[str, str] | None = None,
        user_repositories: list[str] | None = None,
    ) -> dict[str, Any]:
        targets = ["web"]
        if "mobile" in idea.lower():
            targets.append("mobile")
        if "desktop" in idea.lower():
            targets.append("desktop")
        data_models = list(architecture.get("data_models", []))
        resolved_presentation = presentation or build_fallback_presentation(
            idea=idea, requirements=requirements, modules=modules
        )
        normalized_repos = normalize_repository_urls(user_repositories)
        return {
            "schema_version": "1.1",
            "project": {
                "name": resolved_presentation.get("project_title") or infer_project_name(idea),
                "description": (
                    resolved_presentation.get("project_summary") or idea.strip()
                )[:2000],
                "targets": targets,
                "constraints": constraints,
            },
            "target_license": str(constraints.get("target_license") or "PROPRIETARY"),
            "target_chassis": default_target_chassis(architecture.get("stack", {})),
            "canonical_schema": default_canonical_schema(data_models),
            "requirements": requirements,
            "modules": modules,
            "module_dependencies": dependencies,
            "architecture": {
                "stack": architecture.get("stack", {}),
                "directory_structure": [
                    "src/modules",
                    "src/contracts",
                    "src/shared",
                    "tests",
                ],
                "data_models": data_models,
                "interfaces": sorted({value for module in modules for value in module.get("provides", [])}),
                "integration_strategy": "composition_spectrum",
            },
            "risks": architecture.get("risks", []),
            "open_questions": (architecture.get("open_questions", []) + list(questions))[
                :MAX_CLARIFICATION_QUESTIONS
            ],
            "metadata": {
                "idea": idea,
                "generated_by": "planning-agent",
                "presentation": resolved_presentation,
                "user_repositories": normalized_repos,
            },
        }
