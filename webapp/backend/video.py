"""Build downloadable MP4 timelapses from a web session's stored frames."""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def generate(session_root: Path, frames: list[dict], fps: int = 10) -> Path:
    if not frames:
        raise ValueError("La sessió encara no té fotografies")
    if not 1 <= fps <= 30:
        raise ValueError("Els FPS han d’estar entre 1 i 30")
    captures = session_root / "captures"
    output = session_root / "timelapse.mp4"
    render_dir = session_root / ".video-frames"
    if render_dir.exists():
        for path in render_dir.iterdir():
            if path.is_file():
                path.unlink()
    render_dir.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(captures / frames[0]["file"]) as first:
            first.load()
            width = max(2, first.width - first.width % 2)
            height = max(2, first.height - first.height % 2)
        font_size = max(16, min(42, width // 32))
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", font_size)
        except OSError:
            font = ImageFont.load_default()
        for index, frame in enumerate(frames, 1):
            with Image.open(captures / frame["file"]) as opened:
                image = opened.convert("RGB")
                image.thumbnail((width, height), Image.Resampling.LANCZOS)
                canvas = Image.new("RGB", (width, height), "black")
                canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
            draw = ImageDraw.Draw(canvas, "RGBA")
            elapsed = max(0, int(frame.get("elapsed_seconds") or 0))
            timecode = f"{elapsed // 3600:02d}:{(elapsed // 60) % 60:02d}:{elapsed % 60:02d}"
            temperature = frame.get("temperature")
            overlay = timecode if temperature is None else f"{timecode}   {temperature:.1f} °C"
            box = draw.textbbox((0, 0), overlay, font=font)
            pad = max(10, font_size // 2)
            draw.rounded_rectangle((pad, pad, box[2] + pad * 3, box[3] + pad * 3), radius=pad, fill=(0, 0, 0, 180))
            draw.text((pad * 2, pad * 2), overlay, font=font, fill="white")
            canvas.save(render_dir / f"frame_{index:06d}.jpg", "JPEG", quality=92)
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(fps),
            "-i", str(render_dir / "frame_%06d.jpg"), "-c:v", "libx264", "-preset", "medium",
            "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output),
        ]
        subprocess.run(command, check=True, capture_output=True, timeout=600)
        return output
    except FileNotFoundError as exc:
        if exc.filename == "ffmpeg":
            raise RuntimeError("FFmpeg no està instal·lat al contenidor") from exc
        raise
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(exc.stderr.decode("utf-8", errors="replace")[-1000:]) from exc
    finally:
        for path in render_dir.glob("frame_*.jpg"):
            path.unlink(missing_ok=True)
        try:
            render_dir.rmdir()
        except OSError:
            pass
