# Web app architecture

The standalone application lives in `webapp/`, separate from the Home Assistant integration in `custom_components/fermentation_timelapse/`. The web app talks directly to Blink with the same `blinkpy` library used by Home Assistant Core; it does not call Home Assistant or depend on HA entities.

## Runtime shape

```text
Browser (React + TypeScript)
        │ /api/*
        ▼
FastAPI (Python) ───── Blink cloud API (blinkpy)
        │
        ├── SQLite: /data/fermentation.sqlite3
        ├── Blink refresh token: /data/blink_auth.json
        └── Captures, analysis, video: /data/sessions/ and /data/measurements/
```

Coolify builds the root Dockerfile. The first stage compiles the React app; the Python stage installs the API dependencies and includes the generated static files. FastAPI serves both the API and frontend on port `8000`. No external image registry or separate CI/CD system is required.

## Blink connection and credentials

The user connects Blink in the app's sidebar with the Blink account email and password. If Blink asks for verification, the app requests its email/SMS code and completes the 2FA flow. Credentials are held in memory during login and are not written to disk or sent to the browser after submission. The app persists only the refresh-token data and hardware identifier in `/data/blink_auth.json` with owner-only permissions; this lets the connection survive container restarts. The user can disconnect and remove that file from the same settings modal.

The globally selected camera is stored in `/data/blink_settings.json` for test previews and as a fallback for older sessions. New sessions store their own camera name in SQLite and default to the first camera Blink reports. If the Sync Module is powered off and the device list is temporarily empty after powering it on, use **Torna a buscar càmeres** in the Blink panel after it has started. This refreshes devices through the existing authenticated `blinkpy` client and does not repeat login or 2FA. Captures also retry device discovery when the selected camera is missing. A discovery or snapshot error leaves the saved Blink session intact. Direct captures use `blinkpy` to request a new snapshot, then read camera temperature, Wi-Fi signal, battery level/state, motion state, and armed state. The HTTP session uses pinned `curl_cffi` with the Safari iOS TLS profile because Blink's OAuth edge rejects the standard `aiohttp` client fingerprint; the same session carries cookies across the login, 2FA, token, and camera API requests. The original sensor readings are retained in each measurement's `sensors` object; Fahrenheit is normalized to Celsius for the standard temperature field. Blink camera sensors update with image requests and should be treated as a snapshot of the device state, not continuous telemetry. Space captures at least 60 seconds apart; longer intervals are preferable for battery and cloud request load.

`blinkpy` is a community library that implements Blink's cloud API, not an official Blink SDK. Keep both `blinkpy` and `curl_cffi` pinned, and verify the full OAuth flow when upgrading either dependency. The app does not call Home Assistant or make runtime behavior depend on it.

## Measurement lifecycle

Manual entry and direct Blink capture use the same validation and persistence path. A record stores its timestamp, temperature, humidity, Wi-Fi signal and SSID, battery, pressure, notes, arbitrary sensor states and attributes, plus image metadata. Manual uploads retain their original bytes. Blink JPEG snapshots are recompressed at quality 84 with JPEG optimization and progressive encoding, preserving their pixel dimensions; session frames and temperature-annotated derivatives are stored as optimized quality 86 JPEGs. Image metadata records both incoming and stored byte sizes. Images are bounded to 15 MB and decoded before storage.

SQLite migrations execute on startup and are also called from the container command before Uvicorn starts. Keep them idempotent and add a migration version when evolving persisted schemas. Store every mutable file under `DATA_DIR`; Coolify must mount `/data` persistently.

## Sessions, analysis, and timelapse

The web app owns the full session lifecycle: create, pause, resume, finish, rename in any status, change the capture interval, camera and image rotation, capture now, and soft-delete or restore. Each session has a unique four-character `session_code` drawn from an alphabet that omits I, O and 0. Migration 9 assigns codes to existing sessions and creates a unique SQLite index; codes remain reserved after soft deletion. The API returns codes with session records, and the UI shows them in session cards, detail pages, growth selectors and trash. Multiple sessions can run at once, each with its own camera. Migration 8 adds the nullable camera name to session records; existing sessions continue using the Blink panel's selected camera. Blink requests share a process-wide lock because a Sync Module can handle one camera request at a time. The scheduler processes due sessions sequentially; requests blocked by Blink's one-minute snapshot throttle or a temporarily missing camera are deferred and retried, rather than losing the session. The session timeline shows one selected capture in a fixed-position frame viewer with a range slider and previous/next controls; it does not render a second, unbounded list of every photo. The selected frame's readings and soft-delete action stay available in the viewer. Photo elements use their source aspect ratio and scale to the available width without cropping. App screens use distinct browser paths (`/sessions`, `/sessions/{id}`, `/growth/{id}`, `/measurements`, and `/trash`) and the History API, so back and forward navigate within the app and each screen can be reloaded directly. New photos save their applied rotation on the measurement. Users can change an individual saved photo's orientation from its original image in the session viewer or Quadern; this rebuilds the annotated image and session frame without changing the saved original or other photos. A per-image update timestamp changes its browser URL, and mutable image endpoints disable caching so the corrected photo appears immediately. Changing the first session frame clears its growth calibration so it can be drawn again against the corrected image. When Blink is connected, a backend scheduler requests a new photo and sensor snapshot on each interval. When it is not connected, users can still create sessions and upload existing photos and readings manually. Session records and measurement records use `deleted_at` for recoverable deletion. Deleting a session hides its active measurements too; restoring that session restores those linked records while preserving individually deleted measurements.

