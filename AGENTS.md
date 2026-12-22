# Repository guide

## Project boundaries

- `custom_components/fermentation_timelapse/` is the existing Home Assistant plugin. Keep its behavior, package ZIP, and release files independent from the web app.
- `webapp/` is the new standalone fermentation journal. New web features belong there, not in the HA integration.
- The root `Dockerfile` is the web deployment artifact. Coolify builds it from this repository and mounts persistent storage at `/data`.
- Do not add GitHub Actions, CI providers, registry publishing, compose stacks, or extra deployment services. The HA plugin ZIP is built locally with `npm run package`.

## Web app architecture

- `webapp/frontend/` contains the React + TypeScript client, built with Vite.
- `webapp/backend/main.py` contains the FastAPI API and serves the built client from `webapp/backend/static/` in the container. That directory is generated and ignored; edit source under `webapp/frontend/` instead.
- SQLite and all uploaded/captured image files live under `DATA_DIR` (default `/data`). Do not put mutable application data in the repository or container image.
- Apply schema changes through the startup migration function. Migrations must be safe to run on every process start and preserve existing records.
- Measurement readings and arbitrary extra sensor samples belong in SQLite. Keep the untouched uploaded image and create a separate annotated derivative. The temperature annotation must stay visible on every image-backed measurement.
- The web app authenticates directly to Blink with pinned `blinkpy` and `curl_cffi` dependencies. Keep passwords transient, persist only refresh-token data under `/data`, retain the 2FA flow, and throttle snapshot requests. Preserve the Safari iOS TLS transport: Blink's OAuth edge rejects the standard `aiohttp` client fingerprint. Home Assistant is not part of the web capture path.
- Keep algorithm versions in application code and data; do not make runtime behavior depend on an external version service.

## Versioning and commits

- The web UI version comes from `webapp/frontend/package.json`. Bump that manifest and its lockfile for every code or documentation change before committing; the local `.githooks/pre-commit` hook does this and stages the version files automatically. Keep this rule in force for future assistant changes.
- Whenever reporting a commit or push to the user, include the web UI version from `webapp/frontend/package.json`.
- Coolify supplies `SOURCE_COMMIT` at runtime for the health response. The Dockerfile generates the UTC build date; do not make operators configure version, commit, or build-date variables by hand.
- Coolify production should follow `main` and use Deploy on push so each pushed commit is deployed automatically.
- Commit and push completed changes to `origin/main` by default. Do not wait for a separate push request; only hold back a commit or push when the user explicitly asks you to.

## Local checks

Install frontend dependencies with `npm ci --prefix webapp/frontend`; install backend development dependencies with `python -m pip install -r webapp/backend/requirements-dev.txt`.

- `npm run web:check`: TypeScript checks.
- `npm run web:build`: production frontend build.
- `npm run web:test`: backend API/storage tests.
- `npm run web:lint`: Ruff checks for the backend.
- `npm test`: existing plugin frontend tests.
- `uv run python -m pytest -q` and `uv run ruff check custom_components tests`: existing plugin checks.

Run the relevant checks after changing a subsystem. Do not claim a Docker build was verified unless the root Dockerfile was actually built.

## Documentation expectations

Update the relevant `docs/web-*.md` pages and README whenever a feature, environment setting, API contract, storage field, migration, or local workflow changes. Explain how to configure and operate the feature, not only its internal design.
