"""Authenticated, path-safe session media delivery."""

from __future__ import annotations

import re

from aiohttp import web
from homeassistant.components.http import HomeAssistantView

from .const import DOMAIN

SESSION_ID = re.compile(r"[A-Fa-f0-9]{32}")
FRAME_NAME = re.compile(r"[0-9]{6}_[0-9]{8}_[0-9]{6}\.jpg")
ANALYSIS_VERSION = re.compile(r"[A-Za-z0-9._-]{1,40}")
ANALYSIS_METHOD = frozenset({"brightness_threshold", "brightness_edge", "bright_pixels"})
ANNOTATION_NAME = re.compile(r"[0-9]{6}_(?:brightness_threshold|brightness_edge|bright_pixels)\.jpg")
SESSION_FILES = frozenset(
    {"timelapse.mp4", "preview.mp4", "thumbnail.jpg", "sensors.csv", "session.zip"}
)


class SessionMediaView(HomeAssistantView):
    url = "/api/fermentation_timelapse/{entry_id}/{session_id}/{filename}"
    name = "api:fermentation_timelapse:media"
    requires_auth = True

    def register(self, hass, app, router):
        self.hass = hass
        super().register(hass, app, router)

    async def get(self, request, entry_id: str, session_id: str, filename: str):
        from .manager import Manager

        manager = self.hass.data[DOMAIN].get(entry_id)
        if not isinstance(manager, Manager) or not SESSION_ID.fullmatch(session_id):
            raise web.HTTPNotFound()
        if filename not in SESSION_FILES and not FRAME_NAME.fullmatch(filename):
            raise web.HTTPNotFound()
        root = (manager.root / entry_id).resolve()
        folder = await manager.find_session(session_id)
        folder = folder.resolve() if folder else None
        if folder is None or not folder.is_relative_to(root):
            raise web.HTTPNotFound()
        if filename == "session.zip":
            import zipfile

            archive = folder / "session-export.zip"

            def build_archive():
                temporary = folder / "session-export.tmp.zip"
                with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as package:
                    for item in folder.rglob("*"):
                        if (
                            item.is_file()
                            and item not in (archive, temporary)
                            and not item.is_symlink()
                        ):
                            package.write(item, item.relative_to(folder))
                temporary.replace(archive)

            await manager.hass.async_add_executor_job(build_archive)
            candidate = archive.resolve()
        else:
            candidate = (
                folder
                / ("captures" if filename.endswith(".jpg") and filename != "thumbnail.jpg" else "")
                / filename
            ).resolve()
        if not candidate.is_relative_to(folder) or not candidate.is_file():
            raise web.HTTPNotFound()
        content_type = (
            "video/mp4"
            if filename.endswith(".mp4")
            else "text/csv"
            if filename.endswith(".csv")
            else "application/zip"
            if filename == "session.zip"
            else "image/jpeg"
        )
        return web.FileResponse(
            candidate, headers={"Content-Type": content_type, "Cache-Control": "private, no-store"}
        )


class DiagnosticDownloadView(HomeAssistantView):
    url = "/api/fermentation_timelapse/{entry_id}/diagnostics/{filename}"
    name = "api:fermentation_timelapse:diagnostics"
    requires_auth = True

    def register(self, hass, app, router):
        self.hass = hass
        super().register(hass, app, router)

    async def get(self, request, entry_id: str, filename: str):
        from .manager import Manager

        manager = self.hass.data[DOMAIN].get(entry_id)
        if not isinstance(manager, Manager) or not re.fullmatch(
            r"(?:diagnostic_[A-Fa-f0-9]{32}\.zip|logs_[A-Fa-f0-9]{32}\.jsonl)", filename
        ):
            raise web.HTTPNotFound()
        root = (manager.root / "logs").resolve()
        archive = (root / filename).resolve()
        if not archive.is_relative_to(root) or not archive.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(
            archive,
            headers={
                "Content-Type": "application/zip" if filename.endswith(".zip") else "application/x-ndjson",
                "Cache-Control": "private, no-store",
            },
        )


class PreviewImageView(HomeAssistantView):
    """Serve the latest ephemeral still through HA authentication."""

    url = "/api/fermentation_timelapse/{entry_id}/preview.jpg"
    name = "api:fermentation_timelapse:preview"
    requires_auth = True

    def register(self, hass, app, router):
        self.hass = hass
        super().register(hass, app, router)

    async def get(self, request, entry_id: str):
        from .manager import Manager

        manager = self.hass.data[DOMAIN].get(entry_id)
        if not isinstance(manager, Manager) or manager.preview_image_bytes is None:
            raise web.HTTPNotFound()
        return web.Response(
            body=manager.preview_image_bytes,
            content_type="image/jpeg",
            headers={"Cache-Control": "private, no-store"},
        )


class GrowthAnnotationView(HomeAssistantView):
    """Serve generated analysis overlays only through authenticated HA requests."""

    url = "/api/fermentation_timelapse/{entry_id}/{session_id}/analysis/{version}/{method}/{filename}"
    name = "api:fermentation_timelapse:growth_annotation"
    requires_auth = True

    def register(self, hass, app, router):
        self.hass = hass
        super().register(hass, app, router)

    async def get(self, request, entry_id: str, session_id: str, version: str, method: str, filename: str):
        from .manager import Manager

        manager = self.hass.data[DOMAIN].get(entry_id)
        if (
            not isinstance(manager, Manager)
            or not SESSION_ID.fullmatch(session_id)
            or not ANALYSIS_VERSION.fullmatch(version)
            or method not in ANALYSIS_METHOD
            or not ANNOTATION_NAME.fullmatch(filename)
        ):
            raise web.HTTPNotFound()
        if not filename.endswith(f"_{method}.jpg"):
            raise web.HTTPNotFound()
        if await manager.find_session(session_id) is None:
            raise web.HTTPNotFound()
        root = (manager.root / entry_id / "analysis" / session_id).resolve()
        candidate = (root / version / "annotated" / method / filename).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(
            candidate,
            headers={"Content-Type": "image/jpeg", "Cache-Control": "private, no-store"},
        )
