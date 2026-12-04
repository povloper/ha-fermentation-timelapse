from __future__ import annotations

import asyncio
import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.fermentation_timelapse.capture import CaptureResult
from custom_components.fermentation_timelapse.manager import Manager


class FakeBus:
    def async_fire(self, event, data):
        pass


class FakeStates:
    def get(self, entity_id):
        return None


class FakeEntityRegistry:
    def async_get(self, entity_id):
        return None


class FakeHass:
    bus = FakeBus()
    states = FakeStates()

    async def async_add_executor_job(self, func, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: func(*args, **kwargs))


class FakeAdapter:
    async def capture(self, previous_hash=None):
        from io import BytesIO

        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (8, 8), "white").save(buffer, format="JPEG")
        return CaptureResult(buffer.getvalue(), "generic", 1, "unverified", "hash")


@pytest.mark.asyncio
async def test_session_capture_pause_resume_and_recovery(tmp_path: Path, monkeypatch):
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path), "interval": 3600},
        options={},
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_get",
        lambda hass: FakeEntityRegistry(),
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_entries_for_device",
        lambda registry, device_id: [],
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    await manager.async_start()
    await manager.start(measure_growth=False)
    assert len(manager.active["frames"]) == 1
    assert manager.active["measure_growth"] is False
    assert json.loads((Path(manager.active["path"]) / "metadata.json").read_text())["measure_growth"] is False
    capture_path = Path(manager.active["path"]) / "captures" / manager.active["frames"][0]["file"]
    assert capture_path.read_bytes().startswith(b"\xff\xd8")
    assert (Path(manager.active["path"]) / "sensors.csv").is_file()
    assert (Path(manager.active["path"]) / "thumbnail.jpg").is_file()
    await manager.pause()
    assert manager.active["status"] == "paused"
    await manager.async_stop()
    restarted = Manager(FakeHass(), entry)
    restarted.capture_adapter = FakeAdapter()
    await restarted.async_start()
    assert restarted.active["status"] == "paused"
    assert len(restarted.active["frames"]) == 1
    await restarted.resume()
    await restarted.async_stop()
    recovered = Manager(FakeHass(), entry)
    recovered.capture_adapter = FakeAdapter()
    await recovered.async_start()
    assert recovered.active["status"] == "running"
    await recovered.async_stop()


@pytest.mark.asyncio
async def test_manual_recovery_attaches_existing_unfinished_session(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path), "interval": 3600},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    await manager.start()
    await manager.pause()
    session_id = manager.active["id"]
    await manager.async_stop()

    recovered = Manager(FakeHass(), entry)
    result = await recovered.recover_session(session_id)

    assert result["session_id"] == session_id
    assert recovered.active["status"] == "paused"
    assert len(recovered.active["frames"]) == 1
    await recovered.async_stop()


