# AI Research & Task Assistant

A production-ready **Agentic AI Research & Task Assistant** built with **LangGraph**, **FastAPI**, **Pydantic**, **PostgreSQL / SQLAlchemy**, and **React + TypeScript**.

The agent analyzes user requests, breaks them into multi-step research plans, dynamically selects and invokes real tools (`web_search`, `calculator`, `document_reader`, `database_query`), handles timeouts/retries/fallbacks, supports **Human-in-the-Loop (HITL)** approval via LangGraph `interrupt()`, and produces structured, validated reports.

---

## Architecture & LangGraph Workflow

```mermaid
flowchart TD
    A[User Request] --> B[Input Validation]
    B -->|Valid| C[Planning Agent]
    B -->|Invalid| J[Final Response]
    C --> D[Tool Selection]
    D --> E[Tool Execution]
    E -->|Success & More Steps| D
    E -->|Success & Plan Complete| G[Result Evaluation]
    E -->|Failure| F[Retry / Error Handling]
    F -->|Retries <= Max| E
    F -->|Max Retries -> Fallback| G
    G -->|More Research Needed| C
    G -->|Sufficient| H[Human Review if Required]
    H -->|Approved / Not Required| J
    H -->|Rejected| J
```

### System Modules
| Layer | Technology | Location |
|---|---|---|
| Agent & Workflow | LangGraph (`StateGraph`, `MemorySaver`, `interrupt`) | `backend/app/agent/` |
| LLM Integration | Gemini (`langchain-google-genai`), OpenAI (`langchain-openai`), offline fallback | `backend/app/agent/llm.py` |
| Real Tools | DuckDuckGo `web_search`, AST `calculator`, `document_reader`, SQL `database_query` | `backend/app/tools/` |
| API & Validation | FastAPI + Pydantic v2 | `backend/app/api/routes.py`, `backend/app/schemas.py` |
| Database & Memory | SQLAlchemy 2.0 (PostgreSQL + SQLite dev fallback) | `backend/app/db/` |
| Frontend | React 18 + TypeScript + Vite | `frontend/src/` |
| Testing | Pytest + FastAPI TestClient | `backend/tests/` |
| Deployment | Docker + Docker Compose (Postgres, Backend, Nginx Frontend) | `docker-compose.yml` |

---

## Quick Start (Local Development)

### 1. Backend Setup
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env   # Optional: add GOOGLE_API_KEY or OPENAI_API_KEY
uvicorn app.main:app --reload --port 8000
```
- Interactive Swagger API Docs: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/health`

### 2. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

### 3. Run Tests
```bash
cd backend
.venv/bin/pytest -v --cov=app --cov-report=term-missing
```

---

## API Documentation

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service health and LLM configuration status |
| `POST` | `/api/v1/tasks` | Submit a task/research query and run the LangGraph workflow |
| `GET` | `/api/v1/tasks` | List recent tasks |
| `GET` | `/api/v1/tasks/{task_id}` | Get task status, plan, tool calls, execution trace, and final report |
| `POST` | `/api/v1/tasks/{task_id}/approve` | Resume a paused HITL task (`{"approved": true, "feedback": "..."}`) |
| `POST` | `/api/v1/documents/upload` | Upload `.txt`, `.md`, `.json`, `.csv`, or `.pdf` for `document_reader` |
| `GET` | `/api/v1/conversations/{conversation_id}` | Retrieve conversation memory |

---

## Docker & Cloud Deployment

### Run Full Stack with PostgreSQL
```bash
cp .env.example .env
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000`
- PostgreSQL: `localhost:5432`

### Cloud Deployment (Render / Railway / Google Cloud Run)
1. Provision a managed PostgreSQL database and set `DATABASE_URL=postgresql+psycopg://...`.
2. Deploy `backend/Dockerfile` as a web service on port `8000` with `GOOGLE_API_KEY` or `OPENAI_API_KEY`.
3. Deploy `frontend/Dockerfile` (or static `dist/` on Vercel/Cloudflare Pages) with `VITE_API_BASE_URL` pointing to your backend URL.
