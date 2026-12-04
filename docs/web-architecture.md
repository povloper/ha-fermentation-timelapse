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
            Session captures and analysis: /data/sessions/
```

Coolify builds the root Dockerfile. The first stage compiles the React app; the Python stage installs the API dependencies and includes the generated static files. FastAPI serves both the API and frontend on port `8000`. No external image registry or separate CI/CD system is required.

## Measurement lifecycle

Manual entry and Home Assistant capture use the same validation and persistence path. A record stores its timestamp, temperature, humidity, Wi-Fi signal and SSID, battery, pressure, notes, arbitrary sensor states and attributes, plus image metadata. The uploaded/captured image bytes are retained as the original; a separate JPEG derivative receives a legible temperature label. Images are bounded to 15 MB and decoded before storage.

SQLite migrations execute on startup and are also called from the container command before Uvicorn starts. Keep them idempotent and add a migration version when evolving persisted schemas. Store every mutable file under `DATA_DIR`; Coolify must mount `/data` persistently.

## Sessions, analysis, and timelapse

The web app owns the full session lifecycle: create, pause, resume, finish, change the capture interval, capture now, and soft-delete or restore. Only one session can run at a time. When Home Assistant is configured, a backend scheduler captures a fresh camera image and configured sensors on each interval. When it is not configured, users can still create sessions and upload existing photos and readings manually. Session records and measurement records use `deleted_at` for recoverable deletion. Deleting a session hides its active measurements too; restoring that session restores those linked records while preserving individually deleted measurements.

Session photos are normalized to JPEG under `/data/sessions/<session-id>/captures/`; the original upload and temperature-annotated derivative remain under `/data/measurements/`. When growth measurement is enabled, each photo is processed with the three built-in classical detectors (`brightness_threshold`, `brightness_edge`, and `bright_pixels`). Versioned results and annotated frames live under `/data/web/analysis/<session-id>/<algorithm-version>/`. Users can re-run analysis from the growth view.

The session page can generate an MP4 timelapse with a timestamp, elapsed-time, and temperature overlay. The runtime image installs FFmpeg locally; generated videos and temporary render files are kept under that session's `/data/sessions/<session-id>/` directory. No external video or algorithm service is used.

## Home Assistant capture

When configured, the browser exposes a capture button. The backend uses a long-lived Home Assistant token to read `/api/states`, fetch the configured camera proxy image, sample configured sensor entities, and persist the result. It never sends credentials to the browser. Sensor state and attributes are retained in the record's `sensors` object, even when a value is not one of the standard numeric fields.

All `HA_*` values are runtime environment variables; changing them does not require an image rebuild. The camera integration must make a still image available through Home Assistant's camera proxy. Manual entry remains available when no HA connection is configured.

## API summary

- `GET /api/health`: app version, Git commit, build date, and HA configuration status.
- `GET /api/home-assistant`: connection configured flag and non-secret entity IDs.
- `POST /api/home-assistant/capture`: capture image and configured states.
- `GET /api/measurements`: measurements, newest first.
- `POST /api/measurements`: multipart manual measurement and optional image.
- `GET /api/sessions`: session list and capture status.
- `POST /api/sessions`: start a session; `PATCH` updates its name and interval.
- `POST /api/sessions/{id}/pause`, `/resume`, `/finish`, `/capture`, `/analysis`, `/video`.
- `DELETE /api/sessions/{id}` and `DELETE /api/measurements/{id}` soft-delete records; matching `/restore` actions recover them.
- `GET /api/sessions/{id}/analysis` and `/video`: read the selected analysis or download the MP4.
- `GET /api/images/{filename}`: stored original or annotated image.

The API and UI are intended for a trusted private deployment. Do not expose the app publicly without adding authentication and access control.
