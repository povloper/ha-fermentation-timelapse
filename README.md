# HA Fermentation Timelapse

Home Assistant custom integration (`fermentation_timelapse`) for capturing timestamped fermentation camera sessions.

For the Blink Outdoor 4 setup, follow the [Catalan step-by-step camera guide](docs/guia-blink-outdoor-4.md). It explains Blink account/2FA setup, camera selection, a battery-conscious capture interval, and how to check the first real snapshot.

## Install

1. Add this repository to HACS as a custom **Integration**, or unpack `ha-fermentation-timelapse.zip` into your Home Assistant configuration directory so `custom_components/fermentation_timelapse/` is created.
2. Restart Home Assistant.
3. Add **Fermentation Timelapse** under Settings → Devices & services. Add one entry per fermenter; no YAML or manual helper setup is required.

The integration writes to `/media/fermentation_timelapse` by default. The selected directory must be writable. Original camera JPEG data stays in that private directory and is served only through authenticated Home Assistant APIs.

## Current capabilities

The current development build provides config/options flows, read-only sensor entities (controls are in the sidebar panel), session start/pause/resume/finish, scheduled/manual snapshots, camera-linked sensor discovery plus arbitrary configured sensors recorded in frame metadata, CSV export and time-series charts, optional light control, Blink/Generic/custom capture adapters, CSV export, atomic metadata, restart recovery, configurable free-space and retention policies, persistent rotating structured logs, authenticated WebSocket/HTTP APIs, a Lit sidebar panel, MP4 generation with `libx264` verification/progress/decode validation, authenticated frame/video downloads, and redacted diagnostics ZIP export. The panel includes searchable/date-filtered history, editable session names and notes, explicit deletion confirmation, frame date navigation, playback, first/last and selected-frame comparisons, lazy session thumbnails, sensor plots tied to frame selection, runtime capture/FPS settings and informational configuration sensors, manual diagnostic probes, an on-demand timelapse preview for active sessions, and optional user-triggered live video only when the selected camera supports streaming. The Fermentació sidebar also supports a one-off in-memory photo preview that does not enter a session, plus configurable 0–359° image rotation in the viewer and generated MP4; original JPEG captures remain unchanged. When Blink Plus reports an already-running live view, capture reads the current camera image without sending another wake/snapshot action. Blink capture calls are serialized and spaced to respect the five-second minimum documented by Home Assistant.

Each session can opt in to incremental, low-cost dough-height analysis. Three classical detectors estimate visible height relative to that method's first reliable frame; results are stored by stable session ID and analysis version, with duplicate-image detection, background-motion checks, annotated photos and an explicit reprocess action for older sessions. Read [docs/mesura-creixement.md](docs/mesura-creixement.md) for controls, interpretation limits, and ZIP update steps. The feature is experimental and has not been validated across different jars/cameras.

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

`npm run package` builds the Lit frontend and writes `ha-fermentation-timelapse.zip`. CI runs these checks plus hassfest and HACS validation. See [SPEC.md](SPEC.md), [PLAN.md](PLAN.md), and [technical architecture](docs/architecture.md). Real Blink and Home Assistant OS/Container hardware tests remain pending.
