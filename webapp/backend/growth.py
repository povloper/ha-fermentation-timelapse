"""Lightweight, classical image analysis for visible dough-height growth."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

from storage import write_metadata

ANALYSIS_VERSION = "2.4.0"
METHODS = ("brightness_threshold", "brightness_edge", "bright_pixels")
METHOD_PARAMETERS = {
    "brightness_threshold": {"gray_threshold": "adaptive profile midpoint", "smoothing_rows": 7, "transition_window_rows": 3},
    "brightness_edge": {"smoothing_rows": 5, "gradient": "maximum absolute row-to-row brightness step"},
    "bright_pixels": {
        "gray_threshold": 155,
        "row_fraction_threshold": 0.55,
        "smoothing_rows": 7,
        "transition_window_rows": 3,
    },
}
FRAME_NAME = re.compile(r"[0-9]{6}_[0-9]{8}_[0-9]{6}\.(?:jpg|webp)")
SESSION_ID = re.compile(r"[A-Fa-f0-9]{32}")


def _smooth(values: list[float], width: int) -> list[float]:
    if width <= 1:
        return values[:]
    result = []
    half = width // 2
    for index in range(len(values)):
        start = max(0, index - half)
        end = min(len(values), index + half + 1)
        result.append(sum(values[start:end]) / (end - start))
    return result


def _row_means(gray: bytes, width: int, height: int, x0: int, x1: int) -> list[float]:
    span = x1 - x0
    if span < 1:
        raise ValueError("The detected inner pot region has no width")
    means = []
    for y in range(height):
        offset = y * width
        means.append(sum(gray[offset + x0 : offset + x1]) / span)
    return means


def _detect_container(gray: bytes, width: int, height: int) -> dict:
    """Detect broad pot edges and its top/base from image-relative contrast bands."""
    if width < 40 or height < 40:
        raise ValueError("The resized image is too small to locate a pot")
    upper_rows = max(2, int(height * 0.65))
    columns = []
    for x in range(1, width):
        total = 0
        for y in range(upper_rows):
            offset = y * width
            total += abs(gray[offset + x] - gray[offset + x - 1])
        columns.append(total / upper_rows)
    left_start, left_end = 1, max(2, int(width * 0.30))
    right_start, right_end = min(width - 1, int(width * 0.70)), width - 1
    left = max(range(left_start, min(left_end, width - 1)), key=lambda x: columns[x - 1])
    right = max(range(right_start, max(right_start + 1, right_end)), key=lambda x: columns[x - 1])
    if right - left < width * 0.45:
        raise ValueError("Could not find two sufficiently separated pot sides")
    left_strength, right_strength = columns[left - 1], columns[right - 1]
    if min(left_strength, right_strength) < 1.5:
        raise ValueError("Pot side contrast is too weak")

    margin = int((right - left) * 0.15)
    inner_x0, inner_x1 = max(0, left + margin), min(width, right - margin)
    row_edges = [0.0]
    for y in range(1, height):
        offset, previous = y * width, (y - 1) * width
        row_edges.append(
            sum(abs(gray[offset + x] - gray[previous + x]) for x in range(inner_x0, inner_x1))
            / max(1, inner_x1 - inner_x0)
        )
    row_edges = _smooth(row_edges, 5)
    top_end = max(4, int(height * 0.16))
    base_start, base_end = int(height * 0.45), min(height - 3, int(height * 0.65))
    top = max(range(3, min(top_end, height)), key=lambda y: row_edges[y])
    base = max(range(base_start, max(base_start + 1, base_end)), key=lambda y: row_edges[y])
    if base - top < height * 0.25:
        raise ValueError("Detected pot top and base are implausibly close")
    roi_left = left + int((right - left) * 0.24)
    roi_right = right - int((right - left) * 0.24)
    search_top = top + int((base - top) * 0.20)
    search_base = base - int((base - top) * 0.12)
    if roi_right - roi_left < width * 0.15 or search_base - search_top < height * 0.08:
        raise ValueError("The automatically detected interior region is too small")
    return {
        "left": left,
        "right": right,
        "top": top,
        "base": base,
        "roi_left": roi_left,
        "roi_right": roi_right,
        "search_top": search_top,
        "search_base": search_base,
        "confidence": round(min(1.0, min(left_strength, right_strength) / 12.0), 4),
    }


def _calibrated_geometry(calibration: dict, width: int, height: int) -> dict:
    """Scale a normalized, possibly rotated user-drawn box to each frame."""
    selected = calibration["box"]
    box_width = max(2, round(float(selected["width"]) * width))
    box_height = max(2, round(float(selected["height"]) * height))
    center_x = (float(selected["x"]) + float(selected["width"]) / 2) * width
    center_y = (float(selected["y"]) + float(selected["height"]) / 2) * height
    angle = math.radians(float(selected.get("angle", 0)))
    cosine, sine = math.cos(angle), math.sin(angle)
    corners = []
    for local_x, local_y in ((0, 0), (box_width, 0), (box_width, box_height), (0, box_height)):
        dx, dy = local_x - box_width / 2, local_y - box_height / 2
        corners.append((center_x + dx * cosine - dy * sine, center_y + dx * sine + dy * cosine))
    left = max(0, min(width - 2, math.floor(min(point[0] for point in corners))))
    right = max(left + 2, min(width, math.ceil(max(point[0] for point in corners))))
    top = max(0, min(height - 2, math.floor(min(point[1] for point in corners))))
    bottom = max(top + 2, min(height, math.ceil(max(point[1] for point in corners))))
    return {
        "left": left,
        "right": right,
        "top": 0,
        "base": box_height,
        "roi_left": 0,
        "roi_right": box_width,
        "search_top": 0,
        "search_base": box_height,
        "confidence": 1.0,
        "manual": True,
        "center_x": center_x,
        "center_y": center_y,
        "box_width": box_width,
        "box_height": box_height,
        "cosine": cosine,
        "sine": sine,
        "corners": corners,
    }


def _rectify_gray(gray: bytes, width: int, height: int, box: dict) -> bytes:
    """Sample the angled calibration into a level rectangular image for row detectors."""
    affine = (
        box["cosine"], -box["sine"], box["center_x"] - box["box_width"] / 2 * box["cosine"] + box["box_height"] / 2 * box["sine"],
        box["sine"], box["cosine"], box["center_y"] - box["box_width"] / 2 * box["sine"] - box["box_height"] / 2 * box["cosine"],
    )
    source = Image.frombytes("L", (width, height), gray)
    return source.transform(
        (box["box_width"], box["box_height"]), Image.Transform.AFFINE, affine,
        resample=Image.Resampling.BILINEAR, fillcolor=0,
    ).tobytes()


def _threshold_transition(profile: list[float], start: int, end: int, threshold: float, expected_y: float | None = None):
    """Find the strongest sustained threshold crossing in either direction."""
    if expected_y is not None:
        drift = max(8, round((end - start) * 0.20))
        start = max(start, round(expected_y) - drift)
        end = min(end, round(expected_y) + drift)
    candidates = []
    for y in range(max(start + 3, 3), min(end - 3, len(profile) - 3)):
        before = sum(profile[y - 3 : y]) / 3
        after = sum(profile[y : y + 3]) / 3
        crosses = (before < threshold <= after) or (before >= threshold > after)
        change = abs(after - before)
        if crosses and change >= 2:
            candidates.append((change, y, after - before))
    if expected_y is not None and candidates:
        return min(candidates, key=lambda item: (abs(item[1] - expected_y), -item[0]))
    return max(candidates, default=None)


def _detect_surface(gray: bytes, width: int, height: int, box: dict, method: str, expected_y: float | None = None):
    x0, x1 = box["roi_left"], box["roi_right"]
    means = _row_means(gray, width, height, x0, x1)
    top, bottom = box["search_top"], box["search_base"]
    if method == "brightness_threshold":
        profile = _smooth(means, 7)
        # Use the actual tonal range in this frame instead of a fixed gray
        # level. Night captures can put the whole dough surface below 150.
        values = sorted(profile[top:bottom])
        if not values:
            return None, 0.0, "No rows in the surface search interval"
        low = values[int((len(values) - 1) * 0.10)]
        high = values[int((len(values) - 1) * 0.90)]
        threshold = (low + high) / 2
        transition = _threshold_transition(profile, top, bottom, threshold, expected_y)
        if transition is None:
            return None, 0.0, f"No sustained transition across adaptive gray level {threshold:.1f}"
        change, y, signed_change = transition
        direction = "rises" if signed_change > 0 else "falls"
        return y, min(1.0, change / 40), f"Smoothed row brightness {direction} across adaptive gray level {threshold:.1f}; change {signed_change:.1f}"
    if method == "brightness_edge":
        profile = _smooth(means, 5)
        edge_top, edge_bottom = top, bottom
        if expected_y is not None:
            drift = max(8, round((bottom - top) * 0.12))
            edge_top = max(top, round(expected_y) - drift)
            edge_bottom = min(bottom, round(expected_y) + drift)
        candidates = [(abs(profile[y] - profile[y - 1]), y, profile[y] - profile[y - 1]) for y in range(max(1, edge_top), min(edge_bottom, height))]
        if not candidates:
            return None, 0.0, "No rows in the surface search interval"
        peak, y, signed_peak = max(candidates)
        scores = [value for value, _, _ in candidates]
        median = sorted(scores)[len(scores) // 2]
        deviations = sorted(abs(value - median) for value in scores)
        mad = deviations[len(deviations) // 2]
        confidence = min(1.0, max(0.0, (peak - median) / (peak + 2 * mad + 1e-6)))
        if peak <= 1.5:
            return None, confidence, "No strong brightness edge in the surface interval"
        if expected_y is not None and confidence < 0.20:
            return None, confidence, "No confident brightness edge near the previous surface"
        direction = "rising" if signed_peak > 0 else "falling"
        return y, confidence, f"Largest {direction} row brightness step {peak:.1f}"
    if method == "bright_pixels":
        span = x1 - x0
        ratios = []
        for y in range(height):
            offset = y * width
            count = sum(gray[offset + x] >= 155 for x in range(x0, x1))
            ratios.append(count / span)
        profile = _smooth(ratios, 7)
        transition = _threshold_transition(profile, top, bottom, 0.55, expected_y)
        if transition is None:
            return None, 0.0, "No sustained row crossing the 55% bright-pixel threshold"
        change, y, signed_change = transition
        direction = "rises" if signed_change > 0 else "falls"
        return y, min(1.0, change / 0.35), f"Bright-pixel fraction {direction} across 55%; change {signed_change:.2f}"
    raise ValueError(f"Unknown growth-analysis method: {method}")


def _background_shift(current: bytes, previous: bytes, width: int, height: int, box: dict):
    """Estimate small camera movement from fixed points outside both pot walls."""
    y0, y1 = int(height * 0.35), int(height * 0.70)
    xs = [x for x in (range(2, max(3, box["left"] - 4), max(1, width // 35))) if x < box["left"] - 3]
    xs += [x for x in range(min(width - 2, box["right"] + 4), width - 2, max(1, width // 35))]
    ys = list(range(y0, min(y1, height - 4), max(1, height // 25)))
    points = [(x, y) for x in xs for y in ys]
    if len(points) < 12:
        return 0, 0, False, "Not enough fixed background visible to verify camera movement"
    scores = []
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            values = [
                abs(current[y * width + x] - previous[(y - dy) * width + (x - dx)])
                for x, y in points
                if 0 <= x - dx < width and 0 <= y - dy < height
            ]
            scores.append((sum(values) / len(values) if values else 255.0, dx, dy))
    baseline = next(score for score, dx, dy in scores if dx == 0 and dy == 0)
    best, dx, dy = min(scores)
    moved = math.hypot(dx, dy) >= 2 and baseline > 8 and best < baseline * 0.72
    return dx, dy, moved, "Background stable" if not moved else "Fixed background points shifted"


def _frame_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _orientation_to_match(path: Path, reference_path: Path) -> int:
    """Find the right-angle rotation that matches the session's displayed photo."""
    try:
        with Image.open(path) as source_file, Image.open(reference_path) as reference_file:
            source = source_file.convert("RGB")
            reference = reference_file.convert("RGB")
        reference.thumbnail((128, 128), Image.Resampling.LANCZOS)
        reference_gray = reference.convert("L")
        best_rotation, best_score = 0, float("inf")
        for rotation in (0, 90, 180, 270):
            candidate = source.rotate(rotation, expand=True, resample=Image.Resampling.BICUBIC)
            candidate.thumbnail((128, 128), Image.Resampling.LANCZOS)
            if candidate.size != reference.size:
                candidate = candidate.resize(reference.size, Image.Resampling.LANCZOS)
            difference = ImageStat.Stat(ImageChops.difference(candidate.convert("L"), reference_gray)).mean[0]
            if difference < best_score:
                best_rotation, best_score = rotation, difference
        return best_rotation
    except (OSError, ValueError):
        return 0