@pytest.mark.asyncio
async def test_restore_seeds_capture_hash_from_previous_session(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    folder = tmp_path / "one" / "2026-12-03_10-00-00_abcdef01"
    folder.mkdir(parents=True)
    session_id = "a" * 32
    previous_hash = "f" * 64
    (folder / "metadata.json").write_text(
        json.dumps(
            {
                "id": session_id,
                "name": "Prior session",
                "status": "finished",
                "started": "2026-12-03T10:00:00+00:00",
                "ended": "2026-12-03T10:30:00+00:00",
                "path": str(folder),
                "frames": [{"id": 1, "file": "frame.jpg", "sha256": previous_hash}],
                "capture_errors": [],
                "video": {"status": "generated", "validated": True},
            }
        ),
        encoding="utf-8",
    )
    manager = Manager(FakeHass(), entry)

    await manager._restore()

    assert manager.capture_adapter.last_sha256 == previous_hash
    await manager.async_stop()


@pytest.mark.asyncio
async def test_preview_capture_is_viewable_but_never_becomes_a_session_frame(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()

    result = await manager.capture_preview()

    assert manager.preview_image_bytes.startswith(b"\xff\xd8")
    assert result["freshness"] == "unverified"
    assert manager.active is None
    assert list(tmp_path.rglob("*.jpg")) == []
    assert list(tmp_path.rglob("metadata.json")) == []
    await manager.async_stop()


@pytest.mark.asyncio
async def test_unique_session_folders(tmp_path: Path, monkeypatch):
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_get",
        lambda hass: FakeEntityRegistry(),
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_entries_for_device",
        lambda registry, device_id: [],
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    await manager.async_start()
    await manager.start()
    first = manager.active["path"]
    await manager.finish()
    assert manager.as_dict()["active"] is False
    # Missing FFmpeg is reported and does not remove the original frames.
    await manager.start()
    assert manager.active["path"] != first
    await manager.async_stop()


@pytest.mark.asyncio
async def test_ffmpeg_video_generation_and_decode(tmp_path: Path, monkeypatch):
    import imageio_ffmpeg
    from PIL import Image

    import custom_components.fermentation_timelapse.manager as manager_module

    assert Path(imageio_ffmpeg.get_ffmpeg_exe()).is_file()
    monkeypatch.setattr(manager_module.shutil, "which", lambda name: None)
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path), "fps": 2},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    folder = tmp_path / "one" / "session"
    captures = folder / "captures"
    captures.mkdir(parents=True)
    for index, color in enumerate(("red", "blue"), 1):
        Image.new("RGB", (64, 48), color).save(captures / f"{index:06d}_20261125_08000{index}.jpg")
    (captures / "999999_20261125_080099.jpg").write_bytes(b"broken")
    manager.active = {
        "id": "0123456789abcdef0123456789abcdef",
        "name": "Test",
        "path": str(folder),
        "started": "2026-11-25T08:00:00+00:00",
        "status": "finished",
        "frames": [
            {
                "id": index,
                "file": name,
                "time": f"2026-11-25T08:00:0{index}+00:00",
                "elapsed_seconds": index * 30,
                "sensors": {"temperature": {"value": 24.5, "unit": "°C"}},
            }
            for index, name in enumerate(
                ("000001_20261125_080001.jpg", "000002_20261125_080002.jpg"), 1
            )
        ],
    }
    await manager.generate_video(
        fps=2,
        resolution="320x240",
        quality=25,
        overlay_date=True,
        overlay_elapsed=True,
        overlay_temperature=True,
        overlay_position="bottom_right",
        overlay_color="#f0c020",
    )
    video = folder / "timelapse.mp4"
    assert video.is_file() and video.stat().st_size > 256
    assert (folder / "logs" / "ffmpeg.log").is_file()
    assert manager.active["video"]["validated"]
    assert manager.active["video"]["pixel_format"] == "yuv420p"
    assert manager.active["video"]["resolution"] == "320x240"
    assert manager.active["video"]["resolution_requested"] == "320x240"
    assert manager.active["video"]["overlays"]["temperature"] is True
    assert manager.active["video"]["duration_seconds"] > 0
    historical = dict(manager.active)
    (folder / "metadata.json").write_text(__import__("json").dumps(historical))
    manager.active = {
        "id": "fedcba9876543210fedcba9876543210",
        "name": "A different session",
        "path": str(tmp_path / "one" / "other"),
        "started": "2026-11-25T09:00:00+00:00",
        "status": "running",
        "frames": [],
    }
    await manager.generate_video(fps=3, session_id=historical["id"], rotation_degrees=90)
    assert manager.active["id"] == "fedcba9876543210fedcba9876543210"
    assert historical["id"] != manager.active["id"]
    persisted = __import__("json").loads((folder / "metadata.json").read_text())
    assert persisted["video"]["fps"] == 3
    assert persisted["video"]["rotation_degrees"] == 90
    assert persisted["video"]["resolution"] == "48x64"
    await manager.async_stop()


