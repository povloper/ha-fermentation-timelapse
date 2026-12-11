"""Expose the web API as MCP tools and return saved photos as image content."""
from __future__ import annotations

import base64
from typing import Any
from urllib.parse import quote

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi_mcp import AuthConfig, FastApiMCP
from mcp import types
from mcp.types import (
    BlobResourceContents,
    CallToolResult,
    EmbeddedResource,
    ImageContent,
    ListToolsRequest,
    ListToolsResult,
    ResourceLink,
    ServerResult,
    TextContent,
    Tool,
)

from mcp_auth import auth_routes, migrate as migrate_auth, public_url, require_access_token


def _json_api_operations(app: FastAPI) -> list[str]:
    """Select JSON API operations from OpenAPI; adding a route adds its MCP tool."""
    schema = app.openapi()
    routes = {
        (route.path, method): route
        for route in app.routes
        if hasattr(route, "methods")
        for method in route.methods
    }
    operations: list[str] = []
    for path, path_item in schema.get("paths", {}).items():
        if not path.startswith("/api/"):
            continue
        for method, operation in path_item.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            if not isinstance(operation, dict) or not operation.get("operationId"):
                continue
            route = routes.get((path, method.upper()))
            if route:
                response_class = getattr(route.response_class, "value", route.response_class)
                if isinstance(response_class, type) and not issubclass(response_class, JSONResponse):
                    continue  # Derive binary/HTML exclusions from the route instead of maintaining an endpoint list.
            request_body = operation.get("requestBody", {}).get("content", {})
            if request_body and not any(content_type == "application/json" for content_type in request_body):
                continue
            responses = operation.get("responses", {})
            response_types = {
                content_type
                for response in responses.values()
                for content_type in (response.get("content", {}) if isinstance(response, dict) else {})
            }
            if response_types and "application/json" not in response_types:
                continue  # Images, video, static assets and other binary responses use direct image tools.
            operations.append(operation["operationId"])
    return operations