def _load_small_rgb(path: Path, rotation: int):
    with Image.open(path) as source:
        image = source.convert("RGB")
    if rotation % 360:
        image = image.rotate(rotation % 360, expand=True, resample=Image.Resampling.BICUBIC)
    image.thumbnail((640, 640), Image.Resampling.LANCZOS)
    rgb = image.copy()
    gray_image = image.convert("L")
    return rgb, gray_image.tobytes(), gray_image.width, gray_image.height


def _annotate(rgb: Image.Image, gray: bytes, box: dict | None, method: str, measurement: dict, filename: Path):
    image = rgb.copy().convert("RGBA")
    if box and method == "bright_pixels" and not box.get("manual"):
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        pixels = overlay.load()
        width, _height = image.size
        x0, x1 = box["roi_left"], box["roi_right"]
        for y in range(box["search_top"], box["search_base"]):
            offset = y * width
            for x in range(x0, x1):
                if gray[offset + x] >= 155:
                    pixels[x, y] = (20, 220, 80, 105)
        image = Image.alpha_composite(image, overlay)
    draw = ImageDraw.Draw(image)
    if box:
        if box.get("manual"):
            draw.polygon(box["corners"], outline=(30, 205, 220, 255), width=2)
            def project(local_x, local_y):
                dx, dy = local_x - box["box_width"] / 2, local_y - box["box_height"] / 2
                return (box["center_x"] + dx * box["cosine"] - dy * box["sine"], box["center_y"] + dx * box["sine"] + dy * box["cosine"])
            draw.line((*project(0, 0), *project(box["box_width"], 0)), fill=(30, 205, 220, 255), width=2)
            draw.line((*project(0, box["box_height"]), *project(box["box_width"], box["box_height"])), fill=(30, 205, 220, 255), width=2)
        else:
            draw.rectangle((box["left"], box["top"], box["right"], box["base"]), outline=(30, 205, 220, 255), width=2)
            draw.line((box["left"], box["top"], box["right"], box["top"]), fill=(30, 205, 220, 255), width=2)
            draw.line((box["left"], box["base"], box["right"], box["base"]), fill=(30, 205, 220, 255), width=2)
        ref_y = measurement.get("reference_surface_y")
        if ref_y is not None:
            if box.get("manual"):
                draw.line((*project(0, ref_y), *project(box["box_width"], ref_y)), fill=(60, 120, 255, 255), width=2)
            else:
                for x in range(box["roi_left"], box["roi_right"], 10):
                    draw.line((x, ref_y, min(x + 5, box["roi_right"]), ref_y), fill=(60, 120, 255, 255), width=2)
        surface = measurement.get("surface_y")
        if surface is not None:
            if box.get("manual"):
                draw.line((*project(0, surface), *project(box["box_width"], surface)), fill=(255, 45, 45, 255), width=3)
            else:
                draw.line((box["roi_left"], surface, box["roi_right"], surface), fill=(255, 45, 45, 255), width=3)
    status = "NO FIABLE" if not measurement.get("reliable") else f"{measurement.get('factor', 0):.2f}x"
    draw.text((6, 6), f"{method} · {status}", fill="white", stroke_width=2, stroke_fill="black")
    if method == "bright_pixels":
        draw.text((6, 25), "Verd: gris >=155; tall 55% de la fila", fill="white", stroke_width=2, stroke_fill="black")
    filename.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(filename, format="WEBP", quality=82, method=5)


