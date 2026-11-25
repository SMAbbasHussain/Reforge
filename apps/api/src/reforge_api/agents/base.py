"""Common agent task lifecycle (docs 5.12, 14.3)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.enums import AgentType, TaskStatus
from reforge_api.domain.models import AgentTask
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow


async def start_task(
    db: AsyncSession,
    *,
    project_id: str,
    agent_type: AgentType | str,
    task_type: str,
    workflow_id: str | None = None,
    build_id: str | None = None,
    input_artifact_ids: list[str] | None = None,
) -> AgentTask:
    task = AgentTask(
        id=new_id("tsk"),
        project_id=project_id,
        workflow_id=workflow_id,
        build_id=build_id,
        agent_type=AgentType(agent_type).value,
        task_type=task_type,
        input_artifact_ids=input_artifact_ids or [],
        status=TaskStatus.RUNNING.value,
        started_at=utcnow(),
    )
    db.add(task)
    await db.flush()
    return task


async def finish_task(
    db: AsyncSession,
    task: AgentTask,
    *,
    status: TaskStatus | str = TaskStatus.COMPLETED,
    result_artifact_id: str | None = None,
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> AgentTask:
    task.status = TaskStatus(status).value
    task.result_artifact_id = result_artifact_id
    task.error = error
    task.completed_at = utcnow()
    if extra:
        task.input_artifact_ids = [*task.input_artifact_ids, *extra.get("input_artifact_ids", [])]
    await db.flush()
    return task
