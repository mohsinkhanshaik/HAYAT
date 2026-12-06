"""A plain background made transparent, on this computer and without a model.

Red-team audit G12 (2026-11-22, UNSUPPORTED): 'Remove the background from the image "...\\product.png" and save it with
a transparent background.' HAYAT had no way to do it. A product shot, a logo, a drawing or a screenshot on a plain
backdrop is done here: the backdrop's colour is read from the picture's edges, and what is connected to the edges in
that colour becomes transparent, with a soft edge; an enclosed area of the same colour inside the subject stays. A busy
background (a room, a street, a crowd) needs a segmentation model, which HAYAT does not have: it says so and writes
nothing. The original is never changed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

MAX_BYTES = 50 * 2 ** 20
MAX_PIXELS = 40_000_000
#: The share of the picture's edge that must be close to one colour for the background to count as plain.
PLAIN_EDGE = 0.7
LIMITATIONS = ["Only a plain background is removed: the colour along the picture's edges, wherever it reaches from "
               "the edges. A subject touching the edge in the same colour loses that part.",
               "Busy backgrounds (rooms, streets, people behind) need a segmentation model, which is not installed."]


def output_for(source: Path) -> Path:
    """Where the copy goes when no name is given: beside the original, never over it or over an earlier copy."""
    target = source.with_name(f"{source.stem}_no_background.png")
    number = 2
    while target.exists():
        target = source.with_name(f"{source.stem}_no_background_{number}.png")
        number += 1
    return target


def remove_background(source: Path, target: Path, *, tolerance: float | None = None) -> dict[str, Any]:
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    source, target = Path(source), Path(target)
    if source.resolve() == target.resolve():
        raise ValueError("The copy needs a name of its own: the original is never changed.")
    if source.stat().st_size > MAX_BYTES:
        raise ValueError(f"{source.name} is larger than {MAX_BYTES // 2 ** 20} MB.")
    with Image.open(source) as opened:
        if opened.width * opened.height > MAX_PIXELS:
            raise ValueError(f"{source.name} has more than {MAX_PIXELS // 1_000_000} million pixels.")
        image = opened.convert("RGBA")
    pixels = np.asarray(image).astype(np.float32)
    rgb, alpha = pixels[..., :3], pixels[..., 3]
    height, width = alpha.shape
    result: dict[str, Any] = {"local_image_background_removed": True, "source": str(source), "width": width,
                              "height": height, "limitations": LIMITATIONS}
    if min(height, width) < 3:
        return {**result, "removed": False, "reason": f"{source.name} is too small to tell its background from it."}
    edges = (rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1])
    edge, edge_alpha = np.concatenate(edges), np.concatenate((alpha[0], alpha[-1], alpha[:, 0], alpha[:, -1]))
    if float((edge_alpha < 16).mean()) > .9:
        return {**result, "removed": False,
                "reason": f"{source.name} already has a transparent background; nothing was written."}
    colour = np.median(edge, axis=0)
    edge_distance = np.sqrt(((edge - colour) ** 2).sum(axis=1))
    limit = float(tolerance or max(24.0, min(60.0, float(np.percentile(edge_distance, 90)) * 1.5 + 12)))
    plain = float((edge_distance <= limit).mean())
    hex_colour = "#{:02x}{:02x}{:02x}".format(*(int(round(value)) for value in colour))
    if plain < PLAIN_EDGE:
        return {**result, "removed": False, "plain_edge_share": round(plain, 3),
                "reason": (f"The background of {source.name} isn't one plain colour (only {plain:.0%} of its edge is "
                           "close to one colour), and removing a busy background needs a segmentation model, which "
                           "isn't installed here. Nothing was written.")}
    distance = np.sqrt(((rgb - colour) ** 2).sum(axis=2))
    labels, _ = ndimage.label(distance <= limit)
    touching = np.unique(np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1])))
    background = np.isin(labels, touching[touching != 0])
    # A soft edge: the pixels just inside the subject fade with how close their colour is to the background's.
    rim = ndimage.binary_dilation(background) & ~background
    fade = np.clip((distance - limit) / limit, 0.0, 1.0) * 255.0
    new_alpha = np.where(background, 0.0, alpha)
    new_alpha = np.where(rim, np.minimum(alpha, fade), new_alpha)
    share = float((new_alpha < 128).mean())
    if share > .995:
        return {**result, "removed": False, "reason": f"All of {source.name} is the background colour {hex_colour}: "
                                                     "there is nothing in front of it to keep. Nothing was written."}
    out = np.dstack((rgb, new_alpha)).round().clip(0, 255).astype(np.uint8)
    target.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(target, "PNG")
    return {**result, "removed": True, "path": str(target), "background_colour": hex_colour,
            "transparent_share": round(share, 3), "method": "plain background removed by its colour from the edges"}


def format_background_report(value: dict[str, Any]) -> str:
    if not value.get("removed"):
        return str(value.get("reason") or "The background was not removed.")
    return (f"Saved {Path(value['path']).name} with a transparent background: {value['transparent_share']:.0%} of the "
            f"picture is now transparent (the background was the plain colour {value['background_colour']}). "
            f"{Path(value['source']).name} is unchanged.")
