"""Web gateway for FmusCoder.

Provides REST API and WebSocket endpoints for agent execution.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from hashlib import sha1
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from fmuscoder.agents.base import Agent
from fmuscoder.config.loader import get_config
from fmuscoder.session.store import get_session_store

logger = structlog.get_logger()

app = FastAPI(title="FmusCoder Gateway", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECTS_FILE = Path.home() / ".fmuscoder" / "projects.json"


class Project(BaseModel):
    id: str
    name: str
    directory: str
    created_at: str
    updated_at: str


def _load_projects() -> list[Project]:
    PROJECTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not PROJECTS_FILE.exists():
        return []
    try:
        data = json.loads(PROJECTS_FILE.read_text())
        return [Project(**item) for item in data]
    except Exception:
        return []


def _save_projects(projects: list[Project]) -> None:
    PROJECTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROJECTS_FILE.write_text(json.dumps([p.model_dump() for p in projects], indent=2))


def _project_id_for_dir(directory: str) -> str:
    return sha1(directory.encode("utf-8")).hexdigest()[:12]


def _upsert_project(directory: str, name: str | None = None) -> Project:
    from datetime import datetime

    normalized = str(Path(directory).expanduser().resolve())
    project_id = _project_id_for_dir(normalized)
    projects = _load_projects()
    now = datetime.now().isoformat()
    for project in projects:
        if project.id == project_id:
            project.updated_at = now
            project.directory = normalized
            if name:
                project.name = name
            _save_projects(projects)
            return project
    project = Project(
        id=project_id,
        name=name or Path(normalized).name or normalized,
        directory=normalized,
        created_at=now,
        updated_at=now,
    )
    projects.append(project)
    _save_projects(projects)
    return project


def _get_project(project_id: str) -> Project | None:
    for project in _load_projects():
        if project.id == project_id:
            return project
    return None


def _load_session_file(session_id: str) -> dict[str, Any] | None:
    store = get_session_store()
    path = Path(store.session_dir) / f"{session_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


class ChatRequest(BaseModel):
    """Chat request model."""

    message: str
    model: str | None = None
    provider: str | None = None
    agent: str = "code"
    session_id: str | None = None


class ChatResponse(BaseModel):
    """Chat response model."""

    session_id: str
    message: str
    tool_calls: list[dict] | None = None


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok"}


@app.get("/config")
async def get_config_info():
    """Get current configuration."""
    config = get_config()
    return {
        "provider": config.provider,
        "model": config.model,
        "temperature": config.temperature,
    }


@app.get("/project")
async def list_projects():
    return [p.model_dump() for p in _load_projects()]


@app.post("/project/init")
async def init_project(request: Request):
    body = await request.json()
    directory = body.get("directory") or str(Path.cwd())
    name = body.get("name")
    project = _upsert_project(directory, name)
    return project.model_dump()


@app.get("/project/{project_id}/session")
async def list_project_sessions(project_id: str):
    project = _get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    store = get_session_store()
    sessions = []
    for file in Path(store.session_dir).glob("*.json"):
        data = _load_session_file(file.stem)
        if not data:
            continue
        meta = data.get("metadata", {})
                if meta.get("project_id") == project_id:
                    sessions.append(
                        {
                            "id": data.get("session_id"),
                            "name": meta.get("name") or data.get("name") or data.get("session_id"),
                            "created_at": data.get("created_at") or data.get("saved_at"),
                            "updated_at": data.get("saved_at"),
                            "agent": meta.get("agent"),
                            "model": meta.get("model"),
                    "message_count": len(data.get("messages", [])),
                    "project_path": meta.get("directory") or project.directory,
                }
            )
    return sessions


@app.post("/project/{project_id}/session")
async def create_project_session(project_id: str, request: Request):
    project = _get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    body = await request.json()
    directory = body.get("directory") or project.directory
    session_id = body.get("id") or str(uuid.uuid4())
    name = body.get("name") or f"Session {session_id[:8]}"
    metadata = {
        "project_id": project_id,
        "directory": directory,
        "agent": body.get("agent"),
        "model": body.get("model"),
        "provider": body.get("provider"),
        "name": name,
    }
    store = get_session_store()
    store.save_session(session_id, messages=[], metadata=metadata)
    return {
        "id": session_id,
        "name": name,
        "created_at": metadata.get("created_at"),
        "updated_at": metadata.get("updated_at"),
        "agent": metadata.get("agent"),
        "model": metadata.get("model"),
        "provider": metadata.get("provider"),
        "workspace": directory,
        "messages": [],
        "metadata": metadata,
    }


@app.get("/project/{project_id}/session/{session_id}")
async def get_project_session(project_id: str, session_id: str):
    project = _get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    data = _load_session_file(session_id)
    if not data:
        raise HTTPException(status_code=404, detail="Session not found")
    return data


@app.delete("/project/{project_id}/session/{session_id}")
async def delete_project_session(project_id: str, session_id: str):
    project = _get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    store = get_session_store()
    ok = store.delete_session(session_id)
    return {"ok": ok}


@app.get("/project/{project_id}/session/{session_id}/message")
async def list_session_messages(project_id: str, session_id: str):
    if not _get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    data = _load_session_file(session_id)
    if not data:
        raise HTTPException(status_code=404, detail="Session not found")
    return [{"info": msg, "parts": []} for msg in data.get("messages", [])]


@app.post("/project/{project_id}/session/{session_id}/message")
async def add_session_message(project_id: str, session_id: str, request: Request):
    if not _get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    data = _load_session_file(session_id)
    if not data:
        raise HTTPException(status_code=404, detail="Session not found")
    body = await request.json()
    msg = {
        "id": body.get("id") or str(uuid.uuid4()),
        "role": body.get("role") or "user",
        "content": body.get("content") or "",
        "tool_calls": body.get("tool_calls"),
        "tool_call_id": body.get("tool_call_id"),
        "name": body.get("name"),
    }
    data.setdefault("messages", []).append(msg)
    session_path = Path(get_session_store().session_dir) / f"{session_id}.json"
    session_path.write_text(json.dumps(data, indent=2))
    return {"info": msg, "parts": []}


@app.get("/project/{project_id}/session/{session_id}/message/{message_id}")
async def get_session_message(project_id: str, session_id: str, message_id: str):
    if not _get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    data = _load_session_file(session_id)
    if not data:
        raise HTTPException(status_code=404, detail="Session not found")
    for msg in data.get("messages", []):
        if msg.get("id") == message_id:
            return {"info": msg, "parts": []}
    raise HTTPException(status_code=404, detail="Message not found")


@app.get("/project/{project_id}/session/{session_id}/find/file")
async def find_files(project_id: str, session_id: str, pattern: str | None = None, q: str | None = None):
    project = _get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    glob_pattern = pattern or q or "*"
    root = Path(project.directory)
    files = []
    for path in root.rglob("*"):
        if path.is_dir():
            if path.name in {".git", "node_modules"}:
                continue
        elif path.is_file():
            rel = str(path.relative_to(root))
            if Path(rel).match(glob_pattern):
                files.append(rel)
            if len(files) >= 2000:
                break
    return files


@app.get("/project/{project_id}/session/{session_id}/file")
async def read_file(project_id: str, session_id: str, path: str | None = None):
    project = _get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if not path:
        raise HTTPException(status_code=400, detail="path is required")
    full = Path(project.directory) / path
    if not full.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return {"type": "raw", "content": full.read_text()}


@app.get("/project/{project_id}/session/{session_id}/file/status")
async def file_status(project_id: str, session_id: str):
    project = _get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        import subprocess

        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=project.directory,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return []
        rows = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            rows.append({"status": line[:2].strip(), "path": line[3:].strip()})
        return rows
    except Exception:
        return []


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """Execute a chat message."""
    from fmuscoder.tools.registry import get_registry

    config = get_config()
    model = request.model or config.model
    provider = request.provider or config.provider
    session_id = request.session_id or str(uuid.uuid4())[:8]

    registry = get_registry()

    if request.agent == "code":
        agent = Agent.create_code_agent(model, provider)
    elif request.agent == "plan":
        agent = Agent.create_plan_agent(model, provider)
    elif request.agent == "debug":
        agent = Agent.create_debug_agent(model, provider)
    else:
        raise HTTPException(status_code=400, detail=f"Unknown agent: {request.agent}")

    agent_ctx = Agent(agent.config)
    loop = agent_ctx.create_loop(
        session_id=session_id,
        working_dir=str(Path.cwd()),
    )

    response_chunks = []
    tool_calls = []

    try:
        async for chunk in loop.stream(request.message):
            response_chunks.append(chunk)
    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    return ChatResponse(
        session_id=session_id,
        message="".join(response_chunks),
        tool_calls=tool_calls if tool_calls else None,
    )


@app.websocket("/ws")
async def websocket_chat(websocket: WebSocket):
    """WebSocket endpoint for streaming chat."""
    await websocket.accept()

    session_id = str(uuid.uuid4())[:8]
    config = get_config()

    try:
        while True:
            data = await websocket.receive_json()
            message = data.get("message", "")
            model = data.get("model", config.model)
            provider = data.get("provider", config.provider)
            agent_name = data.get("agent", "code")

            if agent_name == "code":
                agent = Agent.create_code_agent(model, provider)
            elif agent_name == "plan":
                agent = Agent.create_plan_agent(model, provider)
            elif agent_name == "debug":
                agent = Agent.create_debug_agent(model, provider)
            else:
                await websocket.send_json({"error": f"Unknown agent: {agent_name}"})
                continue

            agent_ctx = Agent(agent.config)
            loop = agent_ctx.create_loop(
                session_id=session_id,
                working_dir=str(Path.cwd()),
            )

            await websocket.send_json({"type": "start", "session_id": session_id})

            try:
                async for chunk in loop.stream(message):
                    await websocket.send_json(
                        {
                            "type": "content",
                            "content": chunk,
                        }
                    )
            except Exception as e:
                await websocket.send_json({"type": "error", "error": str(e)})

            await websocket.send_json({"type": "end"})

    except WebSocketDisconnect:
        logger.debug(f"WebSocket disconnected: {session_id}")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        await websocket.send_json({"type": "error", "error": str(e)})


def run_gateway(host: str = "0.0.0.0", port: int = 18790):
    """Run the gateway server."""
    import uvicorn

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_gateway()
