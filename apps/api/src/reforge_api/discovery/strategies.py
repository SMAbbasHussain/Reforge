"""Multi-intent repository search strategies (Part 2.1).

Metadata keyword matching finds repositories that *mention* a capability. That
is not the same as finding a reusable implementation, so every blueprint module
is searched through several independent intents:

* capability      - the functional behaviour in plain words,
* technical       - implementation-level vocabulary for the same behaviour,
* framework       - an implementation for the target chassis framework,
* package         - npm packages and SDKs,
* api_service     - HTTP APIs and self-hosted services,
* complete_app    - complete applications that already implement the module,
* alternative     - alternative or lightweight implementations,
* infrastructure  - containerised or self-hostable deployments.

Strategies are interleaved round-robin so a bounded query budget always covers
several intents instead of spending every query on the same phrasing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from reforge_api.discovery.surfaces import SurfaceKind


class SearchIntent(StrEnum):
    CAPABILITY = "capability"
    TECHNICAL = "technical"
    FRAMEWORK = "framework"
    PACKAGE = "package"
    API_SERVICE = "api_service"
    COMPLETE_APP = "complete_app"
    ALTERNATIVE = "alternative"
    INFRASTRUCTURE = "infrastructure"


INTENT_ORDER: tuple[SearchIntent, ...] = (
    SearchIntent.CAPABILITY,
    SearchIntent.TECHNICAL,
    SearchIntent.PACKAGE,
    SearchIntent.API_SERVICE,
    SearchIntent.FRAMEWORK,
    SearchIntent.COMPLETE_APP,
    SearchIntent.ALTERNATIVE,
    SearchIntent.INFRASTRUCTURE,
)

INTENT_LABELS: dict[SearchIntent, str] = {
    SearchIntent.CAPABILITY: "exact functional capability",
    SearchIntent.TECHNICAL: "technical implementation",
    SearchIntent.FRAMEWORK: "framework-specific implementation",
    SearchIntent.PACKAGE: "package or SDK",
    SearchIntent.API_SERVICE: "HTTP API or service",
    SearchIntent.COMPLETE_APP: "complete application example",
    SearchIntent.ALTERNATIVE: "alternative implementation",
    SearchIntent.INFRASTRUCTURE: "infrastructure / self-hosting",
}

INTENT_EXPECTED_SURFACE: dict[SearchIntent, SurfaceKind | None] = {
    SearchIntent.CAPABILITY: None,
    SearchIntent.TECHNICAL: SurfaceKind.SOURCE,
    SearchIntent.FRAMEWORK: SurfaceKind.SOURCE,
    SearchIntent.PACKAGE: SurfaceKind.PACKAGE,
    SearchIntent.API_SERVICE: SurfaceKind.HOSTED_API,
    SearchIntent.COMPLETE_APP: SurfaceKind.SOURCE,
    SearchIntent.ALTERNATIVE: None,
    SearchIntent.INFRASTRUCTURE: SurfaceKind.SERVICE,
}

# ``{name}`` and ``{responsibility}`` are always available; ``{language}`` and
# ``{framework}`` are omitted when the target is unknown.
INTENT_TEMPLATES: dict[SearchIntent, tuple[str, ...]] = {
    SearchIntent.CAPABILITY: (
        "{name}",
        "{responsibility}",
        "{name} {responsibility}",
    ),
    SearchIntent.TECHNICAL: (
        "{name} {language}",
        "{responsibility} library",
        "{responsibility} implementation {language}",
    ),
    SearchIntent.FRAMEWORK: (
        "{name} {framework}",
        "{framework} {responsibility}",
    ),
    SearchIntent.PACKAGE: (
        "{name} npm",
        "{name} sdk",
        "{responsibility} package",
    ),
    SearchIntent.API_SERVICE: (
        "{name} api",
        "{responsibility} rest api",
        "{name} self hosted server",
    ),
    SearchIntent.COMPLETE_APP: (
        "{name} example app",
        "open source {name} application",
    ),
    SearchIntent.ALTERNATIVE: (
        "{name} alternative",
        "lightweight {name} implementation",
        "{responsibility} minimal",
    ),
    SearchIntent.INFRASTRUCTURE: (
        "{name} docker",
        "{name} self-hosted deploy",
    ),
}

FRAMEWORK_ALIASES: dict[str, str] = {
    "nextjs-app-router": "next.js",
    "nextjs": "next.js",
    "next": "next.js",
    "express": "express",
    "fastify": "fastify",
    "nestjs": "nestjs",
    "hono": "hono",
    "remix": "remix",
    "sveltekit": "sveltekit",
    "fastapi": "fastapi",
    "django": "django",
    "vue": "vue",
    "svelte": "svelte",
}

_STOP_TERMS = frozenset(
    {
        "with",
        "from",
        "that",
        "this",
        "into",
        "over",
        "only",
        "have",
        "will",
        "your",
        "their",
        "about",
        "using",
        "based",
        "module",
        "service",
        "application",
        "system",
        "management",
        "behaviour",
        "functionality",
    }
)


@dataclass(frozen=True)
class SearchStrategy:
    intent: SearchIntent
    query: str
    rationale: str
    expected_surface: SurfaceKind | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent.value,
            "query": self.query,
            "rationale": self.rationale,
            "expected_surface": (
                self.expected_surface.value if self.expected_surface else None
            ),
        }


def _framework_from_value(framework: Any) -> str | None:
    raw = str(framework or "").strip().lower()
    if not raw:
        return None
    return FRAMEWORK_ALIASES.get(raw, raw)


def framework_hint(chassis: Any = None) -> str | None:
    """Read the framework out of a TargetChassis model or plain mapping."""
    if chassis is None:
        return None
    if isinstance(chassis, Mapping):
        return _framework_from_value(chassis.get("framework"))
    return _framework_from_value(getattr(chassis, "framework", None))


def module_terms(module: Mapping[str, Any]) -> list[str]:
    """Ordered, de-duplicated, stop-word filtered terms describing a module."""
    values = [
        str(module.get("name") or ""),
        str(module.get("purpose") or ""),
        *[str(value) for value in module.get("responsibilities") or []],
    ]
    terms: list[str] = []
    for value in values:
        for token in value.lower().replace("-", " ").split():
            cleaned = token.strip(".,;:()[]/")
            if len(cleaned) > 3 and cleaned not in _STOP_TERMS and cleaned not in terms:
                terms.append(cleaned)
    return terms[:8]


def _normalize(query: str) -> str:
    return " ".join(str(query or "").split()).strip().lower()


def generate_search_strategies(
    module: Mapping[str, Any],
    *,
    language: str | None = "typescript",
    framework: str | None = None,
    max_strategies: int = 6,
    intents: Iterable[SearchIntent] | None = None,
) -> list[SearchStrategy]:
    """Generate interleaved, de-duplicated strategies within a query budget."""
    if max_strategies <= 0:
        return []
    name = str(module.get("name") or module.get("id") or "").strip()
    responsibilities = [
        str(value).strip()
        for value in module.get("responsibilities") or []
        if str(value).strip()
    ]
    purpose = str(module.get("purpose") or "").strip()
    responsibility = responsibilities[0] if responsibilities else purpose or name
    terms = module_terms(module)
    responsibility_phrase = " ".join(terms[:3]) or responsibility
    # Template queries use the cleaned keyword phrase, not the raw module name:
    # searching GitHub for the literal "PDF Processing Module" surfaces tiny
    # personal repos that mention the phrase, not real libraries.
    name_phrase = responsibility_phrase or name

    values = {
        "name": name_phrase,
        "responsibility": responsibility_phrase,
        "language": (language or "").strip(),
        "framework": _framework_from_value(framework) or "",
    }

    selected_intents = list(intents) if intents is not None else list(INTENT_ORDER)
    per_intent: dict[SearchIntent, list[SearchStrategy]] = {}
    seen: set[str] = set()
    for intent in selected_intents:
        produced: list[SearchStrategy] = []
        for template in INTENT_TEMPLATES.get(intent, ()):
            if any(f"{{{key}}}" in template and not values.get(key) for key in values):
                continue
            query = " ".join(template.format(**values).split())
            key = _normalize(query)
            if not key or key in seen:
                continue
            if key == _normalize(name) and seen:
                continue
            seen.add(key)
            produced.append(
                SearchStrategy(
                    intent=intent,
                    query=query,
                    rationale=f"Search for a module {INTENT_LABELS[intent]}: {query}",
                    expected_surface=INTENT_EXPECTED_SURFACE[intent],
                )
            )
            if len(produced) >= 2:
                break
        per_intent[intent] = produced

    strategies: list[SearchStrategy] = []
    depth = 0
    while len(strategies) < max_strategies:
        added = False
        for intent in selected_intents:
            produced = per_intent.get(intent, [])
            if depth < len(produced):
                strategies.append(produced[depth])
                added = True
                if len(strategies) >= max_strategies:
                    break
        if not added:
            break
        depth += 1
    return strategies


def search_fields_for(intent: SearchIntent) -> tuple[str, ...]:
    """Provider search scope for an intent (GitHub maps these to ``in:``)."""
    if intent in {SearchIntent.PACKAGE, SearchIntent.INFRASTRUCTURE}:
        return ("name", "description")
    if intent is SearchIntent.ALTERNATIVE:
        return ("name", "description", "readme")
    return ("name", "description", "readme")


def search_topics_for(module: Mapping[str, Any]) -> tuple[str, ...]:
    """Repository topic hints derived from the module's primary terms."""
    return tuple(module_terms(module)[:2])


def strategy_intents(strategies: Iterable[SearchStrategy]) -> list[str]:
    ordered: list[str] = []
    for strategy in strategies:
        if strategy.intent.value not in ordered:
            ordered.append(strategy.intent.value)
    return ordered
