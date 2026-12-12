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

## ChatGPT MCP access

To enable the single-user ChatGPT integration, add `MCP_ACCESS_PASSWORD` to the Coolify application's runtime environment. Use a long, unique password and keep it out of Git and the Docker build arguments. `MCP_PUBLIC_URL` defaults to `https://fermentation.repou.dev`; set it only if the app uses another public HTTPS origin. No redeploy-time database setup is needed: the OAuth tables migrate into the existing `/data/fermentation.sqlite3` database at startup.

Add `https://fermentation.repou.dev/mcp` as a custom MCP server in ChatGPT on the web and choose OAuth. The server advertises public OAuth clients (`none`) with PKCE, dynamic client registration, and refresh tokens. On first authorization, enter the configured MCP access password. That single authorization grants full access to every exposed app action. There is no per-tool permission setup in Fermenta. ChatGPT may show its own confirmation for writes. The direct Blink account and 2FA tools are available through this same grant; only enter those credentials when you explicitly intend to connect or reconnect Blink. OpenAI currently documents custom MCP connections for Business and Enterprise/Edu workspaces on the web; check current [ChatGPT connection availability](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) for account-plan changes. The custom connection setup is not available in the ChatGPT mobile app.

If the domain uses Coolify HTTP Basic Auth, exempt `/mcp`, `/.well-known/*`, `/oauth/*`, `/authorize`, `/token`, `/register`, and `/revoke` from that challenge so ChatGPT can discover OAuth and complete authorization. The FastAPI MCP endpoint has its own OAuth access-token check. Keep HTTPS enabled.

Back up `/data` regularly. It contains the SQLite database, direct Blink refresh token, and both original and annotated photos. The container runs as an unprivileged user, so make sure the mounted volume is writable by that user.
