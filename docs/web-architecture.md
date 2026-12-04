# Web app architecture

The standalone web application is under `webapp/`, separate from the Home Assistant integration in `custom_components/fermentation_timelapse/`.

## Runtime shape

```text
Browser (React + TypeScript)
        │ /api/*
        ▼
FastAPI (Python) ───── Home Assistant REST API (optional)
        │
        ├── SQLite: /data/fermentation.sqlite3
        └── Original and annotated images: /data/measurements/
```

Coolify builds the root Dockerfile. The first stage compiles the React app; the Python stage installs the API dependencies and includes the generated static files. FastAPI serves both the API and frontend on port `8000`. No external image registry or separate CI/CD system is required.

## Measurement lifecycle

Manual entry and Home Assistant capture use the same validation and persistence path. A record stores its timestamp, temperature, humidity, Wi-Fi signal and SSID, battery, pressure, notes, arbitrary sensor states and attributes, plus image metadata. The uploaded/captured image bytes are retained as the original; a separate JPEG derivative receives a legible temperature label. Images are bounded to 15 MB and decoded before storage.

SQLite migrations execute on startup and are also called from the container command before Uvicorn starts. Keep them idempotent and add a migration version when evolving persisted schemas. Store every mutable file under `DATA_DIR`; Coolify must mount `/data` persistently.

## Home Assistant capture

When configured, the browser exposes a capture button. The backend uses a long-lived Home Assistant token to read `/api/states`, fetch the configured camera proxy image, sample configured sensor entities, and persist the result. It never sends credentials to the browser. Sensor state and attributes are retained in the record's `sensors` object, even when a value is not one of the standard numeric fields.

All `HA_*` values are runtime environment variables; changing them does not require an image rebuild. The camera integration must make a still image available through Home Assistant's camera proxy. Manual entry remains available when no HA connection is configured.

## API summary

- `GET /api/health`: app version, Git commit, build date, and HA configuration status.
- `GET /api/home-assistant`: connection configured flag and non-secret entity IDs.
- `POST /api/home-assistant/capture`: capture image and configured states.
- `GET /api/measurements`: measurements, newest first.
- `POST /api/measurements`: multipart manual measurement and optional image.
- `GET /api/images/{filename}`: stored original or annotated image.

The API and UI are intended for a trusted private deployment. Do not expose the app publicly without adding authentication and access control.
