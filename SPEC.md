# HA Fermentation Timelapse — Specification

Build a native Home Assistant custom integration (`fermentation_timelapse`, repository `ha-fermentation-timelapse`) with a sidebar panel and authenticated WebSocket API. HACS and single-ZIP installation must work without YAML, add-ons, Docker, external cloud services, or manually authored HA helpers/automations.

## Functional requirements

1. Python backend, TypeScript/Lit frontend (or well-justified alternative), official HA APIs; separated capture, session, storage, video, UI modules.
2. HACS integration repository and install ZIP containing `custom_components/fermentation_timelapse`; manifest, config/options flow, translations, compiled frontend, docs.
3. Visual multi-fermenter setup; camera and capture mode (auto, official Blink, Blink Plus, generic, custom), optional sensors, light/wait, retries, storage, interval/FPS, retention/space policies; discover associated sensors; editable later.
4. Independently reviewed Blink Plus and official Blink adapters (`blink_plus.trigger_camera`, `blink.trigger_camera`) and generic HA camera capture. Verify freshness as far as upstream APIs allow, handle delayed updates/timeouts/retries; use existing live stream where viable without persistent battery-draining streams.
5. Independent persistent sessions: ON creates unique timestamped directory/metadata and immediate frame, scheduled captures; OFF drains inflight capture and makes MP4; pause/resume; prevent duplicates/concurrency and coordinate shared Sync Modules.
6. Storage under configured media root with original photos, atomic metadata, frame id/time/elapsed/name/sensor values/status/errors; HA timezone; no fabricated unavailable sensor values.
7. MP4 H.264 generation off event loop; detect FFmpeg/encoder availability on HA OS/Container, configurable FPS/resolution/quality/overlays, source-time overlays, progress/errors/regeneration/preview, edge cases incl corrupt and zero/one frames.
8. Responsive, accessible sidebar app: active session control/status, frame browser/slider/keyboard/autoplay/zoom/compare/download/lazy thumbnails, history/filter/video/CSV/ZIP/notes/delete, sensor charts and cross-session comparisons.
9. Native switch/number/sensors/buttons, service actions, lifecycle events.
10. Restart recovery, persisted configuration, safe shutdown, atomic writes, no orphan FFmpeg, authenticated media access, path traversal defense, retention and disk limits, recoverable capture failures.
11. Complete Catalan, Spanish, English frontend/config/entity translations.
12. README/technical docs/MIT/changelog/CI/HACS+hassfest/lint/Pytest/frontend tests/reproducible build/package ZIP.
13. Acceptance is all above installed and verified; simulated and real-hardware evidence clearly distinguished.
14. Structured persistent logs at DEBUG/INFO/WARNING/ERROR/CRITICAL, configurable without restart; HA logging integration; correlation IDs and detailed timing/results/exceptions. Global and session JSONL/human logs with rotation/compression/retention. Sidebar log explorer with live updates, filters, pagination, exports, clearing and cross-links; per-session diagnostic summaries and manual probes; redacted diagnostic ZIP excluding media by default. Tests cover logging, rotation, filtering, export and redaction.

## Safety and truthfulness
Never publish private media under `/config/www`. Never claim hardware compatibility without real tests. Keep credentials out of logs and diagnostic bundles. Never auto-delete active sessions. Failures must be visible and logged, not swallowed.

## Detailed acceptance matrix

### Configuration fields
Every fermenter entry must configure its display name and camera using HA entity selectors; capture adapter (`auto`, official Blink, Blink Plus, generic camera, custom service); optional temperature, humidity, battery and Wi-Fi entities; optional switch/light plus post-light delay; retry count, retry delay and timeout; output directory; default interval and FPS; retention age and total-space policy. Options must edit the same fields later. Associated camera sensor discovery should identify device-registry-linked readings. Entries for independent cameras must remain independent.

### Capture and session behavior
Start creates a collision-resistant, local-time-named folder and UUID, persists initial metadata, captures a first frame immediately and schedules subsequent work. Pause keeps the same folder; resume continues it. Finish waits for inflight work, stops scheduling, persists final metadata and starts an asynchronous video task. Simultaneous calls are serialized. Cameras sharing a Blink Sync Module must not be triggered in parallel. Capture failures are recorded with operation IDs and do not silently terminate scheduled sessions. No active session is subject to retention cleanup.

