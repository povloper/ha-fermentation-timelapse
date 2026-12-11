"""Direct server-side Blink connection using the same blinkpy library as HA Core."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

from curl_cffi.requests import AsyncSession
from blinkpy.auth import Auth, BlinkTwoFARequiredError
from blinkpy.blinkpy import Blink


class _CurlResponse:
    """Adapt curl_cffi responses to the async response API expected by blinkpy."""

    def __init__(self, response: Any):
        self._response = response
        self.status = response.status_code
        self.headers = response.headers
        self.reason = response.reason

    async def text(self) -> str:
        return self._response.text

    async def json(self) -> Any:
        return self._response.json()

    async def read(self) -> bytes:
        return self._response.content


class _BlinkHTTPSession:
    """Use a browser TLS fingerprint for Blink's OAuth-protected endpoints."""

    def __init__(self):
        self._session = AsyncSession(impersonate="safari18_0_ios")
        self.closed = False

    async def get(self, *args: Any, **kwargs: Any) -> _CurlResponse:
        return _CurlResponse(await self._session.get(*args, **kwargs))

    async def post(self, *args: Any, **kwargs: Any) -> _CurlResponse:
        return _CurlResponse(await self._session.post(*args, **kwargs))

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            await self._session.close()


class BlinkConnectionError(Exception):
    """Blink could not authenticate or complete an operation."""


class BlinkRateLimitError(BlinkConnectionError):
    """A camera request must wait until the global snapshot cooldown expires."""

    def __init__(self, retry_after: int):
        self.retry_after = max(1, retry_after)
        super().__init__(f"Captura en cua: espera {self.retry_after} segons pel límit de Blink.")