def _version_folder(root: Path, entry_id: str, session_id: str, version: str) -> Path:
    if not SESSION_ID.fullmatch(session_id) or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", version):
        raise ValueError("Invalid session identifier or analysis version")
    return (root / entry_id / "analysis" / session_id / version).resolve()


def _load_result(folder: Path, session_id: str, version: str) -> dict:
    path = folder / "results.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "session_id": session_id,
        "analysis_version": version,
        "status": "queued",
        "created_at": None,
        "updated_at": None,
        "completed_at": None,
        "processed_frames": 0,
        "total_frames": 0,
        "parameters": METHOD_PARAMETERS,
        "geometry": None,
        "calibration": None,
        "reference_frames": {method: None for method in METHODS},
        "frames": [],
        "deleted_frames": [],
    }


def prepare_result(analysis_root: Path, entry_id: str, session_id: str, version: str, total_frames: int):
    """Create or update a version's visible queued/progress state without replacing results."""
    folder = _version_folder(analysis_root, entry_id, session_id, version)
    folder.mkdir(parents=True, exist_ok=True)
    result = _load_result(folder, session_id, version)
    result["total_frames"] = max(int(total_frames), int(result.get("total_frames", 0)))
    if result["processed_frames"] < result["total_frames"]:
        result["status"] = "queued"
        result["completed_at"] = None
    result["created_at"] = result["created_at"] or datetime.now(UTC).isoformat()
    result["updated_at"] = datetime.now(UTC).isoformat()
    write_metadata(folder / "results.json", json.dumps(result, indent=2, ensure_ascii=False))
    return result


