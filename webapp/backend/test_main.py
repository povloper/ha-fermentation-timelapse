import base64
import hashlib
import io
from urllib.parse import parse_qs, urlparse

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
        assert client.get(f"/api/measurements/{record['id']}").json()["id"] == record["id"]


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
        assert client.get("/api/sessions", params={"search": codes[0]}).json()[0]["session_code"] == codes[0]
        assert client.get(f"/api/sessions/{codes[0]}").json()["session_code"] == codes[0]
        renamed = client.patch(f"/api/sessions/{codes[1]}", json={"name": "Canviada pel codi"})
        assert renamed.status_code == 200 and renamed.json()["name"] == "Canviada pel codi"
        assert client.post(f"/api/sessions/{codes[1]}/pause").json()["status"] == "paused"
        assert client.post(f"/api/sessions/{codes[1]}/resume").json()["status"] == "running"
        client.delete(f"/api/sessions/{codes[0]}")
        deleted = client.get("/api/sessions", params={"status": "deleted"}).json()
        assert [session["session_code"] for session in deleted] == [codes[0]]


def test_elaboration_crud_membership_move_and_session_integrity(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main.blink_service, "start", AsyncMock())
    monkeypatch.setattr(main.blink_service, "close", AsyncMock())
    monkeypatch.setattr(main.blink_service, "status", lambda: {"connected": False, "cameras": [], "selected_camera": None})

    with TestClient(main.app) as client:
        sessions = [client.post("/api/sessions", json={"name": f"Sessió {index}"}).json() for index in range(3)]
        first = client.post("/api/elaborations", json={
            "name": "Intent 3", "description": "**massa**", "session_ids": [sessions[0]["session_code"]],
        })
        second = client.post("/api/elaborations", json={
            "name": "Intent 4", "session_ids": [sessions[1]["id"]],
        })
        assert first.status_code == second.status_code == 201
        first = first.json()
        second = second.json()
        assert first["description"] == "**massa**"
        assert [item["id"] for item in client.get(f"/api/elaborations/{first['elaboration_code']}").json()["sessions"]] == [sessions[0]["id"]]
        with main.connect() as db:
            db.execute("UPDATE sessions SET started_at=? WHERE id=?", ("2026-12-12T20:08:00+02:00", sessions[0]["id"]))
            db.execute("UPDATE sessions SET started_at=? WHERE id=?", ("2026-12-07T14:21:00+00:00", sessions[1]["id"]))
            db.execute("UPDATE elaborations SET created_at=? WHERE id=?", ("2026-12-01T00:00:00+00:00", first["id"]))
            db.execute("UPDATE elaborations SET created_at=? WHERE id=?", ("2026-12-30T00:00:00+00:00", second["id"]))
        sorted_groups = client.get("/api/elaborations").json()
        assert [item["id"] for item in sorted_groups] == [first["id"], second["id"]]
        assert sorted_groups[0]["activity_at"] == "2026-12-12T20:08:00+02:00"

        listed = client.get("/api/sessions").json()
        by_id = {item["id"]: item for item in listed}
        assert by_id[sessions[0]["id"]]["elaboration_id"] == first["id"]
        assert by_id[sessions[0]["id"]]["elaboration_name"] == "Intent 3"
        assert by_id[sessions[2]["id"]]["elaboration_id"] is None
        assert [item["id"] for item in client.get("/api/sessions", params={"elaboration": first["elaboration_code"]}).json()] == [sessions[0]["id"]]
        assert {item["id"] for item in client.get("/api/sessions", params={"elaboration": "unassigned"}).json()} == {sessions[2]["id"]}

        duplicate = client.patch(f"/api/elaborations/{first['id']}", json={"session_ids": [sessions[0]["id"], sessions[0]["session_code"]]})
        assert duplicate.status_code == 422 and "més d’una vegada" in duplicate.json()["detail"]
        missing_session = client.patch(f"/api/elaborations/{first['id']}", json={"session_ids": ["missing"]})
        assert missing_session.status_code == 422
        missing_elaboration = client.get("/api/elaborations/missing")
        assert missing_elaboration.status_code == 404

        conflict = client.patch(f"/api/elaborations/{first['id']}", json={"name": "Canvi parcial", "session_ids": [sessions[2]["id"], sessions[1]["id"]]})
        assert conflict.status_code == 409
        unchanged = client.get(f"/api/elaborations/{first['id']}").json()
        assert unchanged["name"] == "Intent 3"
        assert [item["id"] for item in unchanged["sessions"]] == [sessions[0]["id"]]

        # A saved measurement remains linked to its original session through moves and group deletion.
        with main.connect() as db:
            db.execute(
                "INSERT INTO measurements (id,measured_at,temperature,sensors_json,notes,created_at,session_id) VALUES (?,?,?,?,?,?,?)",
                ("measurement-kept", "2026-01-01T00:00:00+00:00", 20.0, "{}", "kept", "2026-01-01T00:00:00+00:00", sessions[1]["id"]),
            )

        detached = client.patch(f"/api/elaborations/{first['id']}", json={"session_ids": []})
        assert detached.status_code == 200 and detached.json()["sessions"] == []
        assert client.get(f"/api/sessions/{sessions[0]['id']}").json()["elaboration_id"] is None
        failed_move = client.post(f"/api/elaborations/{first['id']}/sessions/move", json={"session_ids": [sessions[1]["id"], "missing"]})
        assert failed_move.status_code == 422
        assert [item["id"] for item in client.get(f"/api/elaborations/{second['id']}").json()["sessions"]] == [sessions[1]["id"]]
        moved = client.post(f"/api/elaborations/{first['id']}/sessions/move", json={"session_ids": [sessions[1]["session_code"], sessions[0]["id"]]})
        assert moved.status_code == 200
        assert {item["id"] for item in moved.json()["sessions"]} == {sessions[0]["id"], sessions[1]["id"]}
        assert client.get(f"/api/elaborations/{second['id']}").json()["sessions"] == []
        assert client.get(f"/api/sessions/{sessions[1]['id']}").json()["elaboration_id"] == first["id"]
        with main.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM measurements WHERE id='measurement-kept'").fetchone()[0] == 1

        replaced = client.patch(f"/api/elaborations/{first['id']}", json={"name": "Intent 3 corregit", "session_ids": [sessions[2]["id"]]})
        assert replaced.status_code == 200
        assert replaced.json()["name"] == "Intent 3 corregit"
        assert [item["id"] for item in replaced.json()["sessions"]] == [sessions[2]["id"]]
        assert client.get(f"/api/sessions/{sessions[0]['id']}").json()["elaboration_id"] is None

        deleted = client.delete(f"/api/elaborations/{first['id']}")
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        assert client.get(f"/api/elaborations/{first['id']}").status_code == 404
        for session in sessions:
            assert client.get(f"/api/sessions/{session['id']}").status_code == 200
        with main.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM measurements WHERE id='measurement-kept'").fetchone()[0] == 1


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
    with main.connect() as db:
        db.execute(
            "INSERT INTO sessions (id,name,status,interval_seconds,rotation_degrees,measure_growth,growth_method,started_at,created_at,session_code,growth_box_json,growth_surface_y) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (session_id, "growth", "finished", 300, 0, 1, "all", "2024-01-01T00:00:00+00:00", "2024-01-01T00:00:00+00:00", main._new_session_code(db), '{"x":0.1,"y":0.1,"width":0.8,"height":0.8}', 0.6),
        )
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
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    main.migrate()
    session_id = "a" * 32
    restored_file = "000001_20240101_000000.jpg"
    with main.connect() as db:
        db.execute(
            "INSERT INTO sessions (id,name,status,interval_seconds,rotation_degrees,measure_growth,growth_method,started_at,created_at,session_code,growth_box_json,growth_surface_y) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (session_id, "growth", "finished", 300, 0, 1, "all", "2024-01-01T00:00:00+00:00", "2024-01-01T00:00:00+00:00", main._new_session_code(db), '{"x":0.1,"y":0.1,"width":0.8,"height":0.8}', 0.6),
        )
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


