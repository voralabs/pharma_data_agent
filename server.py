"""FastAPI server for the pharma insights web UI."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from queue import Empty, Queue
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from runtime import (
    DEFAULT_DB_PATH,
    create_pharma_agent,
    new_session_id,
    run_turn,
    serialize_artifact,
    serialize_turn_event,
    serialize_turn_result,
)


@dataclass
class SessionRecord:
    session_id: str
    agent: Any
    turn_number: int
    created_at: str
    updated_at: str


class SessionCreateResponse(BaseModel):
    session_id: str
    created_at: str


class SessionResetResponse(BaseModel):
    session_id: str
    turn_number: int
    reset_at: str


class TurnRequest(BaseModel):
    question: str = Field(min_length=1)


class DatasetMetadataResponse(BaseModel):
    id: str
    label: str
    description: str
    table_description: str
    business_purpose: list[str]
    data_granularity: str
    dataset_origin: list[str] = Field(default_factory=list)
    refresh_cadence: list[str] = Field(default_factory=list)
    skill_name: str | None = None


DB_PATH = DEFAULT_DB_PATH.resolve()
DIST_DIR = Path(__file__).resolve().parent / "web" / "dist"
DATASET_META_PATH = Path(__file__).resolve().parent / "subagents" / "datasets.yaml"
SKILLS_DIR = Path(__file__).resolve().parent / "skills"
DATASET_SKILL_PATHS = {
    "rx_fact": SKILLS_DIR / "rx-dataset" / "SKILL.md",
    "veeva_call_fact": SKILLS_DIR / "veeva-call-dataset" / "SKILL.md",
    "digital_engagement_fact": SKILLS_DIR / "digital-engagement-dataset" / "SKILL.md",
    "call_plan_fact": SKILLS_DIR / "call-plan-dataset" / "SKILL.md",
    "finance_fact": SKILLS_DIR / "finance-dataset" / "SKILL.md",
    "inventory_fact": SKILLS_DIR / "inventory-dataset" / "SKILL.md",
}
SESSIONS: dict[str, SessionRecord] = {}
SESSIONS_LOCK = threading.Lock()

app = FastAPI(title="Pharma Insights API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


def _build_agent() -> Any:
    return create_pharma_agent(db_path=DB_PATH)


def _format_sse(event_type: str, payload: dict[str, Any]) -> str:
    return f"event: {event_type}\ndata: {json.dumps({'type': event_type, 'timestamp': _iso_now(), 'payload': payload})}\n\n"


def _serialize_health_error(exc: Exception) -> dict[str, Any]:
    return {"status": "error", "db_path": str(DB_PATH), "message": str(exc)}


def _create_session_record() -> SessionRecord:
    session_id = new_session_id()
    created_at = _iso_now()
    return SessionRecord(
        session_id=session_id,
        agent=_build_agent(),
        turn_number=1,
        created_at=created_at,
        updated_at=created_at,
    )


def _get_session_or_404(session_id: str) -> SessionRecord:
    with SESSIONS_LOCK:
        record = SESSIONS.get(session_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Unknown session_id: {session_id}")
    return record


def _extract_skill_description(skill_text: str) -> str | None:
    frontmatter_match = re.match(r"---\n(.*?)\n---", skill_text, re.DOTALL)
    if not frontmatter_match:
        return None
    match = re.search(r"^description:\s*(.+)$", frontmatter_match.group(1), re.MULTILINE)
    if not match:
        return None
    return match.group(1).strip()


def _extract_skill_bullets(skill_text: str, heading: str) -> list[str]:
    marker = f"## {heading}"
    if marker not in skill_text:
        return []
    section = skill_text.split(marker, 1)[1]
    lines: list[str] = []
    for line in section.splitlines()[1:]:
        if line.startswith("## "):
            break
        stripped = line.strip()
        if stripped.startswith("- "):
            lines.append(stripped[2:].strip())
    return lines


def _load_dataset_metadata() -> list[DatasetMetadataResponse]:
    if not DATASET_META_PATH.exists():
        return []

    payload = yaml.safe_load(DATASET_META_PATH.read_text()) or {}
    raw_datasets = payload.get("datasets", {})
    datasets: list[DatasetMetadataResponse] = []

    for dataset_id, values in raw_datasets.items():
        table_description = str(values.get("table_description", "")).strip()
        business_purpose = [str(item).strip() for item in values.get("business_purpose", []) if str(item).strip()]
        data_granularity = str(values.get("data_granularity", "")).strip()
        skill_path = DATASET_SKILL_PATHS.get(dataset_id)
        skill_description: str | None = None
        dataset_origin: list[str] = []
        refresh_cadence: list[str] = []
        skill_name: str | None = None

        if skill_path and skill_path.exists():
            skill_text = skill_path.read_text()
            skill_description = _extract_skill_description(skill_text)
            dataset_origin = _extract_skill_bullets(skill_text, "Dataset Origin")
            refresh_cadence = _extract_skill_bullets(skill_text, "Refresh Cadence")
            skill_name = skill_path.parent.name

        datasets.append(
            DatasetMetadataResponse(
                id=dataset_id,
                label=dataset_id,
                description=skill_description or table_description,
                table_description=table_description,
                business_purpose=business_purpose,
                data_granularity=data_granularity,
                dataset_origin=dataset_origin,
                refresh_cadence=refresh_cadence,
                skill_name=skill_name,
            )
        )

    return datasets


@app.get("/api/health")
def health() -> JSONResponse:
    if not DB_PATH.exists():
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "db_path": str(DB_PATH),
                "message": "Database not found. Run the data generation scripts first.",
            },
        )
    try:
        _build_agent()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=503, content=_serialize_health_error(exc))
    return JSONResponse(
        content={
            "status": "ok",
            "db_path": str(DB_PATH),
            "frontend_built": DIST_DIR.exists(),
        }
    )


@app.get("/api/datasets", response_model=list[DatasetMetadataResponse])
def list_datasets() -> list[DatasetMetadataResponse]:
    return _load_dataset_metadata()


@app.post("/api/sessions", response_model=SessionCreateResponse)
def create_session() -> SessionCreateResponse:
    if not DB_PATH.exists():
        raise HTTPException(status_code=503, detail="Database not found. Build data/pharma_mvp.db first.")
    record = _create_session_record()
    with SESSIONS_LOCK:
        SESSIONS[record.session_id] = record
    return SessionCreateResponse(session_id=record.session_id, created_at=record.created_at)


@app.post("/api/sessions/{session_id}/reset", response_model=SessionResetResponse)
def reset_session(session_id: str) -> SessionResetResponse:
    _get_session_or_404(session_id)
    reset_at = _iso_now()
    with SESSIONS_LOCK:
        SESSIONS[session_id] = SessionRecord(
            session_id=session_id,
            agent=_build_agent(),
            turn_number=1,
            created_at=reset_at,
            updated_at=reset_at,
        )
    return SessionResetResponse(session_id=session_id, turn_number=1, reset_at=reset_at)


@app.post("/api/sessions/{session_id}/turns/stream")
def stream_turn(session_id: str, body: TurnRequest) -> StreamingResponse:
    record = _get_session_or_404(session_id)
    queue: Queue[tuple[str, dict[str, Any]]] = Queue()
    turn_number = record.turn_number

    def on_event(event) -> None:
        if event.status_bar_message:
            queue.put(("status", {"message": event.status_bar_message, "phase": event.active_status}))
        queue.put(("event", serialize_turn_event(event)))

    def on_artifact(artifact) -> None:
        queue.put(("artifact", serialize_artifact(artifact)))

    def worker() -> None:
        try:
            result = run_turn(
                agent=record.agent,
                question=body.question,
                session_id=session_id,
                turn_number=turn_number,
                visibility="standard",
                channel="local-web",
                event_callback=on_event,
                artifact_callback=on_artifact,
            )
            queue.put(
                (
                    "turn_completed",
                    {
                        **serialize_turn_result(result),
                        "turn_number": turn_number,
                    },
                )
            )
        except Exception as exc:  # noqa: BLE001
            queue.put(("turn_failed", {"message": str(exc), "turn_number": turn_number}))
        finally:
            with SESSIONS_LOCK:
                current = SESSIONS.get(session_id)
                if current is not None:
                    current.turn_number = turn_number + 1
                    current.updated_at = _iso_now()
            queue.put(("_done", {}))

    threading.Thread(target=worker, daemon=True).start()

    def event_stream():
        yield _format_sse(
            "turn_started",
            {
                "session_id": session_id,
                "turn_number": turn_number,
                "question": body.question,
            },
        )
        while True:
            try:
                event_type, payload = queue.get(timeout=0.25)
            except Empty:
                continue
            if event_type == "_done":
                break
            yield _format_sse(event_type, payload)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


if DIST_DIR.exists() and (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    if full_path.startswith("api"):
        raise HTTPException(status_code=404, detail="Not found")
    if not DIST_DIR.exists():
        return JSONResponse(
            status_code=404,
            content={
                "detail": "Frontend build not found. Run `cd web && npm install && npm run build` or use the Vite dev server.",
            },
        )

    requested = DIST_DIR / full_path
    if full_path and requested.is_file():
        return FileResponse(requested)
    index_path = DIST_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return JSONResponse(status_code=404, content={"detail": "Frontend build is incomplete."})