Session photos are normalized to JPEG under `/data/sessions/<session-id>/captures/`; the original upload and temperature-annotated derivative remain under `/data/measurements/`. Growth analysis is available to every session after the user draws a box around the measured region and marks its initial surface on the first photo. The backend stores normalized box coordinates and the normalized line in SQLite (`growth_box_json`, `growth_surface_y`), then scales them to each photo's own dimensions. Migration 5 adds these fields and makes existing sessions eligible for analysis. Saving a changed calibration resets and recalculates all active frames. New captures use the same calibration incrementally. The three built-in detectors (`brightness_threshold`, `brightness_edge`, and `bright_pixels`) track transitions in either direction near the previous reliable surface, so they avoid latching onto the container's bottom edge and a falling surface can produce a factor below x1.00. Before analysis, the backend aligns each session frame to the saved temperature-annotated photo's orientation, so detector overlays match the image orientation shown elsewhere in the journal. Versioned results and annotated frames live under `/data/web/analysis/<session-id>/<algorithm-version>/`. The growth view shows one multicolor relative-growth chart with a shared x1.00 reference, followed by a single-frame viewer with a slider for moving across captures and tabs for the original and three Python annotations. Soft-deleted photos remain reviewable in this viewer with an explicit deleted label, but they are excluded from active chart and processed-photo counts. If the set or orientation of active photos changes, the view marks results stale. Re-running the analysis recalculates active frames from the saved calibration and retains deleted-frame annotations in a separate archive.

The session page can generate an MP4 timelapse with a timestamp, elapsed-time, and temperature overlay. The runtime image installs FFmpeg locally; generated videos and temporary render files are kept under that session's `/data/sessions/<session-id>/` directory. No external video or algorithm service is used.

## API summary

- `GET /api/health`: app version, Git commit, build date, and Blink connection status.
- `GET /api/blink/status`: connection, 2FA state, selected camera, and available camera names.
- `POST /api/blink/preview`: request an uncatalogued test photo from the selected camera; uses the normal snapshot throttle.
- `POST /api/blink/login`, `POST /api/blink/2fa`: connect and complete Blink verification.
- `POST /api/blink/refresh`: refresh the camera list with the current saved Blink session, without logging in again.
- `PUT /api/blink/camera`, `DELETE /api/blink/connection`: select camera or disconnect.
- `POST /api/blink/capture`: capture directly from Blink.
- `GET /api/measurements`: measurements, newest first, with byte sizes for stored original, annotated, and session-frame files when available.
- `POST /api/measurements`: multipart manual measurement and optional image.
- `PUT /api/measurements/{id}/rotation`: apply an individual photo orientation (0, 90, 180, or 270 degrees) from its untouched original.
- `GET /api/sessions`: session list and capture status.
- `POST /api/sessions`: start a session with its camera, interval, and image rotation; `PATCH` updates those settings.
- `POST /api/sessions/{id}/pause`, `/resume`, `/finish`, `/capture`, `/analysis`, `/video`; `PUT /api/sessions/{id}/growth-calibration` saves a normalized measurement box and initial surface line and recalculates the session.
- `DELETE /api/sessions/{id}` and `DELETE /api/measurements/{id}` soft-delete records; matching `/restore` actions recover them.
- `GET /api/sessions/{id}/analysis` and `/video`: read the selected analysis or download the MP4.
- `GET /api/images/{filename}`: stored original or annotated image.
- `GET /api/analysis-images/{session_id}/{version}/{filename}` and `/api/session-captures/{session_id}/{filename}`: read detector annotations and original session captures.

Keep the site behind HTTPS and the configured Coolify access control because the browser can start captures and the server stores a Blink refresh token.