def test_mcp_measurement_json_adapter_uses_existing_upload_storage(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main, "IMAGE_DIR", tmp_path / "measurements")
    monkeypatch.setattr(main.blink_service, "start", AsyncMock())
    monkeypatch.setattr(main.blink_service, "close", AsyncMock())
    monkeypatch.setattr(main.blink_service, "status", lambda: {"connected": False, "cameras": []})
    main.migrate()
    image = Image.new("RGB", (64, 48), "#b3c58a")
    stream = io.BytesIO()
    image.save(stream, format="JPEG")
    with TestClient(main.app) as client:
        session = client.post("/api/sessions", json={"name": "MCP test"}).json()
        response = client.post("/api/mcp/measurements", json={
            "temperature": 23.8,
            "notes": "MCP manual entry",
            "sensors": {"ph": {"state": 3.8}},
            "session": session["session_code"],
            "image_filename": "jar.jpg",
            "image_base64": base64.b64encode(stream.getvalue()).decode("ascii"),
        })
        assert response.status_code == 201
        record = response.json()
        assert record["session_id"] == session["id"]
        assert record["sensors"]["ph"]["state"] == 3.8
        assert record["sensors"]["_image"]["width"] == 64
        assert (tmp_path / "measurements" / record["image_original"]).is_file()
        import asyncio

        photo = asyncio.run(main.mcp_server._call_image_tool(
            "get_measurement_photo", {"measurement_id": record["id"], "variant": "original"}
        ))
        assert photo.content[0].type == "image"
        assert base64.b64decode(photo.content[0].data) == stream.getvalue()


