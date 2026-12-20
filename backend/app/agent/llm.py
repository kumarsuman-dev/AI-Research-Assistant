from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import re
from typing import TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.config import get_settings
from app.logging_config import get_logger
from app.schemas import (
    PlanStep,
    ResearchPlan,
    ResearchReport,
    ResultEvaluation,
    ToolName,
    ToolSelectionDecision,
)
from app.tools.registry import get_all_tools

logger = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)


def get_chat_model() -> BaseChatModel | None:
    """Return configured Gemini or OpenAI chat model, or None if no API key is set."""
    settings = get_settings()
    provider = settings.llm_provider

    if provider in ("gemini", "auto") and settings.google_api_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.google_api_key,
            temperature=settings.llm_temperature,
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
        )

    if provider in ("openai", "auto") and settings.openai_api_key:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.openai_model,
            api_key=settings.openai_api_key,
            temperature=settings.llm_temperature,
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
        )

    return None


def invoke_structured_llm(
    schema: type[T],
    system_prompt: str,
    user_prompt: str,
) -> T | None:
    """Invoke LLM with Pydantic structured output and timeout protection."""
    llm = get_chat_model()
    if llm is None:
        return None

    settings = get_settings()
    structured = llm.with_structured_output(schema)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(structured.invoke, messages)
    try:
        result = future.result(timeout=settings.llm_timeout_seconds)
        if isinstance(result, schema):
            return result
        return schema.model_validate(result)
    except FuturesTimeoutError:
        logger.warning("llm_structured_timeout", schema=schema.__name__)
        return None
    except Exception as exc:
        logger.warning("llm_structured_failed", schema=schema.__name__, error=str(exc))
        return None
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def invoke_tool_calling_llm(system_prompt: str, user_prompt: str) -> ToolSelectionDecision | None:
    """Use real LLM function/tool binding (`bind_tools`) to dynamically pick a tool and args."""
    llm = get_chat_model()
    if llm is None:
        return None

    settings = get_settings()
    tools = get_all_tools()
    llm_with_tools = llm.bind_tools(tools)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(llm_with_tools.invoke, messages)
    try:
        response = future.result(timeout=settings.llm_timeout_seconds)
        tool_calls = getattr(response, "tool_calls", None) or []
        if tool_calls:
            call = tool_calls[0]
            name = call.get("name", "")
            args = call.get("args", {}) or {}
            if name in {t.value for t in ToolName}:
                return ToolSelectionDecision(
                    tool_name=ToolName(name),
                    tool_args=args,
                    reasoning="Selected dynamically via LLM function calling (bind_tools).",
                )
    except Exception as exc:
        logger.warning("llm_bind_tools_failed", error=str(exc))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    return None


# ---------------------------------------------------------------------------
# Deterministic Offline Fallbacks (used when no API key is set or LLM errors)
# ---------------------------------------------------------------------------

def fallback_build_plan(
    query: str,
    attached_document: str | None = None,
    require_human_approval: bool = False,
) -> ResearchPlan:
    q_lower = query.lower()
    steps: list[PlanStep] = []
    step_num = 1

    if attached_document:
        steps.append(
            PlanStep(
                step_id=step_num,
                title="Read attached document",
                description=f"Extract content from '{attached_document}' to ground the analysis.",
                recommended_tool=ToolName.DOCUMENT_READER,
                tool_input_hint=attached_document,
            )
        )
        step_num += 1

    steps.append(
        PlanStep(
            step_id=step_num,
            title="Query internal knowledge base",
            description="Check stored benchmarks, metrics, and prior research in PostgreSQL/SQLite.",
            recommended_tool=ToolName.DATABASE_QUERY,
            tool_input_hint=query,
        )
    )
    step_num += 1

    if any(k in q_lower for k in ["calculate", "math", "percent", "ratio", "sum", "cost", "roi", "+", "*", "/"]) or re.search(r"\d+\s*[\+\-\*/]\s*\d+", query):
        expr_match = re.search(r"([\d\.\(\)\+\-\*/\^\s]+)", query)
        expr = expr_match.group(1).strip() if expr_match and any(op in expr_match.group(1) for op in "+-*/") else "100 * 0.25"
        steps.append(
            PlanStep(
                step_id=step_num,
                title="Perform quantitative calculation",
                description="Compute exact numerical metrics using the safe AST calculator.",
                recommended_tool=ToolName.CALCULATOR,
                tool_input_hint=expr,
            )
        )
        step_num += 1

    steps.append(
        PlanStep(
            step_id=step_num,
            title="Run web research",
            description="Search the web for latest external information and verify trends.",
            recommended_tool=ToolName.WEB_SEARCH,
            tool_input_hint=query,
        )
    )

    sensitive_keywords = ["delete", "deploy", "publish", "financial", "medical", "legal", "approve"]
    needs_hitl = require_human_approval or any(k in q_lower for k in sensitive_keywords)

    return ResearchPlan(
        goal=query,
        complexity="complex" if len(steps) >= 3 else "moderate",
        requires_human_approval=needs_hitl,
        approval_reason="User requested human-in-the-loop review or sensitive topic detected." if needs_hitl else None,
        steps=steps,
    )


