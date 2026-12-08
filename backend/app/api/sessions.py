from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.config import get_settings
from app.db.database import get_db
from app.db.models import SessionRecord
from app.schemas.session import (
    SessionCreate,
    SessionRead,
    SynthesisConfirmRequest,
    SynthesisConfirmResponse,
    WorkflowResumeResponse,
    WorkflowRunResponse,
)
from app.services.groq_client import GroqService, ModelExecutionError
from app.services.progress import (
    ProgressEvent,
    SessionProgressHub,
    is_allowed_ws_origin,
)
from app.services.web_search import TavilySearchService, WebSearchService
from app.services.workflow import (
    MAX_WORKFLOW_ROUNDS,
    SynapseWorkflowService,
    WorkflowStateError,
    build_session_read,
)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def get_groq_service(request: Request) -> GroqService:
    groq_service = getattr(request.app.state, "groq", None)
    if groq_service is None:
        groq_service = GroqService()
        request.app.state.groq = groq_service
    return groq_service


def get_web_search_service(request: Request) -> WebSearchService:
    web_search = getattr(request.app.state, "web_search", None)
    if web_search is None:
        web_search = TavilySearchService()
        request.app.state.web_search = web_search
    return web_search


def get_progress_hub(request: Request) -> SessionProgressHub:
    hub = getattr(request.app.state, "progress_hub", None)
    if hub is None:
        hub = SessionProgressHub()
        request.app.state.progress_hub = hub
    return hub


def _get_ws_progress_hub(websocket: WebSocket) -> SessionProgressHub:
    hub = getattr(websocket.app.state, "progress_hub", None)
    if hub is None:
        hub = SessionProgressHub()
        websocket.app.state.progress_hub = hub
    return hub


@router.post("", response_model=SessionRead, status_code=201)
def create_session(
    request: SessionCreate,
    db: DbSession = Depends(get_db),
) -> SessionRead:
    settings = get_settings()
    round_limit = max(1, min(settings.max_rounds, MAX_WORKFLOW_ROUNDS))
    session = SessionRecord(
        id=str(uuid4()),
        title=request.title,
        problem=request.problem,
        active_constraints=request.active_constraints,
        status="READY",
        current_round=1,
        round_limit=round_limit,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return build_session_read(session)


@router.get("", response_model=list[SessionRead])
def list_sessions(db: DbSession = Depends(get_db)) -> list[SessionRead]:
    statement = select(SessionRecord).order_by(SessionRecord.created_at.desc())
    sessions = list(db.scalars(statement).all())
    return [build_session_read(session) for session in sessions]


@router.get("/{session_id}", response_model=SessionRead)
def get_session(
    session_id: str,
    db: DbSession = Depends(get_db),
) -> SessionRead:
    session = db.get(SessionRecord, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return build_session_read(session)


@router.post("/{session_id}/run", response_model=WorkflowRunResponse)
async def run_session_workflow(
    session_id: str,
    db: DbSession = Depends(get_db),
    groq_service: GroqService = Depends(get_groq_service),
    web_search: WebSearchService = Depends(get_web_search_service),
    progress_hub: SessionProgressHub = Depends(get_progress_hub),
) -> WorkflowRunResponse:
    orchestrator = SynapseWorkflowService(
        db=db,
        groq_service=groq_service,
        web_search=web_search,
        progress_hub=progress_hub,
    )
    try:
        return await orchestrator.run_debate(session_id)
    except WorkflowStateError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.detail) from exc
    except ModelExecutionError as exc:
        raise HTTPException(
            status_code=exc.http_status,
            detail={
                "error_code": exc.error_code,
                "message": exc.message,
                "model_id": exc.model_id,
            },
        ) from exc


@router.post("/{session_id}/resume", response_model=WorkflowResumeResponse)
async def resume_session_workflow(
    session_id: str,
    db: DbSession = Depends(get_db),
    groq_service: GroqService = Depends(get_groq_service),
    web_search: WebSearchService = Depends(get_web_search_service),
    progress_hub: SessionProgressHub = Depends(get_progress_hub),
) -> WorkflowResumeResponse:
    orchestrator = SynapseWorkflowService(
        db=db,
        groq_service=groq_service,
        web_search=web_search,
        progress_hub=progress_hub,
    )
    try:
        return await orchestrator.resume_session(session_id)
    except WorkflowStateError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.detail) from exc
    except ModelExecutionError as exc:
        raise HTTPException(
            status_code=exc.http_status,
            detail={
                "error_code": exc.error_code,
                "message": exc.message,
                "model_id": exc.model_id,
            },
        ) from exc


@router.post("/{session_id}/confirm", response_model=SynthesisConfirmResponse)
async def confirm_session_synthesis(
    session_id: str,
    request: SynthesisConfirmRequest,
    db: DbSession = Depends(get_db),
    groq_service: GroqService = Depends(get_groq_service),
    web_search: WebSearchService = Depends(get_web_search_service),
    progress_hub: SessionProgressHub = Depends(get_progress_hub),
) -> SynthesisConfirmResponse:
    orchestrator = SynapseWorkflowService(
        db=db,
        groq_service=groq_service,
        web_search=web_search,
        progress_hub=progress_hub,
    )
    try:
        return await orchestrator.confirm_synthesis(
            session_id, confirm=request.confirm
        )
    except WorkflowStateError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.detail) from exc
    except ModelExecutionError as exc:
        raise HTTPException(
            status_code=exc.http_status,
            detail={
                "error_code": exc.error_code,
                "message": exc.message,
                "model_id": exc.model_id,
            },
        ) from exc


@router.websocket("/{session_id}/ws")
async def session_progress_websocket(
    websocket: WebSocket,
    session_id: str,
    db: DbSession = Depends(get_db),
) -> None:
    settings = get_settings()
    origin = websocket.headers.get("origin")
    if not is_allowed_ws_origin(origin, settings.cors_origins):
        db.close()
        await websocket.close(code=1008, reason="Origin not allowed")
        return

    session = db.get(SessionRecord, session_id)
    if session is None:
        db.close()
        await websocket.close(code=4404, reason="Session not found")
        return

    session_read = build_session_read(session)
    completed_turns = sum(1 for t in session_read.turns if t.status == "COMPLETED")
    db.close()

    hub = _get_ws_progress_hub(websocket)
    await websocket.accept()
    hub.register(session_id, websocket)

    snapshot = ProgressEvent(
        type="session_snapshot",
        session_id=session_id,
        status=session_read.status,
        round_number=session_read.current_round,
        message=(
            f"Connected (status={session_read.status}, "
            f"completed_turns={completed_turns})."
        ),
        error_code=session_read.error_code,
        confirmation_question=session_read.confirmation_question,
    )
    try:
        await websocket.send_json(snapshot.model_dump())
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(session_id, websocket)