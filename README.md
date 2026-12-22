# HA Fermentation Timelapse

## Fermenta web app (Coolify)

The standalone web journal lives in [`webapp/`](webapp/); the Home Assistant plugin remains in `custom_components/fermentation_timelapse/`. Deploy the repository directly with Coolify using the root `Dockerfile`, expose port `8000`, and attach a persistent volume at `/data`. The container builds the React frontend and Python API in separate stages. SQLite migrations run at startup; measurement records and original/annotated photos are stored under `/data`.

The web journal opens on **Sessions**, ordered with the newest session first. Session cards fill each row from left to right before continuing on the next row. Open **Elaboracions** from the sidebar to group sessions by panettone, loaf, or other bake. Elaboration cards fill each row from left to right before continuing on the next row. Elaborations have unique four-character IDs (without I, O, or 0), shown in a separate badge color; their session membership can be changed at any time. The elaboration cards show up to six grouped sessions in two columns, filling each row from left to right; the detail page shows one full-width session per row on phones. Clicking any session or elaboration ID copies it to the clipboard and shows “Copiat!” without opening the card. A persistent sidebar also links to elaborations, growth analysis, and recoverable trash. Each screen has its own URL, so browser back and forward navigate through the screens visited in the app. Every session has a unique four-character ID (without I, O, or 0), shown as a large, high-contrast badge beside its name in cards, detail pages, growth analysis, and trash; IDs are assigned to existing sessions during startup migration and stay reserved after soft deletion. Rename any session regardless of its status. Create multiple sessions with their own Blink camera, capture interval, and image rotation (none, 90° right, 90° left, or 180°); pause/resume/finish them, change settings, capture immediately, and upload existing photos manually. The first detected camera is selected by default. A single Sync Module handles one request at a time, so overlapping session captures are serialized and retried after Blink's cooldown or a temporary camera outage. Change the orientation of any saved photo from its session viewer; this rebuilds its annotation and timelapse frame from the untouched original without affecting other photos, then refreshes the displayed image immediately. The session timeline uses one fixed-position frame viewer with a slider and previous/next controls; it shows the selected photo at its natural aspect ratio and lets you rotate or delete that photo without listing every capture below it. The slider stays pinned near the bottom of the screen while browsing tall photos. You can draw a session-wide crop on the first photo; it is applied to saved and future WebP frames, reducing their pixel count and file size while keeping full originals available. If growth analysis is configured, the crop must include its box and analysis recalculates automatically. The selected rotation is applied to saved captures, annotations, analysis frames, and timelapse frames. Measurements and sessions can be soft-deleted and restored. Growth analysis is available for every session: after its first photo, draw the measurement box, rotate it in one-degree steps to follow a tilted container, nudge its position in four directions, and mark the current surface line with touch or a mouse. The backend rectifies that angled region before measuring and maps annotations back onto the full photo. The calibration scales to photos of different aspect ratios and recalculates the entire session whenever it changes. Its three detector series share one colored chart, with the scale extending below x1.00 when the estimated surface falls. The light-threshold detector adapts its gray cutoff to each photo's brightness. The analysis page provides a slider to inspect each active processed capture and switch between its original and three Python annotations; deleted photos are hidden from this page and its counts. Recalculating after calibration or photo changes resets the active baseline. Generate and download an MP4 timelapse from a session. Photo cards and sliders show the stored size of the image variant being displayed.

Elaborations and sessions have an optional notes/description field with a small Markdown editor: use the toolbar or Markdown for bold, italics, headings, and ordered or unordered lists. Notes are saved with the record and rendered as formatted text on its detail page. The session chooser shows each session's start and finish time (for an unfinished session, its current status) and start date. Each session can belong to only one elaboration; the chooser disables sessions already assigned elsewhere. Elaborations are ordered by the latest activity among their sessions, with the newest first.

From an elaboration detail page, you can permanently delete the elaboration after confirmation. Its sessions are unassigned and kept with all photos, measurements, videos, and growth analyses intact.

The app connects directly to Blink with `blinkpy`, including its email/SMS verification flow; it does not need Home Assistant or HA entities. Enter the Blink account in the sidebar after deployment. From the Blink connection panel, choose a camera and request a test photo; the preview is not added to the journal and shares the one-minute snapshot limit. If Blink temporarily returns no cameras, wait for the Sync Module to start and press **Torna a buscar càmeres**; this reuses the saved Blink connection without another login or 2FA. Captures retry discovery if the selected camera is missing. The app persists the refresh token under `/data`, keeps the password out of persistent storage, requests interval snapshots directly, and records the camera's temperature, Wi-Fi signal, battery and motion/armed states. The saved annotated photo displays the measurement temperature. Manual uploads preserve their source bytes and EXIF metadata; new Blink captures, session frames and annotated/analysis images use full-resolution WebP at quality 82. Existing JPEG files remain readable. Manual sessions and uploads also work without a Blink connection. The API is available at `/api/blink`, `/api/sessions`, `/api/measurements`, and `/api/health`. The app version increments on each commit and is displayed in the UI; Coolify supplies the deployed commit and the Dockerfile generates the build date.