def fallback_select_tool(query: str, step: PlanStep, attached_document: str | None = None) -> ToolSelectionDecision:
    tool = step.recommended_tool or ToolName.WEB_SEARCH
    hint = step.tool_input_hint or query

    if tool == ToolName.DOCUMENT_READER:
        filename = attached_document or hint
        return ToolSelectionDecision(
            tool_name=ToolName.DOCUMENT_READER,
            tool_args={"filename": filename},
            reasoning=f"Step '{step.title}' requires reading document '{filename}'.",
        )
    if tool == ToolName.CALCULATOR:
        return ToolSelectionDecision(
            tool_name=ToolName.CALCULATOR,
            tool_args={"expression": hint},
            reasoning=f"Step '{step.title}' requires exact mathematical calculation.",
        )
    if tool == ToolName.DATABASE_QUERY:
        return ToolSelectionDecision(
            tool_name=ToolName.DATABASE_QUERY,
            tool_args={"query": hint},
            reasoning=f"Step '{step.title}' queries the internal knowledge database.",
        )
    return ToolSelectionDecision(
        tool_name=ToolName.WEB_SEARCH,
        tool_args={"query": hint},
        reasoning=f"Step '{step.title}' requires live web search.",
    )


def fallback_evaluate_results(
    query: str,
    findings: list[str],
    iteration: int,
    max_iterations: int,
) -> ResultEvaluation:
    has_findings = len(findings) > 0
    needs_more = (not has_findings) and (iteration < max_iterations)
    return ResultEvaluation(
        is_sufficient=has_findings,
        confidence_score=0.82 if len(findings) >= 2 else (0.68 if has_findings else 0.35),
        missing_information=None if has_findings else "No tool findings collected yet.",
        needs_more_research=needs_more,
        next_research_focus=f"Broader search on: {query}" if needs_more else None,
        verified_facts=[f[:220].replace("\n", " ") for f in findings[:4]],
    )


def fallback_generate_report(
    query: str,
    findings: list[str],
    tool_calls: list[dict],
    evaluation: ResultEvaluation | None,
) -> ResearchReport:
    calc_metrics = [
        tc["output"]
        for tc in tool_calls
        if tc.get("tool_name") == ToolName.CALCULATOR.value and tc.get("success") and tc.get("output")
    ]
    sources = []
    for tc in tool_calls:
        if tc.get("success"):
            sources.append(f"{tc.get('tool_name')} (step {tc.get('step_id')})")

    key_findings = []
    for item in findings[:5]:
        first_line = item.strip().splitlines()[0] if item.strip() else ""
        if first_line:
            key_findings.append(first_line[:240])
    if not key_findings:
        key_findings = ["Completed structured multi-step research execution."]

    detailed = "\n\n".join(findings) if findings else "No external findings were returned."
    return ResearchReport(
        title=f"Research Report: {query[:90]}",
        executive_summary=(
            f"Completed multi-step agentic research for '{query}' using "
            f"{len(tool_calls)} tool execution(s) with structured validation."
        ),
        key_findings=key_findings,
        detailed_analysis=detailed[:4000],
        calculations_or_metrics=calc_metrics,
        sources=sources,
        confidence_score=evaluation.confidence_score if evaluation else 0.78,
        limitations="Generated using available tool outputs and internal knowledge base.",
    )
