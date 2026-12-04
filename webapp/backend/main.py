"""Fermentation journal API with durable SQLite and annotated image storage."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
import uuid
import asyncio
import urllib.error
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from PIL import Image, ImageDraw, ImageFont

DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
DB_PATH = DATA_DIR / "fermentation.sqlite3"
IMAGE_DIR = DATA_DIR / "measurements"
_web_package = {"version": "0.1.0"}
for _manifest in (Path(__file__).parent / "web-package.json", Path(__file__).parent.parent / "frontend" / "package.json"):
    try:
        _web_package = json.loads(_manifest.read_text(encoding="utf-8"))
        break
    except (OSError, ValueError):
        continue
APP_VERSION = _web_package.get("version", "0.1.0")
GIT_COMMIT = os.getenv("SOURCE_COMMIT", "unknown")
try:
    BUILD_DATE = (Path(__file__).parent / "build-date.txt").read_text(encoding="utf-8").strip()
except OSError:
    BUILD_DATE = "unknown"
@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrate()
    scheduler = asyncio.create_task(session_scheduler())
    try:
        yield
    finally:
        scheduler.cancel()
        await asyncio.gather(scheduler, return_exceptions=True)


app = FastAPI(title="Fermentation Journal", version=APP_VERSION, lifespan=lifespan)
HA_ENTITIES = {
    "temperature": os.getenv("HA_TEMPERATURE_ENTITY", ""),
    "humidity": os.getenv("HA_HUMIDITY_ENTITY", ""),
    "wifi": os.getenv("HA_WIFI_ENTITY", ""),
    "battery": os.getenv("HA_BATTERY_ENTITY", ""),
    "pressure": os.getenv("HA_PRESSURE_ENTITY", ""),
}


def ha_configured() -> bool:
    return bool(os.getenv("HA_URL") and os.getenv("HA_TOKEN") and os.getenv("HA_CAMERA_ENTITY"))


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def migrate() -> None:
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS measurements (
            id TEXT PRIMARY KEY, measured_at TEXT NOT NULL, temperature REAL NOT NULL,
            humidity REAL, wifi_signal REAL, wifi_ssid TEXT, battery REAL,
            pressure REAL, sensors_json TEXT NOT NULL, notes TEXT NOT NULL,
            image_original TEXT, image_annotated TEXT, created_at TEXT NOT NULL,
            session_id TEXT, session_frame TEXT, deleted_at TEXT
        )""")
        columns = {row[1] for row in db.execute("PRAGMA table_info(measurements)")}
        for name, kind in (
            ("session_id", "TEXT"),
            ("session_frame", "TEXT"),
            ("deleted_at", "TEXT"),
            ("deleted_by_session", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if name not in columns:
                db.execute(f"ALTER TABLE measurements ADD COLUMN {name} {kind}")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, status TEXT NOT NULL,
            interval_seconds INTEGER NOT NULL, measure_growth INTEGER NOT NULL,
            growth_method TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT,
            next_capture_at TEXT, last_error TEXT, deleted_at TEXT, created_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_measurements_session ON measurements(session_id, measured_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status, next_capture_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_measurements_time ON measurements(measured_at DESC)")
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (1, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (2, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (3, ?)", (datetime.now(timezone.utc).isoformat(),))


async def session_scheduler():
    """Run due captures for active sessions; Coolify restarts recover from SQLite state."""
    while True:
        if ha_configured():
            now = datetime.now(timezone.utc)
            with connect() as db:
                due = db.execute(
                    "SELECT id, interval_seconds FROM sessions WHERE status='running' AND deleted_at IS NULL AND (next_capture_at IS NULL OR next_capture_at<=?)",
                    (now.isoformat(),),
                ).fetchall()
            for session in due:
                try:
                    await capture_from_home_assistant(session["id"])
                    next_capture = (datetime.now(timezone.utc) + timedelta(seconds=session["interval_seconds"])).isoformat()
                    with connect() as db:
                        db.execute("UPDATE sessions SET next_capture_at=?,last_error=NULL WHERE id=? AND status='running'", (next_capture, session["id"]))
                except Exception as exc:
                    next_capture = (datetime.now(timezone.utc) + timedelta(seconds=session["interval_seconds"])).isoformat()
                    with connect() as db:
                        db.execute("UPDATE sessions SET next_capture_at=?,last_error=? WHERE id=? AND status='running'", (next_capture, str(exc), session["id"]))
        await asyncio.sleep(1)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": APP_VERSION, "commit": GIT_COMMIT, "build_date": BUILD_DATE,
            "home_assistant_configured": ha_configured()}


@app.get("/api/home-assistant")
def home_assistant_status():
    return {"configured": ha_configured(), "entities": {key: value for key, value in HA_ENTITIES.items() if value}}


def ha_request(
    path: str,
    accept: str = "application/json",
    method: str = "GET",
    json_body: dict | None = None,
) -> tuple[bytes, str]:
    base = os.getenv("HA_URL", "").rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise HTTPException(503, "Configureu HA_URL amb l’adreça de Home Assistant")
    token = os.getenv("HA_TOKEN", "")
    if not token:
        raise HTTPException(503, "Configureu HA_TOKEN a Coolify")
    url = f"{base}{path}"
    headers = {"Authorization": f"Bearer {token}", "Accept": accept}
    body = None
    if json_body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(json_body).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read(16 * 1024 * 1024 + 1), response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        raise HTTPException(502, f"Home Assistant ha respost amb HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise HTTPException(502, "No s’ha pogut connectar amb Home Assistant") from exc


@app.post("/api/home-assistant/capture", status_code=201)
async def capture_from_home_assistant(session_id: str | None = None):
    if not ha_configured():
        raise HTTPException(503, "Configureu HA_URL, HA_TOKEN i HA_CAMERA_ENTITY a Coolify")

    def fetch_capture():
        camera = os.getenv("HA_CAMERA_ENTITY", "")
        trigger_service = os.getenv("HA_CAMERA_TRIGGER_SERVICE", "").strip()
        if trigger_service:
            parts = trigger_service.split(".")
            if len(parts) != 2 or not all(part.replace("_", "").isalnum() for part in parts):
                raise HTTPException(503, "HA_CAMERA_TRIGGER_SERVICE ha de tenir el format domini.servei")
            domain, service = parts
            ha_request(
                f"/api/services/{urllib.parse.quote(domain, safe='')}/{urllib.parse.quote(service, safe='')}",
                "application/json",
                method="POST",
                json_body={"entity_id": camera},
            )
        image_bytes, content_type = ha_request(
            f"/api/camera_proxy/{urllib.parse.quote(camera, safe='')}", "image/*"
        )
        if len(image_bytes) > 15 * 1024 * 1024:
            raise HTTPException(413, "La imatge de Home Assistant supera els 15 MB")
        states, _ = ha_request("/api/states")
        try:
            state_rows = json.loads(states)
        except json.JSONDecodeError as exc:
            raise HTTPException(502, "Home Assistant ha retornat estats invàlids") from exc
        by_entity = {row.get("entity_id"): row for row in state_rows if isinstance(row, dict)}
        values: dict[str, float | None] = {}
        sampled: dict[str, object] = {}
        wifi_ssid = ""
        for key, entity_id in HA_ENTITIES.items():
            if not entity_id or entity_id not in by_entity:
                values[key] = None
                continue
            row = by_entity[entity_id]
            state = row.get("state", "")
            attrs = row.get("attributes", {})
            if key == "wifi" and isinstance(attrs, dict):
                wifi_ssid = str(attrs.get("ssid", attrs.get("network_name", "")))
            try:
                values[key] = float(state)
            except (TypeError, ValueError):
                values[key] = None
            sampled[entity_id] = {"state": state, "attributes": attrs, "last_changed": row.get("last_changed"), "last_updated": row.get("last_updated")}
        temperature = values.get("temperature")
        temperature_entity = HA_ENTITIES.get("temperature", "")
        temperature_sample = sampled.get(temperature_entity, {})
        temperature_attributes = temperature_sample.get("attributes", {}) if isinstance(temperature_sample, dict) else {}
        temperature_unit = temperature_attributes.get("unit_of_measurement", "") if isinstance(temperature_attributes, dict) else ""
        if temperature is not None and temperature_unit.strip().lower() in {"°f", "f", "fahrenheit"}:
            temperature = (temperature - 32) * 5 / 9
            values["temperature"] = temperature
        if temperature is None:
            raise HTTPException(422, "La temperatura configurada no té una lectura numèrica")
        from io import BytesIO
        from starlette.datastructures import UploadFile as StarletteUploadFile
        image = StarletteUploadFile(filename=f"{camera}.jpg", file=BytesIO(image_bytes), headers={"content-type": content_type})
        return temperature, values, sampled, wifi_ssid, image

    temperature, values, sampled, wifi_ssid, image = await asyncio.to_thread(fetch_capture)
    data = {
        "temperature": str(temperature),
        "humidity": "" if values.get("humidity") is None else str(values["humidity"]),
        "wifi_signal": "" if values.get("wifi") is None else str(values["wifi"]),
        "battery": "" if values.get("battery") is None else str(values["battery"]),
        "pressure": "" if values.get("pressure") is None else str(values["pressure"]),
        "wifi_ssid": wifi_ssid, "measured_at": datetime.now(timezone.utc).isoformat(),
        "notes": "Captura automàtica de Home Assistant", "sensors_json": json.dumps(sampled),
    }
    # Delegate to the same validation, original-image storage and temperature-overlay path as manual entries.
    return await create_measurement(
        temperature, values.get("humidity"), values.get("wifi"), wifi_ssid, values.get("battery"),
        values.get("pressure"), data["measured_at"], data["notes"], data["sensors_json"], image, session_id,
    )


@app.get("/api/measurements")
def list_measurements(session_id: str | None = None, include_deleted: bool = False):
    with connect() as db:
        query = "SELECT * FROM measurements WHERE 1=1"
        params = []
        if not include_deleted:
            query += " AND deleted_at IS NULL"
        if session_id:
            query += " AND session_id=?"
            params.append(session_id)
        rows = db.execute(query + " ORDER BY measured_at DESC", params).fetchall()
    return [serialize(row) for row in rows]


def serialize(row):
    result = dict(row)
    result["sensors"] = json.loads(result.pop("sensors_json"))
    return result


class SessionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    interval_seconds: int = Field(default=300, ge=10, le=86400)
    measure_growth: bool = True
    growth_method: str = "all"


class SessionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    interval_seconds: int | None = Field(default=None, ge=10, le=86400)
    measure_growth: bool | None = None
    growth_method: str | None = None


def session_summary(row):
    item = dict(row)
    visibility = "" if item["deleted_at"] else " AND deleted_at IS NULL"
    with connect() as db:
        item["measurement_count"] = db.execute(
            f"SELECT COUNT(*) FROM measurements WHERE session_id=?{visibility}", (item["id"],)
        ).fetchone()[0]
        latest = db.execute(
            f"SELECT id, measured_at, temperature, humidity, wifi_signal, battery, image_annotated FROM measurements WHERE session_id=?{visibility} ORDER BY measured_at DESC LIMIT 1",
            (item["id"],),
        ).fetchone()
    item["latest_measurement"] = dict(latest) if latest else None
    item["measure_growth"] = bool(item["measure_growth"])
    item["video_available"] = (DATA_DIR / "sessions" / item["id"] / "timelapse.mp4").is_file()
    return item


@app.get("/api/sessions")
def list_sessions(include_deleted: bool = False):
    with connect() as db:
        query = "SELECT * FROM sessions"
        if not include_deleted:
            query += " WHERE deleted_at IS NULL"
        rows = db.execute(query + " ORDER BY started_at DESC").fetchall()
    return [session_summary(row) for row in rows]


@app.post("/api/sessions", status_code=201)
async def create_session(body: SessionCreate):
    if not body.name.strip():
        raise HTTPException(422, "El nom de la sessió no pot estar buit")
    if body.growth_method not in {"all", "brightness_threshold", "brightness_edge", "bright_pixels"}:
        raise HTTPException(422, "Unknown growth method")
    session_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    with connect() as db:
        running = db.execute("SELECT id FROM sessions WHERE status='running' AND deleted_at IS NULL LIMIT 1").fetchone()
        if running:
            raise HTTPException(409, "Finish or pause the running session before starting another")
        db.execute(
            "INSERT INTO sessions (id,name,status,interval_seconds,measure_growth,growth_method,started_at,ended_at,next_capture_at,last_error,deleted_at,created_at) VALUES (?,?, 'running', ?, ?, ?, ?, NULL, ?, NULL, NULL, ?)",
            (session_id, body.name.strip(), body.interval_seconds, int(body.measure_growth), body.growth_method, now.isoformat(), now.isoformat() if ha_configured() else None, now.isoformat()),
        )
    if ha_configured():
        try:
            await capture_from_home_assistant(session_id)
            next_at = (datetime.now(timezone.utc) + timedelta(seconds=body.interval_seconds)).isoformat()
            with connect() as db:
                db.execute("UPDATE sessions SET next_capture_at=? WHERE id=?", (next_at, session_id))
        except Exception as exc:
            next_at = (datetime.now(timezone.utc) + timedelta(seconds=body.interval_seconds)).isoformat()
            with connect() as db:
                db.execute("UPDATE sessions SET next_capture_at=?,last_error=? WHERE id=?", (next_at, str(exc), session_id))
    with connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.patch("/api/sessions/{session_id}")
def update_session(session_id: str, body: SessionUpdate):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No session fields supplied")
    if "growth_method" in changes and changes["growth_method"] not in {"all", "brightness_threshold", "brightness_edge", "bright_pixels"}:
        raise HTTPException(422, "Unknown growth method")
    with connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Session not found")
        fields = dict(changes)
        if "name" in fields:
            fields["name"] = fields["name"].strip()
            if not fields["name"]:
                raise HTTPException(422, "El nom de la sessió no pot estar buit")
        if "measure_growth" in fields:
            fields["measure_growth"] = int(fields["measure_growth"])
        if "interval_seconds" in fields and row["status"] == "running":
            fields["next_capture_at"] = (datetime.now(timezone.utc) + timedelta(seconds=fields["interval_seconds"])).isoformat()
        clause = ",".join(f"{key}=?" for key in fields)
        db.execute(f"UPDATE sessions SET {clause} WHERE id=?", (*fields.values(), session_id))
        updated = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(updated)


@app.post("/api/sessions/{session_id}/pause")
def pause_session(session_id: str):
    with connect() as db:
        changed = db.execute("UPDATE sessions SET status='paused',next_capture_at=NULL WHERE id=? AND status='running' AND deleted_at IS NULL", (session_id,)).rowcount
        if not changed and db.execute("SELECT 1 FROM sessions WHERE id=? AND status='paused' AND deleted_at IS NULL", (session_id,)).fetchone() is None:
            raise HTTPException(404, "Running session not found")
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.post("/api/sessions/{session_id}/resume")
def resume_session(session_id: str):
    with connect() as db:
        row = db.execute("SELECT interval_seconds FROM sessions WHERE id=? AND status='paused' AND deleted_at IS NULL", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Paused session not found")
        next_at = (datetime.now(timezone.utc) + timedelta(seconds=row["interval_seconds"])).isoformat()
        db.execute("UPDATE sessions SET status='running',next_capture_at=? WHERE id=?", (next_at, session_id))
        updated = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(updated)


@app.post("/api/sessions/{session_id}/finish")
def finish_session(session_id: str):
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        changed = db.execute("UPDATE sessions SET status='finished',ended_at=?,next_capture_at=NULL WHERE id=? AND status IN ('running','paused') AND deleted_at IS NULL", (now, session_id)).rowcount
        if not changed:
            raise HTTPException(404, "Active session not found")
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.post("/api/sessions/{session_id}/capture")
async def capture_session(session_id: str):
    with connect() as db:
        row = db.execute("SELECT interval_seconds,status FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Session not found")
    measurement = await capture_from_home_assistant(session_id)
    if row["status"] == "running":
        next_at = (datetime.now(timezone.utc) + timedelta(seconds=row["interval_seconds"])).isoformat()
        with connect() as db:
            db.execute("UPDATE sessions SET next_capture_at=?,last_error=NULL WHERE id=?", (next_at, session_id))
    return measurement


@app.delete("/api/sessions/{session_id}")
def soft_delete_session(session_id: str):
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        changed = db.execute("UPDATE sessions SET deleted_at=?,status='deleted',next_capture_at=NULL WHERE id=? AND deleted_at IS NULL", (now, session_id)).rowcount
        if not changed:
            raise HTTPException(404, "Session not found")
        db.execute(
            "UPDATE measurements SET deleted_at=?,deleted_by_session=1 WHERE session_id=? AND deleted_at IS NULL",
            (now, session_id),
        )
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.post("/api/sessions/{session_id}/restore")
def restore_session(session_id: str):
    with connect() as db:
        changed = db.execute("UPDATE sessions SET deleted_at=NULL,status='paused',last_error=NULL WHERE id=? AND deleted_at IS NOT NULL", (session_id,)).rowcount
        if not changed:
            raise HTTPException(404, "Deleted session not found")
        db.execute(
            "UPDATE measurements SET deleted_at=NULL,deleted_by_session=0 WHERE session_id=? AND deleted_by_session=1",
            (session_id,),
        )
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.delete("/api/measurements/{measurement_id}")
def soft_delete_measurement(measurement_id: str):
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        changed = db.execute("UPDATE measurements SET deleted_at=? WHERE id=? AND deleted_at IS NULL", (now, measurement_id)).rowcount
        if not changed:
            raise HTTPException(404, "Measurement not found")
        row = db.execute("SELECT * FROM measurements WHERE id=?", (measurement_id,)).fetchone()
    return serialize(row)


@app.post("/api/measurements/{measurement_id}/restore")
def restore_measurement(measurement_id: str):
    with connect() as db:
        changed = db.execute("UPDATE measurements SET deleted_at=NULL WHERE id=? AND deleted_at IS NOT NULL", (measurement_id,)).rowcount
        if not changed:
            raise HTTPException(404, "Deleted measurement not found")
        row = db.execute("SELECT * FROM measurements WHERE id=?", (measurement_id,)).fetchone()
    return serialize(row)


def _session_frames(session_id: str):
    with connect() as db:
        rows = db.execute(
            "SELECT id,measured_at,temperature,session_frame FROM measurements WHERE session_id=? AND deleted_at IS NULL AND session_frame IS NOT NULL ORDER BY measured_at,id",
            (session_id,),
        ).fetchall()
        session = db.execute("SELECT started_at FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
    if session is None:
        raise HTTPException(404, "Session not found")
    started = datetime.fromisoformat(session["started_at"].replace("Z", "+00:00"))
    return [
        {
            "id": int(row["session_frame"].split("_", 1)[0]),
            "measurement_id": row["id"],
            "file": row["session_frame"],
            "time": row["measured_at"],
            "elapsed_seconds": max(0, (datetime.fromisoformat(row["measured_at"].replace("Z", "+00:00")) - started).total_seconds()),
            "temperature": row["temperature"],
        }
        for row in rows
    ]


@app.get("/api/sessions/{session_id}/analysis")
def get_growth_analysis(session_id: str, version: str | None = None):
    import growth

    versions = growth.list_versions(DATA_DIR, "web", session_id)
    selected = next((item for item in versions if item.get("analysis_version") == version), None)
    if selected is None:
        completed = [item for item in versions if item.get("status") == "complete"]
        selected = completed[-1] if completed else (versions[-1] if versions else None)
    return {
        "analysis_version": growth.ANALYSIS_VERSION,
        "selected_version": selected.get("analysis_version") if selected else None,
        "versions": [{key: value for key, value in item.items() if key != "frames"} for item in versions],
        "analysis": selected,
    }


@app.post("/api/sessions/{session_id}/analysis")
async def process_growth_analysis(session_id: str):
    import growth

    frames = _session_frames(session_id)
    session_root = DATA_DIR / "sessions" / session_id
    await asyncio.to_thread(growth.prepare_result, DATA_DIR, "web", session_id, growth.ANALYSIS_VERSION, len(frames))
    if not frames:
        result = await asyncio.to_thread(growth.initialize_empty, DATA_DIR, "web", session_id, growth.ANALYSIS_VERSION)
        return {"status": "complete", "analysis": result}
    latest = None
    for frame in frames:
        latest = await asyncio.to_thread(
            growth.process_frame,
            session_root,
            DATA_DIR,
            "web",
            session_id,
            frame,
            0,
            growth.ANALYSIS_VERSION,
            len(frames),
        )
    return {"status": "complete", "analysis": latest["result"] if latest else None}


@app.post("/api/sessions/{session_id}/video")
async def generate_session_video(session_id: str, fps: int = 10):
    if not 1 <= fps <= 30:
        raise HTTPException(422, "Els FPS han d’estar entre 1 i 30")
    frames = _session_frames(session_id)
    if not frames:
        raise HTTPException(422, "Afegeix fotografies a la sessió abans de generar el vídeo")
    import video

    try:
        path = await asyncio.to_thread(video.generate, DATA_DIR / "sessions" / session_id, frames, fps)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(500, str(exc)) from exc
    return {"status": "complete", "filename": path.name, "frames": len(frames), "fps": fps}


@app.get("/api/sessions/{session_id}/video")
def get_session_video(session_id: str):
    with connect() as db:
        exists = db.execute("SELECT 1 FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
    if exists is None:
        raise HTTPException(404, "Session not found")
    path = DATA_DIR / "sessions" / session_id / "timelapse.mp4"
    if not path.is_file():
        raise HTTPException(404, "Encara no s’ha generat el vídeo")
    return FileResponse(path, media_type="video/mp4", filename=f"fermentacio-{session_id[:8]}.mp4")


@app.get("/api/analysis-images/{session_id}/{version}/{filename}")
def get_growth_annotation(session_id: str, version: str, filename: str):
    import growth

    match = re.fullmatch(r"\d{6}_(brightness_threshold|brightness_edge|bright_pixels)\.jpg", filename)
    if not match:
        raise HTTPException(404, "Analysis annotation not found")
    folder = growth._version_folder(DATA_DIR, "web", session_id, version)
    path = (folder / "annotated" / match.group(1) / filename).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise HTTPException(404, "Analysis annotation not found")
    return FileResponse(path, media_type="image/jpeg")


@app.post("/api/measurements", status_code=201)
async def create_measurement(
    temperature: Annotated[float, Form()], humidity: Annotated[float | None, Form()] = None,
    wifi_signal: Annotated[float | None, Form()] = None, wifi_ssid: Annotated[str, Form()] = "",
    battery: Annotated[float | None, Form()] = None, pressure: Annotated[float | None, Form()] = None,
    measured_at: Annotated[str, Form()] = "", notes: Annotated[str, Form()] = "",
    sensors_json: Annotated[str, Form()] = "{}", image: Annotated[UploadFile | None, File()] = None,
    session_id: Annotated[str | None, Form()] = None,
):
    try:
        extra = json.loads(sensors_json)
        if not isinstance(extra, dict):
            raise ValueError
    except ValueError as exc:
        raise HTTPException(422, "sensors_json must be a JSON object") from exc
    measured = measured_at or datetime.now(timezone.utc).isoformat()
    try:
        datetime.fromisoformat(measured.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(422, "Invalid measured_at timestamp") from exc
    record_id = uuid.uuid4().hex
    original_name = annotated_name = session_frame = None
    if image and image.filename:
        payload = await image.read()
        if len(payload) > 15 * 1024 * 1024:
            raise HTTPException(413, "Image exceeds 15 MB")
        try:
            from io import BytesIO
            with Image.open(BytesIO(payload)) as source:
                source.load()
                image_format = source.format or "JPEG"
                image_width, image_height = source.size
                image_exif = {}
                for tag, value in source.getexif().items():
                    try:
                        from PIL.ExifTags import TAGS
                        key = TAGS.get(tag, str(tag))
                        if isinstance(value, bytes):
                            value = value.decode("utf-8", errors="replace")
                        elif not isinstance(value, (str, int, float, bool, list, tuple)):
                            value = str(value)
                        image_exif[key] = value
                    except (TypeError, ValueError):
                        continue
                original = source.convert("RGB")
        except Exception as exc:
            raise HTTPException(422, "Uploaded file is not a supported image") from exc
        IMAGE_DIR.mkdir(parents=True, exist_ok=True)
        extension = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif", "TIFF": ".tiff"}.get(image_format.upper(), ".img")
        original_name, annotated_name = f"{record_id}{extension}", f"{record_id}-annotated.jpg"
        (IMAGE_DIR / original_name).write_bytes(payload)
        if session_id:
            with connect() as db:
                session = db.execute("SELECT id FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
                if session is None:
                    raise HTTPException(404, "Session not found")
                frame_number = db.execute("SELECT COUNT(*) FROM measurements WHERE session_id=?", (session_id,)).fetchone()[0] + 1
            measured_dt = datetime.fromisoformat(measured.replace("Z", "+00:00")).astimezone(timezone.utc)
            session_frame = f"{frame_number:06d}_{measured_dt.strftime('%Y%m%d_%H%M%S')}.jpg"
            frame_dir = DATA_DIR / "sessions" / session_id / "captures"
            frame_dir.mkdir(parents=True, exist_ok=True)
            original.save(frame_dir / session_frame, "JPEG", quality=94)
        extra["_image"] = {
            "filename": image.filename,
            "content_type": image.content_type,
            "size_bytes": len(payload),
            "format": image_format,
            "width": image_width,
            "height": image_height,
            "exif": image_exif,
        }
        annotated = original.copy()
        draw = ImageDraw.Draw(annotated, "RGBA")
        label = f"{temperature:.1f} °C"
        font = ImageFont.load_default(size=max(18, annotated.width // 28))
        bounds = draw.textbbox((0, 0), label, font=font, stroke_width=1)
        padding = max(12, annotated.width // 70)
        draw.rounded_rectangle((padding, padding, bounds[2] + padding * 3, bounds[3] + padding * 3), radius=padding, fill=(0, 0, 0, 175))
        draw.text((padding * 2, padding * 2), label, fill="white", font=font, stroke_width=1, stroke_fill="black")
        annotated.save(IMAGE_DIR / annotated_name, "JPEG", quality=92)
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute("""INSERT INTO measurements (
            id, measured_at, temperature, humidity, wifi_signal, wifi_ssid, battery, pressure,
            sensors_json, notes, image_original, image_annotated, created_at, session_id, session_frame, deleted_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)""",
            (record_id, measured, temperature, humidity, wifi_signal, wifi_ssid, battery, pressure,
             json.dumps(extra, ensure_ascii=False), notes, original_name, annotated_name, now, session_id, session_frame))
        row = db.execute("SELECT * FROM measurements WHERE id=?", (record_id,)).fetchone()
    if session_id and session_frame:
        with connect() as db:
            session = db.execute(
                "SELECT started_at,measure_growth FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)
            ).fetchone()
        if session and session["measure_growth"]:
            try:
                import growth

                started = datetime.fromisoformat(session["started_at"].replace("Z", "+00:00"))
                frame_time = datetime.fromisoformat(measured.replace("Z", "+00:00"))
                frame = {
                    "id": int(session_frame.split("_", 1)[0]),
                    "file": session_frame,
                    "time": measured,
                    "elapsed_seconds": max(0, (frame_time - started).total_seconds()),
                }
                frames = _session_frames(session_id)
                await asyncio.to_thread(
                    growth.prepare_result, DATA_DIR, "web", session_id, growth.ANALYSIS_VERSION, len(frames)
                )
                await asyncio.to_thread(
                    growth.process_frame,
                    DATA_DIR / "sessions" / session_id,
                    DATA_DIR,
                    "web",
                    session_id,
                    frame,
                    0,
                    growth.ANALYSIS_VERSION,
                    len(frames),
                )
            except Exception as exc:
                with connect() as db:
                    db.execute("UPDATE sessions SET last_error=? WHERE id=?", (f"Growth analysis: {exc}", session_id))
    return serialize(row)


@app.get("/api/images/{filename}")
def get_image(filename: str):
    if "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(404)
    path = IMAGE_DIR / filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


@app.get("/assets/{filename:path}")
def get_asset(filename: str):
    if ".." in Path(filename).parts or filename.startswith("/"):
        raise HTTPException(404)
    root = Path(__file__).parent / "static" / "assets"
    path = root / filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


@app.get("/{path:path}", response_class=HTMLResponse)
def frontend(path: str):
    page = Path(__file__).parent / "static" / "index.html"
    if not page.exists():
        raise HTTPException(503, "Frontend build is missing")
    return HTMLResponse(page.read_text(encoding="utf-8"))
