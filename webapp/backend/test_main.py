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


def test_home_assistant_capture_keeps_sensor_attributes(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(main, "IMAGE_DIR", tmp_path / "measurements")
    monkeypatch.setenv("HA_URL", "http://ha.test:8123")
    monkeypatch.setenv("HA_TOKEN", "test-secret")
    monkeypatch.setenv("HA_CAMERA_ENTITY", "camera.ferment")
    monkeypatch.setenv("HA_CAMERA_TRIGGER_SERVICE", "blink.trigger_camera")
    monkeypatch.setattr(main, "HA_ENTITIES", {
        "temperature": "sensor.temp", "humidity": "sensor.humidity", "wifi": "sensor.rssi",
        "battery": "", "pressure": "",
    })
    main.migrate()
    image = Image.new("RGB", (40, 30), "#b3c58a")
    stream = io.BytesIO()
    image.save(stream, format="JPEG")
    states = [
        {"entity_id": "sensor.temp", "state": "77", "attributes": {"unit_of_measurement": "°F"}, "last_changed": "2026-01-01T10:00:00+00:00"},
        {"entity_id": "sensor.humidity", "state": "67", "attributes": {"unit_of_measurement": "%"}},
        {"entity_id": "sensor.rssi", "state": "-58", "attributes": {"ssid": "Ferment WiFi", "unit_of_measurement": "dBm"}},
    ]
    requests = []
    def fake_request(path, accept="application/json", method="GET", json_body=None):
        requests.append((path, method, json_body))
        if path == "/api/states":
            return json.dumps(states).encode(), "application/json"
        if path.startswith("/api/services/"):
            return b"[]", "application/json"
        return stream.getvalue(), "image/jpeg"
    monkeypatch.setattr(main, "ha_request", fake_request)
    with TestClient(main.app) as client:
        response = client.post("/api/home-assistant/capture")
        assert response.status_code == 201
        record = response.json()
        assert record["temperature"] == 25
        assert record["wifi_signal"] == -58
        assert record["wifi_ssid"] == "Ferment WiFi"
        assert requests[0] == ("/api/services/blink/trigger_camera", "POST", {"entity_id": "camera.ferment"})
        assert requests[1][0] == "/api/camera_proxy/camera.ferment"
        assert requests[2][0] == "/api/states"
        assert record["sensors"]["sensor.temp"]["state"] == "77"
        assert record["sensors"]["sensor.temp"]["attributes"]["unit_of_measurement"] == "°F"
        annotated = client.get(f"/api/images/{record['image_annotated']}")
        assert annotated.status_code == 200
        assert annotated.content != stream.getvalue()
