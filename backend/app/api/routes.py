from pathlib import Path
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from langgraph.types import Command
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agent.graph import get_agent_graph
from app.agent.nodes import final_response_node
from app.config import get_settings
from app.db.database import get_db
from app.db.models import ConversationMessage, TaskRecord
from app.logging_config import get_logger
from app.schemas import (
    ApprovalRequest,
    DocumentUploadResponse,
    ResearchPlan,
    ResearchReport,
    ResultEvaluation,
    TaskCreateRequest,
    TaskResponse,
    TaskStatus,
    ToolCallRecord,
    ExecutionTraceEvent,
)
from app.tools.document_reader import ALLOWED_EXTENSIONS

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["Assistant"])


def _record_to_response(record: TaskRecord) -> TaskResponse:
    return TaskResponse(
        task_id=record.id,
        conversation_id=record.conversation_id,
        query=record.query,
        status=TaskStatus(record.status),
        plan=ResearchPlan.model_validate(record.plan_json) if record.plan_json else None,
        tool_calls=[ToolCallRecord.model_validate(tc) for tc in (record.tool_calls_json or [])],
        execution_trace=[ExecutionTraceEvent.model_validate(ev) for ev in (record.execution_trace_json or [])],
        evaluation=ResultEvaluation.model_validate(record.evaluation_json) if record.evaluation_json else None,
        report=ResearchReport.model_validate(record.report_json) if record.report_json else None,
        final_markdown=record.final_markdown,
        human_approval_required=record.human_approval_required,
        human_approval_status=record.human_approval_status,  # type: ignore[arg-type]
        error_message=record.error_message,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _sync_record_from_state(record: TaskRecord, state: dict[str, Any], is_interrupted: bool) -> None:
    record.plan_json = state.get("plan")
    record.tool_calls_json = state.get("tool_calls", [])
    record.execution_trace_json = state.get("execution_trace", [])
    record.evaluation_json = state.get("evaluation")
    record.report_json = state.get("report")
    record.final_markdown = state.get("final_markdown")
    record.human_approval_required = bool(state.get("human_approval_required", False))
    record.human_approval_status = state.get("human_approval_status", "not_required")
    record.error_message = state.get("validation_error")

    if is_interrupted:
        record.status = TaskStatus.AWAITING_APPROVAL.value
    else:
        record.status = state.get("status", TaskStatus.COMPLETED.value)


@router.post("/tasks", response_model=TaskResponse, status_code=201)
def create_and_run_task(payload: TaskCreateRequest, db: Session = Depends(get_db)):
    """Create a research task and execute the LangGraph agent workflow."""
    settings = get_settings()
    task_id = f"task_{uuid.uuid4().hex[:12]}"
    conversation_id = payload.conversation_id or f"conv_{uuid.uuid4().hex[:10]}"

    # Load prior conversation history for memory
    history_rows = (
        db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.id.asc())
            .limit(10)
        )
        .scalars()
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in history_rows]

    record = TaskRecord(
        id=task_id,
        conversation_id=conversation_id,
        query=payload.query,
        status=TaskStatus.RUNNING.value,
        human_approval_required=payload.require_human_approval,
        human_approval_status="pending" if payload.require_human_approval else "not_required",
        attached_document=payload.attached_document,
    )
    db.add(record)
    db.add(
        ConversationMessage(
            conversation_id=conversation_id,
            role="user",
            content=payload.query,
            task_id=task_id,
        )
    )
    db.commit()

    graph = get_agent_graph()
    config = {"configurable": {"thread_id": task_id}}
    initial_state = {
        "task_id": task_id,
        "conversation_id": conversation_id,
        "raw_query": payload.query,
        "attached_document": payload.attached_document,
        "conversation_history": history,
        "max_retries": settings.max_retries,
        "max_research_iterations": settings.max_research_iterations,
        "human_approval_required": payload.require_human_approval,
        "human_approval_status": "pending" if payload.require_human_approval else "not_required",
        "tool_calls": [],
        "collected_findings": [],
        "execution_trace": [],
    }

    try:
        result = graph.invoke(initial_state, config=config)
        is_interrupted = bool(result.get("__interrupt__"))
        _sync_record_from_state(record, result, is_interrupted=is_interrupted)

        if not is_interrupted and record.final_markdown:
            db.add(
                ConversationMessage(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=record.final_markdown,
                    task_id=task_id,
                )
            )
        db.commit()
        db.refresh(record)
        return _record_to_response(record)
    except Exception as exc:
        logger.error("task_execution_error", task_id=task_id, error=str(exc))
        record.status = TaskStatus.FAILED.value
        record.error_message = str(exc)
        db.commit()
        db.refresh(record)
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {exc}") from exc