def _image_tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> Tool:
    return Tool(
        name=name,
        description=description,
        inputSchema={
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    )


class FermentationMCP(FastApiMCP):
    """FastAPI-MCP generated tools plus image-returning tools for vision models."""

    def setup_server(self) -> None:
        super().setup_server()
        server = self.server
        original_list = server.request_handlers[ListToolsRequest]
        original_call = server.request_handlers[types.CallToolRequest]

        extra_tools = [
            _image_tool(
                "get_measurement_photo",
                "Return a saved measurement photo as an image. Choose original or temperature-annotated version.",
                {
                    "measurement_id": {"type": "string", "description": "Measurement UUID"},
                    "variant": {"type": "string", "enum": ["original", "annotated"]},
                },
                ["measurement_id"],
            ),
            _image_tool(
                "get_session_frame_photo",
                "Return a selected session frame as an image. Frame numbers start at 1 in chronological order.",
                {
                    "session": {"type": "string", "description": "Four-character session code or UUID"},
                    "frame_number": {"type": "integer", "minimum": 1},
                },
                ["session", "frame_number"],
            ),
            _image_tool(
                "get_growth_annotation",
                "Return one Python detector annotation for a selected session frame as an image.",
                {
                    "session": {"type": "string", "description": "Four-character session code or UUID"},
                    "frame_number": {"type": "integer", "minimum": 1},
                    "method": {"type": "string", "enum": ["brightness_threshold", "brightness_edge", "bright_pixels"]},
                    "analysis_version": {"type": "string", "description": "Optional saved algorithm version"},
                },
                ["session", "frame_number", "method"],
            ),
            _image_tool(
                "preview_blink_camera",
                "Capture and return a fresh photo from the currently selected Blink camera. Uses the normal Blink rate limit.",
                {},
                [],
            ),
            _image_tool(
                "download_session_video",
                "Return a generated session timelapse video as an MCP file resource. Generate it first if needed.",
                {"session": {"type": "string", "description": "Four-character session code or UUID"}},
                ["session"],
            ),
        ]

        async def list_tools(req: ListToolsRequest):
            response = await original_list(req)
            current = response.root
            existing_names = {item.name for item in current.tools}
            return ServerResult(
                ListToolsResult(tools=[*current.tools, *(tool for tool in extra_tools if tool.name not in existing_names)])
            )

        async def call_tool(req: types.CallToolRequest):
            name = req.params.name
            args = req.params.arguments or {}
            if name in {tool.name for tool in extra_tools}:
                try:
                    return ServerResult(await self._call_image_tool(name, args))
                except Exception as exc:
                    return ServerResult(
                        CallToolResult(
                            content=[types.TextContent(type="text", text=f"Could not retrieve image: {exc}")],
                            isError=True,
                        )
                    )
            return await original_call(req)

        server.request_handlers[ListToolsRequest] = list_tools
        server.request_handlers[types.CallToolRequest] = call_tool

    async def _call_image_tool(self, name: str, args: dict[str, Any]) -> CallToolResult:
        client = self._http_client
        if name == "preview_blink_camera":
            response = await client.post("/api/blink/preview")
            response.raise_for_status()
            return self._image_result(response.content, response.headers.get("content-type", "image/jpeg"), {"source": "Blink preview"})

        if name == "get_measurement_photo":
            measurement_id = str(args["measurement_id"])
            response = await client.get(f"/api/measurements/{quote(measurement_id, safe='')}")
            response.raise_for_status()
            measurement = response.json()
            variant = args.get("variant", "annotated")
            filename = measurement.get("image_original" if variant == "original" else "image_annotated")
            if not filename:
                raise ValueError(f"This measurement has no {variant} photo")
            image_response = await client.get(f"/api/images/{quote(filename, safe='')}")
            image_response.raise_for_status()
            return self._image_result(
                image_response.content,
                image_response.headers.get("content-type", "image/jpeg"),
                {"measurement_id": measurement_id, "variant": variant, "measured_at": measurement.get("measured_at"), "temperature": measurement.get("temperature")},
            )

        if name == "get_growth_annotation":
            session = str(args["session"])
            session_response = await client.get(f"/api/sessions/{quote(session, safe='')}")
            session_response.raise_for_status()
            session_info = session_response.json()
            session_id = session_info["id"]
            analysis_response = await client.get(
                f"/api/sessions/{quote(session_id, safe='')}/analysis",
                params={"version": args["analysis_version"]} if args.get("analysis_version") else None,
            )
            analysis_response.raise_for_status()
            analysis_payload = analysis_response.json()
            analysis = analysis_payload.get("analysis") or {}
            frame_number = int(args["frame_number"])
            frame = next((item for item in analysis.get("frames", []) if item.get("frame_id") == frame_number), None)
            if frame is None:
                raise ValueError(f"No analyzed frame {frame_number} in session {session_info.get('session_code')}")
            method = str(args["method"])
            result = (frame.get("methods") or {}).get(method) or {}
            filename = result.get("annotated_file")
            version = analysis_payload.get("selected_version")
            if not filename or not version:
                raise ValueError(f"No saved {method} annotation for frame {frame_number}")
            image_response = await client.get(
                f"/api/analysis-images/{quote(session_id, safe='')}/{quote(str(version), safe='')}/{quote(filename, safe='')}"
            )
            image_response.raise_for_status()
            return self._image_result(
                image_response.content,
                image_response.headers.get("content-type", "image/jpeg"),
                {
                    "session_code": session_info.get("session_code"),
                    "frame_number": frame_number,
                    "method": method,
                    "growth_factor": result.get("factor"),
                    "reliable": result.get("reliable"),
                    "reason": result.get("reason"),
                    "analysis_version": version,
                },
            )

        if name == "download_session_video":
            session_response = await client.get(f"/api/sessions/{quote(str(args['session']), safe='')}")
            session_response.raise_for_status()
            session = session_response.json()
            session_id = session["id"]
            video_response = await client.get(f"/api/sessions/{quote(session_id, safe='')}/video")
            video_response.raise_for_status()
            size = len(video_response.content)
            title = f"fermentacio-{session.get('session_code', session_id[:8])}.mp4"
            metadata = {
                "session_code": session.get("session_code"),
                "filename": title,
                "size_bytes": size,
                "content_type": video_response.headers.get("content-type", "video/mp4"),
            }
            if size > 24 * 1024 * 1024:
                link = ResourceLink(
                    type="resource_link",
                    name=title,
                    title=title,
                    uri=f"{public_url()}/api/sessions/{quote(session_id, safe='')}/video",
                    mimeType="video/mp4",
                    size=size,
                    description="The generated timelapse exceeds the MCP inline download limit.",
                )
                return CallToolResult(
                    content=[link, TextContent(type="text", text="El vídeo és massa gran per adjuntar-lo directament; obre l'enllaç per baixar-lo.")],
                    structuredContent=metadata,
                )
            resource = EmbeddedResource(
                type="resource",
                resource=BlobResourceContents(
                    uri=f"fermenta://sessions/{session.get('session_code', session_id)}/timelapse.mp4",
                    mimeType="video/mp4",
                    blob=base64.b64encode(video_response.content).decode("ascii"),
                ),
            )
            return CallToolResult(content=[resource], structuredContent=metadata)

        session_response = await client.get(f"/api/sessions/{quote(str(args['session']), safe='')}")
        session_response.raise_for_status()
        session = session_response.json()
        session_id = session["id"]
        measurements_response = await client.get(
            "/api/measurements", params={"session_id": session_id, "include_deleted": True}
        )
        measurements_response.raise_for_status()
        frames = sorted(
            (item for item in measurements_response.json() if item.get("session_frame")),
            key=lambda item: int(item["session_frame"].split("_", 1)[0]),
        )
        number = int(args["frame_number"])
        if number < 1 or number > len(frames):
            raise ValueError(f"Session has {len(frames)} saved frames; requested frame {number}")
        measurement = frames[number - 1]
        filename = measurement["session_frame"]
        image_response = await client.get(
            f"/api/session-captures/{quote(session_id, safe='')}/{quote(filename, safe='')}"
        )
        image_response.raise_for_status()
        return self._image_result(
            image_response.content,
            image_response.headers.get("content-type", "image/jpeg"),
            {
                "session_code": session.get("session_code"),
                "session_id": session_id,
                "frame_number": number,
                "frame_count": len(frames),
                "measurement_id": measurement["id"],
                "measured_at": measurement.get("measured_at"),
                "temperature": measurement.get("temperature"),
                "deleted": measurement.get("deleted_at") is not None,
            },
        )

    @staticmethod
    def _image_result(data: bytes, mime_type: str, metadata: dict[str, Any]) -> CallToolResult:
        if not mime_type.startswith("image/"):
            mime_type = "image/jpeg"
        return CallToolResult(
            content=[ImageContent(type="image", data=base64.b64encode(data).decode("ascii"), mimeType=mime_type)],
            structuredContent=metadata,
            isError=False,
        )


def mount_mcp(app: FastAPI) -> FermentationMCP:
    """Mount OAuth discovery and one full-access MCP endpoint on the existing app."""
    app.router.routes.extend(auth_routes())
    mcp = FermentationMCP(
        app,
        name="Fermenta",
        description="Consulta i gestiona sessions, captures, mesures i anàlisis de fermentació.",
        include_operations=_json_api_operations(app),
        auth_config=AuthConfig(dependencies=[Depends(require_access_token)]),
    )
    mcp.mount_http(mount_path="/mcp")
    return mcp


__all__ = ["FermentationMCP", "mount_mcp", "migrate_auth"]
