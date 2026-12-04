"""FFmpeg-backed video generation and output validation."""

from __future__ import annotations

import asyncio
import math
import re
import shutil
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path

from .const import DOMAIN


def ffmpeg_executable():
    """Use a system FFmpeg when present, otherwise the packaged architecture wheel."""
    executable = shutil.which("ffmpeg")
    if executable:
        return executable
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError, OSError):
        return None


def _capture_clock(value):
    """Return a capture timestamp as 24-hour HH:MM, preserving its stored timezone."""
    if not isinstance(value, str):
        return ""
    try:
        return datetime.fromisoformat(value).strftime("%H:%M")
    except ValueError:
        return ""


def _format_temperature(value):
    """Format temperatures for on-frame text without changing stored sensor data."""
    try:
        temperature = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(temperature):
        return str(value)
    return f"{temperature:.1f}"


async def generate(manager, fps, session, options=None):
    generation_started = time.monotonic()
    options = options or {}
    folder = Path(session["path"])
    preview = bool(options.get("preview"))
    video_key = "preview_video" if preview else "video"
    candidates = sorted((folder / "captures").glob("*.jpg"))

    def validate_frames():
        from PIL import Image, UnidentifiedImageError

        valid = []
        rejected = []
        for image_path in candidates:
            try:
                content = image_path.read_bytes()
                if not content.startswith(b"\xff\xd8") or not content.endswith(b"\xff\xd9"):
                    rejected.append(str(image_path))
                    continue
                with Image.open(image_path) as image:
                    image.verify()
                valid.append(image_path)
            except (OSError, ValueError, UnidentifiedImageError):
                rejected.append(str(image_path))
        return valid, rejected

    images, rejected = await manager.hass.async_add_executor_job(validate_frames)
    if rejected:
        manager.log(
            "WARNING",
            "Corrupt or unreadable video frames skipped",
            count=len(rejected),
            files=rejected,
        )
    if not images:
        raise ValueError("No valid JPEG frames available")
    fps = max(1, min(60, int(fps or manager.cfg.get("fps", 10))))
    resolution = str(options.get("resolution", manager.cfg.get("video_resolution", "original")))
    if resolution != "original" and not re.fullmatch(r"[2-5]\d{2,4}x[2-5]\d{2,4}", resolution):
        raise ValueError("Resolution must be original or WIDTHxHEIGHT (200-59999)")
    quality = max(0, min(51, int(options.get("quality", manager.cfg.get("video_quality", 23)))))
    overlays = {
        "date": bool(options.get("overlay_date", manager.cfg.get("overlay_date", False))),
        "elapsed": bool(options.get("overlay_elapsed", manager.cfg.get("overlay_elapsed", False))),
        "temperature": bool(options.get("overlay_temperature", manager.cfg.get("overlay_temperature", False))),
        "humidity": bool(options.get("overlay_humidity", manager.cfg.get("overlay_humidity", False))),
    }
    overlay_position = str(options.get("overlay_position", manager.cfg.get("overlay_position", "bottom_left")))
    if overlay_position not in {"top_left", "top_right", "bottom_left", "bottom_right"}:
        raise ValueError("Unsupported overlay position")
    overlay_color = str(options.get("overlay_color", manager.cfg.get("overlay_color", "#ffffff")))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", overlay_color):
        raise ValueError("Overlay text color must be #RRGGBB")
    overlay_size = max(12, min(72, int(options.get("overlay_size", manager.cfg.get("overlay_size", 24)))))
    rotation_degrees = options.get("rotation_degrees", manager.cfg.get("rotation_degrees", 0))
    if type(rotation_degrees) is not int or not 0 <= rotation_degrees <= 359:
        raise ValueError("Rotation must be an integer from 0 to 359 degrees")
    stem = "preview" if preview else "timelapse"
    temp = folder / f"{stem}.tmp.mp4"
    target = folder / f"{stem}.mp4"
    ffmpeg = ffmpeg_executable()
    if not ffmpeg:
        raise RuntimeError(
            "FFmpeg executable not found; install/provide ffmpeg in HA environment"
        )
    encoder_status, encoder_output = await manager._run_ffmpeg_probe(
        ffmpeg,
        "-hide_banner",
        "-encoders",
    )
    encoder_text = encoder_output.decode(errors="replace")
    if encoder_status:
        raise RuntimeError(f"Unable to enumerate FFmpeg encoders: {encoder_text[-2000:]}")
    if "libx264" not in encoder_text:
        manager.log(
            "ERROR",
            "FFmpeg lacks required H.264 encoder",
            ffmpeg=ffmpeg,
            encoders=encoder_text[-4000:],
        )
        raise RuntimeError("FFmpeg is installed but its libx264 H.264 encoder is unavailable")
    encoder = "libx264"
    manager.log("INFO", "FFmpeg encoder verified", ffmpeg=ffmpeg, encoder=encoder)
    listing = folder / "frames.txt"
    rendered = folder / f".video-frames-{uuid.uuid4().hex}"

    def draw_overlays():
        if not any(overlays.values()) and rotation_degrees == 0:
            return images
        from PIL import Image, ImageDraw, ImageFont

        rendered.mkdir()
        metadata_by_file = {frame["file"]: frame for frame in session.get("frames", [])}
        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", overlay_size
            )
        except OSError:
            font = ImageFont.load_default()
        color = tuple(int(overlay_color[index : index + 2], 16) for index in (1, 3, 5))
        result = []
        for source in images:
            record = metadata_by_file.get(source.name, {})
            clock_text = _capture_clock(record.get("time")) if overlays["date"] else ""
            lines = []
            if overlays["elapsed"]:
                elapsed = max(0, int(record.get("elapsed_seconds", 0)))
                lines.append(
                    f"{elapsed // 3600:02d}:{(elapsed // 60) % 60:02d}:{elapsed % 60:02d}"
                )
            sensors = record.get("sensors", {})
            for key, label in (("temperature", "T"), ("humidity", "RH")):
                if overlays[key] and sensors.get(key, {}).get("value") is not None:
                    value = sensors[key]
                    display_value = (
                        _format_temperature(value["value"])
                        if key == "temperature"
                        else value["value"]
                    )
                    lines.append(f"{label}: {display_value} {value.get('unit') or ''}".strip())
            output = rendered / source.name
            with Image.open(source) as opened:
                image = opened.convert("RGB")
                if rotation_degrees:
                    image = image.rotate(
                        -rotation_degrees, expand=True, resample=Image.Resampling.BICUBIC
                    )
                if lines:
                    draw = ImageDraw.Draw(image, "RGBA")
                    boxes = [draw.textbbox((0, 0), line, font=font) for line in lines]
                    line_height = max(box[3] - box[1] for box in boxes) + 8
                    padding = max(8, overlay_size // 2)
                    width = max(box[2] - box[0] for box in boxes) + padding * 2
                    height = line_height * len(lines) + padding * 2
                    right = overlay_position.endswith("right")
                    top = overlay_position.startswith("top")
                    x = max(0, image.width - width - padding) if right else padding
                    y = padding if top else max(0, image.height - height - padding)
                    draw.rounded_rectangle(
                        (x, y, x + width, y + height), radius=padding, fill=(0, 0, 0, 160)
                    )
                    for index, line in enumerate(lines):
                        draw.text(
                            (x + padding, y + padding + index * line_height),
                            line,
                            font=font,
                            fill=(*color, 255),
                        )
                if clock_text:
                    clock_size = max(48, min(128, int(image.width * 0.08)))
                    try:
                        clock_font = ImageFont.truetype(
                            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", clock_size
                        )
                    except OSError:
                        try:
                            clock_font = ImageFont.truetype(
                                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", clock_size
                            )
                        except OSError:
                            try:
                                clock_font = ImageFont.load_default(size=clock_size)
                            except TypeError:
                                clock_font = ImageFont.load_default()
                    clock_box = draw.textbbox((0, 0), clock_text, font=clock_font)
                    clock_padding = max(12, clock_size // 3)
                    clock_width = clock_box[2] - clock_box[0] + clock_padding * 2
                    clock_height = clock_box[3] - clock_box[1] + clock_padding * 2
                    clock_right = overlay_position.endswith("right")
                    clock_top = overlay_position.startswith("top")
                    clock_x = (
                        max(0, image.width - clock_width - clock_padding)
                        if clock_right
                        else clock_padding
                    )
                    clock_y = (
                        clock_padding
                        if clock_top
                        else max(0, image.height - clock_height - clock_padding)
                    )
                    draw.rounded_rectangle(
                        (clock_x, clock_y, clock_x + clock_width, clock_y + clock_height),
                        radius=clock_padding // 2,
                        fill=(0, 0, 0, 180),
                    )
                    draw.text(
                        (clock_x + clock_padding, clock_y + clock_padding - clock_box[1]),
                        clock_text,
                        font=clock_font,
                        fill=(*color, 255),
                    )
                image.save(output, format="JPEG", quality=95, subsampling=0)
            result.append(output)
        return result

    images = await manager.hass.async_add_executor_job(draw_overlays)

    def write_list():
        def quote(path):
            return "'" + str(path).replace("\\", "\\\\").replace("'", "'\\''") + "'"

        listing.write_text(
            "".join(f"file {quote(p.resolve())}\nduration {1 / fps:.6f}\n" for p in images)
            + f"file {quote(images[-1].resolve())}\n",
            encoding="utf-8",
        )

    await manager.hass.async_add_executor_job(write_list)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(listing),
        "-vf",
        (
            f"scale={resolution.split('x')[0]}:{resolution.split('x')[1]}:force_original_aspect_ratio=decrease,pad={resolution.split('x')[0]}:{resolution.split('x')[1]}:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
            if resolution != "original"
            else "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p"
        ),
        "-c:v",
        encoder,
        "-pix_fmt",
        "yuv420p",
        "-color_range",
        "tv",
        "-crf",
        str(quality),
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
        "-r",
        str(fps),
        "-progress",
        "pipe:1",
        "-nostats",
        str(temp),
    ]
    manager.log(
        "INFO",
        "Video generation started",
        component="video",
        command=cmd,
        frames=len(images),
        fps=fps,
        resolution=resolution,
        quality=quality,
        overlays=overlays,
        overlay_position=overlay_position,
        overlay_size=overlay_size,
    )
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=folder, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        manager.video_process = proc
        session[video_key] = {
            "status": "generating",
            "progress": 0,
            "fps": fps,
            "task_id": options.get("_operation_id"),
            "preview": preview,
        }
        await manager._async_meta(session)
        stderr_task = asyncio.create_task(proc.stderr.read())
        last_logged_progress = -5
        expected_seconds = max(0.001, len(images) / fps)
        progress_tail = deque()
        progress_tail_size = 0
        max_progress_log_bytes = 1_000_000
        while line := await proc.stdout.readline():
            progress_tail.append(line)
            progress_tail_size += len(line)
            while progress_tail and progress_tail_size > max_progress_log_bytes:
                progress_tail_size -= len(progress_tail.popleft())
            if line.startswith(b"out_time_ms="):
                try:
                    output_seconds = int(line.split(b"=", 1)[1]) / 1_000_000
                    percent = min(99, int(output_seconds / expected_seconds * 100))
                    session[video_key]["progress"] = percent
                    await manager._async_meta(session)
                    if percent >= last_logged_progress + 5:
                        manager.log("INFO", "Video encoding progress", component="video", progress=percent)
                        last_logged_progress = percent
                except (ValueError, IndexError):
                    manager.log(
                        "WARNING",
                        "Unparseable FFmpeg progress record",
                        line=line[:200].decode(errors="replace"),
                    )
        await proc.wait()
        err = await stderr_task
        manager.video_process = None
        ffmpeg_log = folder / "logs" / "ffmpeg.log"

        def persist_ffmpeg_output():
            ffmpeg_log.parent.mkdir(parents=True, exist_ok=True)
            output = (
                b"=== FFmpeg stdout progress (tail) ===\n"
                + b"".join(progress_tail)
                + b"\n=== FFmpeg stderr (tail) ===\n"
                + err[-5_000_000:]
            )
            ffmpeg_log.write_bytes(output)

        await manager.hass.async_add_executor_job(persist_ffmpeg_output)
        if proc.returncode:
            raise RuntimeError(err.decode(errors="replace")[-4000:])
        if not temp.is_file() or temp.stat().st_size < 256:
            raise RuntimeError("FFmpeg output missing or too small")
        probe_status, probe_output = await manager._run_ffmpeg_probe(
            ffmpeg,
            "-hide_banner",
            "-i",
            str(temp),
            "-f",
            "null",
            "-",
        )
        if probe_status:
            raise RuntimeError(
                f"MP4 decode validation failed: {probe_output.decode(errors='replace')[-2000:]}"
            )
        probe_text = probe_output.decode(errors="replace")
        stream_line = next((line for line in probe_text.splitlines() if "Video:" in line), "")
        resolution_match = re.search(r"\b(\d{2,5}x\d{2,5})\b", stream_line)
        duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe_text)
        bitrate_match = re.search(
            r"bitrate:\s*([\d.]+\s*(?:bits/s|kbits/s|Mbits/s|kb/s|Mb/s))",
            probe_text,
        )
        frame_count_match = re.search(r"frame=\s*(\d+)\s+fps=", probe_text)
        if (
            "h264" not in stream_line.lower()
            or "yuv420p" not in stream_line.lower()
            or not resolution_match
            or not duration_match
        ):
            raise RuntimeError(f"MP4 metadata validation failed: {probe_text[-2000:]}")
        if not frame_count_match:
            raise RuntimeError(f"FFmpeg did not report a decoded frame count: {probe_text[-2000:]}")
        decoded_frame_count = int(frame_count_match.group(1))
        if decoded_frame_count < max(1, len(images)):
            raise RuntimeError(
                f"MP4 validation decoded {decoded_frame_count} frames from {len(images)} valid inputs"
            )
        duration_seconds = (
            int(duration_match.group(1)) * 3600
            + int(duration_match.group(2)) * 60
            + float(duration_match.group(3))
        )
        await manager.hass.async_add_executor_job(temp.replace, target)
        session[video_key] = {
            "path": str(target),
            "codec": "h264",
            "pixel_format": "yuv420p",
            "encoder": encoder,
            "fps": fps,
            "preview": preview,
            "resolution_requested": resolution,
            "rotation_degrees": rotation_degrees,
            "quality": quality,
            "overlays": overlays,
            "overlay_position": overlay_position,
            "overlay_color": overlay_color,
            "overlay_size": overlay_size,
            "task_id": options.get("_operation_id"),
            "duration_seconds": round(duration_seconds, 3),
            "output_frame_count": decoded_frame_count,
            "processing_seconds": round(time.monotonic() - generation_started, 3),
            "encoded_fps": round(decoded_frame_count / duration_seconds, 3)
            if duration_seconds > 0
            else None,
            "resolution": resolution_match.group(1),
            "bitrate": bitrate_match.group(1) if bitrate_match else None,
            "frame_count": len(images),
            "bytes": target.stat().st_size,
            "validated": True,
            "progress": 100,
            "status": "generated",
        }
        await manager._async_meta(session)
        manager.log(
            "INFO",
            "Video generated and file validated",
            component="video",
            path=str(target),
            bytes=target.stat().st_size,
            stderr=err.decode(errors="replace")[-1000:],
        )
        manager.hass.bus.async_fire(
            f"{DOMAIN}_video_generated",
            {
                "entry_id": manager.entry.entry_id,
                "session_id": session["id"],
                "path": str(target),
                "fps": fps,
                "preview": preview,
            },
        )
    except Exception as err:
        manager.log("ERROR", "Video generation failed", component="video", error=repr(err))
        raise
    finally:
        if manager.video_process and manager.video_process.returncode is None:
            manager.video_process.terminate()
            try:
                await asyncio.wait_for(manager.video_process.wait(), timeout=3)
            except TimeoutError:
                manager.video_process.kill()
                await manager.video_process.wait()
        manager.video_process = None

        def remove_temporary_files():
            listing.unlink(missing_ok=True)
            temp.unlink(missing_ok=True)
            shutil.rmtree(rendered, ignore_errors=True)

        await manager.hass.async_add_executor_job(remove_temporary_files)

