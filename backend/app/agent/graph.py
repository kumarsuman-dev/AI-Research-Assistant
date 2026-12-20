from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agent.nodes import (
    final_response_node,
    human_review_node,
    input_validation_node,
    planning_agent_node,
    result_evaluation_node,
    retry_error_handling_node,
    tool_execution_node,
    tool_selection_node,
)
from app.agent.state import AgentState
from app.config import get_settings
from app.schemas import ResearchPlan


def route_after_validation(state: AgentState) -> str:
    if state.get("validation_error"):
        return "final_response"
    return "planning_agent"


def route_after_execution(state: AgentState) -> str:
    if not state.get("last_tool_success", False):
        return "retry_error_handling"

    plan = ResearchPlan.model_validate(state["plan"])
    idx = state.get("current_step_index", 0)
    if idx < len(plan.steps):
        return "tool_selection"
    return "result_evaluation"


def route_after_retry(state: AgentState) -> str:
    settings = get_settings()
    max_retries = state.get("max_retries", settings.max_retries)
    retry_count = state.get("retry_count", 0)

    if retry_count <= max_retries:
        return "tool_execution"

    # Fallback was executed and step advanced
    plan = ResearchPlan.model_validate(state["plan"])
    idx = state.get("current_step_index", 0)
    if idx < len(plan.steps):
        return "tool_selection"
    return "result_evaluation"


def route_after_evaluation(state: AgentState) -> str:
    if state.get("needs_more_research", False):
        return "planning_agent"
    return "human_review"


def build_agent_graph(checkpointer=None):
    """Build and compile the multi-node LangGraph workflow."""
    graph = StateGraph(AgentState)

    graph.add_node("input_validation", input_validation_node)
    graph.add_node("planning_agent", planning_agent_node)
    graph.add_node("tool_selection", tool_selection_node)
    graph.add_node("tool_execution", tool_execution_node)
    graph.add_node("retry_error_handling", retry_error_handling_node)
    graph.add_node("result_evaluation", result_evaluation_node)
    graph.add_node("human_review", human_review_node)
    graph.add_node("final_response", final_response_node)

    graph.add_edge(START, "input_validation")
    graph.add_conditional_edges(
        "input_validation",
        route_after_validation,
        {"planning_agent": "planning_agent", "final_response": "final_response"},
    )
    graph.add_edge("planning_agent", "tool_selection")
    graph.add_edge("tool_selection", "tool_execution")
    graph.add_conditional_edges(
        "tool_execution",
        route_after_execution,
        {
            "retry_error_handling": "retry_error_handling",
            "tool_selection": "tool_selection",
            "result_evaluation": "result_evaluation",
        },
    )
    graph.add_conditional_edges(
        "retry_error_handling",
        route_after_retry,
        {
            "tool_execution": "tool_execution",
            "tool_selection": "tool_selection",
            "result_evaluation": "result_evaluation",
        },
    )
    graph.add_conditional_edges(
        "result_evaluation",
        route_after_evaluation,
        {
            "planning_agent": "planning_agent",
            "human_review": "human_review",
        },
    )
    graph.add_edge("human_review", "final_response")
    graph.add_edge("final_response", END)

    saver = checkpointer if checkpointer is not None else MemorySaver()
    return graph.compile(checkpointer=saver)


_compiled_graph = None


def get_agent_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_agent_graph()
    return _compiled_graph
