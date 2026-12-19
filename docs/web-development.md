# Web app development

## Prerequisites

- Node.js 22 or newer and npm.
- Python 3.12 or newer.
- FFmpeg for local MP4 timelapse generation (the production Docker image installs it).
- The pinned `blinkpy` package is installed with the backend requirements.
- The backend requirements include FastAPI-MCP and the MCP Python SDK for the remote chat endpoint.
- Keep the FastAPI and Starlette pins compatible; Starlette 1.0.1 or later contains the upstream Host-header parsing fix required for public OAuth/MCP routes.
- For a container build, Docker or a Coolify builder.

Install dependencies and run the local checks from the repository root:

```sh
npm ci --prefix webapp/frontend
python -m pip install -r webapp/backend/requirements-dev.txt
npm run web:check
npm run web:lint
npm run web:test
npm run web:build
```

Run the API locally with a writable data directory:

```sh
DATA_DIR=./.local-data uvicorn main:app --app-dir webapp/backend --reload
```

The production frontend build is written to `webapp/backend/static/`, which is generated and ignored by Git. Do not edit that output; edit `webapp/frontend/src/` and rebuild.

The repository configures `.githooks/pre-commit` locally. Every code or documentation commit must increment the web app patch version; the hook stages `webapp/frontend/package.json` plus its lockfile automatically. On a fresh clone, enable the same hook with `git config core.hooksPath .githooks`. The hook requires Node.js. Push production commits to `main`; Coolify watches that branch and deploys the latest push. Never push without the user's explicit request.

## Extending the application

- Add frontend components and behavior under `webapp/frontend/src/` and update TypeScript checks/tests as needed.
- Add API behavior and persistence under `webapp/backend/`. Validate uploads and inputs at the API boundary.
- Add or update idempotent SQLite migrations before changing persisted structures. Preserve previous records.
- Keep FastAPI as the single source of truth for browser and MCP actions. MCP tools are generated from the OpenAPI JSON routes at application startup; do not maintain a second copy of CRUD or lifecycle behavior. Add route descriptions and typed request/response schemas so the generated tools are usable by a model.
- The MCP adapter in `webapp/backend/mcp_server.py` excludes only binary response routes from automatic JSON mapping. If a browser action uses multipart or binary content, add the smallest adapter that calls the existing handler and exposes its result in MCP. Keep image-returning tools as MCP `ImageContent` so a model can actually inspect a photo.
- The single-user OAuth implementation lives in `webapp/backend/mcp_auth.py`. Keep one full application scope, use OAuth dynamic client registration and refresh-token rotation, store only hashes of access/refresh tokens under `/data`, and add new auth schema through the idempotent startup migration. Never add per-tool roles or scopes. Do not log the MCP access password, OAuth codes, or tokens.
- The MCP password is `MCP_ACCESS_PASSWORD`, supplied at runtime by Coolify. `MCP_PUBLIC_URL` is optional and defaults to the production origin. OAuth discovery, registration, consent, token, and `/mcp` paths must remain reachable through HTTPS without a proxy Basic Auth challenge.
- Give each fermentation session a unique, permanent four-character `session_code`. Use only the configured ambiguity-safe alphabet (exclude I, O and 0), backfill existing sessions in a startup migration, and keep soft-deleted codes reserved with a unique database index.
- Keep **Sessions** as the app's landing screen, newest first. Keep **Elaboracions** in the sidebar for grouping sessions by bake or product. Persist groups in `elaborations` and membership in `elaboration_sessions`; each active session can belong to at most one group. Assign each elaboration its own permanent, unique four-character code from the same ambiguity-safe alphabet, backfill it for existing rows, and expose its UUID/code in the UI and API. Keep membership editable by selecting only unassigned active sessions and preserve the association when a session is soft-deleted so it returns when restored. Document API fields and add idempotent migrations when this model changes.
- Keep elaboration management in the existing JSON API so FastAPI-MCP exposes the same CRUD and membership rules automatically. Membership replacement and bulk moves must use `BEGIN IMMEDIATE`, reject duplicate or missing session references, and leave session/history rows untouched when an elaboration is deleted. Session responses should include the associated elaboration IDs/code/name; support filtering by elaboration and `unassigned`. Do not invent a persisted ordering field unless manual ordering is deliberately added to the data model.
- Keep session and elaboration descriptions as plain Markdown in SQLite; never store user-supplied HTML. If extending formatting, update the safe renderer, toolbar, and help text together. Include the start/end clock times in the elaboration session picker, and sort elaborations by newest member-session activity.
- Store the session's image rotation in SQLite and apply it to derivatives, analysis frames, and timelapse inputs while preserving the original image bytes.
- Keep session capture scheduling, interval edits, soft-delete/restore, growth analysis, and timelapse generation in the web app. Camera access uses `blinkpy` over the pinned `curl_cffi` Safari iOS transport because Blink's OAuth edge rejects standard `aiohttp` TLS fingerprints; do not reintroduce a Home Assistant bridge for web captures. Test both initial OAuth/2FA and persisted-token restore when updating either dependency.
- Keep photos and database files under `DATA_DIR`; never write durable data into the application source tree.
- Keep Blink passwords transient, persist only refresh-token data in `/data`, handle the two-factor login flow, store camera choice per session, serialize camera requests through the Sync Module lock, and retry scheduled captures after rate limits or temporary camera failures. Preserve manual sessions when Blink is disconnected.
- Keep the Blink test preview separate from journal measurements; it still requests a real camera snapshot and must respect the one-minute throttle. Show an actionable state when no cameras are returned.
- Add tests for API behavior, persistence, uploaded image handling, and rendered temperature annotations.
- Update the architecture/deployment docs and README for new configuration or externally visible behavior.
- The pre-commit hook increments the patch version and stages the manifest/lockfile. Do not push commits to `origin` without an explicit user request.
