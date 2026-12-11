import io

import main
import pytest
from fastapi.testclient import TestClient
from PIL import Image


def test_create_and_list_measurement(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main, "IMAGE_DIR", tmp_path / "measurements")
    main.migrate()
    image = Image.new("RGB", (320, 240), "#b3c58a")
    stream = io.BytesIO()
    image.save(stream, format="JPEG")
    with TestClient(main.app) as client:
        health = client.get("/api/health").json()
        assert health["version"] == main.APP_VERSION
        response = client.post("/api/measurements", data={
            "temperature": "24.6", "humidity": "68", "wifi_signal": "-57",
            "wifi_ssid": "Ferment", "battery": "91", "pressure": "1012.4",
            "sensors_json": '{"ambient":"21.2"}', "notes": "Bona activitat",
        }, files={"image": ("jar.jpg", stream.getvalue(), "image/jpeg")})
        assert response.status_code == 201
        record = response.json()
        assert record["temperature"] == 24.6
        assert record["sensors"]["ambient"] == "21.2"
        image_info = record["sensors"]["_image"]
        assert image_info["width"] == 320 and image_info["height"] == 240
        assert image_info["size_bytes"] == len(stream.getvalue())
        assert (tmp_path / "measurements" / record["image_original"]).read_bytes() == stream.getvalue()
        assert client.get(f"/api/images/{record['image_annotated']}").status_code == 200
        assert client.get("/api/measurements").json()[0]["id"] == record["id"]


def test_rejects_non_image_and_invalid_json(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main, "IMAGE_DIR", tmp_path / "measurements")
    main.migrate()
    with TestClient(main.app) as client:
        assert client.post("/api/measurements", data={"temperature": "20", "sensors_json": "[]"}).status_code == 422
        response = client.post("/api/measurements", data={"temperature": "20"}, files={"image": ("bad.jpg", b"not an image", "image/jpeg")})
        assert response.status_code == 422


def test_session_codes_are_unique_and_legacy_sessions_are_backfilled(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    with sqlite3.connect(main.DB_PATH) as db:
        db.execute("""CREATE TABLE sessions (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, status TEXT NOT NULL,
            interval_seconds INTEGER NOT NULL, measure_growth INTEGER NOT NULL,
            growth_method TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT,
            next_capture_at TEXT, last_error TEXT, deleted_at TEXT, created_at TEXT NOT NULL
        )""")
        for index in range(3):
            db.execute(
                "INSERT INTO sessions (id,name,status,interval_seconds,measure_growth,growth_method,started_at,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (str(index), f"legacy {index}", "finished", 300, 1, "all", "2024-01-01", "2024-01-01"),
            )

    main.migrate()
    with main.connect() as db:
        codes = [row[0] for row in db.execute("SELECT session_code FROM sessions ORDER BY id")]
        assert len(set(codes)) == 3
        assert all(len(code) == 4 and not set(code) & set("IO0") for code in codes)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE sessions SET session_code=? WHERE id='1'", (codes[0],))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO sessions (id,name,status,interval_seconds,measure_growth,growth_method,started_at,created_at,session_code) VALUES (?,?,?,?,?,?,?,?,?)",
                ("duplicate", "duplicate", "finished", 300, 1, "all", "2024-01-01", "2024-01-01", codes[0]),
            )
    main.migrate()
    with main.connect() as db:
        assert [row[0] for row in db.execute("SELECT session_code FROM sessions ORDER BY id")] == codes


def test_new_sessions_receive_distinct_four_character_codes(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main.blink_service, "start", AsyncMock())
    monkeypatch.setattr(main.blink_service, "close", AsyncMock())
    monkeypatch.setattr(main.blink_service, "status", lambda: {"connected": False, "cameras": [], "selected_camera": None})
    with TestClient(main.app) as client:
        codes = []
        for _ in range(12):
            response = client.post("/api/sessions", json={"name": "Prova"})
            assert response.status_code == 201
            code = response.json()["session_code"]
            assert len(code) == 4 and not set(code) & set("IO0")
            codes.append(code)
        assert len(set(codes)) == len(codes)


def test_blink_capture_saves_image_and_device_readings(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main, "IMAGE_DIR", tmp_path / "measurements")
    main.migrate()
    image = Image.new("RGB", (40, 30), "#b3c58a")
    stream = io.BytesIO()
    image.save(stream, format="JPEG")
    capture = {
        "filename": "Outdoor 4.jpg",
        "image": stream.getvalue(),
        "temperature": 25.0,
        "wifi_signal": -58.0,
        "wifi_ssid": "",
        "battery": 91.0,
        "sensors": {
            "temperature": {"state": 77, "attributes": {"unit_of_measurement": "°F"}},
            "battery_state": {"state": "ok"},
            "motion_detected": {"state": False},
        },
    }
    monkeypatch.setattr(main.blink_service, "start", AsyncMock())
    monkeypatch.setattr(main.blink_service, "close", AsyncMock())
    monkeypatch.setattr(main.blink_service, "status", lambda: {"connected": False})
    monkeypatch.setattr(main.blink_service, "capture", AsyncMock(return_value=capture))
    with TestClient(main.app) as client:
        response = client.post("/api/blink/capture")
        assert response.status_code == 201
        record = response.json()
        assert record["temperature"] == 25
        assert record["wifi_signal"] == -58
        assert record["battery"] == 91
        assert record["sensors"]["blink.temperature"]["state"] == 77
        assert record["sensors"]["blink.battery_state"]["state"] == "ok"
        assert client.get(f"/api/images/{record['image_annotated']}").status_code == 200


