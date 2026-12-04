# Deploying the web app with Coolify

Create an application in Coolify from this repository and configure it to build the root `Dockerfile`. Expose container port `8000` and attach a persistent volume at `/data`. Configure a health check at `/api/health` if Coolify does not use the Dockerfile health check. SQLite, Blink authentication, captures, analysis, and videos are lost if `/data` is not persistent.

Build metadata is generated without manually configured application variables:

| Value | Meaning |
| --- | --- |
| Web version | Read from `webapp/frontend/package.json`; incremented by the local pre-commit hook |
| Git commit | Read from Coolify's predefined `SOURCE_COMMIT` runtime variable |
| Build date | Generated in UTC by the backend build stage of the Dockerfile |

No Home Assistant URL, token, or entity IDs are needed. After the first deployment, open the app over HTTPS, choose **Connecta Blink** in the sidebar, enter the Blink account email and password, and submit the verification code Blink sends by email or SMS. Choose the Blink camera from the list if the account has more than one. The app saves the refresh token under `/data` so the connection survives redeploys; it does not save the password. Keep Coolify's access protection enabled because the app can request camera snapshots and stores the Blink refresh token.

The app enforces at least 60 seconds between new Blink snapshots. Use a longer session interval when possible to reduce camera wake-ups and API requests. Manual sessions, photo uploads, growth analysis, and timelapse generation also work without connecting Blink.

Back up `/data` regularly. It contains the SQLite database, direct Blink refresh token, and both original and annotated photos. The container runs as an unprivileged user, so make sure the mounted volume is writable by that user.