class BlinkService:
    MIN_SNAPSHOT_INTERVAL = 60

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.auth_path = data_dir / "blink_auth.json"
        self.settings_path = data_dir / "blink_settings.json"
        self._http: _BlinkHTTPSession | None = None
        self._blink: Blink | None = None
        self._lock = asyncio.Lock()
        self._state = "disconnected"
        self._last_error: str | None = None
        self._settings = self._read_json(self.settings_path, {})

    @staticmethod
    def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else default
        except (OSError, ValueError):
            return default

    async def start(self) -> None:
        """Restore the refresh token from persistent storage when the app boots."""
        if not self.auth_path.is_file():
            return
        async with self._lock:
            try:
                await self._restore_locked()
            except Exception:
                self._state = "reauth_required"
                self._last_error = "La sessió Blink ha caducat. Torna a iniciar sessió."
                await self._close_locked()

    async def close(self) -> None:
        async with self._lock:
            await self._close_locked()

    async def _close_locked(self) -> None:
        if self._http and not self._http.closed:
            await self._http.close()
        self._http = None
        self._blink = None

    async def _new_client(self, login_data: dict[str, Any]) -> Blink:
        self._http = _BlinkHTTPSession()
        client = Blink(refresh_rate=self.MIN_SNAPSHOT_INTERVAL, session=self._http)
        client.auth = Auth(
            login_data=login_data,
            no_prompt=True,
            session=self._http,
            callback=self._save_auth,
        )
        return client

    async def login(self, username: str, password: str) -> dict[str, Any]:
        if not username.strip() or not password:
            raise BlinkConnectionError("Introdueix el correu i la contrasenya de Blink.")
        async with self._lock:
            await self._close_locked()
            client = await self._new_client({"username": username.strip(), "password": password})
            try:
                started = await client.start()
            except BlinkTwoFARequiredError:
                self._blink = client
                self._state = "awaiting_2fa"
                self._last_error = None
                return self.status()
            except Exception as exc:
                await self._close_locked()
                self._state = "disconnected"
                raise BlinkConnectionError(self._safe_message(exc)) from exc
            if not started:
                await self._close_locked()
                self._state = "disconnected"
                raise BlinkConnectionError("Blink no ha acceptat l’inici de sessió. Revisa les credencials.")
            self._blink = client
            self._state = "connected"
            self._last_error = None
            self._remove_password_from_memory()
            self._save_auth()
            self._choose_camera()
            return self.status()

    async def verify_2fa(self, code: str = "") -> dict[str, Any]:
        async with self._lock:
            if self._blink is None or self._state != "awaiting_2fa":
                raise BlinkConnectionError("Torna a iniciar sessió amb Blink per demanar un codi nou.")
            try:
                verified = await self._blink.send_2fa_code(code.strip())
            except Exception as exc:
                raise BlinkConnectionError(self._safe_message(exc)) from exc
            if not verified:
                raise BlinkConnectionError("Blink no ha validat el codi. Comprova’l i torna-ho a provar.")
            self._state = "connected"
            self._last_error = None
            self._remove_password_from_memory()
            self._save_auth()
            self._choose_camera()
            return self.status()

    def _remove_password_from_memory(self) -> None:
        if self._blink is not None:
            self._blink.auth.data.pop("username", None)
            self._blink.auth.data.pop("password", None)

    def _save_auth(self) -> None:
        if self._blink is None:
            return
        payload = dict(self._blink.auth.login_attributes)
        payload.pop("username", None)
        payload.pop("password", None)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.auth_path.with_suffix(".json.tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(self.auth_path)
        self.auth_path.chmod(0o600)

    async def _restore_locked(self) -> None:
        if self._blink is not None and self._state == "connected":
            return
        await self._close_locked()
        client = await self._new_client(self._read_json(self.auth_path, {}))
        try:
            started = await client.start()
        except BlinkTwoFARequiredError as exc:
            self._blink = client
            self._state = "reauth_required"
            raise BlinkConnectionError("Blink requereix tornar a autenticar el compte.") from exc
        if not started:
            raise BlinkConnectionError("Blink no ha pogut renovar la sessió.")
        self._blink = client
        self._state = "connected"
        self._last_error = None
        self._save_auth()
        self._choose_camera()

    def _camera_items(self) -> list[tuple[str, Any]]:
        if self._blink is None:
            return []
        return [(str(name), camera) for name, camera in self._blink.cameras.items()]

    def _choose_camera(self) -> None:
        items = self._camera_items()
        selected = self._settings.get("camera_name")
        if not any(name == selected for name, _camera in items):
            self._settings["camera_name"] = items[0][0] if items else None
            self._save_settings()

    def _save_settings(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.settings_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(self._settings), encoding="utf-8")
        temporary.replace(self.settings_path)

    def select_camera(self, name: str) -> dict[str, Any]:
        if self._state != "connected" or not any(key == name for key, _camera in self._camera_items()):
            raise BlinkConnectionError("Selecciona una càmera Blink disponible.")
        self._settings["camera_name"] = name
        self._save_settings()
        return self.status()

    def status(self) -> dict[str, Any]:
        cameras = [
            {"name": name, "online": camera.online, "camera_id": camera.camera_id}
            for name, camera in self._camera_items()
        ]
        return {
            "status": self._state,
            "connected": self._state == "connected",
            "awaiting_2fa": self._state == "awaiting_2fa",
            "selected_camera": self._settings.get("camera_name"),
            "cameras": cameras,
            "error": self._last_error,
        }

    async def refresh_cameras(self) -> dict[str, Any]:
        """Refresh Blink's device list using the saved session, without logging in again."""
        async with self._lock:
            if self._blink is None or self._state != "connected":
                raise BlinkConnectionError("La sessió Blink no està activa. Connecta el compte una altra vegada.")
            try:
                await self._blink.refresh(force=True)
            except Exception as exc:
                # A powered-off Sync Module or temporary cloud issue must not discard valid auth.
                self._last_error = self._safe_message(exc)
                return self.status()
            if self._camera_items():
                self._choose_camera()
                self._last_error = None
                self._save_auth()
            else:
                # Keep the saved camera name so a later retry can restore the selection.
                self._last_error = "Blink encara no retorna cap càmera. Espera que el Sync Module acabi d’iniciar-se i torna-ho a provar."
            return self.status()

    async def capture(self, camera_name: str | None = None) -> dict[str, Any]:
        async with self._lock:
            if self._blink is None or self._state != "connected":
                if self.auth_path.is_file():
                    try:
                        await self._restore_locked()
                    except Exception as exc:
                        self._state = "reauth_required"
                        self._last_error = self._safe_message(exc)
                        await self._close_locked()
                        raise BlinkConnectionError(self._last_error) from exc
                else:
                    raise BlinkConnectionError("Connecta el compte Blink abans de capturar.")
            now = time.time()
            last_snap = float(self._settings.get("last_snap", 0))
            wait = self.MIN_SNAPSHOT_INTERVAL - (now - last_snap)
            if wait > 0:
                raise BlinkRateLimitError(int(wait) + 1)
            selected_camera = camera_name or self._settings.get("camera_name")
            camera = next((item for name, item in self._camera_items() if name == selected_camera), None)
            if camera is None:
                try:
                    await self._blink.refresh(force=True)
                except Exception as exc:
                    self._last_error = self._safe_message(exc)
                    raise BlinkConnectionError(self._last_error) from exc
                if self._camera_items() and camera_name is None:
                    self._choose_camera()
                selected_camera = camera_name or self._settings.get("camera_name")
                camera = next((item for name, item in self._camera_items() if name == selected_camera), None)
            if camera is None:
                raise BlinkConnectionError(
                    f"No s’ha trobat la càmera {selected_camera!r} al compte Blink. Torna a buscar càmeres i reintentaré la captura."
                    if selected_camera
                    else "No s’ha trobat cap càmera al compte Blink. Torna a buscar càmeres i reintentaré la captura."
                )
            try:
                self._settings["last_snap"] = time.time()
                self._save_settings()
                await camera.snap_picture()
                await self._blink.refresh(force=True)
                camera = next((item for name, item in self._camera_items() if name == selected_camera), camera)
                image_bytes = camera.image_from_cache
            except Exception as exc:
                self._last_error = self._safe_message(exc)
                raise BlinkConnectionError(self._last_error) from exc
            if not image_bytes:
                raise BlinkConnectionError("Blink no ha retornat cap imatge de la càmera.")
            self._settings["last_snap"] = time.time()
            self._save_settings()
            self._save_auth()
            self._last_error = None
            attributes = camera.attributes
            temperature = camera.temperature_c
            if temperature is None:
                raise BlinkConnectionError("Blink no ha retornat una lectura de temperatura vàlida.")
            wifi = self._number(camera.wifi_strength)
            battery = self._number(camera.battery_level)
            sensor_values = {
                "camera": {"state": camera.name, "attributes": {"online": camera.online}},
                "temperature": {"state": camera.temperature, "attributes": {"unit_of_measurement": "°F"}},
                "wifi_strength": {"state": camera.wifi_strength, "attributes": {"unit_of_measurement": "dBm"}},
                "battery_state": {"state": camera.battery, "attributes": {"voltage": camera.battery_voltage}},
                "motion_detected": {"state": camera.motion_detected},
                "motion_enabled": {"state": camera.motion_enabled},
                "camera_armed": {"state": camera.arm},
                "calibrated_temperature_c": {"state": camera.temperature_calibrated},
            }
            return {
                "image": image_bytes,
                "filename": f"{selected_camera}.jpg",
                "temperature": temperature,
                "wifi_signal": wifi,
                "wifi_ssid": "",
                "battery": battery,
                "sensors": sensor_values,
                "camera_attributes": attributes,
            }

    async def disconnect(self) -> dict[str, Any]:
        async with self._lock:
            await self._close_locked()
            self.auth_path.unlink(missing_ok=True)
            self._state = "disconnected"
            self._last_error = None
            self._settings.pop("camera_name", None)
            self._settings.pop("last_snap", None)
            self._save_settings()
            return self.status()

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_message(exc: Exception) -> str:
        message = str(exc)
        for marker in ("password", "authorization", "token"):
            if marker in message.lower():
                return "No s’ha pogut connectar amb Blink. Revisa les credencials i el codi 2FA."
        return f"No s’ha pogut connectar amb Blink: {type(exc).__name__}."
