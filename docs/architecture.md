# Technical architecture

The integration owns one `Manager` per config entry (one fermenter). Session lifecycle, camera capture, filesystem operations, FFmpeg generation, diagnostics logging, and the Lit sidebar are separated into the manager, capture adapter, storage module, video generator, authenticated media view, diagnostic logger, entity platform, and frontend modules.

The capture adapter uses Home Assistant's camera image API, selects `blink.trigger_camera` or `blink_plus.trigger_camera` when the entity registry identifies either platform, and supports generic cameras and a configured custom action. Blink actions are serialized and spaced at least five seconds apart, matching Home Assistant's documented Blink rate limit and avoiding overlapping Sync Module work. If Blink Plus already reports `live_view_state=streaming`, the adapter reads a frame through the camera entity without requesting another snapshot. The current upstream camera implementation returns a live frame in this state. Hashes and HA entity update times are recorded; identical images are preserved because the scene may genuinely be unchanged. The panel only shows a live-view control when Blink Plus or the camera entity reports stream support; the official Blink integration does not expose live viewing.

The session scheduler, manual capture button, switch, and pause/finish actions share a per-manager lock. End/pause waits for an in-flight frame before changing session state. `running` sessions recover and resume scheduling; paused sessions remain paused. Finished sessions with interrupted video generation are queued again after restart. Automatic encoding runs in tracked background tasks; unload cancels every task and child process. Video generation is serialized per manager, uses a verified `libx264` encoder, emits FFmpeg progress, decodes the output to validate it, and atomically replaces the final MP4. Active-session previews use a separate `preview.mp4` artifact. Optional arbitrary sensor entities are sampled into each frame record and CSV column, then charted by entity ID alongside the standard temperature, humidity, battery and Wi-Fi sensors.

The Lit sidebar communicates over authenticated Home Assistant WebSockets. Session/frame and paginated log records use WebSocket commands. Photos, videos, and diagnostic archives use `HomeAssistantView` routes requiring an HA-authenticated request. Media route path segments are allowlisted and resolved beneath a session directory. Administrative deletion, log clearing, runtime settings and diagnostic probes check Home Assistant administrator access. Persistent log writes run in the executor; queued records are flushed before unload, export, and deletion. Diagnostic bundles redact secret-bearing fields and strings and exclude original media by default.

## Storage

```text
<storage>/
  logs/integration.jsonl
  logs/integration.log
  logs/errors.log
  <entry_id>/<timestamp>_<session_id>/
    metadata.json
    frame_pages/*.json
    sensors.csv
    captures/*.jpg
    logs/session.jsonl
    logs/session.log
    logs/captures.log
    logs/video.log
    logs/ffmpeg.log
    timelapse.mp4
    preview.mp4
```

Metadata is atomically replaced. Captured JPEG bytes are written unchanged. Frame pages let the sidebar fetch small windows from long sessions. A low free-space reserve stops new captures with a recorded error. Retention removes oldest completed session directories only; active sessions are skipped.

## FFmpeg dependency

The integration prefers a system `ffmpeg` executable, then falls back to the pinned `imageio-ffmpeg` wheel. The official Home Assistant Core Container image installs FFmpeg in its Alpine base ([official Dockerfile](https://github.com/home-assistant/docker/blob/master/Dockerfile)); the fallback wheel supports compatible glibc Linux x86_64/aarch64 platforms ([platform notes](https://github.com/imageio/imageio-ffmpeg#readme)). Encoders are checked at runtime, and encoding fails with a logged diagnostic if `libx264` is missing. Synthetic JPEGs were encoded and decoded locally through the fallback on aarch64/glibc. HA OS, custom container images, and physical cameras have not been tested.

## Verification boundaries

The test suite exercises capture adapters, session recovery and concurrency, FFmpeg generation/validation, the config-entry setup/unload lifecycle with the official `pytest-homeassistant` package matching Home Assistant Core 2026.11.3, diagnostic tools, authenticated endpoint path rules, and panel behavior in a browser DOM. Hassfest runs against the current Home Assistant Core checkout. These checks do not replace an installation on a user's live Home Assistant instance.

No physical Blink Outdoor 4, official Blink camera, or Blink Sync Module was available. Blink freshness and active live-stream reuse have only been tested with simulated state/capture behavior and reviewed against the current upstream [Blink Plus camera implementation](https://github.com/akramercury/ha-blink-plus/blob/main/custom_components/blink_plus/camera.py). An image that cannot be distinguished from a cached response is explicitly flagged rather than dropped. HA OS/Container installation, actual HACS execution, browser-specific HLS playback and a live Blink camera remain unverified.
