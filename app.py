"""FastAPI application serving the enterprise admin API and React frontend."""

import logging
import os
from pathlib import Path
from threading import Lock, RLock
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI
from pydantic import BaseModel, Field

from admin_app.graph import AdminGraphState, build_admin_langgraph
from admin_app.livekit_support import (
    create_room_token,
    dispatch_agent,
    livekit_configuration,
    publish_telemetry,
)
from admin_app.scenarios import DEMO_SCENARIOS
from admin_app.state import bind_state, build_ambient_context, create_initial_state


load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="AdminHelp Operations Intelligence", version="2.0.0")
FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
SESSION_STATES: dict[str, dict] = {}
SESSION_LOCKS: dict[str, RLock] = {}
SESSIONS_LOCK = Lock()


class WorkflowRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=12000)
    model_id: str = "gemini-3.1-flash-lite"
    api_key: str | None = None
    room_name: str | None = None


def get_session_lock(session_id: str) -> RLock:
    with SESSIONS_LOCK:
        if session_id not in SESSION_LOCKS:
            SESSION_LOCKS[session_id] = RLock()
        return SESSION_LOCKS[session_id]


def get_session_state(session_id: str) -> dict:
    state = SESSION_STATES.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Workspace not found. Create a new workspace.")
    return state


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/session")
def create_session() -> dict:
    session_id = str(uuid4())
    with SESSIONS_LOCK:
        SESSION_STATES[session_id] = create_initial_state()
        SESSION_LOCKS[session_id] = RLock()
    return {"session_id": session_id}


@app.get("/api/session/{session_id}/state")
def session_state(session_id: str) -> dict:
    with get_session_lock(session_id):
        state = get_session_state(session_id)
        with bind_state(state):
            return {**state, "ambient_context": build_ambient_context()}


@app.post("/api/session/{session_id}/reset")
def reset_session(session_id: str) -> dict:
    with get_session_lock(session_id):
        get_session_state(session_id)
        SESSION_STATES[session_id] = create_initial_state()
        return {"status": "reset"}


@app.post("/api/session/{session_id}/voice-token")
def voice_token(session_id: str) -> dict:
    with get_session_lock(session_id):
        get_session_state(session_id)
    try:
        url, api_key, api_secret = livekit_configuration()
        token_data = create_room_token(session_id, url, api_key, api_secret)
        dispatch_agent(token_data["room_name"], url, api_key, api_secret)
        return token_data
    except Exception as exc:
        logger.exception("Could not start LiveKit voice session for %s", session_id)
        raise HTTPException(
            status_code=503,
            detail=f"LiveKit voice session could not be started ({type(exc).__name__}).",
        ) from exc


@app.get("/api/scenarios")
def scenarios() -> list[dict[str, str]]:
    return [{"name": name, "prompt": prompt} for name, prompt in DEMO_SCENARIOS.items()]


@app.post("/api/session/{session_id}/run")
def run_workflow(session_id: str, request: WorkflowRequest) -> dict:
    prompt = request.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=422, detail="Enter an instruction before running the workflow.")
    api_key = request.api_key or os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        raise HTTPException(status_code=400, detail="Configure GEMINI_API_KEY.")
    expected_room_prefix = f"adminhelp-{session_id}-"
    if request.room_name and not request.room_name.startswith(expected_room_prefix):
        raise HTTPException(status_code=400, detail="The voice room does not match this workspace.")

    with get_session_lock(session_id):
        state = get_session_state(session_id)
        state["routing_trace"] = []
        state["tool_logs"] = []
        state["last_graph_state"] = {}
        state["final_summary"] = None
        initial_state: AdminGraphState = {
            "user_request": prompt,
            "ambient_context": "",
            "completed_agents": [],
            "agent_reports": [],
            "next_agent": "",
            "routing_reason": "",
            "final_summary": "",
        }

        try:
            with bind_state(state):
                initial_state["ambient_context"] = build_ambient_context()
                telemetry = None
                if request.room_name:
                    room_name = request.room_name
                    telemetry = lambda packet: publish_telemetry(room_name, packet)
                graph = build_admin_langgraph(
                    OpenAI(
                        api_key=api_key,
                        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                    ),
                    request.model_id,
                    emit_telemetry=telemetry,
                )
                for event in graph.stream(initial_state):
                    for node_update in event.values():
                        state["last_graph_state"].update(node_update)
                state["final_summary"] = state["last_graph_state"].get("final_summary")
                return {
                    "summary": state["final_summary"],
                    "routing_trace": state["routing_trace"],
                    "tool_logs": state["tool_logs"],
                }
        except Exception as exc:
            logger.exception("Workflow execution failed for session %s", session_id)
            raise HTTPException(
                status_code=502,
                detail=f"Workflow execution failed ({type(exc).__name__}). Check the server logs for details.",
            ) from exc


if FRONTEND_DIST.is_dir():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def serve_frontend(path: str) -> FileResponse:
        requested_file = FRONTEND_DIST / path
        if path and requested_file.is_file() and FRONTEND_DIST in requested_file.resolve().parents:
            return FileResponse(requested_file)
        return FileResponse(FRONTEND_DIST / "index.html")
