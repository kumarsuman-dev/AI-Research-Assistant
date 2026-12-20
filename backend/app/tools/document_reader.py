import json
from pathlib import Path

from langchain_core.tools import tool
from pypdf import PdfReader

from app.config import get_settings

ALLOWED_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".pdf"}
MAX_CHAR_OUTPUT = 6000


def read_local_document(filename: str, max_chars: int = MAX_CHAR_OUTPUT) -> str:
    """Safely read a document from the configured upload directory."""
    settings = get_settings()
    base_dir = settings.upload_dir.resolve()
    safe_name = Path(filename).name
    target = (base_dir / safe_name).resolve()

    if not str(target).startswith(str(base_dir)):
        raise ValueError("Invalid document path.")
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"Document '{safe_name}' not found in uploads directory.")
    if target.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{target.suffix}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}")

    suffix = target.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(target))
        pages = [page.extract_text() or "" for page in reader.pages]
        content = "\n\n".join(pages).strip()
    elif suffix == ".json":
        data = json.loads(target.read_text(encoding="utf-8"))
        content = json.dumps(data, indent=2)
    else:
        content = target.read_text(encoding="utf-8")

    if not content:
        return f"Document '{safe_name}' is empty."
    if len(content) > max_chars:
        return content[:max_chars] + f"\n\n[Truncated at {max_chars} characters]"
    return content


@tool
def document_reader(filename: str) -> str:
    """Read and extract text content from an uploaded document (.txt, .md, .json, .csv, .pdf)."""
    return read_local_document(filename)
