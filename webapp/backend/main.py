"""Fermentation journal API with durable SQLite and annotated image storage."""
from __future__ import annotations

import json
import mimetypes
import os
import sqlite3
import uuid
import asyncio
import urllib.error
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse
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
    yield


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
            image_original TEXT, image_annotated TEXT, created_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_measurements_time ON measurements(measured_at DESC)")
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (1, ?)", (datetime.now(timezone.utc).isoformat(),))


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
async def capture_from_home_assistant():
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
        values.get("pressure"), data["measured_at"], data["notes"], data["sensors_json"], image,
    )


@app.get("/api/measurements")
def list_measurements():
    with connect() as db:
        rows = db.execute("SELECT * FROM measurements ORDER BY measured_at DESC").fetchall()
    return [serialize(row) for row in rows]


def serialize(row):
    result = dict(row)
    result["sensors"] = json.loads(result.pop("sensors_json"))
    return result


@app.post("/api/measurements", status_code=201)
async def create_measurement(
    temperature: Annotated[float, Form()], humidity: Annotated[float | None, Form()] = None,
    wifi_signal: Annotated[float | None, Form()] = None, wifi_ssid: Annotated[str, Form()] = "",
    battery: Annotated[float | None, Form()] = None, pressure: Annotated[float | None, Form()] = None,
    measured_at: Annotated[str, Form()] = "", notes: Annotated[str, Form()] = "",
    sensors_json: Annotated[str, Form()] = "{}", image: Annotated[UploadFile | None, File()] = None,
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
    original_name = annotated_name = None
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
        db.execute("""INSERT INTO measurements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (record_id, measured, temperature, humidity, wifi_signal, wifi_ssid, battery, pressure,
             json.dumps(extra, ensure_ascii=False), notes, original_name, annotated_name, now))
        row = db.execute("SELECT * FROM measurements WHERE id=?", (record_id,)).fetchone()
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
