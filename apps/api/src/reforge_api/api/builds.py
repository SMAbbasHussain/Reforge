"""Build Mode endpoints (docs 17.1, 20.1-20.5)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select

from reforge_api.api.deps import CurrentUser, OwnedBuild, OwnedProject, SessionDep
from reforge_api.api.schemas import (
    AgentTaskOut,
    ArtifactOut,
    BuildCreateRequest,
    BuildOut,
    BuildRetryRequest,
    EmulatorLaunchRequest,
    PreviewChatRequest,
)
from reforge_api.compatibility.app_generator import (
    apply_preview_chat_edit,
    fallback_app_html,
)
from reforge_api.domain.artifacts import put_artifact
from reforge_api.domain.blueprints import get_version
from reforge_api.domain.enums import STAGE_ORDER, BuildStage, BuildStatus, ProjectStatus
from reforge_api.domain.models import AgentTask, Artifact, Build, Project, Workspace
from reforge_api.domain.projects import transition_project
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.execution.packager import (
    build_executable_bundle,
    slugify_filename,
    zip_workspace,
)
from reforge_api.execution.preview import (
    detect_local_emulators,
    detect_targets,
    launch_local_emulator,
)
from reforge_api.execution.workspaces import resolve_workspace, workspace_checkpoint
from reforge_api.providers.llm.byok import resolve_llm_for_project
from reforge_api.security.policies import build_mode
from reforge_api.shared.errors import Conflict, NotFound, ValidationFailed
from reforge_api.shared.time import utcnow
from reforge_api.workflows.build import _first_incomplete_stage, run_build, schedule_build, start_build

router = APIRouter(prefix="/api", tags=["builds"])


@router.post("/projects/{project_id}/builds", response_model=BuildOut, status_code=201)
async def create_build(
    payload: BuildCreateRequest, project: OwnedProject, db: SessionDep, user: CurrentUser
):
    build = await start_build(db, project, idempotency_key=payload.idempotency_key)
    await db.commit()
    await db.refresh(build)
    if payload.auto_start:
        schedule_build(build.id)
    return build


@router.get("/projects/{project_id}/builds", response_model=list[BuildOut])
async def list_builds(project: OwnedProject, db: SessionDep):
    statement = (
        select(Build).where(Build.project_id == project.id).order_by(Build.created_at.desc())
    )
    return list((await db.execute(statement)).scalars().all())


@router.get("/builds/{build_id}", response_model=BuildOut)
async def get_build(build: OwnedBuild):
    return build


@router.post("/builds/{build_id}/run", response_model=BuildOut)
async def run_build_inline(build: OwnedBuild, db: SessionDep):
    """Synchronous run used by operators and tests; the UI uses the background start."""
    result = await run_build(db, build.id)
    await db.refresh(result)
    return result


@router.post("/builds/{build_id}/pause", response_model=BuildOut)
async def pause_build(build: OwnedBuild, db: SessionDep):
    if build.status != BuildStatus.RUNNING.value:
        raise Conflict(f"build is {build.status}; only running builds can be paused")
    build.pause_requested = True
    await db.commit()
    await db.refresh(build)
    return build


@router.post("/builds/{build_id}/resume", response_model=BuildOut)
async def resume_build(build: OwnedBuild, db: SessionDep):
    if build.status not in {BuildStatus.PAUSED.value, BuildStatus.PENDING.value}:
        raise Conflict(f"build is {build.status}; only paused builds can be resumed")
    build.pause_requested = False
    build.cancel_requested = False
    await db.commit()
    schedule_build(build.id)
    await db.refresh(build)
    return build


@router.post("/builds/{build_id}/retry", response_model=BuildOut)
async def retry_build(
    build: OwnedBuild,
    db: SessionDep,
    payload: BuildRetryRequest | None = None,
):
    """Retry a failed or paused build starting from a specific (or failed) stage."""
    if build.status not in {BuildStatus.FAILED.value, BuildStatus.PAUSED.value}:
        raise Conflict(f"build is {build.status}; only failed or paused builds can be retried")
    requested_stage = payload.stage if payload else None
    if requested_stage:
        try:
            target_stage = BuildStage(requested_stage)
        except ValueError as exc:
            raise ValidationFailed(
                f"unknown build stage: {requested_stage}",
                details={"valid_stages": [s.value for s in STAGE_ORDER]},
            ) from exc
    else:
        target_stage = _first_incomplete_stage(build)

    auto_start = payload.auto_start if payload is not None else True
    if auto_start:
        schedule_build(build.id, resume_from_stage=target_stage)
    else:
        await run_build(db, build.id, resume_from_stage=target_stage)
    await db.refresh(build)
    return build


@router.post("/builds/{build_id}/cancel", response_model=BuildOut)
async def cancel_build(build: OwnedBuild, db: SessionDep):
    if build.status in {
        BuildStatus.COMPLETED.value,
        BuildStatus.CANCELLED.value,
        BuildStatus.FAILED.value,
    }:
        raise Conflict(f"build is already {build.status}")
    if build.status in {BuildStatus.PENDING.value, BuildStatus.PAUSED.value}:
        # No worker is running in either state to observe a cancellation flag.
        # Finish here rather than blocking the project on an inactive build.
        was_pending = build.status == BuildStatus.PENDING.value
        build.status = BuildStatus.CANCELLED.value
        build.cancel_requested = False
        build.pause_requested = False
        build.completed_at = utcnow()
        build.failure_summary = "cancelled before start" if was_pending else "cancelled while paused"
        project = await db.get(Project, build.project_id)
        if project is not None and project.status in {
            ProjectStatus.BUILDING.value,
            ProjectStatus.TESTING.value,
        }:
            await transition_project(db, project, ProjectStatus.CANCELLED, reason="build cancelled")
        await publish(
            db,
            project_id=build.project_id,
            event_type=EventType.BUILD_CANCELLED,
            payload={"build_id": build.id, "stage": build.current_stage},
            build_id=build.id,
        )
    else:
        build.cancel_requested = True
    await db.commit()
    await db.refresh(build)
    return build


@router.get("/builds/{build_id}/tasks", response_model=list[AgentTaskOut])
async def build_tasks(build: OwnedBuild, db: SessionDep):
    statement = (
        select(AgentTask)
        .where(AgentTask.build_id == build.id)
        .order_by(AgentTask.created_at.asc())
    )
    return list((await db.execute(statement)).scalars().all())


@router.get("/builds/{build_id}/artifacts", response_model=list[ArtifactOut])
async def build_artifacts(build: OwnedBuild, db: SessionDep):
    statement = (
        select(Artifact)
        .where(Artifact.build_id == build.id)
        .order_by(Artifact.created_at.asc())
    )
    return list((await db.execute(statement)).scalars().all())


@router.get("/builds/{build_id}/preview-info")
async def build_preview_info(build: OwnedBuild, db: SessionDep):
    """Describe how to preview this built application (web browser and/or mobile emulator)."""
    version = await get_version(db, build.blueprint_version_id)
    target_info = detect_targets(version.document or {})
    emulators = await detect_local_emulators() if target_info["is_mobile"] else []
    return {
        "build_id": build.id,
        "status": build.status,
        "targets": target_info["targets"],
        "is_web": target_info["is_web"],
        "is_mobile": target_info["is_mobile"],
        "preview_url": f"/api/builds/{build.id}/preview",
        "available_emulators": emulators,
    }


async def _ensure_preview_html(
    build: Build, db: SessionDep
) -> tuple[str, Project | None, Workspace | None]:
    project = await db.get(Project, build.project_id)
    version = await get_version(db, build.blueprint_version_id)
    workspace = await db.get(Workspace, build.workspace_id) if build.workspace_id else None
    workspace_root = resolve_workspace(workspace) if workspace is not None else None

    if workspace_root is not None:
        app_file = workspace_root / "public" / "app.html"
        if app_file.is_file():
            return app_file.read_text(encoding="utf-8", errors="replace"), project, workspace

    # Instant, non-blocking app UI rendering so Preview never hangs on slow upstream LLMs.
    html_doc = fallback_app_html(
        project_name=project.name if project else "Reforge Application",
        description=project.description if project else "",
        blueprint_doc=version.document or {},
    )
    if workspace_root is not None:
        try:
            (workspace_root / "public").mkdir(parents=True, exist_ok=True)
            (workspace_root / "public" / "app.html").write_text(html_doc, encoding="utf-8")
            (workspace_root / "public" / "index.html").write_text(html_doc, encoding="utf-8")
        except OSError:
            pass
    return html_doc, project, workspace


@router.get("/builds/{build_id}/preview", response_class=HTMLResponse)
async def build_preview_html(build: OwnedBuild, db: SessionDep):
    """Serve the actual interactive built application in the browser (instant)."""
    if build.status != BuildStatus.COMPLETED.value:
        raise Conflict(f"build is {build.status}; preview is available once a build completes")
    html_doc, _, _ = await _ensure_preview_html(build, db)
    return HTMLResponse(
        content=html_doc,
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@router.post("/builds/{build_id}/preview/chat")
async def preview_chat_edit(
    payload: PreviewChatRequest,
    build: OwnedBuild,
    db: SessionDep,
):
    """Allow the user to ask the agent to modify the built app directly while previewing."""
    if build.status != BuildStatus.COMPLETED.value:
        raise Conflict(f"build is {build.status}; preview chat requires a completed build")
    current_html, project, workspace = await _ensure_preview_html(build, db)
    if project is None:
        raise NotFound("build project no longer exists")
    resolution = await resolve_llm_for_project(db, project)
    updated_html, reply, changed = await apply_preview_chat_edit(
        current_html=current_html,
        instruction=payload.message,
        history=payload.history,
        llm=resolution.provider,
    )
    revision = int((build.metrics or {}).get("preview_revision", 0))
    if changed:
        revision += 1
        if workspace is not None:
            root = resolve_workspace(workspace)
            (root / "public").mkdir(parents=True, exist_ok=True)
            (root / "public" / "app.html").write_text(updated_html, encoding="utf-8")
            (root / "public" / "index.html").write_text(updated_html, encoding="utf-8")
            try:
                with build_mode():
                    await workspace_checkpoint(workspace, f"preview chat edit #{revision}")
            except Exception:
                pass
        metrics_copy = dict(build.metrics or {})
        metrics_copy["preview_revision"] = revision
        build.metrics = metrics_copy
        await put_artifact(
            db,
            project_id=build.project_id,
            kind="preview-edit",
            data={
                "revision": revision,
                "instruction": payload.message,
                "reply": reply,
            },
            build_id=build.id,
        )
        await db.commit()

    return {
        "reply": reply,
        "updated": changed,
        "revision": revision,
        "preview_url": f"/api/builds/{build.id}/preview?rev={revision}",
        "project_name": project.name if project else "Reforge Application",
    }


@router.get("/builds/{build_id}/download/code")
async def download_build_code(build: OwnedBuild, db: SessionDep):
    """Download the latest assembled source code archive (including any preview chat edits)."""
    if build.status != BuildStatus.COMPLETED.value:
        raise Conflict(f"build is {build.status}; code export requires a completed build")
    _, project, workspace = await _ensure_preview_html(build, db)
    if workspace is None:
        raise Conflict("build workspace is no longer available")
    root = resolve_workspace(workspace)
    slug = slugify_filename(project.name if project else build.id)
    archive_bytes = zip_workspace(root)
    return Response(
        content=archive_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{slug}-source.zip"'},
    )


@router.get("/builds/{build_id}/download/executable")
async def download_build_executable(build: OwnedBuild, db: SessionDep):
    """Download a standalone executable (.exe on Windows, .sh launcher elsewhere) for the built app."""
    if build.status != BuildStatus.COMPLETED.value:
        raise Conflict(f"build is {build.status}; executable export requires a completed build")
    app_html, project, _ = await _ensure_preview_html(build, db)
    title = project.name if project else "Reforge App"
    payload_bytes, filename, media_type, fmt = await build_executable_bundle(
        app_title=title,
        app_html=app_html,
    )
    return Response(
        content=payload_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Executable-Format": fmt,
        },
    )


@router.post("/builds/{build_id}/emulator/launch")
async def launch_build_emulator(
    build: OwnedBuild,
    db: SessionDep,
    payload: EmulatorLaunchRequest | None = None,
):
    """Launch a local mobile emulator if installed, or return browser device-emulator fallback."""
    if build.status != BuildStatus.COMPLETED.value:
        raise Conflict(f"build is {build.status}; emulator launch requires a completed build")
    emulators = await detect_local_emulators()
    chosen_platform = payload.platform if payload and payload.platform else None
    chosen_device = payload.device_id if payload and payload.device_id else None

    if not chosen_device and emulators:
        match = (
            next((e for e in emulators if e["platform"] == chosen_platform), None)
            if chosen_platform
            else emulators[0]
        )
        if match:
            chosen_platform = match["platform"]
            chosen_device = match["id"]

    if chosen_platform and chosen_device:
        result = await launch_local_emulator(chosen_platform, chosen_device)
        if result.get("launched"):
            return {
                "mode": "local_emulator",
                "preview_url": f"/api/builds/{build.id}/preview",
                **result,
            }

    return {
        "mode": "browser_emulator",
        "launched": False,
        "preview_url": f"/api/builds/{build.id}/preview",
        "available_emulators": emulators,
        "message": (
            "No local Android AVD or iOS Simulator was detected on this machine; "
            "opened the built-in mobile device emulator in your browser."
        ),
    }
