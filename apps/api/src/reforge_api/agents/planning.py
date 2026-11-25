"""Planning Agent: requirements, decomposition, architecture (docs 6.2, 11)."""

from __future__ import annotations

import re
from typing import Any

from reforge_observability import get_logger

from reforge_api.providers.llm.base import LLMProvider, LLMProviderError

log = get_logger(__name__)

MAX_CLARIFICATION_QUESTIONS = 5


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "module"


def infer_project_name(idea: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", idea)
    if not words:
        return "Reforged Application"
    return " ".join(word.capitalize() for word in words[:6])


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
            modules.append(
                {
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
                    "status": "proposed",
                }
            )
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
                    normalised.append(
                        {
                            "id": slugify(str(item.get("id") or f"req-{index}")),
                            "type": item.get("type")
                            if item.get("type")
                            in {"functional", "non_functional", "constraint", "preference"}
                            else "functional",
                            "statement": str(item["statement"]),
                            "priority": str(item.get("priority") or "should"),
                            "acceptance_criteria": [
                                {
                                    "id": slugify(str(criterion.get("id") or f"ac-{index}-1")),
                                    "statement": str(criterion.get("statement") or "Verified by an automated test"),
                                }
                                for criterion in (item.get("acceptance_criteria") or [])
                                if isinstance(criterion, dict)
                            ]
                            or [
                                {
                                    "id": f"ac-{index}-1",
                                    "statement": f"{item['statement']} is verified by an automated test",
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
            payload = {}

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
            **constraints,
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
    ) -> dict[str, Any]:
        targets = ["web"]
        if "mobile" in idea.lower():
            targets.append("mobile")
        if "desktop" in idea.lower():
            targets.append("desktop")
        return {
            "schema_version": "1.0",
            "project": {
                "name": infer_project_name(idea),
                "description": idea.strip()[:2000],
                "targets": targets,
                "constraints": constraints,
            },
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
                "data_models": architecture.get("data_models", []),
                "interfaces": sorted({value for module in modules for value in module.get("provides", [])}),
                "integration_strategy": "source_extraction",
            },
            "risks": architecture.get("risks", []),
            "open_questions": (architecture.get("open_questions", []) + list(questions))[
                :MAX_CLARIFICATION_QUESTIONS
            ],
            "metadata": {"idea": idea, "generated_by": "planning-agent"},
        }
