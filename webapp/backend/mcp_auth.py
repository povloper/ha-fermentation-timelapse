"""Single-user OAuth authorization for the remote fermentation MCP endpoint."""
from __future__ import annotations

import hashlib
import html
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RegistrationError,
    RefreshToken,
    TokenError,
)
from mcp.server.auth.routes import MetadataHandler, create_auth_routes, create_protected_resource_routes, build_metadata, cors_middleware
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyHttpUrl
from starlette.routing import Route


DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
DB_PATH = DATA_DIR / "fermentation.sqlite3"
FULL_ACCESS_SCOPE = "fermentation:full"
REFRESH_SCOPE = "offline_access"
ACCESS_TOKEN_SECONDS = 3600
REFRESH_TOKEN_SECONDS = 60 * 60 * 24 * 90


def public_url() -> str:
    return os.getenv("MCP_PUBLIC_URL", "https://fermentation.repou.dev").rstrip("/")


def _db() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def migrate() -> None:
    """Keep OAuth registrations and long-lived refresh tokens across deployments."""
    with _db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS mcp_oauth_clients (
            client_id TEXT PRIMARY KEY, client_json TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS mcp_oauth_pending (
            request_hash TEXT PRIMARY KEY, pending_json TEXT NOT NULL, expires_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS mcp_oauth_codes (
            code_hash TEXT PRIMARY KEY, code_json TEXT NOT NULL, expires_at INTEGER NOT NULL
        )""")
        code_columns = {row[1] for row in db.execute("PRAGMA table_info(mcp_oauth_codes)")}
        if "expires_at" not in code_columns:
            db.execute("ALTER TABLE mcp_oauth_codes ADD COLUMN expires_at INTEGER NOT NULL DEFAULT 0")
        db.execute("""CREATE TABLE IF NOT EXISTS mcp_oauth_tokens (
            token_hash TEXT PRIMARY KEY, token_type TEXT NOT NULL, token_json TEXT NOT NULL,
            family_id TEXT NOT NULL, expires_at INTEGER NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_mcp_oauth_tokens_family ON mcp_oauth_tokens(family_id)")
        db.execute("INSERT OR IGNORE INTO schema_migrations VALUES (10, datetime('now'))")


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _json_model(value: Any) -> str:
    return value.model_dump_json(exclude_none=True)


class SingleUserOAuthProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    """OAuth authorization server with one shared full-access password."""

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with _db() as db:
            row = db.execute("SELECT client_json FROM mcp_oauth_clients WHERE client_id=?", (client_id,)).fetchone()
        return OAuthClientInformationFull.model_validate_json(row["client_json"]) if row else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        if not client_info.client_id or not client_info.redirect_uris:
            raise RegistrationError("invalid_client_metadata", "A client ID and redirect URI are required")
        if client_info.token_endpoint_auth_method not in {None, "none"}:
            raise RegistrationError("invalid_client_metadata", "Only public OAuth clients are supported")
        with _db() as db:
            now = int(time.time())
            db.execute("DELETE FROM mcp_oauth_pending WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM mcp_oauth_codes WHERE expires_at<=?", (now,))
            db.execute(
                "INSERT OR REPLACE INTO mcp_oauth_clients(client_id,client_json) VALUES (?,?)",
                (client_info.client_id, _json_model(client_info)),
            )

    async def authorize(self, client: OAuthClientInformationFull, params: Any) -> str:
        if not os.getenv("MCP_ACCESS_PASSWORD"):
            raise AuthorizeError("temporarily_unavailable", "Set MCP_ACCESS_PASSWORD to enable MCP access")
        if params.resource and params.resource.rstrip("/") != (public_url() + "/mcp"):
            raise AuthorizeError("invalid_target", "The requested resource does not match this server")
        request_id = secrets.token_urlsafe(32)
        pending = {
            "client_id": client.client_id,
            "state": params.state,
            "scopes": list(dict.fromkeys([*(params.scopes or []), FULL_ACCESS_SCOPE, REFRESH_SCOPE])),
            "code_challenge": params.code_challenge,
            "redirect_uri": str(params.redirect_uri),
            "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
            "resource": params.resource,
        }
        with _db() as db:
            db.execute(
                "INSERT INTO mcp_oauth_pending(request_hash,pending_json,expires_at) VALUES (?,?,?)",
                (_hash(request_id), json.dumps(pending), int(time.time()) + 600),
            )
        return f"{public_url()}/oauth/consent?request_id={request_id}"

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        with _db() as db:
            row = db.execute(
                "SELECT code_json,expires_at FROM mcp_oauth_codes WHERE code_hash=?", (_hash(authorization_code),)
            ).fetchone()
            if row and row["expires_at"] <= int(time.time()):
                db.execute("DELETE FROM mcp_oauth_codes WHERE code_hash=?", (_hash(authorization_code),))
                return None
        if not row:
            return None
        code = AuthorizationCode.model_validate_json(row["code_json"])
        return code if code.client_id == client.client_id else None

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        code_hash = _hash(authorization_code.code)
        with _db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT expires_at FROM mcp_oauth_codes WHERE code_hash=?", (code_hash,)).fetchone()
            if not row or row["expires_at"] <= int(time.time()):
                db.execute("DELETE FROM mcp_oauth_codes WHERE code_hash=?", (code_hash,))
                raise TokenError("invalid_grant", "Authorization code was already used")
            db.execute("DELETE FROM mcp_oauth_codes WHERE code_hash=?", (code_hash,))
        return self._issue_tokens(client.client_id or "", authorization_code.scopes, authorization_code.resource)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        return self._load_token(client.client_id or "", refresh_token, "refresh", RefreshToken)

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        with _db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT family_id FROM mcp_oauth_tokens WHERE token_hash=? AND token_type='refresh'",
                (_hash(refresh_token.token),),
            ).fetchone()
            if not old:
                raise TokenError("invalid_grant", "Refresh token was already used")
            family_id = old["family_id"]
            db.execute("DELETE FROM mcp_oauth_tokens WHERE family_id=?", (family_id,))
        return self._issue_tokens(client.client_id or "", scopes, family_id=family_id)

    async def load_access_token(self, token: str) -> AccessToken | None:
        with _db() as db:
            row = db.execute(
                "SELECT token_json,expires_at FROM mcp_oauth_tokens WHERE token_hash=? AND token_type='access'",
                (_hash(token),),
            ).fetchone()
        if not row or row["expires_at"] <= int(time.time()):
            return None
        return AccessToken.model_validate_json(row["token_json"])

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        token_hash = _hash(token.token)
        with _db() as db:
            row = db.execute("SELECT family_id FROM mcp_oauth_tokens WHERE token_hash=?", (token_hash,)).fetchone()
            if row:
                db.execute("DELETE FROM mcp_oauth_tokens WHERE family_id=?", (row["family_id"],))

    def create_authorization_code(self, client_id: str, pending: dict[str, Any]) -> str:
        code_value = secrets.token_urlsafe(32)
        code = AuthorizationCode(
            code=code_value,
            scopes=pending["scopes"],
            expires_at=time.time() + 300,
            client_id=client_id,
            code_challenge=pending["code_challenge"],
            redirect_uri=pending["redirect_uri"],
            redirect_uri_provided_explicitly=pending["redirect_uri_provided_explicitly"],
            resource=pending["resource"],
        )
        with _db() as db:
            db.execute(
                "INSERT INTO mcp_oauth_codes(code_hash,code_json,expires_at) VALUES (?,?,?)",
                (_hash(code_value), _json_model(code), int(code.expires_at)),
            )
        return code_value

    def consume_pending(self, request_id: str) -> dict[str, Any] | None:
        with _db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT pending_json,expires_at FROM mcp_oauth_pending WHERE request_hash=?",
                (_hash(request_id),),
            ).fetchone()
            if not row or row["expires_at"] <= int(time.time()):
                db.execute("DELETE FROM mcp_oauth_pending WHERE request_hash=?", (_hash(request_id),))
                return None
            db.execute("DELETE FROM mcp_oauth_pending WHERE request_hash=?", (_hash(request_id),))
        return json.loads(row["pending_json"])

    def peek_pending(self, request_id: str) -> dict[str, Any] | None:
        with _db() as db:
            row = db.execute(
                "SELECT pending_json,expires_at FROM mcp_oauth_pending WHERE request_hash=?",
                (_hash(request_id),),
            ).fetchone()
        if not row or row["expires_at"] <= int(time.time()):
            return None
        return json.loads(row["pending_json"])

    def _load_token(self, client_id: str, value: str, kind: str, model: Any) -> Any | None:
        with _db() as db:
            row = db.execute(
                "SELECT token_json,expires_at FROM mcp_oauth_tokens WHERE token_hash=? AND token_type=?",
                (_hash(value), kind),
            ).fetchone()
        if not row or row["expires_at"] <= int(time.time()):
            return None
        token = model.model_validate_json(row["token_json"])
        return token if token.client_id == client_id else None

    def _issue_tokens(
        self, client_id: str, scopes: list[str], resource: str | None = None, family_id: str | None = None
    ) -> OAuthToken:
        access_value = secrets.token_urlsafe(40)
        refresh_value = secrets.token_urlsafe(40)
        family_id = family_id or secrets.token_urlsafe(24)
        now = int(time.time())
        access = AccessToken(
            token=access_value,
            client_id=client_id,
            scopes=scopes,
            expires_at=now + ACCESS_TOKEN_SECONDS,
            resource=resource,
        )
        refresh = RefreshToken(
            token=refresh_value,
            client_id=client_id,
            scopes=scopes,
            expires_at=now + REFRESH_TOKEN_SECONDS,
        )
        with _db() as db:
            db.executemany(
                "INSERT INTO mcp_oauth_tokens(token_hash,token_type,token_json,family_id,expires_at) VALUES (?,?,?,?,?)",
                [
                    (_hash(access_value), "access", _json_model(access), family_id, now + ACCESS_TOKEN_SECONDS),
                    (_hash(refresh_value), "refresh", _json_model(refresh), family_id, now + REFRESH_TOKEN_SECONDS),
                ],
            )
            db.execute("DELETE FROM mcp_oauth_tokens WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM mcp_oauth_pending WHERE expires_at<=?", (now,))
        return OAuthToken(
            access_token=access_value,
            expires_in=ACCESS_TOKEN_SECONDS,
            refresh_token=refresh_value,
            scope=" ".join(scopes),
        )


provider = SingleUserOAuthProvider()


async def require_access_token(request: Request) -> AccessToken:
    authorization = request.headers.get("authorization", "")
    scheme, _, value = authorization.partition(" ")
    token = await provider.load_access_token(value) if scheme.lower() == "bearer" and value else None
    if (
        token
        and FULL_ACCESS_SCOPE in token.scopes
        and (not token.resource or token.resource.rstrip("/") == f"{public_url()}/mcp")
    ):
        return token
    metadata = f"{public_url()}/.well-known/oauth-protected-resource/mcp"
    raise HTTPException(
        status_code=401,
        detail="MCP authorization required",
        headers={"WWW-Authenticate": f'Bearer resource_metadata="{metadata}"'},
    )


async def consent_page(request: Request) -> Response:
    request_id = request.query_params.get("request_id", "")
    if not provider.peek_pending(request_id):
        return HTMLResponse("<h1>Autorització caducada</h1><p>Torna a iniciar la connexió des de ChatGPT.</p>", status_code=400)
    content = f"""<!doctype html><html lang="ca"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
    <title>Autoritza Fermenta</title><body style="font:16px system-ui;max-width:34rem;margin:10vh auto;padding:1rem;color:#20352a">
    <h1>Accés de ChatGPT a Fermenta</h1><p>Aquesta autorització permet llegir i gestionar sessions, captures, el compte i les càmeres Blink, fotos, mesures, anàlisis i timelapses.</p>
    <p>És un únic accés complet. No hi ha permisos separats per eina.</p>
    <form method="post" action="/oauth/consent"><input type="hidden" name="request_id" value="{html.escape(request_id, quote=True)}">
    <label for="password">Contrasenya d’accés MCP</label><br><input id="password" name="password" type="password" required autocomplete="current-password" style="font:inherit;padding:.7rem;width:100%;box-sizing:border-box;margin:.5rem 0 1rem">
    <button style="font:inherit;padding:.7rem 1rem">Autoritza accés complet</button></form></body></html>"""
    return HTMLResponse(content, headers={"Cache-Control": "no-store"})


async def consent_submit(request: Request) -> Response:
    form = await request.form()
    request_id = str(form.get("request_id", ""))
    password = str(form.get("password", ""))
    configured = os.getenv("MCP_ACCESS_PASSWORD", "")
    if not configured or not secrets.compare_digest(password.encode(), configured.encode()):
        return HTMLResponse(
            "<h1>Contrasenya incorrecta</h1><p>Tanca aquesta pàgina i torna a iniciar la connexió des de ChatGPT.</p>",
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )
    pending = provider.consume_pending(request_id)
    if not pending:
        return HTMLResponse("<h1>Autorització caducada</h1><p>Torna a iniciar la connexió des de ChatGPT.</p>", status_code=400)
    code = provider.create_authorization_code(pending["client_id"], pending)
    params = {"code": code}
    if pending.get("state"):
        params["state"] = pending["state"]
    return RedirectResponse(f"{pending['redirect_uri']}?{urlencode(params)}", status_code=303, headers={"Cache-Control": "no-store"})


def auth_routes() -> list[Route]:
    issuer = AnyHttpUrl(public_url())
    metadata = build_metadata(
        issuer,
        service_documentation_url=None,
        client_registration_options=ClientRegistrationOptions(
            enabled=True,
            valid_scopes=[FULL_ACCESS_SCOPE, REFRESH_SCOPE],
            default_scopes=[FULL_ACCESS_SCOPE, REFRESH_SCOPE],
        ),
        revocation_options=RevocationOptions(enabled=True),
    )
    # This server only registers public clients (no client secret). The MCP SDK
    # metadata defaults to confidential client methods, so advertise the method
    # that register_client and the token endpoint actually support.
    metadata.token_endpoint_auth_methods_supported = ["none"]
    metadata.revocation_endpoint_auth_methods_supported = ["none"]
    routes = create_auth_routes(
        provider,
        issuer_url=issuer,
        client_registration_options=ClientRegistrationOptions(
            enabled=True,
            valid_scopes=[FULL_ACCESS_SCOPE, REFRESH_SCOPE],
            default_scopes=[FULL_ACCESS_SCOPE, REFRESH_SCOPE],
        ),
        revocation_options=RevocationOptions(enabled=True),
    )
    routes = [route for route in routes if route.path != "/.well-known/oauth-authorization-server"]
    routes.insert(0, Route(
        "/.well-known/oauth-authorization-server",
        endpoint=cors_middleware(MetadataHandler(metadata).handle, ["GET", "OPTIONS"]),
        methods=["GET", "OPTIONS"],
    ))
    return [
        *routes,
        *create_protected_resource_routes(
            resource_url=AnyHttpUrl(f"{public_url()}/mcp"),
            authorization_servers=[issuer],
            scopes_supported=[FULL_ACCESS_SCOPE],
            resource_name="Fermenta",
        ),
        Route("/oauth/consent", consent_page, methods=["GET"]),
        Route("/oauth/consent", consent_submit, methods=["POST"]),
    ]
