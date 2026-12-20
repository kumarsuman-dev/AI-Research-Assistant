from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    task_id: str
    conversation_id: str
    raw_query: str
    validated_query: str
    attached_document: str | None
    conversation_history: list[dict[str, str]]
    validation_error: str | None

    plan: dict[str, Any] | None
    current_step_index: int
    selected_tool: dict[str, Any] | None

    last_tool_success: bool
    last_tool_error: str | None
    retry_count: int
    max_retries: int
    research_iteration: int
    max_research_iterations: int

    tool_calls: list[dict[str, Any]]
    collected_findings: list[str]
    evaluation: dict[str, Any] | None
    needs_more_research: bool

    human_approval_required: bool
    human_approval_status: str  # not_required | pending | approved | rejected
    human_feedback: str | None

    report: dict[str, Any] | None
    final_markdown: str | None
    execution_trace: list[dict[str, Any]]
    status: str