@pytest.mark.asyncio
async def test_retention_never_removes_active_session(tmp_path: Path, monkeypatch):
    import os
    import time

    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_get",
        lambda hass: FakeEntityRegistry(),
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_entries_for_device",
        lambda registry, device_id: [],
    )
    entry = SimpleNamespace(
        entry_id="one",
        data={
            "name": "Dough",
            "camera": "camera.test",
            "storage": str(tmp_path),
            "retention_days": 1,
        },
        options={},
    )
    manager = Manager(FakeHass(), entry)
    active = tmp_path / "one" / "active"
    old = tmp_path / "one" / "old"
    active.mkdir(parents=True)
    old.mkdir()
    (active / "metadata.json").write_text("{}")
    (old / "metadata.json").write_text("{}")
    os.utime(old, (time.time() - 90000, time.time() - 90000))
    manager.active = {"id": "active", "path": str(active), "status": "running", "frames": []}
    await manager._apply_retention()
    assert active.exists()
    assert not old.exists()


@pytest.mark.asyncio
async def test_retention_skips_session_with_video_generation_in_progress(tmp_path: Path):
    import os
    import time

    entry = SimpleNamespace(
        entry_id="one",
        data={
            "name": "Dough",
            "camera": "camera.test",
            "storage": str(tmp_path),
            "retention_days": 1,
        },
        options={},
    )
    manager = Manager(FakeHass(), entry)
    session_id = "0123456789abcdef0123456789abcdef"
    folder = tmp_path / "one" / "old-finished-session"
    folder.mkdir(parents=True)
    (folder / "metadata.json").write_text(
        f'{{"id":"{session_id}","status":"finished","frames":[]}}'
    )
    os.utime(folder, (time.time() - 90000, time.time() - 90000))

    class RunningTask:
        def done(self):
            return False

    manager.video_tasks[session_id] = RunningTask()
    await manager._apply_retention()

    assert folder.exists()


@pytest.mark.asyncio
async def test_session_notes_rename_and_delete_are_scoped(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_get",
        lambda hass: FakeEntityRegistry(),
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_entries_for_device",
        lambda registry, device_id: [],
    )
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    await manager.async_start()
    await manager.start()
    session_id = manager.active["id"]
    with pytest.raises(ValueError, match="active session"):
        await manager.delete_session(session_id)
    updated = await manager.update_session(session_id, name="Morning dough", notes="Room was cool")
    assert updated["name"] == "Morning dough"
    assert updated["notes"] == "Room was cool"
    assert Path(manager.active["path"], "metadata.json").is_file()
    await manager.finish()
    folder = Path(manager.active["path"])
    await manager.delete_session(session_id)
    assert not folder.exists()
    assert manager.active is None
    await manager.async_stop()


@pytest.mark.asyncio
async def test_finish_schedules_video_in_background(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_get",
        lambda hass: FakeEntityRegistry(),
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_entries_for_device",
        lambda registry, device_id: [],
    )
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    await manager.async_start()
    await manager.start()
    session_id = manager.active["id"]
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_video(*, session_id=None):
        assert session_id == session_id_expected
        started.set()
        await release.wait()

    session_id_expected = session_id
    manager.generate_video = slow_video
    await manager.finish()
    await asyncio.wait_for(started.wait(), timeout=1)
    assert manager.active["status"] == "finished"
    assert manager.video_task is not None and not manager.video_task.done()
    release.set()
    await manager.video_task
    await manager.async_stop()


