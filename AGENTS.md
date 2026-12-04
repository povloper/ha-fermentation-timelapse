# Repository guide

## Project boundaries

- `custom_components/fermentation_timelapse/` is the existing Home Assistant plugin. Keep its behavior, package ZIP, and release files independent from the web app.
- `webapp/` is the new standalone fermentation journal. New web features belong there, not in the HA integration.
- The root `Dockerfile` is the web deployment artifact. Coolify builds it from this repository and mounts persistent storage at `/data`.
- Do not add GitHub Actions, CI providers, registry publishing, compose stacks, or extra deployment services. Keep the existing workflow for the HA ZIP unchanged.

## Web app architecture

- `webapp/frontend/` contains the React + TypeScript client, built with Vite.
- `webapp/backend/main.py` contains the FastAPI API and serves the built client from `webapp/backend/static/` in the container. That directory is generated and ignored; edit source under `webapp/frontend/` instead.
- SQLite and all uploaded/captured image files live under `DATA_DIR` (default `/data`). Do not put mutable application data in the repository or container image.
- Apply schema changes through the startup migration function. Migrations must be safe to run on every process start and preserve existing records.
- Measurement readings and arbitrary extra sensor samples belong in SQLite. Keep the untouched uploaded image and create a separate annotated derivative. The temperature annotation must stay visible on every image-backed measurement.
- Home Assistant credentials are supplied as runtime environment secrets. Never return the token to the browser or log it. Keep the manual measurement flow usable when Home Assistant is not configured.
- When `HA_CAMERA_TRIGGER_SERVICE` is configured, invoke it before fetching the camera proxy image, then sample sensor states after the image request so camera sensors can refresh. Keep trigger actions optional for non-Blink cameras.
- Keep algorithm versions in application code and data; do not make runtime behavior depend on an external version service.

## Versioning and commits

- The web UI version comes from `webapp/frontend/package.json`. Bump that manifest and its lockfile for every code or documentation change before committing; the local `.githooks/pre-commit` hook does this and stages the version files automatically. Keep this rule in force for future assistant changes.
- Coolify supplies `SOURCE_COMMIT` at runtime for the health response. The Dockerfile generates the UTC build date; do not make operators configure version, commit, or build-date variables by hand.
- Coolify production should follow `main` and use Deploy on push so each pushed commit is deployed automatically.
- Commit changes locally when requested. Never push to `origin` unless the user explicitly changes that instruction.

## Local checks

Install frontend dependencies with `npm ci --prefix webapp/frontend`; install backend development dependencies with `python -m pip install -r webapp/backend/requirements-dev.txt`.

- `npm run web:check`: TypeScript checks.
- `npm run web:build`: production frontend build.
- `npm run web:test`: backend API/storage tests.
- `npm run web:lint`: Ruff checks for the backend.
- `npm test`: existing Home Assistant frontend tests.
- `uv run python -m pytest -q` and `uv run ruff check custom_components tests`: existing plugin checks.

Run the relevant checks after changing a subsystem. Do not claim a Docker build was verified unless the root Dockerfile was actually built.

## Documentation expectations

Update the relevant `docs/web-*.md` pages and README whenever a feature, environment setting, API contract, storage field, migration, or local workflow changes. Explain how to configure and operate the feature, not only its internal design.
