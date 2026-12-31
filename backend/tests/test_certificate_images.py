from __future__ import annotations

import struct
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _write_png(path: Path, size: tuple[int, int] = (832, 508)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    width, height = size
    rows = []
    for y in range(height):
        row = bytearray(b"\x00")
        for x in range(width):
            row.extend(((x * 3) % 256, (y * 5) % 256, (x + y) % 256))
        rows.append(bytes(row))
    raw = b"".join(rows)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw, 0))
        + _chunk(b"IEND", b"")
    )


def _png_size(data: bytes) -> tuple[int, int]:
    return struct.unpack(">II", data[16:24])


def test_certificate_png_is_served_as_webp_and_avif(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("app.main.IMAGE_SITE_ROOT", tmp_path)
    monkeypatch.setattr("app.images.CACHE_DIR", tmp_path / "image-cache")
    source = tmp_path / "new_image" / "sample-cert.png"
    _write_png(source)

    client = TestClient(app)
    png = client.get("/new_image/sample-cert.png")
    webp = client.get("/new_image/sample-cert.webp")
    avif = client.get("/new_image/sample-cert.avif")

    assert png.status_code == 200
    assert png.headers["content-type"].startswith("image/png")
    assert _png_size(png.content) == (832, 508)
    assert webp.status_code == 200
    assert webp.headers["content-type"].startswith("image/webp")
    assert webp.content[:4] == b"RIFF" and webp.content[8:12] == b"WEBP"
    assert avif.status_code == 200
    assert avif.headers["content-type"].startswith("image/avif")
    assert b"ftyp" in avif.content[:32]
    assert len(webp.content) < len(png.content)
    assert len(avif.content) < len(png.content)


def test_certificate_markup_uses_modern_formats_and_dimensions():
    html = (Path(__file__).parents[2] / "index.html").read_text(encoding="utf-8")
    assert 'type="image/avif"' in html
    assert 'type="image/webp"' in html
    assert 'width="832" height="508"' in html
    assert 'loading="lazy"' in html
    assert "function certMedia(src, alt)" in html
    assert "new_image/bootdev_certificate.webp" in html
