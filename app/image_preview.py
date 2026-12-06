"""Bounded, read-only thumbnails for local image surfaces."""
from __future__ import annotations

import base64
import io
import os
from pathlib import Path

from PIL import Image, ImageOps

from app.failures import FailureClass

MAX_IMAGE_BYTES = 64 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_PREVIEW_BYTES = 160 * 1024


class PreviewLimit(ValueError):
    def failure_fields(self):
        return {"failure_class": FailureClass.RESOURCE_EXHAUSTED}


def thumbnail(path: Path | str, box: tuple[int, int]) -> tuple[Image.Image, tuple[int, int], int]:
    with Path(path).open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        if size <= 0:
            raise ValueError("The image file is empty.")
        if size > MAX_IMAGE_BYTES:
            raise PreviewLimit("The image exceeds the local preview file limit.")
        with Image.open(stream, formats=["PNG", "JPEG", "WEBP", "BMP", "GIF", "TIFF"]) as source:
            dimensions = source.size
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise PreviewLimit("The image exceeds the safe preview pixel limit.")
            # JPEG can downsample at decode time. For other formats the pixel
            # guard bounds the decoded image before making any copies.
            source.draft("RGB", (max(box), max(box)))
            orientation = source.getexif().get(274)
            source.thumbnail(box[::-1] if orientation in {5, 6, 7, 8} else box, Image.Resampling.LANCZOS)
            preview = ImageOps.exif_transpose(source)
            if preview.mode not in {"RGB", "RGBA"}:
                preview = preview.convert("RGBA" if "transparency" in preview.info else "RGB")
            return preview, dimensions, size


def png_payload(image: Image.Image) -> tuple[str, tuple[int, int]]:
    """Keep the existing PNG wire format within a fixed encoded byte budget."""
    for colors in (None, 128, 32):
        candidate = image if colors is None else image.quantize(colors=colors)
        if colors == 32:
            candidate.thumbnail((240, 180), Image.Resampling.LANCZOS)
        with io.BytesIO() as buffer:
            candidate.save(buffer, format="PNG", optimize=True)
            if buffer.tell() <= MAX_PREVIEW_BYTES:
                return base64.b64encode(buffer.getvalue()).decode("ascii"), candidate.size
    raise PreviewLimit("The preview could not fit the display payload limit.")
