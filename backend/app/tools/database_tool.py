from langchain_core.tools import tool
from sqlalchemy import or_, select

from app.db.database import db_session
from app.db.models import KnowledgeEntry


def query_knowledge_base(query: str, limit: int = 5) -> str:
    """Search the internal PostgreSQL/SQLite knowledge base for matching entries."""
    terms = [t.strip() for t in query.split() if len(t.strip()) >= 2]
    with db_session() as db:
        stmt = select(KnowledgeEntry)
        if terms:
            filters = []
            for term in terms[:6]:
                pattern = f"%{term}%"
                filters.append(KnowledgeEntry.topic.ilike(pattern))
                filters.append(KnowledgeEntry.summary.ilike(pattern))
                filters.append(KnowledgeEntry.category.ilike(pattern))
            stmt = stmt.where(or_(*filters))
        stmt = stmt.limit(limit)
        rows = db.execute(stmt).scalars().all()

        if not rows:
            # Return top entries if no keyword matched so agent still gets context
            rows = db.execute(select(KnowledgeEntry).limit(limit)).scalars().all()

        if not rows:
            return "No records found in internal knowledge database."

        lines = ["Internal Knowledge Base Results:"]
        for row in rows:
            metric = (
                f" | Metric: {row.metric_value} {row.metric_unit or ''}".strip()
                if row.metric_value is not None
                else ""
            )
            lines.append(f"- [{row.category}] {row.topic}: {row.summary}{metric} (Source: {row.source})")
        return "\n".join(lines)


@tool
def database_query(query: str) -> str:
    """Query the internal PostgreSQL/SQLite knowledge database for stored facts, metrics, and benchmarks."""
    return query_knowledge_base(query)
