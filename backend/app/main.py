
from fastapi import FastAPI
from backend.app.config import settings
from backend.app.relationship_intelligence import index_relationships

app = FastAPI(
    title="VTrace API",
    description="Local-first codebase intelligence and engineering memory.",
    version="0.1.0",
)


from fastapi.responses import HTMLResponse
from backend.app.ui import PAGE


@app.get("/", response_class=HTMLResponse)
def root():
    return PAGE


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "vtrace-api",
        "llm_provider": settings.llm_provider,
        "llm_configured": __import__("backend.app.llm", fromlist=["x"]).available(),
    }



from backend.app.database import get_projects


@app.get("/api/projects")
def list_projects():
    return {
        "projects": get_projects()
    }


from fastapi import HTTPException
from backend.app.database import (
    get_project_by_id,
    get_project_records,
)


@app.get("/api/projects/{project_id}")
def project_details(project_id: str):
    project = get_project_by_id(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return {"project": project}


@app.get("/api/projects/{project_id}/files")
def project_files(project_id: str, limit: int = 200):
    return {
        "files": get_project_records(project_id, "files", limit)
    }


@app.get("/api/projects/{project_id}/symbols")
def project_symbols(project_id: str, limit: int = 200):
    return {
        "symbols": get_project_records(project_id, "symbols", limit)
    }


@app.get("/api/projects/{project_id}/commits")
def project_commits(project_id: str, limit: int = 200):
    return {
        "commits": get_project_records(project_id, "commits", limit)
    }


@app.get("/api/projects/{project_id}/dependencies")
def project_dependencies(project_id: str, limit: int = 200):
    return {
        "dependencies": get_project_records(
            project_id, "dependencies", limit
        )
    }


@app.get("/api/projects/{project_id}/relationships")
def project_relationships(project_id: str, limit: int = 200):
    return {
        "relationships": get_project_records(
            project_id, "relationships", limit
        )
    }


from pydantic import BaseModel, HttpUrl
from backend.app.repository_ingestion import clone_github_repository
from backend.app.code_intelligence import index_project


class CloneRepositoryRequest(BaseModel):
    url: HttpUrl


@app.post("/api/repositories/clone")
def clone_repository(request: CloneRepositoryRequest):
    try:
        result = clone_github_repository(str(request.url))
        intelligence = index_project(result["id"])
        relationships = index_relationships(result["id"])
        from backend.app.memory_intelligence import index_project_memory
        result.update(index_project_memory(result["id"]))
        result.update(intelligence)
        result.update(relationships)
        return {
            "message": "Repository cloned and indexed successfully",
            "repository": result,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


class ProjectQuestionRequest(BaseModel):
    question: str
    limit: int = 5


@app.post("/api/projects/{project_id}/ask")
def ask_project(project_id: str, request: ProjectQuestionRequest):
    from backend.app.memory_intelligence import retrieve_project_context

    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        return retrieve_project_context(
            project_id, question, request.limit
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/projects/{project_id}/reindex")
def reindex_project(project_id: str):
    from backend.app.memory_intelligence import index_project_memory
    from backend.app.code_intelligence import index_project
    try:
        return {**index_project(project_id), **index_relationships(project_id),
                **index_project_memory(project_id)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# Optional single-command run: after `npm run build`, open http://127.0.0.1:8000/app
from pathlib import Path as _Path
from fastapi.staticfiles import StaticFiles
_dist = _Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.is_dir():
    app.mount("/app", StaticFiles(directory=str(_dist), html=True), name="frontend")


from backend.app import llm as _llm, insights as _insights


@app.get("/api/llm/status")
def llm_status():
    return _llm.status()


@app.post("/api/llm/test")
def llm_test():
    try:
        return {"ok": True, "reply": _llm.complete("Reply with the single word: ready", "ping", max_tokens=20)}
    except _llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/projects/{project_id}/insights/overview")
def project_overview(project_id: str, refresh: bool = False):
    try:
        return _insights.repo_overview(project_id, refresh)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/projects/{project_id}/commits/{commit_hash}/explain")
def explain_commit(project_id: str, commit_hash: str, refresh: bool = False):
    try:
        return _insights.explain_commit(project_id, commit_hash, refresh)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
