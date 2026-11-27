"""Linear agent graph.

LangGraph executes the node sequence while the caller persists state after each
node, so a workflow survives a restart even though the in-process graph does
not. If LangGraph is unavailable the same nodes run sequentially.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any, TypedDict, cast

from reforge_observability import get_logger

log = get_logger(__name__)

NodeFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class WorkflowState(TypedDict, total=False):
    idea: str
    constraints: dict[str, str]
    user_repositories: list[str]
    requirements: list[dict[str, Any]]
    modules: list[dict[str, Any]]
    module_dependencies: list[dict[str, Any]]
    architecture: dict[str, Any]
    presentation: dict[str, str]
    risks: list[dict[str, Any]]
    questions: list[dict[str, Any]]
    blueprint: dict[str, Any]
    completed: list[str]
    error: str


async def run_linear_graph(
    *,
    name: str,
    nodes: Sequence[tuple[str, NodeFn]],
    state: dict[str, Any],
    on_node_complete: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    completed = list(state.get("completed") or [])

    async def _invoke(node_name: str, node: NodeFn, current: dict[str, Any]) -> dict[str, Any]:
        partial = await node(current)
        merged = {**current, **(partial or {})}
        done = list(dict.fromkeys([*merged.get("completed", []), node_name]))
        merged["completed"] = done
        if on_node_complete is not None:
            await on_node_complete(node_name, merged)
        return merged

    pending = [(node_name, node) for node_name, node in nodes if node_name not in completed]

    try:
        from langgraph.graph import END, StateGraph

        graph = StateGraph(WorkflowState)
        for node_name, node in nodes:
            graph.add_node(node_name, _make_node(node_name, node))
        graph.set_entry_point(nodes[0][0])
        for (left, _), (right, _) in zip(nodes, nodes[1:], strict=False):
            graph.add_edge(left, right)
        graph.add_edge(nodes[-1][0], END)
        compiled = graph.compile()
        initial = cast("WorkflowState", {**state, "completed": completed})
        result = await compiled.ainvoke(initial)
        merged = {**state, **cast("dict[str, Any]", result)}
        if on_node_complete is not None:
            for node_name, _ in pending:
                await on_node_complete(node_name, merged)
        return merged
    except Exception as exc:  # pragma: no cover - fallback path
        log.warning("langgraph_unavailable", graph=name, error=str(exc))
        current = dict(state)
        for node_name, node in pending:
            current = await _invoke(node_name, node, current)
        return current


def _make_node(node_name: str, node: NodeFn) -> Any:
    async def _node(state: dict[str, Any]) -> dict[str, Any]:
        partial = await node(state)
        done = list(dict.fromkeys([*(state.get("completed") or []), node_name]))
        return {**(partial or {}), "completed": done}

    _node.__name__ = f"node_{node_name}"
    return _node