@pytest.mark.asyncio
async def test_concurrent_captures_are_serialized(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    folder = tmp_path / "one" / "session"
    (folder / "captures").mkdir(parents=True)
    manager.active = {
        "id": "0123456789abcdef0123456789abcdef",
        "name": "test",
        "path": str(folder),
        "started": "2026-11-25T08:00:00+00:00",
        "status": "running",
        "frames": [],
    }
    await asyncio.gather(manager.capture(), manager.capture())
    assert [frame["id"] for frame in manager.active["frames"]] == [1, 2]
    assert len(list((folder / "captures").glob("*.jpg"))) == 2
    await manager.async_stop()


@pytest.mark.asyncio
async def test_optional_capture_light_is_restored_after_blink_snapshot(tmp_path: Path):
    class Services:
        def __init__(self):
            self.calls = []

        async def async_call(self, domain, service, data, blocking=False):
            self.calls.append((domain, service, data["entity_id"], blocking))

    entry = SimpleNamespace(
        entry_id="one",
        data={
            "name": "Dough",
            "camera": "camera.test",
            "storage": str(tmp_path),
            "light": "light.fermentation",
            "light_wait": 0,
        },
        options={},
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    manager.hass.services = Services()
    manager.hass.states = SimpleNamespace(
        get=lambda entity_id: SimpleNamespace(state="off") if entity_id == "light.fermentation" else None
    )
    folder = tmp_path / "one" / "session"
    (folder / "captures").mkdir(parents=True)
    manager.active = {
        "id": "0123456789abcdef0123456789abcdef",
        "name": "test",
        "path": str(folder),
        "started": "2026-11-25T08:00:00+00:00",
        "status": "running",
        "frames": [],
    }

    await manager.capture()

    assert [call[1] for call in manager.hass.services.calls] == ["turn_on", "turn_off"]
    assert all(call[2] == "light.fermentation" and call[3] for call in manager.hass.services.calls)
    assert len(manager.active["frames"]) == 1
    await manager.async_stop()


@pytest.mark.asyncio
async def test_additional_configured_sensor_is_saved_and_exported_to_csv(tmp_path: Path):
    entry = SimpleNamespace(
        entry_id="one",
        data={
            "name": "Dough",
            "camera": "camera.test",
            "storage": str(tmp_path),
            "additional_sensors": ["sensor.proofing_pressure"],
        },
        options={},
    )
    manager = Manager(FakeHass(), entry)
    manager.capture_adapter = FakeAdapter()
    manager.hass.states = SimpleNamespace(
        get=lambda entity_id: (
            SimpleNamespace(
                state="101.3",
                attributes={"unit_of_measurement": "kPa"},
                last_changed=SimpleNamespace(isoformat=lambda: "2026-11-28T12:00:00+00:00"),
            )
            if entity_id == "sensor.proofing_pressure"
            else None
        )
    )
    folder = tmp_path / "one" / "session"
    (folder / "captures").mkdir(parents=True)
    manager.active = {
        "id": "0123456789abcdef0123456789abcdef",
        "name": "test",
        "path": str(folder),
        "started": "2026-11-28T12:00:00+00:00",
        "status": "running",
        "frames": [],
    }

    await manager.capture()

    sample = manager.active["frames"][0]["sensors"]["sensor.proofing_pressure"]
    assert sample["value"] == "101.3"
    assert sample["unit"] == "kPa"
    with (folder / "sensors.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["sensor.proofing_pressure"] == "101.3"


@pytest.mark.asyncio
async def test_video_handles_zero_and_one_frame(tmp_path: Path, monkeypatch):
    import imageio_ffmpeg
    from PIL import Image

    import custom_components.fermentation_timelapse.manager as manager_module

    assert Path(imageio_ffmpeg.get_ffmpeg_exe()).is_file()
    monkeypatch.setattr(manager_module.shutil, "which", lambda name: None)
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    folder = tmp_path / "one" / "empty"
    (folder / "captures").mkdir(parents=True)
    manager.active = {
        "id": "0123456789abcdef0123456789abcdef",
        "name": "Empty",
        "path": str(folder),
        "started": "2026-11-25T08:00:00+00:00",
        "status": "finished",
        "frames": [],
    }
    with pytest.raises(ValueError, match="No valid JPEG"):
        await manager.generate_video()
    Image.new("RGB", (32, 32), "white").save(folder / "captures" / "000001_20261125_080000.jpg")
    await manager.generate_video(fps=1)
    assert (folder / "timelapse.mp4").is_file()
    assert manager.active["video"]["validated"]
    ffmpeg_log = (folder / "logs" / "ffmpeg.log").read_text()
    assert "FFmpeg stdout progress" in ffmpeg_log
    assert "FFmpeg stderr" in ffmpeg_log
    (folder / "captures" / "000002_20261125_080001.jpg").write_bytes(
        b"\xff\xd8not-a-valid-jpeg\xff\xd9"
    )
    await manager.generate_video(fps=1)
    assert manager.active["video"]["validated"]
    assert manager.active["video"]["frame_count"] == 1
    await manager.async_stop()


@pytest.mark.asyncio
async def test_active_session_preview_is_separate_from_final_video(tmp_path: Path, monkeypatch):
    import imageio_ffmpeg
    from PIL import Image

    import custom_components.fermentation_timelapse.manager as manager_module

    assert Path(imageio_ffmpeg.get_ffmpeg_exe()).is_file()
    monkeypatch.setattr(manager_module.shutil, "which", lambda name: None)
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path)},
        options={},
    )
    manager = Manager(FakeHass(), entry)
    folder = tmp_path / "one" / "preview-session"
    captures = folder / "captures"
    captures.mkdir(parents=True)
    name = "000001_20261125_080000.jpg"
    Image.new("RGB", (32, 32), "white").save(captures / name)
    manager.active = {
        "id": "0123456789abcdef0123456789abcdef",
        "name": "Active preview",
        "path": str(folder),
        "started": "2026-11-25T08:00:00+00:00",
        "status": "running",
        "frames": [{"id": 1, "file": name, "time": "2026-11-25T08:00:00+00:00"}],
    }

    await manager.generate_video(fps=1, preview=True)

    assert (folder / "preview.mp4").is_file()
    assert not (folder / "timelapse.mp4").exists()
    assert manager.active["status"] == "running"
    assert manager.active["preview_video"]["validated"] is True
    assert "video" not in manager.active
    await manager.async_stop()


