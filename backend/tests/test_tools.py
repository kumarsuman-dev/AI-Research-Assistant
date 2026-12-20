import time
from pathlib import Path
import pytest

from app.config import get_settings
from app.tools.calculator import calculator, evaluate_math_expression
from app.tools.database_tool import database_query
from app.tools.document_reader import read_local_document
from app.tools.registry import execute_fallback_for_tool, execute_tool_with_timeout


def test_calculator_valid_expressions():
    assert evaluate_math_expression("2 + 3 * 4") == "14"
    assert evaluate_math_expression("sqrt(144) + 8") == "20"
    assert evaluate_math_expression("(100 - 25) / 3") == "25"
    out = calculator.invoke({"expression": "10 ** 2"})
    assert "100" in out


def test_calculator_rejects_unsafe_code():
    with pytest.raises(ValueError):
        evaluate_math_expression("__import__('os').system('ls')")
    with pytest.raises(ValueError):
        evaluate_math_expression("open('/etc/passwd').read()")


def test_document_reader_txt_and_json():
    settings = get_settings()
    txt_file = settings.upload_dir / "notes.txt"
    txt_file.write_text("AI trends 2026: LangGraph multi-agent orchestration.", encoding="utf-8")

    content = read_local_document("notes.txt")
    assert "LangGraph" in content

    json_file = settings.upload_dir / "metrics.json"
    json_file.write_text('{"adoption": 68}', encoding="utf-8")
    json_content = read_local_document("metrics.json")
    assert '"adoption": 68' in json_content


def test_document_reader_missing_file():
    with pytest.raises(FileNotFoundError):
        read_local_document("does_not_exist.txt")


def test_database_query_returns_seeded_entries():
    output = database_query.invoke({"query": "LangGraph AI trends"})
    assert "Agentic AI" in output
    assert "68" in output


def test_tool_timeout_handling(monkeypatch: pytest.MonkeyPatch):
    class SlowTool:
        def invoke(self, args):
            time.sleep(0.4)
            return "done"

    monkeypatch.setattr("app.tools.registry.get_tool", lambda name: SlowTool())
    record = execute_tool_with_timeout(
        tool_name="web_search",
        tool_args={"query": "test"},
        step_id=1,
        attempt=1,
        timeout_seconds=0.05,
    )
    assert record.success is False
    assert "timed out" in (record.error or "").lower()


def test_tool_fallback_for_web_search():
    record = execute_fallback_for_tool(
        failed_tool="web_search",
        tool_args={"query": "inference cost"},
        step_id=1,
        attempt=3,
        original_error="Network error",
    )
    assert record.success is True
    assert record.used_fallback is True
    assert "Internal Knowledge Base Results" in (record.output or "")