def test_mcp_video_download_returns_an_embedded_resource(tmp_path, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main.blink_service, "start", AsyncMock())
    monkeypatch.setattr(main.blink_service, "close", AsyncMock())
    monkeypatch.setattr(main.blink_service, "status", lambda: {"connected": False, "cameras": []})
    main.migrate()
    with TestClient(main.app) as client:
        session = client.post("/api/sessions", json={"name": "MCP video"}).json()
        video = b"small encoded mp4 fixture"
        video_path = tmp_path / "sessions" / session["id"] / "timelapse.mp4"
        video_path.parent.mkdir(parents=True)
        video_path.write_bytes(video)
        result = asyncio.run(main.mcp_server._call_image_tool("download_session_video", {"session": session["session_code"]}))
        assert result.content[0].type == "resource"
        assert result.content[0].resource.mimeType == "video/mp4"
        assert base64.b64decode(result.content[0].resource.blob) == video


def test_mcp_oauth_grants_full_access_and_rotates_refresh_token(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    import mcp_auth

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setenv("MCP_ACCESS_PASSWORD", "a long test secret")
    monkeypatch.setattr(main.blink_service, "start", AsyncMock())
    monkeypatch.setattr(main.blink_service, "close", AsyncMock())
    monkeypatch.setattr(main.blink_service, "status", lambda: {"connected": False, "cameras": []})
    main.migrate()
    code_verifier = "verifier-string-long-enough-for-pkce"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")
    with TestClient(main.app) as client:
        registration = client.post("/register", json={
            "redirect_uris": ["https://client.example/callback"],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": f"{mcp_auth.FULL_ACCESS_SCOPE} {mcp_auth.REFRESH_SCOPE}",
            "client_name": "Fermenta test",
        })
        assert registration.status_code == 201
        client_id = registration.json()["client_id"]
        authorization = client.get("/authorize", params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": "https://client.example/callback",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "test-state",
            "scope": f"{mcp_auth.FULL_ACCESS_SCOPE} {mcp_auth.REFRESH_SCOPE}",
            "resource": "https://fermentation.repou.dev/mcp",
        }, follow_redirects=False)
        assert authorization.status_code == 302
        consent_id = parse_qs(urlparse(authorization.headers["location"]).query)["request_id"][0]
        consent = client.post("/oauth/consent", data={
            "request_id": consent_id,
            "password": "a long test secret",
        }, follow_redirects=False)
        assert consent.status_code == 303
        callback = urlparse(consent.headers["location"])
        code = parse_qs(callback.query)["code"][0]
        assert parse_qs(callback.query)["state"] == ["test-state"]
        token_response = client.post("/token", data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": "https://client.example/callback",
            "code_verifier": code_verifier,
        })
        assert token_response.status_code == 200
        issued = token_response.json()
        assert mcp_auth.FULL_ACCESS_SCOPE in issued["scope"].split()
        denied = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert denied.status_code == 401
        assert "/.well-known/oauth-protected-resource/mcp" in denied.headers["www-authenticate"]
        initialized = client.post(
            "/mcp",
            headers={
                "Authorization": f"Bearer {issued['access_token']}",
                "Accept": "application/json, text/event-stream",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "fermenta-test", "version": "1"},
                },
            },
        )
        assert initialized.status_code == 200
        session_id = initialized.headers["mcp-session-id"]
        tool_list = client.post(
            "/mcp",
            headers={
                "Authorization": f"Bearer {issued['access_token']}",
                "Accept": "application/json, text/event-stream",
                "Mcp-Session-Id": session_id,
            },
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert tool_list.status_code == 200
        assert "get_growth_annotation" in tool_list.text
        assert "get_session_frame_photo" in tool_list.text
        assert "create_session_api_sessions_post" in tool_list.text
        for name in (
            "list_elaborations_api_elaborations_get", "create_elaboration_api_elaborations_post",
            "get_elaboration_api_elaborations__elaboration_ref__get", "update_elaboration_api_elaborations__elaboration_ref__patch",
            "delete_elaboration_api_elaborations__elaboration_ref__delete",
            "move_elaboration_sessions_api_elaborations__elaboration_ref__sessions_move_post",
        ):
            assert name in tool_list.text
        tool_call = client.post(
            "/mcp",
            headers={
                "Authorization": f"Bearer {issued['access_token']}",
                "Accept": "application/json, text/event-stream",
                "Mcp-Session-Id": session_id,
            },
            json={
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "list_elaborations_api_elaborations_get", "arguments": {}},
            },
        )
        assert tool_call.status_code == 200
        assert '"isError":false' in tool_call.text or '"isError": false' in tool_call.text
        refreshed = client.post("/token", data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": issued["refresh_token"],
        })
        assert refreshed.status_code == 200
        assert refreshed.json()["refresh_token"] != issued["refresh_token"]
        import asyncio

        assert asyncio.run(mcp_auth.provider.load_access_token(issued["access_token"])) is None
