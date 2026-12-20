from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.models import Base, KnowledgeEntry

_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
        _engine = create_engine(
            settings.database_url,
            connect_args=connect_args,
            pool_pre_ping=True,
        )
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=get_engine())
    return _SessionLocal


def reset_engine() -> None:
    """Reset cached engine/session factory (useful for tests with overridden DB URL)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def init_db() -> None:
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    seed_knowledge_base()


def seed_knowledge_base() -> None:
    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        existing = db.execute(select(KnowledgeEntry).limit(1)).scalar_one_or_none()
        if existing is not None:
            return
        entries = [
            KnowledgeEntry(
                topic="Agentic AI & Multi-Agent Workflows (2026)",
                category="ai_trends",
                summary="Enterprise adoption shifted from single-prompt chatbots to stateful multi-agent orchestration using LangGraph, tool calling, and human-in-the-loop verification.",
                metric_value=68.0,
                metric_unit="percent enterprise pilot adoption",
                source="2026 AI Engineering Benchmark",
            ),
            KnowledgeEntry(
                topic="Inference Cost & Small Language Models",
                category="ai_economics",
                summary="Inference token prices dropped ~75% YoY due to quantized reasoning models, speculative decoding, and specialized small models routing simple tasks.",
                metric_value=75.0,
                metric_unit="percent YoY cost reduction",
                source="LLM Cost Index 2026",
            ),
            KnowledgeEntry(
                topic="Multimodal & Real-Time Voice/Video Agents",
                category="ai_trends",
                summary="Native multimodal models process text, code, audio, and UI screenshots in unified context windows with sub-500ms latency.",
                metric_value=420.0,
                metric_unit="ms median latency",
                source="Multimodal Systems Report 2026",
            ),
            KnowledgeEntry(
                topic="AI Governance & Structured Evaluation",
                category="ai_safety",
                summary="Organizations enforce Pydantic schema validation, deterministic guardrails, and automated evaluation pipelines before deploying autonomous agents.",
                metric_value=92.0,
                metric_unit="percent regulated teams requiring audit traces",
                source="Enterprise AI Governance Survey",
            ),
        ]
        db.add_all(entries)
        db.commit()


def get_db() -> Generator[Session, None, None]:
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def db_session() -> Generator[Session, None, None]:
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
