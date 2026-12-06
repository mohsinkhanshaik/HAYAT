"""Resolve a bounded set of image outputs before scheduling the local engine."""
import re
from pathlib import Path


#: Asking for a named picture to be made over, not described: "Use the image X as the reference and turn it into a
#: watercolour painting" went to the vision model, which described the picture (red-team audit, 2026-11-22).
_TRANSFORM = re.compile(
    r"(?i)\b(?:as (?:the |a )?(?:reference|starting point|base)|turn (?:it|this|that|the (?:image|photo|picture)) into|"
    r"transform|restyle|repaint|redraw|keep(?:ing)? (?:the|its) composition|in the style of|watercolou?r|oil painting|"
    r"pencil sketch|pixel art|make (?:it|this|that) (?:look|into|a|an|more|less)|change (?:it|this|the (?:image|photo|"
    r"picture)) (?:into|to)|recolou?r)\b")
#: A short instruction right after an image was made: "Now make the apple green." (it made no new image).
_FOLLOW_EDIT = re.compile(r"(?i)^\s*(?:(?:now|then|ok(?:ay)?|and|also|great|nice)[\s,!.]+)*(?:make|turn|change|"
                          r"recolou?r|paint|colou?r)\s+(?:the|it|its|this|that|them|him|her)\b")
#: "the same image again with the same prompt and seed 12345".
_SAME_AGAIN = re.compile(r"(?i)\b(?:the same|an identical|that) (?:image|picture|photo)\b.*\bagain\b|\bagain\b.*\bsame "
                         r"(?:prompt|seed)\b")
_SEED = re.compile(r"(?i)\bseed\s*(?:=|:|of|number)?\s*(\d{1,10})\b")


def interpret(text, session):
    value = str(text).strip()
    seed = {"seed": int(found[1])} if (found := _SEED.search(value)) else {}
    edit = re.fullmatch(r"(?:edit|modify|change) (this|that|the attached|the last|the first|the second|the third|the fourth|the fifth|the sixth) "
                        r"(?:image|photo|picture)(?:\s*[:,]\s*|\s+(?:to|so that)\s+)(.+)", value, re.I | re.S)
    if edit:
        positions = ["the first", "the second", "the third", "the fourth", "the fifth", "the sixth"]
        target = edit[1].casefold()
        index = positions.index(target) if target in positions else -1
        return {"modality": "image", "prompt": edit[2], "reference": session.image_reference(index),
                "edit_requested": True, "quality": "quality"}
    from app.intent.router import image_file_in

    named = image_file_in(value)
    if named and _TRANSFORM.search(value) and not re.search(r"(?i)\bremove (?:the |its )?background\b", value):
        prompt = " ".join(value.replace(named, "the picture").replace('"the picture"', "the picture").split())
        return {"modality": "image", "prompt": prompt.strip(" ."), "reference": named, "edit_requested": True,
                "quality": "quality", **seed}
    last = session.image_reference(-1) if hasattr(session, "image_reference") else ""
    previous = dict(getattr(getattr(session, "last_intent", None), "entities", None) or {})
    if last and previous.get("modality") == "image":
        if _SAME_AGAIN.search(value) and previous.get("prompt"):
            return {"modality": "image", "prompt": str(previous["prompt"]), "quality": previous.get("quality", "quality"),
                    **({"seed": previous["seed"]} if previous.get("seed") is not None else {}), **seed}
        if _FOLLOW_EDIT.match(value) and len(value.split()) <= 25:
            base = str(previous.get("prompt") or "").strip(" .")
            prompt = f"{base}; {value.strip(' .')}" if base else value.strip(" .")
            return {"modality": "image", "prompt": prompt, "reference": last, "edit_requested": True,
                    "quality": "quality"}
    match = re.fullmatch(r"(?:please )?(?:generate|create|draw|make)\s+(?:(quick|fast)\s+)?(\d{1,4}|two|three|four|five|six)\s+(?:(?:quick|fast)\s+)?"
                         r"(?:related\s+|separate\s+|different\s+|distinct\s+|individual\s+)?(?:images|photos|pictures)"
                         r"(?:\s+of)?[\s:,-]+(.+)", value, re.I | re.S)
    if not match:
        if seed and re.match(r"(?i)^(?:please\s+)?(?:generate|create|make|draw|paint)\b", value) and \
                re.search(r"(?i)\b(?:image|picture|photo|drawing|painting)\b", value):
            # "Generate an image of a lighthouse on a cliff, seed 12345": the seed goes to the engine, so the same
            # request can make the same picture again (it was only words in the prompt).
            subject = re.sub(r"(?i)^(?:please\s+)?(?:generate|create|make|draw|paint)\s+(?:me\s+)?(?:an?\s+|the\s+)?"
                             r"(?:image|picture|photo|drawing|painting)?\s*(?:of\s+)?", "", _SEED.sub("", value))
            return {"modality": "image", "prompt": subject.strip(" ,.") or value, "quality": "quality", **seed}
        return None
    numbers = dict(two=2, three=3, four=4, five=5, six=6)
    count = int(numbers.get(match[2].lower(), match[2]))
    subject, _, details = match[3].partition(":")
    if not details and count > 1:
        # "Make two separate images: a cat on a sofa, and a dog on a beach" -- one scene per image, in its own words.
        parts = [part.strip(" .") for part in re.split(r"\s*;\s*|,?\s+and\s+(?=an?\s|the\s)|\s+then\s+", subject,
                                                        flags=re.I) if part.strip(" .")]
        if len(parts) == count:
            return {"modality": "image", "prompt": " / ".join(parts), "quality": "quality", "scenes": parts, **seed}
    specifics = [re.sub(r"^(?:first|then|next|finally|second|third)\s+", "", item.strip(), flags=re.I)
                 for item in re.split(r";|\s+then\s+", details, flags=re.I) if item.strip()]
    if not 1 <= count <= 6 or (details and len(specifics) != count):
        return {"error": "Choose one to six images. For separate scenes, give one description per image, separated by semicolons."}
    return {"modality": "image", "prompt": subject.strip(), "quality": "fast" if re.search(r"\b(?:fast|quick)\b", value, re.I) else "quality",
            "scenes": [subject.strip() + (", " + scene if scene else "") for scene in (specifics or [""] * count)]}


def checked_reference(registry, path):
    if not path or str(path).startswith(("//", "\\\\")) or "://" in str(path):
        raise ValueError("Choose a local source image first.")
    try:
        source = Path(registry.permissions.validate_project_path(path, write=False))
    except PermissionError:
        # An image HAYAT generated itself is always a source it may edit, wherever the file tools' roots point: "Now
        # make the apple green" was refused because the image just made lay outside them (red-team audit, 2026-11-22).
        from app.models import diffusion

        own = Path(path).resolve()
        if not own.is_relative_to(Path(diffusion.IMAGE_ROOT).resolve()):
            raise
        source = own
    from PIL import Image
    with Image.open(source) as image:
        if image.format not in {"JPEG", "PNG", "WEBP", "BMP"} or image.width * image.height > 24_000_000:
            raise ValueError("Choose a supported source image under 24 megapixels.")
        image.verify()
    return str(source)


def night_sky_mismatch(scene, path):
    """A limited check for an explicit dark night sky. Other scene semantics still require inspection."""
    if not re.search(r"\bdark (?:blue )?night sky\b", scene, re.I):
        return False
    from PIL import Image, ImageStat
    with Image.open(path) as pic:
        top = pic.convert("L").crop((0, 0, pic.width, max(1, pic.height // 3)))
        return ImageStat.Stat(top).median[0] > 100
