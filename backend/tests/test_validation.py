import pytest
from pydantic import ValidationError

from app.schemas import PlanStep, ResearchPlan, ResultEvaluation, TaskCreateRequest, ToolName


def test_task_create_request_sanitizes_whitespace():
    req = TaskCreateRequest(query="   Research   2026   AI   trends  ")
    assert req.query == "Research 2026 AI trends"


def test_task_create_request_rejects_short_query():
    with pytest.raises(ValidationError):
        TaskCreateRequest(query="  a ")


def test_research_plan_requires_at_least_one_step():
    with pytest.raises(ValidationError):
        ResearchPlan(goal="Test", steps=[])

    plan = ResearchPlan(
        goal="Analyze 2026 AI trends",
        steps=[
            PlanStep(
                step_id=1,
                title="Search web",
                description="Find trends",
                recommended_tool=ToolName.WEB_SEARCH,
            )
        ],
    )
    assert len(plan.steps) == 1


def test_result_evaluation_confidence_bounds():
    with pytest.raises(ValidationError):
        ResultEvaluation(is_sufficient=True, confidence_score=1.5)
