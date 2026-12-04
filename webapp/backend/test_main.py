import io

from fastapi.testclient import TestClient
from PIL import Image

import main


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
