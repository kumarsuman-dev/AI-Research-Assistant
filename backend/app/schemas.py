from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class ToolName(str, Enum):
    WEB_SEARCH = "web_search"
    CALCULATOR = "calculator"
    DOCUMENT_READER = "document_reader"
    DATABASE_QUERY = "database_query"


class PlanStep(BaseModel):
    step_id: int
    title: str
    description: str
    recommended_tool: ToolName | None = None
    tool_input_hint: str | None = None
    status: Literal["pending", "in_progress", "completed", "failed", "skipped"] = "pending"


class ResearchPlan(BaseModel):
    goal: str
    complexity: Literal["simple", "moderate", "complex"] = "moderate"
    requires_human_approval: bool = False
    approval_reason: str | None = None
    steps: list[PlanStep] = Field(min_length=1, max_length=8)


class ToolSelectionDecision(BaseModel):
    tool_name: ToolName
    tool_args: dict[str, Any] = Field(default_factory=dict)
    reasoning: str


class ToolCallRecord(BaseModel):
    step_id: int
    tool_name: str
    tool_args: dict[str, Any] = Field(default_factory=dict)
    success: bool
    output: str | None = None
    error: str | None = None
    used_fallback: bool = False
    duration_ms: float = 0.0
    attempt: int = 1
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ExecutionTraceEvent(BaseModel):
    node: str
    status: Literal["started", "completed", "failed", "routing", "paused"]
    message: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ResultEvaluation(BaseModel):
    is_sufficient: bool
    confidence_score: float = Field(ge=0.0, le=1.0)
    missing_information: str | None = None
    needs_more_research: bool = False
    next_research_focus: str | None = None
    verified_facts: list[str] = Field(default_factory=list)


class ResearchReport(BaseModel):
    title: str
    executive_summary: str
    key_findings: list[str] = Field(default_factory=list)
    detailed_analysis: str
    calculations_or_metrics: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.8)
    limitations: str | None = None


class TaskCreateRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=4000, description="User task or research question")
    conversation_id: str | None = Field(default=None, max_length=128)
    require_human_approval: bool = Field(
        default=False,
        description="If true, pauses before final response for human-in-the-loop approval",
    )
    attached_document: str | None = Field(
        default=None,
        description="Optional filename of an uploaded document to include in context",
    )

    @field_validator("query")
    @classmethod
    def sanitize_query(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 3:
            raise ValueError("Query must contain at least 3 non-whitespace characters.")
        return cleaned


class ApprovalRequest(BaseModel):
    approved: bool
    feedback: str | None = Field(default=None, max_length=2000)


class TaskResponse(BaseModel):
    task_id: str
    conversation_id: str
    query: str
    status: TaskStatus
    plan: ResearchPlan | None = None
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    execution_trace: list[ExecutionTraceEvent] = Field(default_factory=list)
    evaluation: ResultEvaluation | None = None
    report: ResearchReport | None = None
    final_markdown: str | None = None
    human_approval_required: bool = False
    human_approval_status: Literal["pending", "approved", "rejected", "not_required"] = "not_required"
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    filename: str
    size_bytes: int
    content_type: str | None = None
    message: str
