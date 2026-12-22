"""Fermentation journal API with durable SQLite and annotated image storage."""
from __future__ import annotations

import asyncio
import base64
import json
import math
import mimetypes
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from blink_client import BlinkConnectionError, BlinkRateLimitError, BlinkService
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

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

blink_service = BlinkService(DATA_DIR)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrate()
    await blink_service.start()
    scheduler = asyncio.create_task(session_scheduler())
    try:
        yield
    finally:
        scheduler.cancel()
        await asyncio.gather(scheduler, return_exceptions=True)
        await blink_service.close()


app = FastAPI(title="Fermentation Journal", version=APP_VERSION, lifespan=lifespan)


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def _resolve_session_id(session_ref: str, include_deleted: bool = False) -> str:
    """Accept either a permanent UUID or the user-facing four-character session code."""
    normalized_code = session_ref.strip().lstrip("#").upper()
    with connect() as db:
        row = db.execute(
            "SELECT id,deleted_at FROM sessions WHERE id=? OR upper(session_code)=?",
            (session_ref, normalized_code),
        ).fetchone()
    if row is None or (row["deleted_at"] is not None and not include_deleted):
        raise HTTPException(404, "Session not found")
    return row["id"]


SESSION_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ123456789"


def _new_session_code(db: sqlite3.Connection) -> str:
    """Return an unused four-character code, including soft-deleted sessions."""
    while True:
        code = "".join(secrets.choice(SESSION_CODE_ALPHABET) for _ in range(4))
        used_by_session = db.execute("SELECT 1 FROM sessions WHERE session_code=?", (code,)).fetchone()
        used_by_elaboration = db.execute("SELECT 1 FROM elaborations WHERE elaboration_code=?", (code,)).fetchone()
        if used_by_session is None and used_by_elaboration is None:
            return code


