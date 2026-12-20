from unittest.mock import patch
from fastapi.testclient import TestClient

from app.schemas import ToolCallRecord


def test_health_endpoint(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"


def test_create_and_fetch_task_integration(client: TestClient):
    def mock_execute(tool_name, tool_args, step_id, attempt=1, timeout_seconds=None):
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=True,
            output=f"Sample output from {tool_name}",
            attempt=attempt,
        )

    with patch("app.agent.nodes.execute_tool_with_timeout", side_effect=mock_execute):
        create_res = client.post(
            "/api/v1/tasks",
            json={"query": "Research 2026 AI trends and compute 10 + 20"},
        )
    assert create_res.status_code == 201
    body = create_res.json()
    assert body["status"] == "completed"
    assert body["plan"] is not None
    assert len(body["execution_trace"]) >= 4
    assert body["report"] is not None

    task_id = body["task_id"]
    get_res = client.get(f"/api/v1/tasks/{task_id}")
    assert get_res.status_code == 200
    assert get_res.json()["task_id"] == task_id

    conv_res = client.get(f"/api/v1/conversations/{body['conversation_id']}")
    assert conv_res.status_code == 200
    assert len(conv_res.json()["messages"]) == 2


def test_hitl_approval_flow_via_api(client: TestClient):
    def mock_execute(tool_name, tool_args, step_id, attempt=1, timeout_seconds=None):
        return ToolCallRecord(
            step_id=step_id,
            tool_name=tool_name,
            tool_args=tool_args,
            success=True,
            output="Tool output",
            attempt=attempt,
        )

    with patch("app.agent.nodes.execute_tool_with_timeout", side_effect=mock_execute):
        create_res = client.post(
            "/api/v1/tasks",
            json={
                "query": "Analyze 2026 AI trends",
                "require_human_approval": True,
            },
        )
    assert create_res.status_code == 201
    data = create_res.json()
    assert data["status"] == "awaiting_approval"

    approve_res = client.post(
        f"/api/v1/tasks/{data['task_id']}/approve",
        json={"approved": True, "feedback": "Approved by reviewer"},
    )
    assert approve_res.status_code == 200
    approved_data = approve_res.json()
    assert approved_data["status"] == "completed"
    assert approved_data["human_approval_status"] == "approved"


def test_document_upload_endpoint(client: TestClient):
    res = client.post(
        "/api/v1/documents/upload",
        files={"file": ("brief.txt", b"2026 AI roadmap summary", "text/plain")},
    )
    assert res.status_code == 201
    assert res.json()["filename"] == "brief.txt"


def test_cors_headers_for_vercel_origin_and_preflight(client: TestClient):
    vercel_origin = "https://kumarsuman-ai-research.vercel.app"

    get_res = client.get("/api/v1/tasks", headers={"Origin": vercel_origin})
    assert get_res.status_code == 200
    assert get_res.headers.get("access-control-allow-origin") == vercel_origin

    preflight_res = client.options(
        "/api/v1/tasks",
        headers={
            "Origin": vercel_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight_res.status_code == 200
    assert preflight_res.headers.get("access-control-allow-origin") == vercel_origin

    preview_origin = "https://kumarsuman-ai-research-git-main.vercel.app"
    preview_res = client.get("/api/v1/tasks", headers={"Origin": preview_origin})
    assert preview_res.status_code == 200
    assert preview_res.headers.get("access-control-allow-origin") == preview_origin

    disallowed_res = client.get("/api/v1/tasks", headers={"Origin": "https://evil.example.com"})
    assert disallowed_res.status_code == 200
    assert disallowed_res.headers.get("access-control-allow-origin") is None


def test_cors_origins_env_parsing(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("CORS_ORIGINS", "https://one.example.com/, https://two.example.com")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.cors_origins == ["https://one.example.com", "https://two.example.com"]

    monkeypatch.setenv("CORS_ORIGINS", '["https://three.example.com/"]')
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.cors_origins == ["https://three.example.com"]
    get_settings.cache_clear()
