# Deploying the web app with Coolify

Create an application in Coolify from this repository and configure it to build the root `Dockerfile`. Expose container port `8000` and attach a persistent volume at `/data`. Configure a health check at `/api/health` if Coolify does not use the Dockerfile health check. SQLite and photos are lost if `/data` is not persistent.

Build metadata is generated without manually configured application variables:

| Argument | Meaning |
| --- | --- |
| Web version | Read from `webapp/frontend/package.json`; incremented by the local pre-commit hook |
| Git commit | Read from Coolify's predefined `SOURCE_COMMIT` runtime variable |
| Build date | Generated in UTC by the backend build stage of the Dockerfile |

Set these as runtime environment variables to enable Home Assistant capture:

| Variable | Required | Example |
| --- | --- | --- |
| `HA_URL` | Yes | `http://homeassistant.local:8123` |
| `HA_TOKEN` | Yes | Home Assistant long-lived access token; store as a Coolify secret |
| `HA_CAMERA_ENTITY` | Yes | `camera.fermentacio` |
| `HA_CAMERA_TRIGGER_SERVICE` | No | `blink.trigger_camera` to request a fresh Blink image |
| `HA_TEMPERATURE_ENTITY` | Yes | `sensor.fermentador_temperature` |
| `HA_HUMIDITY_ENTITY` | No | `sensor.fermentador_humidity` |
| `HA_WIFI_ENTITY` | No | `sensor.camera_wifi_signal` (numeric dBm; optional `ssid` attribute) |
| `HA_BATTERY_ENTITY` | No | `sensor.camera_battery` |
| `HA_PRESSURE_ENTITY` | No | `sensor.room_pressure` |

The application container must be able to reach the Home Assistant URL over the network. The web app never exposes `HA_TOKEN` through its API. After updating environment variables, restart the application so the backend reads the new configuration.

Back up `/data` regularly. It contains the SQLite database and both original and annotated photos. The container runs as an unprivileged user, so make sure the mounted volume is writable by that user.
