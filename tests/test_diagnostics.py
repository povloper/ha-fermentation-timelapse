import json
from pathlib import Path

from custom_components.fermentation_timelapse.diagnostics import DiagnosticLogger, redact


def test_redaction_recurses_and_masks_bearer():
    result = redact(
        {
            "api_token": "abc",
            "nested": [{"authorization": "Bearer xyz", "username": "blink-user"}],
            "client_secret": "private-client-secret",
            "note": "Bearer abc123",
        }
    )
    assert result["api_token"] == "[REDACTED]"
    assert result["nested"][0]["authorization"] == "[REDACTED]"
    assert result["nested"][0]["username"] == "[REDACTED]"
    assert result["client_secret"] == "[REDACTED]"
    assert "[REDACTED]" in result["note"]
    assert (
        redact("request failed: token=blink-private&retry=1")
        == "request failed: token=[REDACTED]&retry=1"
    )


def test_diagnostic_persistence_and_rotation(tmp_path: Path):
    logger = DiagnosticLogger(tmp_path, "entry", max_bytes=100, backups=2)
    logger.emit("INFO", "first", password="top-secret")
    logger.emit("ERROR", "second", error="failure")
    events = (tmp_path / "logs" / "integration.jsonl").read_text().splitlines()
    assert all("top-secret" not in line for line in events)
    assert json.loads(events[-1])["level"] == "ERROR"
    logger.emit("INFO", "third", details="x" * 200)
    assert list((tmp_path / "logs").glob("*.gz"))


import asyncio
import zipfile
from types import SimpleNamespace

import pytest

from custom_components.fermentation_timelapse.manager import Manager


class ExportHass:
    class bus:
        @staticmethod
        def async_fire(event, data):
            return None

    class states:
        @staticmethod
        def get(entity_id):
            return None

    async def async_add_executor_job(self, func, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: func(*args, **kwargs))


@pytest.mark.asyncio
async def test_diagnostics_bundle_redacts_and_excludes_media(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="entry",
        data={
            "name": "Dough",
            "camera": "camera.test",
            "storage": str(tmp_path),
            "password": "never-export",
        },
        options={},
    )
    manager = Manager(ExportHass(), entry)
    session = tmp_path / "entry" / "session"
    (session / "captures").mkdir(parents=True)
    (session / "metadata.json").write_text(
        '{"id":"0123456789abcdef0123456789abcdef","status":"finished","frames":[]}'
    )
    (session / "captures" / "frame.jpg").write_bytes(b"private-photo")
    result = await manager.export_diagnostics("0123456789abcdef0123456789abcdef")
    with zipfile.ZipFile(result) as archive:
        names = archive.namelist()
        assert any(name.endswith("metadata.json") for name in names)
        assert not any(name.endswith("frame.jpg") for name in names)
        assert "never-export" not in archive.read("config.json").decode()
    included = await manager.export_diagnostics(
        "0123456789abcdef0123456789abcdef", include_media=True
    )
    with zipfile.ZipFile(included) as archive:
        assert any(name.endswith("frame.jpg") for name in archive.namelist())


@pytest.mark.asyncio
async def test_manager_persists_logs_without_blocking_callers(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="entry",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(ExportHass(), entry)
    manager.log("ERROR", "capture failed", operation_id="op-1", secret_token="private")
    await manager.async_flush_logs()
    records = (tmp_path / "logs" / "integration.jsonl").read_text().splitlines()
    event = json.loads(records[-1])
    assert event["operation_id"] == "op-1"
    assert event["level"] == "ERROR"
    assert "duration_ms" in event and "result" in event
    assert event["details"]["secret_token"] == "[REDACTED]"


def test_structured_record_has_correlation_and_operation_result_fields(tmp_path: Path):
    logger = DiagnosticLogger(tmp_path, "entry")
    event = logger.emit(
        "INFO", "capture complete", session_id="session", operation_id="capture-1",
        component="capture", duration_ms=125, result="success",
    )
    assert event["timestamp"].endswith("Z") or "+" in event["timestamp"]
    assert event["component"] == "capture"
    assert event["session_id"] == "session"
    assert event["operation_id"] == "capture-1"
    assert event["duration_ms"] == 125
    assert event["result"] == "success"


@pytest.mark.asyncio
async def test_manual_storage_and_sensor_probes_are_recorded(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="entry",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(ExportHass(), entry)
    await manager.hass.async_add_executor_job(lambda: tmp_path.mkdir(exist_ok=True))
    storage = await manager.diagnostic_probe("storage")
    sensors = await manager.diagnostic_probe("sensors")
    await manager.async_flush_logs()
    assert storage["ok"] and storage["details"]["writable"]
    assert sensors["ok"] and sensors["details"]["temperature"]["value"] is None
    records = (tmp_path / "logs" / "integration.jsonl").read_text().splitlines()
    assert any(json.loads(row)["message"] == "Diagnostic probe succeeded" for row in records)


@pytest.mark.asyncio
async def test_manual_video_generation_probe_validates_and_cleans_scratch(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="entry",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(ExportHass(), entry)

    result = await manager.diagnostic_probe("generate_video")
    await manager.async_flush_logs()

    assert result["ok"] is True, result
    assert result["details"]["validated"] is True
    assert result["details"]["codec"] == "h264"
    assert result["details"]["bytes"] > 256
    assert not list(tmp_path.glob(".diagnostic_video_*"))


@pytest.mark.asyncio
async def test_clear_logs_preserves_diagnostic_archives(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="entry",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(ExportHass(), entry)
    manager.log("ERROR", "before clear")
    await manager.async_flush_logs()
    archive = tmp_path / "logs" / "diagnostic_0123456789abcdef0123456789abcdef.zip"
    archive.write_bytes(b"keep")
    count = await manager.clear_logs()
    await manager.async_flush_logs()
    records = (tmp_path / "logs" / "integration.jsonl").read_text()
    assert count >= 1
    assert "before clear" not in records
    assert archive.read_bytes() == b"keep"


@pytest.mark.asyncio
async def test_two_fermenters_write_valid_shared_jsonl_records_concurrently(tmp_path: Path):
    managers = []
    for entry_id in ("one", "two"):
        entry = SimpleNamespace(
            entry_id=entry_id,
            data={"name": entry_id, "camera": "camera.test", "storage": str(tmp_path)},
            options={},
        )
        managers.append(Manager(ExportHass(), entry))

    for manager in managers:
        for index in range(30):
            manager.log("INFO", "concurrent record", index=index)
    await asyncio.gather(*(manager.async_flush_logs() for manager in managers))

    records = (tmp_path / "logs" / "integration.jsonl").read_text().splitlines()
    parsed = [json.loads(record) for record in records]
    assert len(parsed) == 60
    assert {record["fermenter_id"] for record in parsed} == {"one", "two"}


def test_runtime_log_levels_are_scoped_to_each_fermenter(tmp_path: Path):
    managers = []
    for entry_id in ("one", "two"):
        entry = SimpleNamespace(
            entry_id=entry_id,
            data={"name": entry_id, "camera": "camera.test", "storage": str(tmp_path)},
            options={},
        )
        managers.append(Manager(ExportHass(), entry))

    managers[0].diagnostics.logger.setLevel("DEBUG")

    assert managers[0].diagnostics.logger.level == 10
    assert managers[1].diagnostics.logger.level == 20
