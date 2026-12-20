from duckduckgo_search import DDGS
from langchain_core.tools import tool


def perform_web_search(query: str, max_results: int = 5) -> str:
    """Execute a live web search via DuckDuckGo."""
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Search query cannot be empty.")

    with DDGS() as ddgs:
        results = list(ddgs.text(cleaned, max_results=max_results))

    if not results:
        return f"No web search results found for: {cleaned}"

    formatted = [f"Web Search Results for '{cleaned}':"]
    for idx, item in enumerate(results, start=1):
        title = item.get("title", "Untitled")
        href = item.get("href", "")
        body = item.get("body", "")
        formatted.append(f"{idx}. {title}\n   URL: {href}\n   Snippet: {body}")
    return "\n".join(formatted)


@tool
def web_search(query: str) -> str:
    """Search the web for up-to-date information, news, trends, and references."""
    return perform_web_search(query)