def initialize_empty(analysis_root: Path, entry_id: str, session_id: str, version: str):
    """Persist a complete empty analysis for a session that contains no captures."""
    result = prepare_result(analysis_root, entry_id, session_id, version, 0)
    result.update({"status": "complete", "total_frames": 0, "processed_frames": 0})
    write_metadata(
        _version_folder(analysis_root, entry_id, session_id, version) / "results.json",
        json.dumps(result, indent=2, ensure_ascii=False),
    )
    return result


def reset_result(
    analysis_root: Path,
    entry_id: str,
    session_id: str,
    version: str,
    total_frames: int,
    deleted_frames: list[dict],
    calibration: dict | None = None,
):
    """Start a clean active-frame pass while retaining annotations for soft-deleted photos."""
    folder = _version_folder(analysis_root, entry_id, session_id, version)
    folder.mkdir(parents=True, exist_ok=True)
    previous = _load_result(folder, session_id, version)
    archived = list(deleted_frames)
    unique = {}
    for frame in archived:
        key = (frame.get("frame_id"), frame.get("file"))
        unique[key] = frame
    result = {
        "session_id": session_id,
        "analysis_version": version,
        "status": "queued" if total_frames else "complete",
        "created_at": previous.get("created_at") or datetime.now(UTC).isoformat(),
        "updated_at": datetime.now(UTC).isoformat(),
        "completed_at": None if total_frames else datetime.now(UTC).isoformat(),
        "processed_frames": 0,
        "total_frames": total_frames,
        "parameters": METHOD_PARAMETERS,
        "geometry": None,
        "calibration": calibration,
        "reference_frames": {method: None for method in METHODS},
        "frames": [],
        "deleted_frames": list(unique.values()),
    }
    write_metadata(folder / "results.json", json.dumps(result, indent=2, ensure_ascii=False))
    return result


