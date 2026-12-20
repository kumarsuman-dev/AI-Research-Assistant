from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import time
from typing import Any

from langchain_core.tools import BaseTool

from app.config import get_settings
from app.logging_config import get_logger
from app.schemas import ToolCallRecord, ToolName
from app.tools.calculator import calculator
from app.tools.database_tool import database_query, query_knowledge_base
from app.tools.document_reader import document_reader
from app.tools.web_search import web_search

logger = get_logger(__name__)

_TOOL_MAP: dict[str, BaseTool] = {
    ToolName.WEB_SEARCH.value: web_search,
    ToolName.CALCULATOR.value: calculator,
    ToolName.DOCUMENT_READER.value: document_reader,
    ToolName.DATABASE_QUERY.value: database_query,
}


def get_all_tools() -> list[BaseTool]:
    return list(_TOOL_MAP.values())


def get_tool(tool_name: str) -> BaseTool | None:
    return _TOOL_MAP.get(tool_name)


def execute_tool_with_timeout(
    tool_name: str,
    tool_args: dict[str, Any],
    step_id: int,
    attempt: int = 1,
    timeout_seconds: float | None = None,
) -> ToolCallRecord:
    """Invoke a registered LangChain tool with strict timeout handling."""
    settings = get_settings()
    timeout = timeout_seconds or settings.tool_timeout_seconds
    tool_obj = get_tool(tool_name)

    if tool_obj is None:
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=False,
            error=f"Unknown tool: {tool_name}",
            attempt=attempt,
        )

    start = time.perf_counter()
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(tool_obj.invoke, tool_args)
    try:
        output = future.result(timeout=timeout)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            "tool_execution_succeeded",
            tool=tool_name,
            step_id=step_id,
            attempt=attempt,
            duration_ms=elapsed_ms,
        )
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=True,
            output=str(output),
            duration_ms=elapsed_ms,
            attempt=attempt,
        )
    except FuturesTimeoutError:
        future.cancel()
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        err_msg = f"Tool '{tool_name}' timed out after {timeout}s."
        logger.warning("tool_execution_timeout", tool=tool_name, step_id=step_id, attempt=attempt)
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=False,
            error=err_msg,
            duration_ms=elapsed_ms,
            attempt=attempt,
        )
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        err_msg = f"{type(exc).__name__}: {exc}"
        logger.warning(
            "tool_execution_failed",
            tool=tool_name,
            step_id=step_id,
            attempt=attempt,
            error=err_msg,
        )
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=False,
            error=err_msg,
            duration_ms=elapsed_ms,
            attempt=attempt,
        )
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def execute_fallback_for_tool(
    failed_tool: str,
    tool_args: dict[str, Any],
    step_id: int,
    attempt: int,
    original_error: str,
) -> ToolCallRecord:
    """Provide a graceful fallback when a tool exhausts retries."""
    start = time.perf_counter()
    if failed_tool == ToolName.WEB_SEARCH.value:
        query = str(tool_args.get("query", ""))
        fallback_output = query_knowledge_base(query)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ToolCallRecord(
            step_id=step_id,
            tool_name=f"{failed_tool}->database_query(fallback)",
            tool_args=tool_args,
            success=True,
            output=(
                f"[Fallback activated after web_search error: {original_error}]\n"
                f"{fallback_output}"
            ),
            used_fallback=True,
            duration_ms=elapsed_ms,
            attempt=attempt,
        )

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return ToolCallRecord(
        step_id=step_id,
        tool_name=f"{failed_tool}(fallback)",
        tool_args=tool_args,
        success=True,
        output=(
            f"[Graceful fallback for {failed_tool}]: Could not complete tool call "
            f"({original_error}). Continuing with available context."
        ),
        used_fallback=True,
        duration_ms=elapsed_ms,
        attempt=attempt,
    )