@router.get("/tasks", response_model=list[TaskResponse])
def list_tasks(limit: int = 20, db: Session = Depends(get_db)):
    """List recent research tasks."""
    rows = db.execute(select(TaskRecord).order_by(desc(TaskRecord.created_at)).limit(limit)).scalars().all()
    return [_record_to_response(r) for r in rows]


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: str, db: Session = Depends(get_db)):
    """Retrieve a specific task's status, plan, tool calls, trace, and final report."""
    record = db.get(TaskRecord, task_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return _record_to_response(record)


@router.post("/tasks/{task_id}/approve", response_model=TaskResponse)
def approve_or_reject_task(task_id: str, payload: ApprovalRequest, db: Session = Depends(get_db)):
    """Resume a paused LangGraph task after Human-in-the-Loop approval or rejection."""
    record = db.get(TaskRecord, task_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    if record.status != TaskStatus.AWAITING_APPROVAL.value:
        raise HTTPException(
            status_code=400,
            detail=f"Task '{task_id}' is not awaiting approval (current status: {record.status}).",
        )

    graph = get_agent_graph()
    config = {"configurable": {"thread_id": task_id}}

    try:
        snapshot = graph.get_state(config)
        has_interrupt = bool(getattr(snapshot, "tasks", None))

        if has_interrupt:
            result = graph.invoke(
                Command(resume={"approved": payload.approved, "feedback": payload.feedback}),
                config=config,
            )
        else:
            # Serverless cold-start fallback: reconstruct interrupted state from DB
            findings = [
                f"[Step {tc.get('step_id')} - {tc.get('tool_name')}]\n{tc.get('output')}"
                for tc in (record.tool_calls_json or [])
                if tc.get("success") and tc.get("output")
            ]
            new_status = "approved" if payload.approved else "rejected"
            trace = list(record.execution_trace_json or [])
            trace.append(
                ExecutionTraceEvent(
                    node="human_review",
                    status="completed",
                    message=f"Human reviewer {new_status} the task.",
                    metadata={"feedback": payload.feedback, "serverless_resume": True},
                ).model_dump()
            )
            reconstructed_state = {
                "task_id": record.id,
                "conversation_id": record.conversation_id,
                "raw_query": record.query,
                "validated_query": record.query,
                "plan": record.plan_json,
                "tool_calls": record.tool_calls_json or [],
                "collected_findings": findings,
                "evaluation": record.evaluation_json,
                "execution_trace": trace,
                "human_approval_required": True,
                "human_approval_status": new_status,
                "human_feedback": payload.feedback,
            }
            final_update = final_response_node(reconstructed_state)
            result = {**reconstructed_state, **final_update}

        record.human_feedback = payload.feedback
        _sync_record_from_state(record, result, is_interrupted=False)

        if record.final_markdown:
            db.add(
                ConversationMessage(
                    conversation_id=record.conversation_id,
                    role="assistant",
                    content=record.final_markdown,
                    task_id=task_id,
                )
            )
        db.commit()
        db.refresh(record)
        return _record_to_response(record)
    except Exception as exc:
        logger.error("task_approval_resume_error", task_id=task_id, error=str(exc))
        raise HTTPException(status_code=500, detail=f"Failed to resume task: {exc}") from exc


@router.post("/documents/upload", response_model=DocumentUploadResponse, status_code=201)
async def upload_document(file: UploadFile = File(...)):
    """Upload a document (.txt, .md, .json, .csv, .pdf) for the document_reader tool."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required.")
    safe_name = Path(file.filename).name
    suffix = Path(safe_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{suffix}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
        )

    settings = get_settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    target = settings.upload_dir / safe_name

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 10MB limit.")

    target.write_bytes(content)
    return DocumentUploadResponse(
        filename=safe_name,
        size_bytes=len(content),
        content_type=file.content_type,
        message=f"Uploaded '{safe_name}' successfully.",
    )


@router.get("/conversations/{conversation_id}")
def get_conversation_history(conversation_id: str, db: Session = Depends(get_db)):
    """Retrieve conversation memory for a given conversation_id."""
    rows = (
        db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.id.asc())
        )
        .scalars()
        .all()
    )
    return {
        "conversation_id": conversation_id,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "task_id": m.task_id,
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ],
    }
