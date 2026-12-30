"""Save a local reading image as WebP without changing its dimensions."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

QUALITY = 82


def webp_filename(name: str, fallback: str = "image.webp") -> str:
    raw = (name or "").strip() or fallback
    stem = Path(raw).stem or Path(fallback).stem
    return f"{stem}.webp"


def _header_is_webp(path: Path) -> bool:
    header = path.read_bytes()[:12]
    return header.startswith(b"RIFF") and header[8:12] == b"WEBP"


def save_as_webp(src: Path, dest: Path | None = None, quality: int = QUALITY) -> Path:
    src = Path(src)
    dest = Path(dest) if dest is not None else src.with_suffix(".webp")
    if dest.suffix.lower() != ".webp":
        dest = dest.with_suffix(".webp")
    dest.parent.mkdir(parents=True, exist_ok=True)

    if src.resolve() == dest.resolve() and _header_is_webp(src):
        return dest

    if _header_is_webp(src):
        if src.resolve() != dest.resolve():
            shutil.copyfile(src, dest)
            if src.parent == dest.parent and src.suffix.lower() != ".webp":
                src.unlink(missing_ok=True)
        return dest

    tmp = dest.with_name(dest.name + ".tmp.webp")
    try:
        _encode_webp(src, tmp, quality)
        if not tmp.exists() or tmp.stat().st_size < 32 or not _header_is_webp(tmp):
            raise RuntimeError(f"webp conversion failed: {src}")
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)

    return dest


def _encode_webp(src: Path, dest: Path, quality: int) -> None:
    try:
        from PIL import Image

        Image.init()
        with Image.open(src) as im:
            im.load()
            if im.mode in {"RGBA", "LA"} or (im.mode == "P" and "transparency" in im.info):
                work = im.convert("RGBA")
            elif im.mode != "RGB":
                work = im.convert("RGB")
            else:
                work = im
            work.save(dest, "WEBP", quality=quality, method=6)
        return
    except Exception:
        pass

    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-c:v",
            "libwebp",
            "-quality",
            str(quality),
            "-compression_level",
            "6",
            str(dest),
        ]
    )
