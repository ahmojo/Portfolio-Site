"""Serve certificate images as AVIF/WebP while keeping the original fallback."""
from __future__ import annotations

import hashlib
import logging
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse, Response

log = logging.getLogger("portfolio")

SITE_ROOT = Path(__file__).resolve().parent.parent.parent
CACHE_DIR = Path("data/image-cache")
DERIVED_FORMATS = {
    ".avif": ("AVIF", "image/avif"),
    ".webp": ("WEBP", "image/webp"),
}
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".pdf": "application/pdf",
}
CACHE_HEADERS = {"Cache-Control": "public, max-age=604800, stale-while-revalidate=86400"}
FFMPEG_TIMEOUT_SECONDS = 20


def _safe_file(root: Path, relative: str) -> Path:
    if not relative or relative.startswith("/") or "\\" in relative:
        raise HTTPException(status_code=404, detail="not found")
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="not found") from exc
    return candidate


def _source_for_derived(requested: Path) -> Path | None:
    stem_path = requested.with_suffix("")
    for ext in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        candidate = stem_path.with_suffix(ext)
        if candidate.is_file():
            return candidate
    return None


def _cache_path(source: Path, derived_ext: str) -> Path:
    stat = source.stat()
    digest = hashlib.sha256(
        f"{source.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{derived_ext}".encode()
    ).hexdigest()
    return CACHE_DIR / f"{digest}{derived_ext}"


@lru_cache(maxsize=1)
def _ffmpeg_encoders() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return ""
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout + result.stderr


def _ffmpeg_command(source: Path, destination: Path, fmt: str) -> list[str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed")
    command = [ffmpeg, "-y", "-i", str(source)]
    if fmt == "WEBP":
        command += ["-c:v", "libwebp", "-quality", "90"]
    elif fmt == "AVIF":
        encoders = _ffmpeg_encoders()
        if "libaom-av1" in encoders:
            command += ["-c:v", "libaom-av1", "-still-picture", "1", "-crf", "32"]
        elif "libsvtav1" in encoders:
            command += ["-c:v", "libsvtav1", "-crf", "32"]
        else:
            raise RuntimeError("no AVIF encoder available")
    else:
        raise RuntimeError(f"unsupported format {fmt}")
    command.append(str(destination))
    return command


def _encode(source: Path, destination: Path, fmt: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destination.with_name(f"{destination.stem}.tmp{destination.suffix}")
    try:
        subprocess.run(
            _ffmpeg_command(source, tmp_path, fmt),
            check=True,
            capture_output=True,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        )
        tmp_path.replace(destination)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def derived_image_response(root: Path, relative: str) -> Response:
    requested = _safe_file(root, relative)
    suffix = requested.suffix.lower()

    if suffix in DERIVED_FORMATS:
        source = requested if requested.is_file() else _source_for_derived(requested)
        if source is None:
            raise HTTPException(status_code=404, detail="not found")
        if requested.is_file() and requested == source:
            return FileResponse(
                requested,
                media_type=MEDIA_TYPES.get(suffix, "application/octet-stream"),
                headers=CACHE_HEADERS,
            )
        fmt, media_type = DERIVED_FORMATS[suffix]
        cache_file = _cache_path(source, suffix)
        if not cache_file.is_file():
            try:
                _encode(source, cache_file, fmt)
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                log.warning("image conversion failed for %s: %s", source.name, exc)
                raise HTTPException(status_code=404, detail="not found") from exc
        return FileResponse(cache_file, media_type=media_type, headers=CACHE_HEADERS)

    if not requested.is_file():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(
        requested,
        media_type=MEDIA_TYPES.get(suffix, "application/octet-stream"),
        headers=CACHE_HEADERS,
    )