def _new_elaboration_code(db: sqlite3.Connection) -> str:
    """Return an unused, readable four-character elaboration code."""
    while True:
        code = "".join(secrets.choice(SESSION_CODE_ALPHABET) for _ in range(4))
        used_by_elaboration = db.execute("SELECT 1 FROM elaborations WHERE elaboration_code=?", (code,)).fetchone()
        used_by_session = db.execute("SELECT 1 FROM sessions WHERE session_code=?", (code,)).fetchone()
        if used_by_elaboration is None and used_by_session is None:
            return code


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
            ("rotation_degrees", "INTEGER"),
            ("image_updated_at", "TEXT"),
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
        db.execute("""CREATE TABLE IF NOT EXISTS elaborations (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, elaboration_code TEXT,
            description TEXT NOT NULL DEFAULT ''
        )""")
        elaboration_columns = {row[1] for row in db.execute("PRAGMA table_info(elaborations)")}
        if "elaboration_code" not in elaboration_columns:
            db.execute("ALTER TABLE elaborations ADD COLUMN elaboration_code TEXT")
        if "description" not in elaboration_columns:
            db.execute("ALTER TABLE elaborations ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        db.execute("""CREATE TABLE IF NOT EXISTS elaboration_sessions (
            elaboration_id TEXT NOT NULL REFERENCES elaborations(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            added_at TEXT NOT NULL,
            PRIMARY KEY (elaboration_id, session_id)
        )""")
        # A session belongs to one elaboration. When upgrading older data that
        # allowed duplicates, keep the membership in the newest-created group.
        db.execute("""DELETE FROM elaboration_sessions
            WHERE rowid NOT IN (
                SELECT membership.rowid
                FROM elaboration_sessions AS membership
                JOIN elaborations AS current_group ON current_group.id=membership.elaboration_id
                WHERE NOT EXISTS (
                    SELECT 1 FROM elaboration_sessions AS newer_membership
                    JOIN elaborations AS newer_group ON newer_group.id=newer_membership.elaboration_id
                    WHERE newer_membership.session_id=membership.session_id
                      AND (newer_group.created_at>current_group.created_at
                           OR (newer_group.created_at=current_group.created_at AND newer_group.id>current_group.id))
                )
            )""")
        db.execute("DROP INDEX IF EXISTS idx_elaboration_sessions_session")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_elaboration_sessions_session ON elaboration_sessions(session_id)")
        session_columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
        if "rotation_degrees" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN rotation_degrees INTEGER NOT NULL DEFAULT 0")
        if "camera_name" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN camera_name TEXT")
        if "growth_box_json" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN growth_box_json TEXT")
        if "growth_surface_y" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN growth_surface_y REAL")
        if "frame_crop_json" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN frame_crop_json TEXT")
        if "session_code" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN session_code TEXT")
        if "description" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        for row in db.execute("SELECT id FROM sessions WHERE session_code IS NULL OR session_code=''").fetchall():
            db.execute("UPDATE sessions SET session_code=? WHERE id=?", (_new_session_code(db), row["id"]))
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_code ON sessions(session_code)")
        for row in db.execute("SELECT id FROM elaborations WHERE elaboration_code IS NULL OR elaboration_code='' ").fetchall():
            db.execute("UPDATE elaborations SET elaboration_code=? WHERE id=?", (_new_elaboration_code(db), row["id"]))
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_elaborations_code ON elaborations(elaboration_code)")
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS elaborations_code_required
            BEFORE INSERT ON elaborations
            WHEN NEW.elaboration_code IS NULL OR length(NEW.elaboration_code) != 4
                 OR NEW.elaboration_code GLOB '*[^{SESSION_CODE_ALPHABET}]*'
            BEGIN SELECT RAISE(ABORT, 'Invalid elaboration code'); END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS elaborations_code_immutable
            BEFORE UPDATE OF elaboration_code ON elaborations
            WHEN NEW.elaboration_code != OLD.elaboration_code
            BEGIN SELECT RAISE(ABORT, 'Elaboration code cannot be changed'); END""")
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS sessions_code_required
            BEFORE INSERT ON sessions
            WHEN NEW.session_code IS NULL OR length(NEW.session_code) != 4
                 OR NEW.session_code GLOB '*[^{SESSION_CODE_ALPHABET}]*'
            BEGIN SELECT RAISE(ABORT, 'Invalid session code'); END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS sessions_code_immutable
            BEFORE UPDATE OF session_code ON sessions
            WHEN NEW.session_code != OLD.session_code
            BEGIN SELECT RAISE(ABORT, 'Session code cannot be changed'); END""")
        db.execute("UPDATE sessions SET measure_growth=1 WHERE measure_growth=0")
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (1, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (2, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (3, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (4, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (5, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (6, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (7, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (8, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (9, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (10, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (11, ?)", (datetime.now(timezone.utc).isoformat(),))
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (12, ?)", (datetime.now(timezone.utc).isoformat(),))
    import mcp_auth

    mcp_auth.DATA_DIR = DATA_DIR
    mcp_auth.DB_PATH = DB_PATH
    mcp_auth.migrate()


async def session_scheduler():
    """Run due captures for active sessions; Coolify restarts recover from SQLite state."""
    while True:
        if blink_service.status()["connected"]:
            now = datetime.now(timezone.utc)
            with connect() as db:
                due = db.execute(
                    "SELECT id, interval_seconds,camera_name FROM sessions WHERE status='running' AND deleted_at IS NULL AND (next_capture_at IS NULL OR next_capture_at<=?) ORDER BY COALESCE(next_capture_at,started_at),started_at",
                    (now.isoformat(),),
                ).fetchall()
            for session in due:
                try:
                    await capture_from_blink(session["id"])
                    next_capture = (datetime.now(timezone.utc) + timedelta(seconds=session["interval_seconds"])).isoformat()
                    with connect() as db:
                        db.execute("UPDATE sessions SET next_capture_at=?,last_error=NULL WHERE id=? AND status='running'", (next_capture, session["id"]))
                except Exception as exc:
                    retry_seconds = _capture_retry_seconds(exc, session["interval_seconds"])
                    next_capture = (datetime.now(timezone.utc) + timedelta(seconds=retry_seconds)).isoformat()
                    with connect() as db:
                        db.execute("UPDATE sessions SET next_capture_at=?,last_error=? WHERE id=? AND status='running'", (next_capture, str(exc), session["id"]))
        await asyncio.sleep(1)


def _capture_retry_seconds(error: Exception, interval_seconds: int) -> int:
    if isinstance(error, BlinkRateLimitError):
        return error.retry_after
    if isinstance(error, HTTPException) and error.status_code == 429:
        try:
            return max(1, int((error.headers or {}).get("Retry-After", 1)))
        except ValueError:
            pass
    return max(blink_service.MIN_SNAPSHOT_INTERVAL, min(interval_seconds, 300))


@app.get("/api/health")
def health():
    return {"status": "ok", "version": APP_VERSION, "commit": GIT_COMMIT, "build_date": BUILD_DATE,
            "blink_connected": blink_service.status()["connected"]}


class BlinkLogin(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=512)


class BlinkTwoFactorCode(BaseModel):
    code: str = Field(default="", max_length=32)


class BlinkCameraSelection(BaseModel):
    name: str = Field(min_length=1, max_length=255)


@app.post("/api/blink/preview", response_class=Response)
async def blink_preview():
    try:
        capture = await blink_service.capture()
    except BlinkConnectionError as exc:
        raise HTTPException(503, str(exc)) from exc
    return Response(content=capture["image"], media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/blink/status")
def blink_status():
    return blink_service.status()


@app.post("/api/blink/refresh")
async def blink_refresh_cameras():
    try:
        return await blink_service.refresh_cameras()
    except BlinkConnectionError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/blink/login")
async def blink_login(body: BlinkLogin):
    try:
        return await blink_service.login(body.username, body.password)
    except BlinkConnectionError as exc:
        raise HTTPException(401, str(exc)) from exc


@app.post("/api/blink/2fa")
async def blink_two_factor(body: BlinkTwoFactorCode):
    try:
        return await blink_service.verify_2fa(body.code)
    except BlinkConnectionError as exc:
        raise HTTPException(401, str(exc)) from exc


@app.put("/api/blink/camera")
def blink_camera(body: BlinkCameraSelection):
    try:
        return blink_service.select_camera(body.name)
    except BlinkConnectionError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.delete("/api/blink/connection")
async def blink_disconnect():
    return await blink_service.disconnect()


@app.post("/api/blink/capture", status_code=201)
async def capture_from_blink(session_id: str | None = None):
    camera_name = None
    if session_id:
        session_id = _resolve_session_id(session_id)
        with connect() as db:
            session = db.execute(
                "SELECT camera_name FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)
            ).fetchone()
        if session is None:
            raise HTTPException(404, "Session not found")
        camera_name = session["camera_name"]
    try:
        capture = await blink_service.capture(camera_name=camera_name)
    except BlinkRateLimitError as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)}) from exc
    except BlinkConnectionError as exc:
        raise HTTPException(503, str(exc)) from exc
    from io import BytesIO

    from starlette.datastructures import UploadFile as StarletteUploadFile

    image = StarletteUploadFile(
        filename=capture["filename"],
        file=BytesIO(capture["image"]),
        headers={"content-type": "image/jpeg"},
    )
    measured = datetime.now(timezone.utc).isoformat()
    sensors = {f"blink.{key}": value for key, value in capture["sensors"].items()}
    return await create_measurement(
        capture["temperature"], None, capture["wifi_signal"], "", capture["battery"], None,
        measured, "Captura directa de Blink", json.dumps(sensors, ensure_ascii=False), image, session_id,
    )


@app.get("/api/measurements")
def list_measurements(session_id: str | None = None, include_deleted: bool = False):
    if session_id:
        try:
            session_id = _resolve_session_id(session_id, include_deleted=include_deleted)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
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
    result["image_original_size_bytes"] = _image_size(IMAGE_DIR, result.get("image_original"))
    result["image_annotated_size_bytes"] = _image_size(IMAGE_DIR, result.get("image_annotated"))
    result["session_frame_size_bytes"] = None
    if result.get("session_id") and result.get("session_frame"):
        result["session_frame_size_bytes"] = _image_size(
            DATA_DIR / "sessions" / result["session_id"] / "captures", result["session_frame"]
        )
    return result


@app.get("/api/measurements/{measurement_id}")
def get_measurement(measurement_id: str):
    with connect() as db:
        row = db.execute("SELECT * FROM measurements WHERE id=?", (measurement_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Measurement not found")
    return serialize(row)


def _image_size(folder: Path, filename: str | None) -> int | None:
    if not filename or Path(filename).name != filename:
        return None
    try:
        path = folder / filename
        return path.stat().st_size if path.is_file() else None
    except OSError:
        return None


class SessionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=20000)
    interval_seconds: int = Field(default=300, ge=60, le=86400)
    rotation_degrees: int = Field(default=0, ge=0, le=270)
    camera_name: str | None = Field(default=None, max_length=255)
    measure_growth: bool = True
    growth_method: str = "all"


class SessionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=20000)
    interval_seconds: int | None = Field(default=None, ge=60, le=86400)
    rotation_degrees: int | None = Field(default=None, ge=0, le=270)
    camera_name: str | None = Field(default=None, max_length=255)
    measure_growth: bool | None = None
    growth_method: str | None = None


class SessionFrameCropUpdate(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)


class ElaborationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100, description="Required display name for the elaboration")
    description: str = Field(default="", max_length=20000, description="Optional Markdown notes")
    session_ids: list[str] = Field(default_factory=list, max_length=200, description="Optional session UUIDs or four-character codes to associate; each session may belong to one elaboration")


class ElaborationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100, description="Optional replacement name")
    description: str | None = Field(default=None, max_length=20000, description="Optional replacement Markdown notes")
    session_ids: list[str] | None = Field(default=None, max_length=200, description="Optional full replacement membership. Use an empty list to detach all sessions; values may be session UUIDs or four-character codes.")


class ElaborationSessionMove(BaseModel):
    session_ids: list[str] = Field(min_length=1, max_length=200, description="Session UUIDs or four-character session codes to move into this elaboration")


def elaboration_summary(row: sqlite3.Row, db: sqlite3.Connection) -> dict:
    sessions = db.execute(
        "SELECT sessions.* FROM sessions JOIN elaboration_sessions ON elaboration_sessions.session_id=sessions.id "
        "WHERE elaboration_sessions.elaboration_id=? AND sessions.deleted_at IS NULL ORDER BY sessions.started_at DESC",
        (row["id"],),
    ).fetchall()
    serialized_sessions = [session_summary(session) for session in sessions]
    for session in serialized_sessions:
        # A newly written membership is not visible to session_summary's
        # independent connection until this transaction commits.
        session["elaboration_id"] = row["id"]
        session["elaboration_code"] = row["elaboration_code"]
        session["elaboration_name"] = row["name"]
    activity_values = []
    for session in serialized_sessions:
        measurement = session.get("latest_measurement") or {}
        activity_values.append(measurement.get("measured_at") or session.get("started_at"))
    activity_at = max(activity_values, key=_activity_timestamp) if activity_values else row["created_at"]
    return {
        "id": row["id"],
        "elaboration_code": row["elaboration_code"],
        "name": row["name"],
        "description": row["description"],
        "created_at": row["created_at"],
        "activity_at": activity_at,
        "sessions": serialized_sessions,
    }


def _activity_timestamp(value: str | None) -> float:
    if not value:
        return 0
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0


def _resolve_elaboration_row(db: sqlite3.Connection, elaboration_ref: str) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM elaborations WHERE id=? OR upper(elaboration_code)=?",
        (elaboration_ref, elaboration_ref.strip().lstrip("#").upper()),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "No s’ha trobat l’elaboració")
    return row


def _resolve_session_refs(db: sqlite3.Connection, session_refs: list[str]) -> list[str]:
    if len(set(session_refs)) != len(session_refs):
        raise HTTPException(422, "La llista conté sessions duplicades")
    ids: list[str] = []
    for session_ref in session_refs:
        normalized_code = session_ref.strip().lstrip("#").upper()
        row = db.execute(
            "SELECT id,deleted_at FROM sessions WHERE id=? OR upper(session_code)=?",
            (session_ref, normalized_code),
        ).fetchone()
        if row is None or row["deleted_at"] is not None:
            raise HTTPException(422, f"La sessió «{session_ref}» no existeix o és a la paperera")
        ids.append(row["id"])
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "La llista conté la mateixa sessió més d’una vegada")
    return ids


def _replace_elaboration_sessions(db: sqlite3.Connection, elaboration_id: str, session_ids: list[str]) -> None:
    ids = _resolve_session_refs(db, session_ids)
    if ids:
        placeholders = ",".join("?" for _ in ids)
        found = db.execute(
            f"SELECT id FROM sessions WHERE deleted_at IS NULL AND id IN ({placeholders})", ids
        ).fetchall()
        if len(found) != len(ids):
            raise HTTPException(422, "Una o més sessions no existeixen o són a la paperera")
        placeholders = ",".join("?" for _ in ids)
        conflicts = db.execute(
            f"SELECT sessions.session_code, elaborations.name FROM elaboration_sessions "
            f"JOIN elaborations ON elaborations.id=elaboration_sessions.elaboration_id "
            f"JOIN sessions ON sessions.id=elaboration_sessions.session_id "
            f"WHERE elaboration_sessions.session_id IN ({placeholders}) AND elaboration_sessions.elaboration_id<>? LIMIT 1",
            (*ids, elaboration_id),
        ).fetchone()
        if conflicts:
            raise HTTPException(409, f"La sessió #{conflicts['session_code']} ja pertany a l’elaboració «{conflicts['name']}»")
    db.execute("DELETE FROM elaboration_sessions WHERE elaboration_id=?", (elaboration_id,))
    added_at = datetime.now(timezone.utc).isoformat()
    db.executemany(
        "INSERT INTO elaboration_sessions (elaboration_id,session_id,added_at) VALUES (?,?,?)",
        [(elaboration_id, session_id, added_at) for session_id in ids],
    )


class GrowthCalibrationUpdate(BaseModel):
    box: dict[str, float]
    surface_y: float


class MeasurementRotationUpdate(BaseModel):
    rotation_degrees: int = Field(ge=0, le=270)


def _session_growth_calibration(session_id: str):
    with connect() as db:
        row = db.execute(
            "SELECT growth_box_json,growth_surface_y FROM sessions WHERE id=? AND deleted_at IS NULL",
            (session_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Session not found")
    box = json.loads(row["growth_box_json"]) if row["growth_box_json"] else None
    if box is None or row["growth_surface_y"] is None:
        return None
    surface_y = float(row["growth_surface_y"])
    if "angle" not in box:
        surface_y = (surface_y - float(box["y"])) / max(float(box["height"]), 1e-9)
        box["angle"] = 0.0
    return {"box": box, "surface_y": surface_y}


def session_summary(row):
    item = dict(row)
    raw_growth_box = item.pop("growth_box_json", None)
    growth_surface_y = item.pop("growth_surface_y", None)
    growth_box = json.loads(raw_growth_box) if raw_growth_box else None
    item["growth_calibration"] = (
        {"box": growth_box, "surface_y": growth_surface_y}
        if growth_box is not None and growth_surface_y is not None
        else None
    )
    raw_crop = item.pop("frame_crop_json", None)
    item["frame_crop"] = json.loads(raw_crop) if raw_crop else None
    visibility = "" if item["deleted_at"] else " AND deleted_at IS NULL"
    with connect() as db:
        elaboration = db.execute(
            "SELECT elaborations.id,elaborations.elaboration_code,elaborations.name "
            "FROM elaboration_sessions JOIN elaborations ON elaborations.id=elaboration_sessions.elaboration_id "
            "WHERE elaboration_sessions.session_id=?",
            (item["id"],),
        ).fetchone()
        item["elaboration_id"] = elaboration["id"] if elaboration else None
        item["elaboration_code"] = elaboration["elaboration_code"] if elaboration else None
        item["elaboration_name"] = elaboration["name"] if elaboration else None
        item["measurement_count"] = db.execute(
            f"SELECT COUNT(*) FROM measurements WHERE session_id=?{visibility}", (item["id"],)
        ).fetchone()[0]
        latest = db.execute(
            f"SELECT id, measured_at, temperature, humidity, wifi_signal, battery, image_annotated, image_updated_at, rotation_degrees FROM measurements WHERE session_id=?{visibility} ORDER BY measured_at DESC LIMIT 1",
            (item["id"],),
        ).fetchone()
    item["latest_measurement"] = dict(latest) if latest else None
    if item["latest_measurement"]:
        item["latest_measurement"]["image_annotated_size_bytes"] = _image_size(
            IMAGE_DIR, item["latest_measurement"].get("image_annotated")
        )
    item["measure_growth"] = bool(item["measure_growth"])
    if item.get("camera_name") is None:
        item["camera_name"] = blink_service.status().get("selected_camera")
    item["video_available"] = (DATA_DIR / "sessions" / item["id"] / "timelapse.mp4").is_file()
    return item


def _crop_image(image: Image.Image, crop: dict[str, float]) -> Image.Image:
    left = max(0, min(image.width - 1, round(crop["x"] * image.width)))
    top = max(0, min(image.height - 1, round(crop["y"] * image.height)))
    right = max(left + 1, min(image.width, round((crop["x"] + crop["width"]) * image.width)))
    bottom = max(top + 1, min(image.height, round((crop["y"] + crop["height"]) * image.height)))
    return image.crop((left, top, right, bottom))


@app.put("/api/sessions/{session_id}/frame-crop")
async def update_session_frame_crop(session_id: str, body: SessionFrameCropUpdate):
    session_id = _resolve_session_id(session_id)
    crop = {key: float(getattr(body, key)) for key in ("x", "y", "width", "height")}
    if crop["x"] + crop["width"] > 1 or crop["y"] + crop["height"] > 1 or crop["width"] < 0.05 or crop["height"] < 0.05:
        raise HTTPException(422, "El retall ha de quedar dins de la foto i tenir una mida mínima del 5 %")
    staged: list[tuple[Path, Path]] = []
    try:
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            session = db.execute("SELECT frame_crop_json,growth_box_json,growth_surface_y FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
            if session is None:
                raise HTTPException(404, "Session not found")
            old_crop = json.loads(session["frame_crop_json"]) if session["frame_crop_json"] else {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}
            transformed_box = json.loads(session["growth_box_json"]) if session["growth_box_json"] else None
            if transformed_box is not None and session["growth_surface_y"] is not None:
                center_x = float(old_crop["x"]) + (float(transformed_box["x"]) + float(transformed_box["width"]) / 2) * float(old_crop["width"])
                center_y = float(old_crop["y"]) + (float(transformed_box["y"]) + float(transformed_box["height"]) / 2) * float(old_crop["height"])
                global_width = float(transformed_box["width"]) * float(old_crop["width"])
                global_height = float(transformed_box["height"]) * float(old_crop["height"])
                angle = math.radians(float(transformed_box.get("angle", 0)))
                half_w = (abs(math.cos(angle)) * global_width + abs(math.sin(angle)) * global_height) / 2
                half_h = (abs(math.sin(angle)) * global_width + abs(math.cos(angle)) * global_height) / 2
                if center_x-half_w < crop["x"] or center_x+half_w > crop["x"]+crop["width"] or center_y-half_h < crop["y"] or center_y+half_h > crop["y"]+crop["height"]:
                    raise HTTPException(422, "El retall ha d'incloure tota la caixa de creixement configurada")
                transformed_box["x"] = (center_x - global_width / 2 - crop["x"]) / crop["width"]
                transformed_box["y"] = (center_y - global_height / 2 - crop["y"]) / crop["height"]
                transformed_box["width"] = global_width / crop["width"]
                transformed_box["height"] = global_height / crop["height"]
            rows = db.execute("SELECT id,image_original,rotation_degrees,session_frame FROM measurements WHERE session_id=? AND session_frame IS NOT NULL", (session_id,)).fetchall()
            frame_dir = DATA_DIR / "sessions" / session_id / "captures"
            frame_dir.mkdir(parents=True, exist_ok=True)
            for row in rows:
                if not row["image_original"]:
                    raise HTTPException(409, "No es pot retallar: falta l'original d'una fotografia de la sessió")
                source_path = IMAGE_DIR / row["image_original"]
                if not source_path.is_file():
                    raise HTTPException(409, "No es pot retallar: falta l'original d'una fotografia de la sessió")
                with Image.open(source_path) as source:
                    source.load()
                    rotated = source.convert("RGB").rotate(int(row["rotation_degrees"] or 0), expand=True)
                    cropped = _crop_image(rotated, crop)
                    final_path = frame_dir / row["session_frame"]
                    temp_path = frame_dir / f".{row['session_frame']}.{uuid.uuid4().hex}.tmp.webp"
                    cropped.save(temp_path, "WEBP", quality=82, method=5)
                    staged.append((temp_path, final_path))
            for temp_path, final_path in staged:
                temp_path.replace(final_path)
            db.execute("UPDATE sessions SET frame_crop_json=?,growth_box_json=? WHERE id=?", (json.dumps(crop), json.dumps(transformed_box) if transformed_box is not None else None, session_id))
            if rows:
                db.execute("UPDATE sessions SET measure_growth=1 WHERE id=?", (session_id,))
        if transformed_box is not None:
            await process_growth_analysis(session_id)
    except HTTPException:
        for temp_path, _ in staged:
            temp_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        for temp_path, _ in staged:
            temp_path.unlink(missing_ok=True)
        raise HTTPException(500, f"No s'han pogut retallar les fotos: {exc}") from exc
    with connect() as db:
        updated = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(updated)


@app.get("/api/elaborations", summary="Llista les elaboracions i les sessions agrupades")
def list_elaborations():
    with connect() as db:
        rows = db.execute("SELECT * FROM elaborations ORDER BY created_at DESC").fetchall()
        result = [elaboration_summary(row, db) for row in rows]
        return sorted(result, key=lambda item: _activity_timestamp(item["activity_at"]), reverse=True)


@app.post("/api/elaborations", status_code=201, summary="Crea una elaboració i hi agrupa sessions")
def create_elaboration(body: ElaborationCreate):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "El nom de l’elaboració no pot estar buit")
    elaboration_id = uuid.uuid4().hex
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        code = _new_elaboration_code(db)
        now = datetime.now(timezone.utc).isoformat()
        db.execute(
            "INSERT INTO elaborations (id,name,created_at,elaboration_code,description) VALUES (?,?,?,?,?)",
            (elaboration_id, name, now, code, body.description.strip()),
        )
        _replace_elaboration_sessions(db, elaboration_id, body.session_ids)
        row = db.execute("SELECT * FROM elaborations WHERE id=?", (elaboration_id,)).fetchone()
        return elaboration_summary(row, db)


@app.get("/api/elaborations/{elaboration_ref}", summary="Obre una elaboració pel seu identificador o codi")
def get_elaboration(elaboration_ref: str):
    with connect() as db:
        row = _resolve_elaboration_row(db, elaboration_ref)
        return elaboration_summary(row, db)


@app.patch("/api/elaborations/{elaboration_ref}", summary="Canvia el nom o les sessions d’una elaboració")
def update_elaboration(elaboration_ref: str, body: ElaborationUpdate):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No s’han indicat canvis")
    if "name" in changes:
        changes["name"] = changes["name"].strip()
        if not changes["name"]:
            raise HTTPException(422, "El nom de l’elaboració no pot estar buit")
    if "description" in changes:
        changes["description"] = (changes["description"] or "").strip()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = _resolve_elaboration_row(db, elaboration_ref)
        if "name" in changes:
            db.execute("UPDATE elaborations SET name=? WHERE id=?", (changes["name"], row["id"]))
        if "description" in changes:
            db.execute("UPDATE elaborations SET description=? WHERE id=?", (changes["description"], row["id"]))
        if "session_ids" in changes:
            _replace_elaboration_sessions(db, row["id"], changes["session_ids"] or [])
        updated = db.execute("SELECT * FROM elaborations WHERE id=?", (row["id"],)).fetchone()
        return elaboration_summary(updated, db)


@app.post("/api/elaborations/{elaboration_ref}/sessions/move", summary="Mou sessions cap a aquesta elaboració")
def move_elaboration_sessions(elaboration_ref: str, body: ElaborationSessionMove):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        elaboration = _resolve_elaboration_row(db, elaboration_ref)
        ids = _resolve_session_refs(db, body.session_ids)
        placeholders = ",".join("?" for _ in ids)
        db.execute(f"DELETE FROM elaboration_sessions WHERE session_id IN ({placeholders})", ids)
        added_at = datetime.now(timezone.utc).isoformat()
        db.executemany(
            "INSERT INTO elaboration_sessions (elaboration_id,session_id,added_at) VALUES (?,?,?)",
            [(elaboration["id"], session_id, added_at) for session_id in ids],
        )
        updated = db.execute("SELECT * FROM elaborations WHERE id=?", (elaboration["id"],)).fetchone()
        return elaboration_summary(updated, db)


@app.delete("/api/elaborations/{elaboration_ref}", summary="Elimina una elaboració sense eliminar-ne les sessions")
def delete_elaboration(elaboration_ref: str):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = _resolve_elaboration_row(db, elaboration_ref)
        db.execute("DELETE FROM elaboration_sessions WHERE elaboration_id=?", (row["id"],))
        db.execute("DELETE FROM elaborations WHERE id=?", (row["id"],))
        return {"deleted": True, "id": row["id"], "elaboration_code": row["elaboration_code"], "name": row["name"]}


@app.get("/api/sessions")
def list_sessions(
    include_deleted: bool = False,
    search: str | None = None,
    status: str | None = None,
    elaboration: str | None = Query(default=None, description="Filter by elaboration UUID or four-character code; use 'unassigned' for sessions in no elaboration"),
):
    if status and status not in {"running", "paused", "finished", "deleted"}:
        raise HTTPException(422, "Unknown session status")
    search_value = search.strip().lstrip("#") if search else ""
    with connect() as db:
        elaboration_id = None
        if elaboration and elaboration.lower() != "unassigned":
            elaboration_id = _resolve_elaboration_row(db, elaboration)["id"]
        query = "SELECT * FROM sessions"
        clauses = []
        params = []
        if status == "deleted":
            clauses.append("deleted_at IS NOT NULL")
        elif not include_deleted:
            clauses.append("deleted_at IS NULL")
        if status:
            clauses.append("status=?")
            params.append(status)
        if search_value:
            clauses.append("(upper(session_code)=? OR id=? OR name LIKE ?)")
            params.extend([search_value.upper(), search.strip(), f"%{search.strip()}%"])
        if elaboration and elaboration.lower() == "unassigned":
            clauses.append("NOT EXISTS (SELECT 1 FROM elaboration_sessions es WHERE es.session_id=sessions.id)")
        elif elaboration_id:
            clauses.append("EXISTS (SELECT 1 FROM elaboration_sessions es WHERE es.session_id=sessions.id AND es.elaboration_id=?)")
            params.append(elaboration_id)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        rows = db.execute(query + " ORDER BY started_at DESC", params).fetchall()
    return [session_summary(row) for row in rows]


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    session_id = _resolve_session_id(session_id, include_deleted=True)
    with connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Session not found")
    return session_summary(row)


@app.post("/api/sessions", status_code=201)
async def create_session(body: SessionCreate):
    if not body.name.strip():
        raise HTTPException(422, "El nom de la sessió no pot estar buit")
    if body.growth_method not in {"all", "brightness_threshold", "brightness_edge", "bright_pixels"}:
        raise HTTPException(422, "Unknown growth method")
    if body.rotation_degrees not in {0, 90, 180, 270}:
        raise HTTPException(422, "Rotation must be 0, 90, 180 or 270 degrees")
    session_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    blink_status = blink_service.status()
    available_cameras = blink_status["cameras"]
    camera_name = body.camera_name or (available_cameras[0]["name"] if available_cameras else None)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        session_code = _new_session_code(db)
        running = db.execute("SELECT id FROM sessions WHERE status='running' AND deleted_at IS NULL LIMIT 1").fetchone()
        first_capture_at = (
            now.isoformat()
            if running and blink_status["connected"]
            else (now + timedelta(seconds=body.interval_seconds)).isoformat()
            if blink_status["connected"]
            else None
        )
        db.execute(
            "INSERT INTO sessions (id,name,status,interval_seconds,rotation_degrees,camera_name,measure_growth,growth_method,started_at,ended_at,next_capture_at,last_error,deleted_at,created_at,session_code,description) VALUES (?,?, 'running', ?, ?, ?, ?, ?, ?, NULL, ?, NULL, NULL, ?, ?, ?)",
            (session_id, body.name.strip(), body.interval_seconds, body.rotation_degrees, camera_name, int(body.measure_growth), body.growth_method, now.isoformat(), first_capture_at, now.isoformat(), session_code, body.description.strip()),
        )
    if blink_status["connected"] and not running:
        try:
            await capture_from_blink(session_id)
            next_at = (datetime.now(timezone.utc) + timedelta(seconds=body.interval_seconds)).isoformat()
            with connect() as db:
                db.execute("UPDATE sessions SET next_capture_at=? WHERE id=?", (next_at, session_id))
        except Exception as exc:
            next_at = (datetime.now(timezone.utc) + timedelta(seconds=_capture_retry_seconds(exc, body.interval_seconds))).isoformat()
            with connect() as db:
                db.execute("UPDATE sessions SET next_capture_at=?,last_error=? WHERE id=?", (next_at, str(exc), session_id))
    with connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.patch("/api/sessions/{session_id}")
def update_session(session_id: str, body: SessionUpdate):
    session_id = _resolve_session_id(session_id)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No session fields supplied")
    if "growth_method" in changes and changes["growth_method"] not in {"all", "brightness_threshold", "brightness_edge", "bright_pixels"}:
        raise HTTPException(422, "Unknown growth method")
    if "rotation_degrees" in changes and changes["rotation_degrees"] not in {0, 90, 180, 270}:
        raise HTTPException(422, "Rotation must be 0, 90, 180 or 270 degrees")
    with connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Session not found")
        fields = dict(changes)
        if "name" in fields:
            fields["name"] = fields["name"].strip()
            if not fields["name"]:
                raise HTTPException(422, "El nom de la sessió no pot estar buit")
        if "description" in fields:
            fields["description"] = (fields["description"] or "").strip()
        if "measure_growth" in fields:
            fields["measure_growth"] = int(fields["measure_growth"])
        if "interval_seconds" in fields and row["status"] == "running":
            fields["next_capture_at"] = (datetime.now(timezone.utc) + timedelta(seconds=fields["interval_seconds"])).isoformat()
        elif "camera_name" in fields and row["status"] == "running":
            fields["next_capture_at"] = datetime.now(timezone.utc).isoformat()
        clause = ",".join(f"{key}=?" for key in fields)
        db.execute(f"UPDATE sessions SET {clause} WHERE id=?", (*fields.values(), session_id))
        updated = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(updated)


@app.post("/api/sessions/{session_id}/pause")
def pause_session(session_id: str):
    session_id = _resolve_session_id(session_id)
    with connect() as db:
        changed = db.execute("UPDATE sessions SET status='paused',next_capture_at=NULL WHERE id=? AND status='running' AND deleted_at IS NULL", (session_id,)).rowcount
        if not changed and db.execute("SELECT 1 FROM sessions WHERE id=? AND status='paused' AND deleted_at IS NULL", (session_id,)).fetchone() is None:
            raise HTTPException(404, "Running session not found")
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.post("/api/sessions/{session_id}/resume")
def resume_session(session_id: str):
    session_id = _resolve_session_id(session_id)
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
    session_id = _resolve_session_id(session_id)
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        changed = db.execute("UPDATE sessions SET status='finished',ended_at=?,next_capture_at=NULL WHERE id=? AND status IN ('running','paused') AND deleted_at IS NULL", (now, session_id)).rowcount
        if not changed:
            raise HTTPException(404, "Active session not found")
        row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    return session_summary(row)


@app.post("/api/sessions/{session_id}/capture")
async def capture_session(session_id: str):
    session_id = _resolve_session_id(session_id)
    with connect() as db:
        row = db.execute("SELECT interval_seconds,status FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Session not found")
    try:
        measurement = await capture_from_blink(session_id)
    except Exception as exc:
        if row["status"] == "running":
            next_at = (datetime.now(timezone.utc) + timedelta(seconds=_capture_retry_seconds(exc, row["interval_seconds"]))).isoformat()
            with connect() as db:
                db.execute("UPDATE sessions SET next_capture_at=?,last_error=? WHERE id=?", (next_at, str(exc), session_id))
        raise
    if row["status"] == "running":
        next_at = (datetime.now(timezone.utc) + timedelta(seconds=row["interval_seconds"])).isoformat()
        with connect() as db:
            db.execute("UPDATE sessions SET next_capture_at=?,last_error=NULL WHERE id=?", (next_at, session_id))
    return measurement


@app.delete("/api/sessions/{session_id}")
def soft_delete_session(session_id: str):
    session_id = _resolve_session_id(session_id)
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
    session_id = _resolve_session_id(session_id, include_deleted=True)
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


@app.put("/api/measurements/{measurement_id}/rotation")
def update_measurement_rotation(measurement_id: str, body: MeasurementRotationUpdate):
    if body.rotation_degrees not in {0, 90, 180, 270}:
        raise HTTPException(422, "Rotation must be 0, 90, 180 or 270 degrees")
    old_annotated_name = None
    with connect() as db:
        row = db.execute(
            "SELECT measurements.*,sessions.rotation_degrees AS session_rotation,sessions.frame_crop_json "
            "FROM measurements LEFT JOIN sessions ON sessions.id=measurements.session_id "
            "WHERE measurements.id=? AND measurements.deleted_at IS NULL",
            (measurement_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Measurement not found")
        if not row["image_original"]:
            raise HTTPException(409, "This measurement has no saved original image")
        original_path = IMAGE_DIR / row["image_original"]
        if not original_path.is_file():
            raise HTTPException(404, "Original image not found")
        try:
            with Image.open(original_path) as source:
                source.load()
                rotated = source.convert("RGB").rotate(body.rotation_degrees, expand=True)
                if row["frame_crop_json"]:
                    rotated = _crop_image(rotated, json.loads(row["frame_crop_json"]))
        except Exception as exc:
            raise HTTPException(422, "The saved original image cannot be opened") from exc

        old_annotated_name = row["image_annotated"]
        annotated_name = f"{measurement_id}-annotated.webp"
        annotated_path = IMAGE_DIR / annotated_name
        annotated = rotated.copy()
        draw = ImageDraw.Draw(annotated, "RGBA")
        label = f"{row['temperature']:.1f} °C"
        font = ImageFont.load_default(size=max(18, annotated.width // 28))
        bounds = draw.textbbox((0, 0), label, font=font, stroke_width=1)
        padding = max(12, annotated.width // 70)
        draw.rounded_rectangle(
            (padding, padding, bounds[2] + padding * 3, bounds[3] + padding * 3),
            radius=padding,
            fill=(0, 0, 0, 175),
        )
        draw.text(
            (padding * 2, padding * 2), label, fill="white", font=font,
            stroke_width=1, stroke_fill="black",
        )
        annotated.save(annotated_path, "WEBP", quality=82, method=5)

        if row["session_id"] and row["session_frame"]:
            frame_dir = DATA_DIR / "sessions" / row["session_id"] / "captures"
            frame_dir.mkdir(parents=True, exist_ok=True)
            frame_path = frame_dir / row["session_frame"]
            if frame_path.suffix.lower() == ".webp":
                rotated.save(frame_path, "WEBP", quality=82, method=5)
            else:
                rotated.save(frame_path, "JPEG", quality=86, optimize=True, progressive=True)
            first = db.execute(
                "SELECT id FROM measurements WHERE session_id=? AND deleted_at IS NULL "
                "AND session_frame IS NOT NULL ORDER BY measured_at,id LIMIT 1",
                (row["session_id"],),
            ).fetchone()
            current_rotation = row["rotation_degrees"]
            if current_rotation is None:
                current_rotation = row["session_rotation"] or 0
            rotation_changed = row["rotation_degrees"] is None or current_rotation != body.rotation_degrees
            if first and first["id"] == measurement_id and rotation_changed:
                db.execute(
                    "UPDATE sessions SET growth_box_json=NULL,growth_surface_y=NULL WHERE id=?",
                    (row["session_id"],),
                )
        db.execute(
            "UPDATE measurements SET image_annotated=?,rotation_degrees=?,image_updated_at=? WHERE id=?",
            (annotated_name, body.rotation_degrees, datetime.now(timezone.utc).isoformat(), measurement_id),
        )
        updated = db.execute("SELECT * FROM measurements WHERE id=?", (measurement_id,)).fetchone()
    if old_annotated_name and old_annotated_name != annotated_name:
        (IMAGE_DIR / old_annotated_name).unlink(missing_ok=True)
    return serialize(updated)


def _session_frames(session_id: str):
    with connect() as db:
        rows = db.execute(
            "SELECT id,measured_at,temperature,session_frame,image_annotated FROM measurements WHERE session_id=? AND deleted_at IS NULL AND session_frame IS NOT NULL ORDER BY measured_at,id",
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
            "orientation_reference": str(IMAGE_DIR / row["image_annotated"]) if row["image_annotated"] else None,
            "time": row["measured_at"],
            "elapsed_seconds": max(0, (datetime.fromisoformat(row["measured_at"].replace("Z", "+00:00")) - started).total_seconds()),
            "temperature": row["temperature"],
        }
        for row in rows
    ]


def _include_analysis_source_state(session_id: str, analysis_result: dict | None):
    """Keep every saved annotation visible while excluding soft-deleted photos from live counts."""
    if analysis_result is None:
        return None
    with connect() as db:
        rows = db.execute(
            "SELECT session_frame,deleted_at,image_annotated FROM measurements WHERE session_id=? AND session_frame IS NOT NULL",
            (session_id,),
        ).fetchall()
    measurements = {row["session_frame"]: row for row in rows}
    frames = []
    active_processed = 0
    deleted_processed = 0
    active_frames = analysis_result.get("frames") or []
    archived_frames = analysis_result.get("deleted_frames") or []
    archived_keys = {(frame.get("frame_id"), frame.get("file")) for frame in archived_frames}
    for frame in [*active_frames, *archived_frames]:
        item = dict(frame)
        source_row = measurements.get(item.get("file"))
        source_deleted = (
            (frame.get("frame_id"), frame.get("file")) in archived_keys
            or source_row is None
            or source_row["deleted_at"] is not None
        )
        item["source_deleted"] = source_deleted
        filename = item.get("file")
        safe_filename = isinstance(filename, str) and re.fullmatch(r"[0-9]{6,}_[0-9]{8}_[0-9]{6}\.(?:jpg|webp)", filename)
        item["source_available"] = bool(
            source_row is not None
            and safe_filename
            and (DATA_DIR / "sessions" / session_id / "captures" / filename).is_file()
        )
        item["source_size_bytes"] = (
            _image_size(DATA_DIR / "sessions" / session_id / "captures", filename)
            if safe_filename else None
        )
        version = analysis_result.get("analysis_version")
        if isinstance(version, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,40}", version):
            analysis_folder = DATA_DIR / "web" / "analysis" / session_id / version / "annotated"
            for method, result in (item.get("methods") or {}).items():
                annotation = result.get("annotated_file") if isinstance(result, dict) else None
                if (
                    method in {"brightness_threshold", "brightness_edge", "bright_pixels"}
                    and isinstance(annotation, str)
                    and re.fullmatch(
                        r"\d{6}_(brightness_threshold|brightness_edge|bright_pixels)\.(?:jpg|webp)",
                        annotation,
                    )
                ):
                    result["annotated_size_bytes"] = _image_size(analysis_folder / method, annotation)
        frames.append(item)
        if source_deleted:
            deleted_processed += 1
        else:
            active_processed += 1
    active_total = sum(row["deleted_at"] is None for row in rows)
    active_files = {row["session_frame"] for row in rows if row["deleted_at"] is None}
    analyzed_active_files = {
        frame.get("file")
        for frame in active_frames
        if (row := measurements.get(frame.get("file"))) is not None and row["deleted_at"] is None
    }
    rotation_changed = False
    if analysis_result.get("status") == "complete":
        import growth

        for frame in active_frames:
            source_row = measurements.get(frame.get("file"))
            if source_row is None or source_row["deleted_at"] is not None or not source_row["image_annotated"]:
                continue
            source = DATA_DIR / "sessions" / session_id / "captures" / frame["file"]
            reference = IMAGE_DIR / source_row["image_annotated"]
            if source.is_file() and reference.is_file():
                expected_rotation = growth._orientation_to_match(source, reference)
                if int(frame.get("rotation_degrees", 0) or 0) % 360 != expected_rotation:
                    rotation_changed = True
                    break
    result = dict(analysis_result)
    result["frames"] = frames
    result["stored_processed_frames"] = analysis_result.get("processed_frames", len(frames))
    result["stored_total_frames"] = analysis_result.get("total_frames", len(frames))
    result["processed_frames"] = active_processed
    result["total_frames"] = active_total
    result["deleted_processed_frames"] = deleted_processed
    result["stale"] = (
        analyzed_active_files != active_files
        or len(analyzed_active_files) != len(active_frames)
        or rotation_changed
    )
    return result


@app.get("/api/sessions/{session_id}/analysis")
def get_growth_analysis(session_id: str, version: str | None = None):
    import growth

    session_id = _resolve_session_id(session_id)
    calibration = _session_growth_calibration(session_id)
    versions = growth.list_versions(DATA_DIR, "web", session_id)
    selected = next((item for item in versions if item.get("analysis_version") == version), None)
    if selected is None:
        completed = [item for item in versions if item.get("status") == "complete"]
        selected = completed[-1] if completed else (versions[-1] if versions else None)
    if selected is not None:
        selected = _include_analysis_source_state(session_id, selected)
    return {
        "analysis_version": growth.ANALYSIS_VERSION,
        "calibration": calibration,
        "selected_version": selected.get("analysis_version") if selected else None,
        "versions": [{key: value for key, value in item.items() if key != "frames"} for item in versions],
        "analysis": selected,
    }


@app.put("/api/sessions/{session_id}/growth-calibration")
async def set_growth_calibration(session_id: str, body: GrowthCalibrationUpdate):
    session_id = _resolve_session_id(session_id)
    if not {"x", "y", "width", "height"}.issubset(body.box) or set(body.box) - {"x", "y", "width", "height", "angle"}:
        raise HTTPException(422, "La caixa ha d'incloure x, y, amplada i alçada normalitzades")
    box = {key: float(body.box[key]) for key in ("x", "y", "width", "height")}
    legacy_surface = "angle" not in body.box
    box["angle"] = float(body.box.get("angle", 0))
    surface_y = (float(body.surface_y) - box["y"]) / box["height"] if legacy_surface and box["height"] else float(body.surface_y)
    if any(not math.isfinite(value) for value in [*box.values(), surface_y]):
        raise HTTPException(422, "La caixa i la línia han de ser coordenades finites")
    if (
        box["x"] < 0 or box["y"] < 0 or box["width"] <= 0 or box["height"] <= 0
        or box["x"] + box["width"] > 1 or box["y"] + box["height"] > 1
        or abs(box["angle"]) > 20 or not 0 < surface_y < 1
    ):
        raise HTTPException(422, "La línia de creixement ha d'estar dins de la caixa")
    with connect() as db:
        changed = db.execute(
            "UPDATE sessions SET growth_box_json=?,growth_surface_y=?,measure_growth=1 WHERE id=? AND deleted_at IS NULL",
            (json.dumps(box), surface_y, session_id),
        ).rowcount
    if not changed:
        raise HTTPException(404, "Session not found")
    result = await process_growth_analysis(session_id)
    return {"calibration": {"box": box, "surface_y": surface_y}, **result}


@app.post("/api/sessions/{session_id}/analysis")
async def process_growth_analysis(session_id: str):
    import growth

    session_id = _resolve_session_id(session_id)
    frames = _session_frames(session_id)
    calibration = _session_growth_calibration(session_id)
    if calibration is None:
        raise HTTPException(422, "Marca la caixa i la línia de creixement sobre la primera foto")
    calibration["reference_frame_id"] = frames[0]["id"] if frames else None
    calibration["reference_file"] = frames[0]["file"] if frames else None
    session_root = DATA_DIR / "sessions" / session_id
    previous_versions = await asyncio.to_thread(growth.list_versions, DATA_DIR, "web", session_id)
    previous = next(
        (item for item in previous_versions if item.get("analysis_version") == growth.ANALYSIS_VERSION),
        None,
    )
    active_files = {frame["file"] for frame in frames}
    deleted_frames = [
        frame for frame in (previous or {}).get("deleted_frames", []) if frame.get("file") not in active_files
    ]
    deleted_frames.extend(
        frame for frame in (previous or {}).get("frames", []) if frame.get("file") not in active_files
    )
    await asyncio.to_thread(
        growth.reset_result,
        DATA_DIR,
        "web",
        session_id,
        growth.ANALYSIS_VERSION,
        len(frames),
        deleted_frames,
        calibration,
    )
    if not frames:
        result = await asyncio.to_thread(
            growth.reset_result, DATA_DIR, "web", session_id, growth.ANALYSIS_VERSION, 0, deleted_frames, calibration
        )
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
            calibration,
        )
    return {"status": "complete", "analysis": latest["result"] if latest else None}


@app.post("/api/sessions/{session_id}/video")
async def generate_session_video(session_id: str, fps: int = 10):
    session_id = _resolve_session_id(session_id)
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


@app.get("/api/sessions/{session_id}/video", response_class=FileResponse)
def get_session_video(session_id: str):
    session_id = _resolve_session_id(session_id)
    with connect() as db:
        exists = db.execute("SELECT 1 FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
    if exists is None:
        raise HTTPException(404, "Session not found")
    path = DATA_DIR / "sessions" / session_id / "timelapse.mp4"
    if not path.is_file():
        raise HTTPException(404, "Encara no s’ha generat el vídeo")
    return FileResponse(path, media_type="video/mp4", filename=f"fermentacio-{session_id[:8]}.mp4")


@app.get("/api/analysis-images/{session_id}/{version}/{filename}", response_class=FileResponse)
def get_growth_annotation(session_id: str, version: str, filename: str):
    import growth

    match = re.fullmatch(r"\d{6}_(brightness_threshold|brightness_edge|bright_pixels)\.(?:jpg|webp)", filename)
    if not match:
        raise HTTPException(404, "Analysis annotation not found")
    folder = growth._version_folder(DATA_DIR, "web", session_id, version)
    path = (folder / "annotated" / match.group(1) / filename).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise HTTPException(404, "Analysis annotation not found")
    media_type = "image/webp" if path.suffix.lower() == ".webp" else "image/jpeg"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store, max-age=0"})


@app.get("/api/session-captures/{session_id}/{filename}", response_class=FileResponse)
def get_session_capture(session_id: str, filename: str):
    if not re.fullmatch(r"[a-fA-F0-9]{32}", session_id) or not re.fullmatch(r"[0-9]{6,}_[0-9]{8}_[0-9]{6}\.(?:jpg|webp)", filename):
        raise HTTPException(404, "Session capture not found")
    capture_dir = (DATA_DIR / "sessions" / session_id / "captures").resolve()
    path = (capture_dir / filename).resolve()
    if not path.is_relative_to(capture_dir) or not path.is_file():
        raise HTTPException(404, "Session capture not found")
    media_type = "image/webp" if path.suffix.lower() == ".webp" else "image/jpeg"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store, max-age=0"})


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
    rotation_degrees = 0
    frame_number = None
    if session_id:
        with connect() as db:
            session = db.execute("SELECT id,rotation_degrees,frame_crop_json FROM sessions WHERE id=? AND deleted_at IS NULL", (session_id,)).fetchone()
            if session is None:
                raise HTTPException(404, "Session not found")
            rotation_degrees = session["rotation_degrees"] or 0
            frame_crop = json.loads(session["frame_crop_json"]) if session["frame_crop_json"] else None
            frame_number = db.execute("SELECT COUNT(*) FROM measurements WHERE session_id=?", (session_id,)).fetchone()[0] + 1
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
        is_blink_capture = any(key.startswith("blink.") for key in extra)
        stored_payload = payload
        stored_format = image_format.upper()
        if is_blink_capture:
            compressed = BytesIO()
            original.save(compressed, format="WEBP", quality=82, method=5)
            stored_payload = compressed.getvalue()
            stored_format = "WEBP"
        extension = (
            ".webp" if is_blink_capture
            else {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif", "TIFF": ".tiff"}.get(image_format.upper(), ".img")
        )
        original_name, annotated_name = f"{record_id}{extension}", f"{record_id}-annotated.webp"
        (IMAGE_DIR / original_name).write_bytes(stored_payload)
        rotated = original.rotate(rotation_degrees, expand=True) if rotation_degrees else original.copy()
        if session_id and frame_crop:
            rotated = _crop_image(rotated, frame_crop)
        if session_id:
            measured_dt = datetime.fromisoformat(measured.replace("Z", "+00:00")).astimezone(timezone.utc)
            session_frame = f"{frame_number:06d}_{measured_dt.strftime('%Y%m%d_%H%M%S')}.webp"
            frame_dir = DATA_DIR / "sessions" / session_id / "captures"
            frame_dir.mkdir(parents=True, exist_ok=True)
            frame_path = frame_dir / session_frame
            rotated.save(frame_path, "WEBP", quality=82, method=5)
        extra["_image"] = {
            "filename": image.filename,
            "content_type": image.content_type,
            "size_bytes": len(payload),
            "stored_size_bytes": len(stored_payload),
            "format": image_format,
            "stored_format": stored_format,
            "width": image_width,
            "height": image_height,
            "exif": image_exif,
        }
        annotated = rotated.copy()
        draw = ImageDraw.Draw(annotated, "RGBA")
        label = f"{temperature:.1f} °C"
        font = ImageFont.load_default(size=max(18, annotated.width // 28))
        bounds = draw.textbbox((0, 0), label, font=font, stroke_width=1)
        padding = max(12, annotated.width // 70)
        draw.rounded_rectangle((padding, padding, bounds[2] + padding * 3, bounds[3] + padding * 3), radius=padding, fill=(0, 0, 0, 175))
        draw.text((padding * 2, padding * 2), label, fill="white", font=font, stroke_width=1, stroke_fill="black")
        annotated.save(IMAGE_DIR / annotated_name, "WEBP", quality=82, method=5)
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute("""INSERT INTO measurements (
            id, measured_at, temperature, humidity, wifi_signal, wifi_ssid, battery, pressure,
            sensors_json, notes, image_original, image_annotated, created_at, session_id, session_frame, deleted_at,
            rotation_degrees, image_updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
            (record_id, measured, temperature, humidity, wifi_signal, wifi_ssid, battery, pressure,
             json.dumps(extra, ensure_ascii=False), notes, original_name, annotated_name, now, session_id, session_frame,
             rotation_degrees, now if original_name else None))
        row = db.execute("SELECT * FROM measurements WHERE id=?", (record_id,)).fetchone()
    if session_id and session_frame:
        with connect() as db:
            session = db.execute(
                "SELECT started_at,measure_growth,growth_box_json,growth_surface_y FROM sessions WHERE id=? AND deleted_at IS NULL",
                (session_id,),
            ).fetchone()
        if session and session["measure_growth"] and session["growth_box_json"] and session["growth_surface_y"] is not None:
            try:
                import growth

                started = datetime.fromisoformat(session["started_at"].replace("Z", "+00:00"))
                frame_time = datetime.fromisoformat(measured.replace("Z", "+00:00"))
                frame = {
                    "id": int(session_frame.split("_", 1)[0]),
                    "file": session_frame,
                    "orientation_reference": str(IMAGE_DIR / annotated_name) if annotated_name else None,
                    "time": measured,
                    "elapsed_seconds": max(0, (frame_time - started).total_seconds()),
                }
                frames = _session_frames(session_id)
                calibration = {
                    "box": json.loads(session["growth_box_json"]),
                    "surface_y": float(session["growth_surface_y"]),
                    "reference_frame_id": frames[0]["id"],
                    "reference_file": frames[0]["file"],
                }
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
                    calibration,
                )
            except Exception as exc:
                with connect() as db:
                    db.execute("UPDATE sessions SET last_error=? WHERE id=?", (f"Growth analysis: {exc}", session_id))
    return serialize(row)


