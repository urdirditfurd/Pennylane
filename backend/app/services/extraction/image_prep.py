"""Redimensionnement / compression avant envoi à l'API vision (coût)."""

from __future__ import annotations

import io
import logging
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

MAX_EDGE_PX = 1600
JPEG_QUALITY = 82


def _register_heif() -> None:
    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except ImportError:
        logger.warning("pillow-heif non installé — conversion HEIC indisponible")


_register_heif()


def prepare_image_for_vision(source: Path, dest: Path | None = None) -> tuple[Path, int]:
    """
    Retourne (chemin_fichier_prep, taille_octets).
    PDF : fichier original. Images (y compris HEIC) : JPEG compressé.
    """
    suffix = source.suffix.lower()
    if suffix == ".pdf":
        size = source.stat().st_size
        return source, size

    if suffix not in {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".heic",
        ".heif",
        ".tif",
        ".tiff",
    }:
        size = source.stat().st_size
        return source, size

    try:
        img = Image.open(source)
    except OSError as exc:
        logger.warning("Impossible d'ouvrir %s : %s", source, exc)
        size = source.stat().st_size
        return source, size

    if getattr(img, "n_frames", 1) > 1:
        img.seek(0)
    img = img.convert("RGB")

    w, h = img.size
    scale = min(1.0, MAX_EDGE_PX / max(w, h))
    if scale < 1.0:
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

    out = dest or source.with_name(source.stem + ".vision.jpg")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    data = buf.getvalue()
    out.write_bytes(data)
    return out, len(data)