@pytest.mark.asyncio
async def test_recovery_resumes_interrupted_video_generation(tmp_path: Path, monkeypatch):
    import json

    import imageio_ffmpeg
    from PIL import Image

    import custom_components.fermentation_timelapse.manager as manager_module

    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_get",
        lambda hass: FakeEntityRegistry(),
    )
    monkeypatch.setattr(
        "custom_components.fermentation_timelapse.manager.er.async_entries_for_device",
        lambda registry, device_id: [],
    )
    monkeypatch.setattr(manager_module.shutil, "which", lambda name: None)
    entry = SimpleNamespace(
        entry_id="one",
        data={"name": "Dough", "camera": "camera.test", "storage": str(tmp_path), "fps": 1},
        options={},
    )
    folder = tmp_path / "one" / "interrupted"
    captures = folder / "captures"
    captures.mkdir(parents=True)
    Image.new("RGB", (32, 32), "green").save(captures / "000001_20261125_080000.jpg")
    (folder / "metadata.json").write_text(
        json.dumps(
            {
                "id": "0123456789abcdef0123456789abcdef",
                "name": "Finished",
                "path": str(folder),
                "started": "2026-11-25T08:00:00+00:00",
                "status": "finished",
                "frames": [],
                "video": {"status": "generating", "fps": 1},
            }
        )
    )
    assert Path(imageio_ffmpeg.get_ffmpeg_exe()).is_file()
    manager = Manager(FakeHass(), entry)
    await manager.async_start()
    assert manager.active is None
    task = manager.video_tasks["0123456789abcdef0123456789abcdef"]
    await task
    metadata = json.loads((folder / "metadata.json").read_text())
    assert metadata["video"]["validated"] is True
    await manager.async_stop()