def test_analysis_source_state_keeps_deleted_annotations_but_excludes_them_from_counts(tmp_path, monkeypatch):
    import uuid

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    main.migrate()
    session_id = uuid.uuid4().hex
    active_one = "000001_20240101_000000.jpg"
    deleted = "000002_20240101_000100.jpg"
    active_two = "000003_20240101_000200.jpg"
    with main.connect() as db:
        db.execute(
            "INSERT INTO sessions (id,name,status,interval_seconds,rotation_degrees,measure_growth,growth_method,started_at,created_at,session_code) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (session_id, "test", "running", 300, 0, 1, "all", "2024-01-01T00:00:00+00:00", "2024-01-01T00:00:00+00:00", main._new_session_code(db)),
        )
        for index, (filename, deleted_at) in enumerate(((active_one, None), (deleted, "2024-01-01T00:02:00+00:00"), (active_two, None))):
            db.execute(
                "INSERT INTO measurements (id,measured_at,temperature,sensors_json,notes,created_at,session_id,session_frame,deleted_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (str(index), f"2024-01-01T00:0{index}:00+00:00", 24.0, "{}", "", "2024-01-01T00:00:00+00:00", session_id, filename, deleted_at),
            )
    captures = tmp_path / "sessions" / session_id / "captures"
    captures.mkdir(parents=True)
    (captures / active_one).write_bytes(b"first")
    (captures / deleted).write_bytes(b"deleted but retained")
    result = main._include_analysis_source_state(session_id, {
        "status": "complete",
        "processed_frames": 2,
        "total_frames": 2,
        "frames": [{"frame_id": 1, "file": active_one}, {"frame_id": 2, "file": deleted}],
    })

    assert result["processed_frames"] == 1
    assert result["total_frames"] == 2
    assert result["deleted_processed_frames"] == 1
    assert result["frames"][0]["source_deleted"] is False
    assert result["frames"][0]["source_available"] is True
    assert result["frames"][1]["source_deleted"] is True
    assert result["frames"][1]["source_available"] is True
    assert result["stale"] is True


def test_growth_analysis_reads_results_created_before_deleted_frame_archive(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    main.migrate()
    session_id = "b" * 32
    result_path = tmp_path / "web" / "analysis" / session_id / "1.0.0" / "results.json"
    result_path.parent.mkdir(parents=True)
    result_path.write_text(json.dumps({
        "session_id": session_id,
        "analysis_version": "1.0.0",
        "status": "complete",
        "processed_frames": 0,
        "total_frames": 0,
        "frames": [],
    }))

    response = main.get_growth_analysis(session_id)

    assert response["analysis"]["frames"] == []
    assert response["analysis"]["deleted_processed_frames"] == 0


def test_reset_analysis_archives_deleted_frames_and_clears_active_reference(tmp_path):
    import growth

    archived = {"frame_id": 1, "file": "000001_20240101_000000.jpg", "methods": {}}
    growth.reset_result(tmp_path, "web", "a" * 32, growth.ANALYSIS_VERSION, 1, [archived])
    result = growth.reset_result(
        tmp_path, "web", "a" * 32, growth.ANALYSIS_VERSION, 1, [archived, archived]
    )

    assert result["status"] == "queued"
    assert result["processed_frames"] == 0
    assert result["reference_frames"] == {method: None for method in growth.METHODS}
    assert result["frames"] == []
    assert result["deleted_frames"] == [archived]


def test_reanalysis_moves_restored_photo_out_of_deleted_archive(tmp_path, monkeypatch):
    import asyncio

    import growth

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    session_id = "a" * 32
    restored_file = "000001_20240101_000000.jpg"
    growth.reset_result(
        tmp_path,
        "web",
        session_id,
        growth.ANALYSIS_VERSION,
        0,
        [{"frame_id": 1, "file": restored_file, "methods": {}}],
    )
    monkeypatch.setattr(main, "_session_frames", lambda _: [{"id": 1, "file": restored_file}])
    monkeypatch.setattr(
        growth,
        "process_frame",
        lambda *args: {"result": {"status": "complete", "frames": [{"file": restored_file}]}},
    )

    result = asyncio.run(main.process_growth_analysis(session_id))
    saved = growth.list_versions(tmp_path, "web", session_id)[0]

    assert result["status"] == "complete"
    assert saved["deleted_frames"] == []


def test_session_capture_endpoint_serves_retained_capture_and_rejects_traversal(tmp_path, monkeypatch):
    import uuid
    from unittest.mock import AsyncMock

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main.blink_service, "start", AsyncMock())
    monkeypatch.setattr(main.blink_service, "close", AsyncMock())
    main.migrate()
    session_id = uuid.uuid4().hex
    filename = "000001_20240101_000000.jpg"
    captures = tmp_path / "sessions" / session_id / "captures"
    captures.mkdir(parents=True)
    (captures / filename).write_bytes(b"retained capture")

    with TestClient(main.app) as client:
        response = client.get(f"/api/session-captures/{session_id}/{filename}")
        assert response.status_code == 200
        assert response.content == b"retained capture"
    with pytest.raises(main.HTTPException) as error:
        main.get_session_capture(session_id, "../../test.sqlite3")
    assert error.value.status_code == 404
