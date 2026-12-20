from typing import Any

from langgraph.types import interrupt

from app.agent.llm import (
    fallback_build_plan,
    fallback_evaluate_results,
    fallback_generate_report,
    fallback_select_tool,
    invoke_structured_llm,
    invoke_tool_calling_llm,
)
from app.agent.state import AgentState
from app.config import get_settings
from app.logging_config import get_logger
from app.schemas import (
    ExecutionTraceEvent,
    PlanStep,
    ResearchPlan,
    ResearchReport,
    ResultEvaluation,
    TaskStatus,
    ToolName,
    ToolSelectionDecision,
)
from app.tools.registry import execute_fallback_for_tool, execute_tool_with_timeout

logger = get_logger(__name__)


def _trace(node: str, status: str, message: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    event = ExecutionTraceEvent(
        node=node,
        status=status,  # type: ignore[arg-type]
        message=message,
        metadata=metadata or {},
    )
    return event.model_dump()


def input_validation_node(state: AgentState) -> dict[str, Any]:
    raw_query = state.get("raw_query", "")
    cleaned = " ".join(raw_query.strip().split())
    trace = list(state.get("execution_trace", []))

    if len(cleaned) < 3:
        err = "Input validation failed: query must be at least 3 characters."
        trace.append(_trace("input_validation", "failed", err))
        return {
            "validation_error": err,
            "status": TaskStatus.FAILED.value,
            "execution_trace": trace,
        }

    if len(cleaned) > 4000:
        cleaned = cleaned[:4000]

    trace.append(
        _trace(
            "input_validation",
            "completed",
            "Validated and sanitized user request.",
            {"query_length": len(cleaned), "has_document": bool(state.get("attached_document"))},
        )
    )
    logger.info("input_validated", task_id=state.get("task_id"), query_length=len(cleaned))
    return {
        "validated_query": cleaned,
        "validation_error": None,
        "status": TaskStatus.RUNNING.value,
        "execution_trace": trace,
    }


def planning_agent_node(state: AgentState) -> dict[str, Any]:
    query = state.get("validated_query") or state.get("raw_query", "")
    attached_doc = state.get("attached_document")
    iteration = state.get("research_iteration", 0) + 1
    trace = list(state.get("execution_trace", []))
    require_hitl = state.get("human_approval_required", False)

    system_prompt = (
        "You are a Planning Agent in an AI Research & Task Assistant. "
        "Break the user's request into 2 to 5 concrete, actionable steps. "
        "Available tools: web_search, calculator, document_reader, database_query. "
        "Assign the best recommended_tool and tool_input_hint for each step."
    )
    extra_context = ""
    if attached_doc:
        extra_context += f"\nAttached document available for document_reader: {attached_doc}"
    if state.get("evaluation") and state["evaluation"].get("missing_information"):
        extra_context += f"\nPrevious research gap to address: {state['evaluation']['missing_information']}"

    plan = invoke_structured_llm(
        ResearchPlan,
        system_prompt=system_prompt,
        user_prompt=f"User Request: {query}{extra_context}",
    )
    if plan is None:
        plan = fallback_build_plan(
            query=query,
            attached_document=attached_doc,
            require_human_approval=require_hitl,
        )

    if require_hitl:
        plan.requires_human_approval = True

    trace.append(
        _trace(
            "planning_agent",
            "completed",
            f"Created research plan with {len(plan.steps)} step(s) (iteration {iteration}).",
            {"steps": [s.title for s in plan.steps], "complexity": plan.complexity},
        )
    )
    logger.info("plan_created", task_id=state.get("task_id"), step_count=len(plan.steps), iteration=iteration)

    return {
        "plan": plan.model_dump(),
        "current_step_index": 0,
        "research_iteration": iteration,
        "human_approval_required": plan.requires_human_approval,
        "human_approval_status": "pending" if plan.requires_human_approval else "not_required",
        "execution_trace": trace,
    }


def tool_selection_node(state: AgentState) -> dict[str, Any]:
    plan_dict = state.get("plan") or {}
    plan = ResearchPlan.model_validate(plan_dict)
    idx = state.get("current_step_index", 0)
    trace = list(state.get("execution_trace", []))
    query = state.get("validated_query", "")
    attached_doc = state.get("attached_document")

    if idx >= len(plan.steps):
        idx = len(plan.steps) - 1

    step = plan.steps[idx]
    step.status = "in_progress"
    plan.steps[idx] = step

    system_prompt = (
        "You are a Tool Selection agent. Choose the single best tool and exact arguments "
        "to execute the current plan step. Call one of: web_search, calculator, document_reader, database_query."
    )
    user_prompt = (
        f"User Goal: {query}\n"
        f"Current Step ({step.step_id}): {step.title} - {step.description}\n"
        f"Recommended Tool: {step.recommended_tool}\n"
        f"Input Hint: {step.tool_input_hint}\n"
        f"Attached Document: {attached_doc}"
    )

    decision = invoke_tool_calling_llm(system_prompt=system_prompt, user_prompt=user_prompt)
    if decision is None:
        decision = fallback_select_tool(query=query, step=step, attached_document=attached_doc)

    trace.append(
        _trace(
            "tool_selection",
            "completed",
            f"Selected tool '{decision.tool_name.value}' for step {step.step_id}: {step.title}.",
            {"tool": decision.tool_name.value, "args": decision.tool_args, "reasoning": decision.reasoning},
        )
    )
    return {
        "plan": plan.model_dump(),
        "selected_tool": decision.model_dump(),
        "retry_count": 0,
        "last_tool_error": None,
        "execution_trace": trace,
    }


def tool_execution_node(state: AgentState) -> dict[str, Any]:
    plan = ResearchPlan.model_validate(state["plan"])
    idx = state.get("current_step_index", 0)
    step = plan.steps[idx]
    decision = ToolSelectionDecision.model_validate(state["selected_tool"])
    attempt = state.get("retry_count", 0) + 1

    trace = list(state.get("execution_trace", []))
    tool_calls = list(state.get("tool_calls", []))
    findings = list(state.get("collected_findings", []))

    record = execute_tool_with_timeout(
        tool_name=decision.tool_name.value,
        tool_args=decision.tool_args,
        step_id=step.step_id,
        attempt=attempt,
    )
    tool_calls.append(record.model_dump())

    if record.success:
        step.status = "completed"
        plan.steps[idx] = step
        if record.output:
            findings.append(f"[Step {step.step_id} - {decision.tool_name.value}]\n{record.output}")
        trace.append(
            _trace(
                "tool_execution",
                "completed",
                f"Executed '{decision.tool_name.value}' in {record.duration_ms}ms (attempt {attempt}).",
                {"step_id": step.step_id, "duration_ms": record.duration_ms},
            )
        )
        return {
            "plan": plan.model_dump(),
            "current_step_index": idx + 1,
            "last_tool_success": True,
            "last_tool_error": None,
            "tool_calls": tool_calls,
            "collected_findings": findings,
            "execution_trace": trace,
        }

    trace.append(
        _trace(
            "tool_execution",
            "failed",
            f"Tool '{decision.tool_name.value}' failed on attempt {attempt}: {record.error}",
            {"step_id": step.step_id, "error": record.error},
        )
    )
    return {
        "last_tool_success": False,
        "last_tool_error": record.error or "Unknown tool error",
        "tool_calls": tool_calls,
        "execution_trace": trace,
    }


def retry_error_handling_node(state: AgentState) -> dict[str, Any]:
    settings = get_settings()
    max_retries = state.get("max_retries", settings.max_retries)
    retry_count = state.get("retry_count", 0) + 1
    trace = list(state.get("execution_trace", []))

    if retry_count <= max_retries:
        trace.append(
            _trace(
                "retry_error_handling",
                "routing",
                f"Retrying tool execution (retry {retry_count}/{max_retries}).",
                {"retry_count": retry_count, "max_retries": max_retries},
            )
        )
        return {
            "retry_count": retry_count,
            "execution_trace": trace,
        }

    # Max retries exhausted -> invoke fallback tool & advance step
    plan = ResearchPlan.model_validate(state["plan"])
    idx = state.get("current_step_index", 0)
    step = plan.steps[idx]
    decision = ToolSelectionDecision.model_validate(state["selected_tool"])
    tool_calls = list(state.get("tool_calls", []))
    findings = list(state.get("collected_findings", []))

    fallback_record = execute_fallback_for_tool(
        failed_tool=decision.tool_name.value,
        tool_args=decision.tool_args,
        step_id=step.step_id,
        attempt=retry_count,
        original_error=state.get("last_tool_error") or "Max retries exceeded",
    )
    tool_calls.append(fallback_record.model_dump())
    if fallback_record.output:
        findings.append(f"[Step {step.step_id} - Fallback]\n{fallback_record.output}")

    step.status = "completed"
    plan.steps[idx] = step

    trace.append(
        _trace(
            "retry_error_handling",
            "completed",
            f"Max retries ({max_retries}) reached. Executed fallback for '{decision.tool_name.value}'.",
            {"fallback_tool": fallback_record.tool_name},
        )
    )
    return {
        "plan": plan.model_dump(),
        "current_step_index": idx + 1,
        "retry_count": retry_count,
        "last_tool_success": True,
        "tool_calls": tool_calls,
        "collected_findings": findings,
        "execution_trace": trace,
    }


def result_evaluation_node(state: AgentState) -> dict[str, Any]:
    query = state.get("validated_query", "")
    findings = state.get("collected_findings", [])
    iteration = state.get("research_iteration", 1)
    max_iterations = state.get("max_research_iterations", get_settings().max_research_iterations)
    trace = list(state.get("execution_trace", []))

    system_prompt = (
        "You are a Result Evaluation agent. Verify whether the collected findings "
        "sufficiently answer the user's request. Set needs_more_research=True only if "
        "critical information is missing and more iterations remain."
    )
    findings_text = "\n\n".join(findings) if findings else "No findings collected."
    evaluation = invoke_structured_llm(
        ResultEvaluation,
        system_prompt=system_prompt,
        user_prompt=f"User Request: {query}\nIteration: {iteration}/{max_iterations}\n\nFindings:\n{findings_text[:5000]}",
    )
    if evaluation is None:
        evaluation = fallback_evaluate_results(
            query=query,
            findings=findings,
            iteration=iteration,
            max_iterations=max_iterations,
        )

    if iteration >= max_iterations:
        evaluation.needs_more_research = False

    trace.append(
        _trace(
            "result_evaluation",
            "completed",
            f"Evaluated findings (confidence={evaluation.confidence_score:.2f}, needs_more_research={evaluation.needs_more_research}).",
            {"confidence_score": evaluation.confidence_score, "needs_more_research": evaluation.needs_more_research},
        )
    )
    return {
        "evaluation": evaluation.model_dump(),
        "needs_more_research": evaluation.needs_more_research,
        "execution_trace": trace,
    }


def human_review_node(state: AgentState) -> dict[str, Any]:
    trace = list(state.get("execution_trace", []))
    requires_hitl = state.get("human_approval_required", False)
    current_status = state.get("human_approval_status", "not_required")

    if not requires_hitl or current_status in ("approved", "rejected"):
        trace.append(
            _trace(
                "human_review",
                "completed",
                f"Human review status: {current_status}.",
            )
        )
        return {"execution_trace": trace}

    # Pause execution using LangGraph interrupt() for Human-in-the-Loop approval
    trace.append(
        _trace(
            "human_review",
            "paused",
            "Awaiting human-in-the-loop approval before generating final report.",
        )
    )
    decision = interrupt(
        {
            "task_id": state.get("task_id"),
            "query": state.get("validated_query"),
            "plan": state.get("plan"),
            "evaluation": state.get("evaluation"),
            "message": "Please approve or reject before generating the final report.",
        }
    )

    approved = bool(decision.get("approved", False)) if isinstance(decision, dict) else False
    feedback = decision.get("feedback") if isinstance(decision, dict) else None
    new_status = "approved" if approved else "rejected"

    trace.append(
        _trace(
            "human_review",
            "completed",
            f"Human reviewer {new_status} the task.",
            {"feedback": feedback},
        )
    )
    return {
        "human_approval_status": new_status,
        "human_feedback": feedback,
        "status": TaskStatus.RUNNING.value if approved else TaskStatus.REJECTED.value,
        "execution_trace": trace,
    }


def final_response_node(state: AgentState) -> dict[str, Any]:
    trace = list(state.get("execution_trace", []))

    if state.get("validation_error"):
        return {
            "status": TaskStatus.FAILED.value,
            "final_markdown": f"### Validation Error\n{state['validation_error']}",
            "execution_trace": trace,
        }

    if state.get("human_approval_status") == "rejected":
        feedback = state.get("human_feedback") or "No feedback provided."
        trace.append(_trace("final_response", "completed", "Task rejected by human reviewer."))
        return {
            "status": TaskStatus.REJECTED.value,
            "final_markdown": f"### Task Rejected\nHuman reviewer rejected this task.\n\n**Feedback:** {feedback}",
            "execution_trace": trace,
        }

    query = state.get("validated_query") or state.get("raw_query", "")
    findings = state.get("collected_findings", [])
    tool_calls = state.get("tool_calls", [])
    eval_obj = ResultEvaluation.model_validate(state["evaluation"]) if state.get("evaluation") else None

    system_prompt = (
        "You are a Research Synthesis agent. Produce a well-structured, accurate final ResearchReport "
        "based strictly on the collected tool findings and verified facts."
    )
    findings_text = "\n\n".join(findings) if findings else "No tool outputs recorded."
    report = invoke_structured_llm(
        ResearchReport,
        system_prompt=system_prompt,
        user_prompt=f"User Request: {query}\n\nCollected Findings:\n{findings_text[:6000]}",
    )
    if report is None:
        report = fallback_generate_report(
            query=query,
            findings=findings,
            tool_calls=tool_calls,
            evaluation=eval_obj,
        )

    findings_md = "\n".join(f"- {item}" for item in report.key_findings)
    metrics_md = (
        "\n".join(f"- {m}" for m in report.calculations_or_metrics)
        if report.calculations_or_metrics
        else "- None required"
    )
    sources_md = "\n".join(f"- {s}" for s in report.sources) if report.sources else "- Internal reasoning"

    final_md = (
        f"# {report.title}\n\n"
        f"## Executive Summary\n{report.executive_summary}\n\n"
        f"## Key Findings\n{findings_md}\n\n"
        f"## Detailed Analysis\n{report.detailed_analysis}\n\n"
        f"## Calculations & Metrics\n{metrics_md}\n\n"
        f"## Sources & Tools Used\n{sources_md}\n\n"
        f"**Confidence Score:** {report.confidence_score:.2f}"
    )

    trace.append(
        _trace(
            "final_response",
            "completed",
            "Generated and validated structured final report.",
            {"confidence_score": report.confidence_score},
        )
    )
    logger.info("final_report_generated", task_id=state.get("task_id"))
    return {
        "report": report.model_dump(),
        "final_markdown": final_md,
        "status": TaskStatus.COMPLETED.value,
        "execution_trace": trace,
    }