class MCPMeasurementCreate(BaseModel):
    """JSON form of the manual measurement form for MCP clients."""

    temperature: float
    humidity: float | None = None
    wifi_signal: float | None = None
    wifi_ssid: str = ""
    battery: float | None = None
    pressure: float | None = None
    measured_at: str = ""
    notes: str = ""
    sensors: dict = Field(default_factory=dict)
    session: str | None = None
    image_filename: str | None = Field(default=None, max_length=255)
    image_content_type: str = "image/jpeg"
    image_base64: str | None = Field(default=None, max_length=21_000_000)


@app.post("/api/mcp/measurements", status_code=201)
async def create_mcp_measurement(body: MCPMeasurementCreate):
    """Create a measurement through the same persistence path as the multipart UI form."""
    from io import BytesIO
    from starlette.datastructures import Headers, UploadFile as StarletteUploadFile

    session_id = None
    if body.session:
        session = get_session(body.session)
        session_id = session["id"]
    image = None
    if body.image_base64:
        try:
            image_bytes = base64.b64decode(body.image_base64, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise HTTPException(422, "image_base64 must contain valid base64 data") from exc
        if len(image_bytes) > 15 * 1024 * 1024:
            raise HTTPException(413, "Image exceeds 15 MB")
        image = StarletteUploadFile(
            filename=body.image_filename or "manual-upload.jpg",
            file=BytesIO(image_bytes),
            headers=Headers({"content-type": body.image_content_type}),
        )
    return await create_measurement(
        body.temperature,
        body.humidity,
        body.wifi_signal,
        body.wifi_ssid,
        body.battery,
        body.pressure,
        body.measured_at,
        body.notes,
        json.dumps(body.sensors, ensure_ascii=False),
        image,
        session_id,
    )


@app.get("/api/images/{filename}", response_class=FileResponse)
def get_image(filename: str):
    if "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(404)
    path = IMAGE_DIR / filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@app.get("/assets/{filename:path}")
def get_asset(filename: str):
    if ".." in Path(filename).parts or filename.startswith("/"):
        raise HTTPException(404)
    root = Path(__file__).parent / "static" / "assets"
    path = root / filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


from mcp_server import mount_mcp  # noqa: E402

mcp_server = mount_mcp(app)


@app.get("/{path:path}", response_class=HTMLResponse)
def frontend(path: str):
    page = Path(__file__).parent / "static" / "index.html"
    if not page.exists():
        raise HTTPException(503, "Frontend build is missing")
    return HTMLResponse(page.read_text(encoding="utf-8"))
