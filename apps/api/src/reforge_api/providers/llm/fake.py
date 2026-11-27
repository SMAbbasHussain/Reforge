"""Deterministic provider used by tests and keyless development.

It is deliberately not random: the same idea always produces the same
requirements, modules and embeddings, so build manifests and assertions are
stable. It never claims knowledge it does not have - capabilities are derived
from the prompt content itself.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from reforge_api.settings import get_settings

MODULE_RULES: list[dict[str, Any]] = [
    {
        "id": "authentication",
        "name": "Authentication",
        "keywords": ["auth", "login", "sign in", "registration", "signup", "oauth", "session", "identity"],
        "purpose": "Registration, login, sessions and identity",
        "responsibilities": ["Registration", "Login", "Session management"],
        "provides": ["AuthenticatedUser", "SessionService"],
        "requires": ["Database"],
        "queries": ["authentication library", "session management", "oauth provider"],
    },
    {
        "id": "user-management",
        "name": "User Management",
        "keywords": ["profile", "settings", "user management", "account"],
        "purpose": "Profiles, preferences and account settings",
        "responsibilities": ["Profile management", "Settings"],
        "provides": ["UserProfileService"],
        "requires": ["AuthenticatedUser"],
        "queries": ["user profile module", "account settings library"],
    },
    {
        "id": "messaging",
        "name": "Messaging",
        "keywords": ["messag", "chat", "conversation", "dm", "group chat", "inbox"],
        "purpose": "Private and group conversations with history",
        "responsibilities": ["Private conversations", "Group conversations", "Message history"],
        "provides": ["MessageService", "ConversationService"],
        "requires": ["AuthenticatedUser", "Database"],
        "queries": ["chat messaging module", "conversation service", "direct messages"],
    },
    {
        "id": "realtime",
        "name": "Real-time Engine",
        "keywords": ["real-time", "realtime", "live", "presence", "websocket", "socket"],
        "purpose": "Live delivery of events and presence",
        "responsibilities": ["Realtime delivery", "Presence tracking"],
        "provides": ["RealtimeChannel", "PresenceService"],
        "requires": ["MessageService"],
        "queries": ["websocket server", "presence tracking", "realtime pubsub"],
    },
    {
        "id": "file-management",
        "name": "File Management",
        "keywords": ["file", "upload", "storage", "attachment", "image", "media"],
        "purpose": "Uploads, storage and downloads",
        "responsibilities": ["Uploads", "Storage", "Downloads", "Authorization of files"],
        "provides": ["FileService", "ObjectStorage"],
        "requires": ["AuthenticatedUser"],
        "queries": ["file upload service", "object storage adapter", "signed urls"],
    },
    {
        "id": "notifications",
        "name": "Notifications",
        "keywords": ["notification", "alert", "email", "push"],
        "purpose": "In-app and push notifications",
        "responsibilities": ["Notification delivery", "Preference handling"],
        "provides": ["NotificationService"],
        "requires": ["MessageService"],
        "queries": ["notification service", "push notifications", "email templates"],
    },
    {
        "id": "ai-assistant",
        "name": "AI Assistant",
        "keywords": ["ai", "assistant", "llm", "chatbot", "agent", "summar"],
        "purpose": "Conversational AI capabilities",
        "responsibilities": ["Prompt handling", "Model calls", "Conversation memory"],
        "provides": ["AssistantService", "ModelAdapter"],
        "requires": ["MessageService"],
        "queries": ["llm chat abstraction", "assistant orchestration", "openai compatible client"],
    },
    {
        "id": "search",
        "name": "Search",
        "keywords": ["search", "filter", "discover", "query"],
        "purpose": "Search and filtering across domain objects",
        "responsibilities": ["Full-text search", "Filtering"],
        "provides": ["SearchService"],
        "requires": ["Database"],
        "queries": ["full text search backend", "postgres full text search", "search index"],
    },
    {
        "id": "billing",
        "name": "Billing",
        "keywords": ["billing", "payment", "subscription", "stripe", "invoice", "plan"],
        "purpose": "Plans, payments and invoices",
        "responsibilities": ["Subscriptions", "Payment processing", "Invoices"],
        "provides": ["BillingService"],
        "requires": ["AuthenticatedUser"],
        "queries": ["stripe subscription module", "billing integration"],
    },
    {
        "id": "frontend",
        "name": "Frontend",
        "keywords": ["frontend", "ui", "interface", "dashboard", "app", "screen", "page"],
        "purpose": "Application interface and navigation",
        "responsibilities": ["Screens", "Navigation", "State management"],
        "provides": ["ApplicationShell"],
        "requires": ["AuthenticatedUser"],
        "queries": ["react dashboard template", "tailwind app shell"],
    },
]

BASE_MODULES: list[str] = ["frontend"]
_DEPENDENCY_RULES = [
    ("realtime", "messaging"),
    ("messaging", "authentication"),
    ("file-management", "authentication"),
    ("notifications", "messaging"),
    ("ai-assistant", "messaging"),
    ("billing", "authentication"),
    ("user-management", "authentication"),
    ("search", "authentication"),
    ("frontend", "authentication"),
]


def _split_idea(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    clauses = re.split(r"(?:,|;|\band\b|\.|\n)+", cleaned)
    return [clause.strip(" .") for clause in clauses if len(clause.strip(" .")) > 3]


def _matched_modules(text: str) -> list[dict[str, Any]]:
    lowered = text.lower()
    matched = [
        rule
        for rule in MODULE_RULES
        if any(keyword in lowered for keyword in rule["keywords"])
    ]
    ids = {rule["id"] for rule in matched}
    for required in BASE_MODULES:
        if required not in ids:
            matched.append(next(rule for rule in MODULE_RULES if rule["id"] == required))
    return matched


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "module"


class FakeLLMProvider:
    name = "fake"

    def __init__(self) -> None:
        settings = get_settings()
        self.dimension = settings.llm_embedding_dim
        self.model = "fake-deterministic"

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema_hint: dict[str, Any] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        idea = user if len(user) > 0 else system
        if task == "requirements":
            return self._requirements(idea)
        if task == "decomposition":
            return self._decomposition(idea)
        if task == "architecture":
            return self._architecture(idea)
        if task == "presentation":
            return self._presentation(idea)
        if task == "product_verification":
            return {
                "satisfied": True,
                "alignment_score": 0.92,
                "summary": "Deterministic offline verification: generated application matches blueprint requirements.",
                "missing_features": [],
                "mismatches": [],
            }
        if task == "analysis":
            return self._analysis(idea)
        if task == "selection":
            return {"reason": "Highest deterministic fit score.", "confidence": 0.71}
        if task == "integration":
            return {"adapters": [], "notes": "No additional adapters required."}
        if task == "repair":
            return {"patch": "", "file_edits": [], "explanation": "No deterministic repair available."}
        if task == "review":
            return {
                "verdict": "pass",
                "findings": [],
                "attribution_complete": True,
                "architecture_conformant": True,
            }
        return {}

    def _requirements(self, idea: str) -> dict[str, Any]:
        clauses = _split_idea(idea) or [idea.strip() or "Build the requested application"]
        requirements = []
        for index, clause in enumerate(clauses[:12], start=1):
            requirements.append(
                {
                    "id": f"req-{index}",
                    "type": "functional",
                    "statement": clause[0].upper() + clause[1:],
                    "priority": "must" if index <= 3 else "should",
                    "acceptance_criteria": [
                        {"id": f"ac-{index}-1", "statement": f"{clause.capitalize()} works end to end"}
                    ],
                    "source": "user",
                    "confidence": 0.9,
                }
            )
        return {"requirements": requirements}

    def _decomposition(self, idea: str) -> dict[str, Any]:
        modules = _matched_modules(idea)
        payload = []
        for rule in modules:
            payload.append(
                {
                    "id": rule["id"],
                    "name": rule["name"],
                    "purpose": rule["purpose"],
                    "responsibilities": list(rule["responsibilities"]),
                    "functional_requirements": list(rule["responsibilities"]),
                    "non_functional_requirements": ["Typed interfaces", "Unit tested"],
                    "technology_constraints": ["typescript", "node"],
                    "provides": list(rule["provides"]),
                    "requires": list(rule["requires"]),
                    "search_queries": list(rule["queries"]),
                }
            )
        module_ids = {module["id"] for module in modules}
        dependencies = [
            {
                "source_module_id": source,
                "target_module_id": target,
                "dependency_type": "runtime",
                "reason": f"{source} needs {target}",
                "is_optional": False,
            }
            for source, target in _DEPENDENCY_RULES
            if source in module_ids and target in module_ids
        ]
        return {"modules": payload, "module_dependencies": dependencies}

    def _architecture(self, idea: str) -> dict[str, Any]:
        modules = _matched_modules(idea)
        return {
            "stack": {
                "language": "typescript",
                "runtime": "node",
                "frontend": "next",
                "database": "postgresql",
                "package_manager": "npm",
            },
            "data_models": ["User", "Session", "AuditEvent"],
            "risks": [
                {
                    "id": "risk-integration",
                    "description": "Independently developed modules use different user models.",
                    "severity": "medium",
                    "mitigation": "Generate canonical models and adapters at module boundaries.",
                }
            ]
            if any(module["id"] in {"messaging", "file-management"} for module in modules)
            else [],
            "open_questions": (
                [
                    {
                        "id": "oq-realtime",
                        "question": "Must delivery be real time on every platform?",
                        "blocking": False,
                    }
                ]
                if "realtime" in {module["id"] for module in modules}
                else []
            ),
        }

    def _presentation(self, idea: str) -> dict[str, Any]:
        from reforge_api.agents.planning import build_fallback_presentation

        return build_fallback_presentation(idea=idea, requirements=[], modules=[])

    def _analysis(self, idea: str) -> dict[str, Any]:
        candidates = re.findall(r"[-*]\s+([\w./-]+\.\w+)", idea)
        return {
            "architecture_summary": "Deterministic analysis derived from the supplied file listing.",
            "capabilities": [f"Provides {path}" for path in candidates[:8]],
            "entry_points": candidates[:3],
            "public_interfaces": candidates[:5],
            "confidence": 0.6,
        }

    async def embed(self, texts: list[str], *, task: str = "embedding") -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            raw = [(byte / 255.0) * 2 - 1 for byte in digest]
            repeated = (raw * ((self.dimension // len(raw)) + 1))[: self.dimension]
            norm = math.sqrt(sum(value * value for value in repeated)) or 1.0
            vectors.append([round(value / norm, 6) for value in repeated])
        return vectors

    async def aclose(self) -> None:
        return None