Each source JPEG is kept byte-for-byte. Metadata uses atomic replacement, HA timezone-aware timestamps, and per-frame capture time, elapsed time, sensor values/units/read times, adapter, attempt/result, file, hash, dimensions/size where available, and freshness verification state. Missing/unavailable sensors are omitted. CSV is exportable.

### MP4 and media API
The MP4 must be H.264/yuv420p for broad browser support. Runtime dependency checks must enumerate FFmpeg encoders and report unavailable H.264 support. Work must not block the HA event loop. Output must be decode-tested before success and replaced atomically. Preserve source frames. Zero valid frames report a visible error; one frame remains a valid video. Corrupt JPEGs are logged and skipped. Support regeneration at alternate FPS without recapturing. Overlay controls must cover source timestamp, elapsed time, configured sensor values, position, font scale and color; show exact original capture timestamps. Preview should not interrupt session capture.

Private frame, video, CSV, ZIP and diagnostics retrieval must use authenticated HA HTTP/WS routes, never `/config/www`. Every client-supplied path segment must be validated and resolved beneath the chosen session. ZIP session export includes originals, metadata, sensor CSV and video when present.

### Sidebar behavior
The app must work at phone, tablet and desktop sizes and follow HA light/dark CSS variables. Session controls expose selected fermenter, ON/OFF, pause/resume, interval/FPS, session name, latest capture and timestamp, next-capture countdown, elapsed duration/count, selected sensors, free space, errors, manual capture and supported live stream.

The frame browser supports active and historic sessions; selected time and elapsed values; keyboard/first/previous/next/last/date selection; autoplay speed; zoom/fullscreen; two-frame and first-vs-last comparisons; individual image download; progressive loading and thumbnails. History supports fermenter/date/name search, representative thumbnail, start/end/duration/count, average/min/max temperature, video state and inline playback, download/regeneration, CSV and full ZIP exports, notes/rename, and explicit-confirmation deletion. Charts for configured sensors link the nearest frame and permit cross-session comparison.

### HA integrations
Expose switch, interval and FPS numbers; state/count/duration/last/next/video/sensor readings; capture and regenerate buttons. Services cover start, stop, pause, resume, capture, generation. Fire events for session start, frame success/failure, session finish and video success/failure.

### Reliability, security and operations
Recover and resume or safely pause sessions after restart with originals intact. Cancel schedulers and subprocesses on unload; never leave FFmpeg orphaned. Retention excludes active folders and honors free-space reserve. Configuration/media routes enforce HA authentication and role appropriate to the action. Logs redact credentials, tokens, cookies, authorization and custom action payloads. No blanket exception may hide a failure without a persistent structured record.

### Observability
Each structured event carries millisecond timestamp, level, component, fermenter/session/operation IDs, message, duration/result, structured technical fields and stack trace when relevant. Capture logs include scheduled/actual timing, selected camera/adapter/action, latency, retries, stale/hash status, JPEG validation/dimensions/hash/bytes, sensor age and next schedule. Video logs include frame counts/valid counts/order/resolution/FPS/quality/overlays/codec/encoder/command/progress/stdout/stderr/exit/validation/output metadata/cleanup.

Persist readable human logs and JSONL globally and by session, rotate/compress/retain them, and expose runtime level control without restart. Sidebar logs support realtime tail/autoscroll/pause, text/level/fermenter/session/component/date/operation/result filters, severity colors, expanded technical records/stack traces, copy and export/clear actions, pagination/virtualization, counters, and links from session/frame/video views. Session diagnostics summarize success rates, timings, retry/error counts, storage by class, output properties and absolute paths. Manual probes cover camera, fresh image, sensors, storage, permissions, FFmpeg, sample generation, session/frame/video validation and free space. A shareable redacted ZIP includes environment/config/entity state/logs/session metadata/FFmpeg/inventory/probes; media is excluded by default with explicit opt-in.

### Quality gates and truthfulness
Tests must cover capture simulation, session restart/concurrency/errors, JPEG/MP4 edge cases, route traversal/auth, diagnostic persistence/rotation/filter/export/redaction and frontend behavior. Build must be reproducible and ZIP contents independently verifiable. HACS validation, hassfest, Python/TS lint and all test suites must pass. Distinguish synthetic tests from real Home Assistant OS/Container and Blink Outdoor 4 tests; never claim the latter without physical verification.
