from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw

from custom_components.fermentation_timelapse import growth
from custom_components.fermentation_timelapse.manager import Manager

SESSION_ID = "0123456789abcdef0123456789abcdef"


def make_jar(path: Path, surface_y: int, rotation: int = 0):
    image = Image.new("RGB", (400, 800), (24, 28, 32))
    draw = ImageDraw.Draw(image)
    # Fixed background details provide stable reference points outside the vessel.
    for y in range(80, 650, 32):
        draw.line((8, y, 54, y), fill=(70 + y % 35, 75, 80), width=3)
        draw.line((346, y, 390, y), fill=(80, 85 + y % 25, 90), width=3)
    draw.rectangle((75, 45, 325, 510), outline=(220, 220, 220), width=5)
    draw.rectangle((80, 50, 320, 505), fill=(62, 62, 62))
    draw.rectangle((82, surface_y, 318, 500), fill=(205, 205, 205))
    if rotation:
        image = image.rotate(rotation, expand=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="JPEG", quality=94)


def frame(number: int, *, rotation=0):
    return {
        "id": number,
        "file": f"{number:06d}_20261204_1200{number:02d}.jpg",
        "time": f"2026-12-04T12:{number:02d}:00+00:00",
        "elapsed_seconds": number * 60,
        "rotation_degrees": rotation,
    }


def test_three_detectors_agree_on_synthetic_rising_surface(tmp_path):
    source = tmp_path / "captures" / frame(1)["file"]
    make_jar(source, surface_y=380)
    rgb, gray, width, height = growth._load_small_rgb(source, 0)
    box = growth._detect_container(gray, width, height)

    threshold = growth._detect_surface(gray, width, height, box, "brightness_threshold")
    edge = growth._detect_surface(gray, width, height, box, "brightness_edge")
    bright = growth._detect_surface(gray, width, height, box, "bright_pixels")

    assert rgb.size == (320, 640)
    assert box["left"] < box["roi_left"] < box["roi_right"] < box["right"]
    assert box["top"] < threshold[0] < box["base"]
    assert abs(threshold[0] - edge[0]) <= 4
    assert abs(threshold[0] - bright[0]) <= 4
    assert min(threshold[1], edge[1], bright[1]) >= 0.2


def test_rotation_reference_factor_deduplication_and_version_isolation(tmp_path):
    entry_id = "fermenter"
    session_root = tmp_path / entry_id / "2026-12-04_120000_01234567"
    capture_dir = session_root / "captures"
    first, second, duplicate = (frame(1, rotation=90), frame(2, rotation=90), frame(3, rotation=90))
    make_jar(capture_dir / first["file"], surface_y=380, rotation=90)
    make_jar(capture_dir / second["file"], surface_y=320, rotation=90)
    (capture_dir / duplicate["file"]).write_bytes((capture_dir / second["file"]).read_bytes())

    first_result = growth.process_frame(session_root, tmp_path, entry_id, SESSION_ID, first, 90, total_frames=3)
    assert first_result["result"]["status"] == "running"
    for method in growth.METHODS:
        measurement = first_result["result"]["frames"][0]["methods"][method]
        assert measurement["reliable"]
        assert measurement["factor"] == 1.0
        assert measurement["reference_frame_id"] == 1
        assert (tmp_path / entry_id / "analysis" / SESSION_ID / growth.ANALYSIS_VERSION / "annotated" / method / measurement["annotated_file"]).is_file()

    second_result = growth.process_frame(session_root, tmp_path, entry_id, SESSION_ID, second, 90, total_frames=3)
    for method in growth.METHODS:
        assert second_result["result"]["frames"][1]["methods"][method]["factor"] > 1.0
    assert growth.process_frame(session_root, tmp_path, entry_id, SESSION_ID, second, 90, total_frames=3)["skipped"]

    duplicate_result = growth.process_frame(session_root, tmp_path, entry_id, SESSION_ID, duplicate, 90, total_frames=3)
    assert duplicate_result["result"]["status"] == "complete"
    assert duplicate_result["result"]["frames"][2]["duplicate_of"] == 2
    assert all(not duplicate_result["result"]["frames"][2]["methods"][method]["reliable"] for method in growth.METHODS)
    assert all(duplicate_result["result"]["frames"][2]["methods"][method]["factor"] is None for method in growth.METHODS)

    newer = growth.process_frame(session_root, tmp_path, entry_id, SESSION_ID, first, 90, version="1.0.1", total_frames=3)
    assert newer["result"]["analysis_version"] == "1.0.1"
    assert len(growth.list_versions(tmp_path, entry_id, SESSION_ID)) == 2
    assert (tmp_path / entry_id / "analysis" / SESSION_ID / growth.ANALYSIS_VERSION / "results.json").is_file()


class FakeBus:
    def __init__(self):
        self.events = []

    def async_fire(self, event, data):
        self.events.append((event, data))


class FakeHass:
    def __init__(self):
        self.bus = FakeBus()

    async def async_add_executor_job(self, func, *args, **kwargs):
        return await asyncio.get_running_loop().run_in_executor(None, lambda: func(*args, **kwargs))


def test_explicit_reprocess_of_renamed_legacy_session_uses_stable_id(tmp_path, monkeypatch):
    entry_id = "fermenter"
    session_root = tmp_path / entry_id / "old_label_01234567"
    frames = [frame(1), frame(2)]
    for item, surface in zip(frames, (380, 330), strict=True):
        make_jar(session_root / "captures" / item["file"], surface)
    metadata_path = session_root / "metadata.json"
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    metadata_path.write_text(json.dumps({"id": SESSION_ID, "name": "Renamed jar", "status": "finished", "started": frames[0]["time"], "frames": frames}), encoding="utf-8")
    entry = SimpleNamespace(entry_id=entry_id, title="Fermenter", data={"name": "Fermenter", "camera": "camera.test", "storage": str(tmp_path)}, options={})
    manager = Manager(FakeHass(), entry)

    async def reprocess():
        result = await manager.process_growth_session(SESSION_ID)
        task = manager.analysis_session_tasks[(SESSION_ID, growth.ANALYSIS_VERSION)]
        await task
        await manager.async_flush_logs()
        return result

    queued = asyncio.run(reprocess())
    result_path = tmp_path / entry_id / "analysis" / SESSION_ID / growth.ANALYSIS_VERSION / "results.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert queued["status"] == "queued"
    assert result["status"] == "complete"
    assert result["processed_frames"] == 2
    assert metadata_path.is_file()
    assert session_root.name == "old_label_01234567"

    # Editing the label keeps both the source path and stable analysis folder intact.
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["name"] = "A different visible label"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    asyncio.run(reprocess())
    after_rename = json.loads(result_path.read_text(encoding="utf-8"))
    assert len(after_rename["frames"]) == 2
    assert after_rename["session_id"] == SESSION_ID
    assert metadata_path.is_file()
