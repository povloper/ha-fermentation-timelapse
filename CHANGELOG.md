## 0.2.16

- Start the visible-height chart axis at x1.00 and draw the series lines above, rather than underneath, the point markers.

## 0.2.15

- Render the growth chart with responsive HTML/CSS marks instead of SVG primitives so Home Assistant consistently paints the curves and points.

## 0.2.14

- Make every reliable growth measurement visible as a chart point, even when unreliable frames split the line into gaps; improve chart grid and method legend.

## 0.2.13

- Add a release-version query to the sidebar panel module URL so Home Assistant browsers load updated panel code after an upgrade.

## 0.2.12

- Compare Blink captures with the last image across sessions and Home Assistant restarts, including previews and diagnostic captures.
- Mark identical returned images as unverified in the panel and diagnostics instead of implying that a new camera image was confirmed.

## 0.2.11

- Display temperatures with one decimal place throughout the panel, integration sensor, charts, session statistics and generated video text.

## 0.2.10

- Made frame-slider selection replace the image immediately and cancel stale authenticated media requests.

## 0.2.9

- Moved the large HH:MM capture-time overlay from the center to the selected video-overlay corner.

## 0.2.8

- Video time overlay now displays each frame's capture time as a large centered 24-hour HH:MM clock without the date.

## 0.2.7

- Removed the duplicate last-capture image from the current-session column.

## 0.2.6

- Added a history action to recover an unfinished session when automatic restart recovery did not attach it.

# Changelog

## 0.2.0
- Add authenticated Home Assistant sidebar, session history and frame exploration.
- Add camera adapters, session recovery, retention, sensor CSV and H.264 video validation.
- Add persistent redacted diagnostics, manual probes, log controls, and a HACS/ZIP release build.
- Enforce Blink's documented five-second minimum between snapshot actions and hide live-view controls when the camera integration does not support streaming.
- Add a Blink Outdoor 4 setup and troubleshooting guide, included in the release ZIP.
- Expand startup diagnostics with the selected camera adapter, entity availability, dependencies and encoder checks; keep the manager running if Home Assistant refuses to unload a platform.
- Allow additional sensor entities to be selected and include their per-frame readings in metadata, charts, CSV exports and sensor diagnostics.
- Record safe before/after values for configuration changes, and scope Home Assistant logger-level changes to the selected fermenter.
- Run Python package metadata and bundled FFmpeg discovery in Home Assistant's executor to avoid blocking the event loop during startup.

## 0.1.0
- Initial integration skeleton with config flow, capture sessions and persistent JSONL logs.

## 0.2.1
- Add an authenticated, in-memory still preview that can be taken from the Fermentació sidebar without creating or changing a timelapse session.
- Add 0–359 degree viewing and video rotation while preserving original camera JPEGs.
- Resolve sidebar media through the same validated session resolver used by frame browsing to improve downloads and image access.

## 0.2.2
- Load authenticated images, thumbnails and MP4 files through bearer-authenticated requests, and download protected exports through authenticated fetches. This fixes broken photo and download links in the sidebar panel.

## 0.2.3
- Route sidebar session controls through an authenticated WebSocket action command and show an in-progress state; keep HA services available for automations with proper async handlers.
- Keep the device page informational by loading sensors only and removing legacy switch, number and button entities.
- Add read-only sensors for capture interval, FPS, rotation, capture method, camera entity and storage path.

## 0.2.4
- Add a close/show control and a bounded preview area so the one-off camera image cannot cover the sidebar controls.

## 0.2.5
- Rotate displayed photos into a correctly sized in-memory bitmap so they fit the panel without overlap or cropping; remove the frame viewer's scroll area.