def process_frame(
    session_root: Path,
    analysis_root: Path,
    entry_id: str,
    session_id: str,
    frame: dict,
    rotation_degrees: int,
    version: str = ANALYSIS_VERSION,
    total_frames: int = 0,
    calibration: dict | None = None,
) -> dict:
    """Idempotently analyze one frame and atomically persist versioned results."""
    filename = frame.get("file")
    if not isinstance(filename, str) or not FRAME_NAME.fullmatch(filename):
        raise ValueError("Invalid frame filename")
    source = (session_root / "captures" / filename).resolve()
    if not source.is_relative_to(session_root.resolve()) or not source.is_file():
        raise FileNotFoundError("Session frame is missing or outside its capture directory")
    output = _version_folder(analysis_root, entry_id, session_id, version)
    output.mkdir(parents=True, exist_ok=True)
    result = _load_result(output, session_id, version)
    digest = _frame_digest(source)
    existing = next((row for row in result["frames"] if row.get("frame_id") == frame.get("id")), None)
    if existing and existing.get("sha256") == digest:
        return {"result": result, "skipped": True}
    # Keep prior attempts for the same frame; a hash change is a new image revision, not a duplicate.
    duplicate = next((row for row in result["frames"] if row.get("sha256") == digest), None)
    rotation = int(frame.get("rotation_degrees", rotation_degrees or 0)) % 360
    orientation_reference = frame.get("orientation_reference")
    if isinstance(orientation_reference, (str, Path)) and Path(orientation_reference).is_file():
        rotation = _orientation_to_match(source, Path(orientation_reference))
    started = time.monotonic()
    row = {
        "frame_id": frame.get("id"),
        "file": filename,
        "time": frame.get("time"),
        "elapsed_seconds": frame.get("elapsed_seconds"),
        "sha256": digest,
        "rotation_degrees": rotation,
        "analysis_version": version,
        "duplicate_of": duplicate.get("frame_id") if duplicate else None,
        "methods": {},
    }
    box = result.get("geometry")
    moved = False
    motion_verified = True
    motion_note = None
    try:
        rgb, gray, width, height = _load_small_rgb(source, rotation)
        detector_gray, detector_width, detector_height = gray, width, height
        if duplicate:
            for method in METHODS:
                row["methods"][method] = {
                    "reliable": False,
                    "reason": f"Identical image to frame {duplicate.get('frame_id')}; not counted as growth",
                    "factor": None,
                    "confidence": 0.0,
                    "surface_y": None,
                    "annotated_file": None,
                    "parameters": METHOD_PARAMETERS[method],
                }
        else:
            previous = next((item for item in reversed(result["frames"]) if not item.get("duplicate_of")), None)
            if calibration:
                box = _calibrated_geometry(calibration, width, height)
                detector_width, detector_height = box["box_width"], box["box_height"]
                detector_gray = _rectify_gray(gray, width, height, box)
            elif box is None:
                box = _detect_container(gray, width, height)
            elif previous:
                prev_name = previous.get("file")
                if isinstance(prev_name, str) and FRAME_NAME.fullmatch(prev_name):
                    previous_path = (session_root / "captures" / prev_name).resolve()
                    if previous_path.is_file():
                        prev_rotation = int(previous.get("rotation_degrees", rotation)) % 360
                        _, prev_gray, prev_width, prev_height = _load_small_rgb(previous_path, prev_rotation)
                        if (prev_width, prev_height) == (width, height):
                            dx, dy, moved, motion_note = _background_shift(gray, prev_gray, width, height, box)
                            motion_verified = motion_note == "Background stable" or moved
                            if moved:
                                box = _detect_container(gray, width, height)
                        elif not calibration:
                            moved = True
                            motion_verified = False
                            motion_note = "Image orientation or dimensions changed"
            if not moved or calibration:
                result["geometry"] = box
            for method in METHODS:
                expected_surface_y = None
                if calibration:
                    baseline_y = round(float(calibration["surface_y"]) * detector_height)
                    expected_surface_y = baseline_y
                    for prior_frame in reversed(result["frames"]):
                        prior_method = (prior_frame.get("methods") or {}).get(method) or {}
                        prior_surface = prior_method.get("surface_y")
                        prior_top, prior_base = prior_method.get("pot_top_y"), prior_method.get("pot_base_y")
                        if (
                            prior_method.get("reliable")
                            and all(isinstance(value, (int, float)) for value in (prior_surface, prior_top, prior_base))
                            and prior_base > prior_top
                        ):
                            relative_surface = (prior_surface - prior_top) / (prior_base - prior_top)
                            expected_surface_y = round(box["top"] + relative_surface * (box["base"] - box["top"]))
                            break
                surface, confidence, reason = _detect_surface(
                    detector_gray, detector_width, detector_height, box, method, expected_surface_y
                )
                reference = result["reference_frames"].get(method)
                baseline_y = round(float(calibration["surface_y"]) * detector_height) if calibration else None
                is_reference_frame = calibration and frame.get("id") == calibration.get("reference_frame_id")
                if is_reference_frame:
                    surface, confidence, reason = baseline_y, 1.0, "User-marked initial surface"
                minimum_confidence = 0.12 if method == "brightness_threshold" else 0.20
                reliable = (
                    surface is not None
                    and confidence >= minimum_confidence
                    and not moved
                    and motion_verified
                    and bool(box.get("confidence", 0) >= 0.08)
                )
                reference_surface = reference.get("surface_y") if reference else None
                if calibration:
                    reference_surface = baseline_y
                    initial_height = box["base"] - baseline_y
                    reference = {
                        "frame_id": calibration.get("reference_frame_id"),
                        "file": calibration.get("reference_file"),
                        "surface_y": baseline_y,
                        "fraction": initial_height / max(1, box["base"] - box["top"]),
                    }
                    result["reference_frames"][method] = reference
                elif reliable and reference is None:
                    reference = {
                        "frame_id": frame.get("id"),
                        "file": filename,
                        "surface_y": surface,
                        "fraction": (box["base"] - surface) / (box["base"] - box["top"]),
                    }
                    result["reference_frames"][method] = reference
                    reference_surface = surface
                pot_height = box["base"] - box["top"]
                initial_fraction = reference.get("fraction") if reference else None
                current_fraction = (box["base"] - surface) / pot_height if surface is not None and pot_height > 0 else None
                factor = current_fraction / initial_fraction if initial_fraction and current_fraction is not None else None
                if reliable and (factor is None or not math.isfinite(factor) or initial_fraction <= 0):
                    reliable = False
                    reason = "Initial surface reference does not define a positive pot-height fraction"
                if moved:
                    reason = f"Camera movement detected ({dx},{dy}); surface is not counted as growth"
                elif not motion_verified:
                    reason = motion_note or "Camera movement could not be verified against fixed background points"
                elif confidence < minimum_confidence and surface is not None:
                    reason = f"Low detector confidence ({confidence:.2f}): {reason}"
                annotation_name = f"{int(frame.get('id', 0)):06d}_{method}.webp"
                annotation_path = output / "annotated" / method / annotation_name
                measurement = {
                    "idempotency_key": f"{session_id}:{digest}:{version}:{method}",
                    "reliable": reliable,
                    "reason": reason,
                    "confidence": round(confidence, 5),
                    "surface_y": surface,
                    "reference_surface_y": reference_surface,
                    "reference_frame_id": reference.get("frame_id") if reference else None,
                    "pot_top_y": box["top"],
                    "pot_base_y": box["base"],
                    "pot_left_x": box["left"],
                    "pot_right_x": box["right"],
                    "initial_fraction": initial_fraction,
                    "current_fraction": current_fraction,
                    "factor": factor if reliable else None,
                    "parameters": METHOD_PARAMETERS[method],
                    "annotated_file": annotation_name,
                    "background_motion": moved,
                    "motion_note": motion_note,
                }
                _annotate(rgb, gray, box, method, measurement, annotation_path)
                row["methods"][method] = measurement
            result["geometry"] = box
            if calibration:
                result["calibration"] = calibration
    except Exception as err:
        row["error"] = f"{type(err).__name__}: {err}"
        for method in METHODS:
            row["methods"].setdefault(
                method,
                {
                    "reliable": False,
                    "reason": row["error"],
                    "confidence": 0.0,
                    "surface_y": None,
                    "factor": None,
                    "parameters": METHOD_PARAMETERS[method],
                    "annotated_file": None,
                },
            )
    row["duration_ms"] = round((time.monotonic() - started) * 1000, 2)
    result["frames"] = [item for item in result["frames"] if item.get("frame_id") != frame.get("id")]
    result["frames"].append(row)
    result["frames"].sort(key=lambda item: (item.get("frame_id") or 0, item.get("time") or ""))
    result["processed_frames"] = len(result["frames"])
    result["total_frames"] = max(total_frames, result["total_frames"], result["processed_frames"])
    result["status"] = "running" if result["processed_frames"] < result["total_frames"] else "complete"
    result["created_at"] = result["created_at"] or frame.get("time")
    result["updated_at"] = datetime.now(UTC).isoformat()
    if result["status"] == "complete":
        result["completed_at"] = result["updated_at"]
    write_metadata(output / "results.json", json.dumps(result, indent=2, ensure_ascii=False))
    return {"result": result, "skipped": False}


def list_versions(analysis_root: Path, entry_id: str, session_id: str) -> list[dict]:
    if not SESSION_ID.fullmatch(session_id):
        raise ValueError("Invalid session identifier")
    base = (analysis_root / entry_id / "analysis" / session_id).resolve()
    root = (analysis_root / entry_id).resolve()
    if not base.is_relative_to(root) or not base.is_dir():
        return []
    versions = []
    for result_path in base.glob("*/results.json"):
        try:
            item = json.loads(result_path.read_text(encoding="utf-8"))
            versions.append(
                {
                    key: item.get(key)
                    for key in (
                        "analysis_version",
                        "status",
                        "created_at",
                        "updated_at",
                        "completed_at",
                        "processed_frames",
                        "total_frames",
                        "reference_frames",
                        "parameters",
                        "calibration",
                        "frames",
                        "deleted_frames",
                    )
                }
            )
        except (OSError, ValueError, TypeError):
            continue
    return sorted(versions, key=lambda item: item.get("completed_at") or item.get("updated_at") or "")