ChatGPT can connect to the same API through the authenticated MCP endpoint at `/mcp`. MCP operations are generated from the JSON API schema, so session, elaboration, measurement, Blink, analysis and lifecycle behavior is shared with the web UI. It can list, create, update, move sessions between, and delete elaborations; removing an elaboration preserves its sessions and historical data. Session lookup includes its elaboration and can filter by elaboration code or UUID. The integration uses one full-access OAuth grant for all actions, with public OAuth clients using PKCE and no client secret, plus photo tools that return viewable images. Configure `MCP_ACCESS_PASSWORD` in Coolify, then add `https://fermentation.repou.dev/mcp` in ChatGPT's web app settings. See [ChatGPT MCP deployment](docs/web-deployment.md#chatgpt-mcp-access) and [MCP architecture](docs/web-architecture.md#chatgpt-mcp-connection).

See the step-by-step [Coolify deployment tutorial](docs/tutorial-coolify.md), [deployment reference](docs/web-deployment.md), [architecture](docs/web-architecture.md), and [development guide](docs/web-development.md). Repository conventions and the local version-bump commit hook are described in [AGENTS.md](AGENTS.md).

Local web app commands:

```sh
npm ci --prefix webapp/frontend
npm run web:check
npm run web:build
python -m pip install -r webapp/backend/requirements-dev.txt
npm run web:test
npm run web:lint
```

To run locally, start the API with `uvicorn main:app --app-dir webapp/backend --reload` and set `DATA_DIR` to a writable directory. Coolify builds the root Dockerfile directly. There are no GitHub Actions workflows; build the Home Assistant plugin ZIP locally with `npm run package`.

Home Assistant custom integration (`fermentation_timelapse`) for capturing timestamped fermentation camera sessions.

For the Blink Outdoor 4 setup, follow the [Catalan step-by-step camera guide](docs/guia-blink-outdoor-4.md). It explains Blink account/2FA setup, camera selection, a battery-conscious capture interval, and how to check the first real snapshot.

## Install

1. Add this repository to HACS as a custom **Integration**, or unpack `ha-fermentation-timelapse.zip` into your Home Assistant configuration directory so `custom_components/fermentation_timelapse/` is created.
2. Restart Home Assistant.
3. Add **Fermentation Timelapse** under Settings → Devices & services. Add one entry per fermenter; no YAML or manual helper setup is required.

The integration writes to `/media/fermentation_timelapse` by default. The selected directory must be writable. Original camera JPEG data stays in that private directory and is served only through authenticated Home Assistant APIs.

## Current capabilities

The current development build provides config/options flows, read-only sensor entities (controls are in the sidebar panel), session start/pause/resume/finish, scheduled/manual snapshots, camera-linked sensor discovery plus arbitrary configured sensors recorded in frame metadata, CSV export and time-series charts, optional light control, Blink/Generic/custom capture adapters, CSV export, atomic metadata, restart recovery, configurable free-space and retention policies, persistent rotating structured logs, authenticated WebSocket/HTTP APIs, a Lit sidebar panel, MP4 generation with `libx264` verification/progress/decode validation, authenticated frame/video downloads, and redacted diagnostics ZIP export. The panel includes searchable/date-filtered history, editable session names and notes, explicit deletion confirmation, frame date navigation, playback, first/last and selected-frame comparisons, lazy session thumbnails, sensor plots tied to frame selection, runtime capture/FPS settings and informational configuration sensors, manual diagnostic probes, an on-demand timelapse preview for active sessions, and optional user-triggered live video only when the selected camera supports streaming. The Fermentació sidebar also supports a one-off in-memory photo preview that does not enter a session, plus configurable 0–359° image rotation in the viewer and generated MP4; original JPEG captures remain unchanged. When Blink Plus reports an already-running live view, capture reads the current camera image without sending another wake/snapshot action. Blink capture calls are serialized and spaced to respect the five-second minimum documented by Home Assistant.

Growth analysis starts after the user calibrates the first session photo with a box and an initial surface line. Three classical detectors estimate visible height relative to that line; normalized calibration coordinates work across photo dimensions, and changing the calibration recalculates the session. Results are stored by stable session ID and analysis version, with duplicate-image detection and annotated photos. Read [docs/mesura-creixement.md](docs/mesura-creixement.md) for controls and interpretation limits. The feature is experimental and has not been validated across different jars/cameras.

Freshness cannot be proven if the source camera exposes cached stills; identical frames are preserved and flagged in logs. The integration prefers a system `ffmpeg` executable. The official Home Assistant Core Container image installs FFmpeg; the pinned `imageio-ffmpeg` wheel is a fallback for compatible glibc Linux x86_64/aarch64 systems. The fallback binary and encoder were exercised locally on aarch64, but HA OS, custom container images, and physical cameras have not been tested. See the [official Home Assistant image build](https://github.com/home-assistant/docker/blob/master/Dockerfile) and [imageio-ffmpeg platform notes](https://github.com/imageio/imageio-ffmpeg#readme).

## Development and verification

```sh
npm ci
npm run check
npm test
npm run package
uv sync --extra test
uv run python -m pytest -q
uv run ruff check custom_components tests
```

`npm run package` builds the Lit frontend and writes `ha-fermentation-timelapse.zip`. Run linting, tests, and validation locally with the commands above. See [SPEC.md](SPEC.md), [PLAN.md](PLAN.md), and [technical architecture](docs/architecture.md). Real Blink and Home Assistant OS/Container hardware checks remain manual.
