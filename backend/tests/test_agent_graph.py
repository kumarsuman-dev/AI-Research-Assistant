from unittest.mock import patch
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agent.graph import build_agent_graph
from app.schemas import TaskStatus, ToolCallRecord


def test_langgraph_end_to_end_with_retry_and_fallback():
    """Verify full graph execution, retry on failure, and fallback activation."""
    graph = build_agent_graph(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "test_thread_1"}}

    def mock_execute(tool_name, tool_args, step_id, attempt=1, timeout_seconds=None):
        if tool_name == "web_search":
            return ToolCallRecord(
                step_id=step_id,
                tool_name=tool_name,
                tool_args=tool_args,
                success=False,
                error="Simulated timeout",
                attempt=attempt,
            )
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=True,
            output=f"Mock output for {tool_name}",
            attempt=attempt,
        )

    with patch("app.agent.nodes.execute_tool_with_timeout", side_effect=mock_execute):
        result = graph.invoke(
            {
                "task_id": "t1",
                "conversation_id": "c1",
                "raw_query": "Research 2026 AI trends and calculate 50 * 2",
                "max_retries": 1,
                "max_research_iterations": 2,
                "human_approval_required": False,
                "human_approval_status": "not_required",
                "tool_calls": [],
                "collected_findings": [],
                "execution_trace": [],
            },
            config=config,
        )

    assert result["status"] == TaskStatus.COMPLETED.value
    assert result["report"] is not None
    assert "Research Report" in result["final_markdown"]
    # Verify web_search retried (1 initial + 1 retry) and then used fallback
    ws_calls = [tc for tc in result["tool_calls"] if "web_search" in tc["tool_name"]]
    assert len(ws_calls) == 3  # attempt 1 fail, attempt 2 fail, fallback success
    assert any(tc["used_fallback"] for tc in ws_calls)


def test_langgraph_human_in_the_loop_interrupt_and_approve():
    """Verify graph pauses at human_review and resumes cleanly on approval."""
    graph = build_agent_graph(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "test_thread_hitl"}}

    def mock_execute(tool_name, tool_args, step_id, attempt=1, timeout_seconds=None):
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=True,
            output="Verified data",
            attempt=attempt,
        )

    with patch("app.agent.nodes.execute_tool_with_timeout", side_effect=mock_execute):
        paused = graph.invoke(
            {
                "task_id": "t_hitl",
                "conversation_id": "c_hitl",
                "raw_query": "Summarize enterprise AI governance",
                "max_retries": 1,
                "max_research_iterations": 2,
                "human_approval_required": True,
                "human_approval_status": "pending",
                "tool_calls": [],
                "collected_findings": [],
                "execution_trace": [],
            },
            config=config,
        )
        assert "__interrupt__" in paused

        resumed = graph.invoke(
            Command(resume={"approved": True, "feedback": "Looks good!"}),
            config=config,
        )
        assert resumed["status"] == TaskStatus.COMPLETED.value
        assert resumed["human_approval_status"] == "approved"
        assert resumed["report"] is not None
