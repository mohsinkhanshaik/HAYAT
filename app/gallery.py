"""Permission-gated previews shared by the gallery and image tools."""
import json


def gallery_records(images, memory, query=""):
    rows = [{**row, "origin": "Generated"} for row in images.history(200)]
    with memory.connect() as db:
        records = db.execute("SELECT metadata_json FROM memories WHERE source='attachment' ORDER BY id DESC LIMIT 1000").fetchall()
    for record in records:
        try:
            metadata = json.loads(record[0])
            if isinstance(metadata, dict) and metadata.get("file_kind") == "image":
                rows.append({"path": metadata["path"], "prompt": metadata.get("name", ""), "origin": "Attached"})
        except (ValueError, KeyError, TypeError):
            continue
    unique = {}
    for row in reversed(rows):
        path = str(row.get("path") or "")
        if path and query.casefold() in (path + " " + str(row.get("prompt", ""))).casefold():
            unique.setdefault(path.casefold(), row)
    return list(unique.values())


def register_gallery_tools(registry, permissions, scanner, images, memory):
    def image_preview(path):
        from app.image_preview import MAX_IMAGE_BYTES, PreviewLimit, png_payload, thumbnail
        target = permissions.validate_project_path(path)
        if target.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
            raise ValueError("Unsupported preview format")
        if target.stat().st_size > MAX_IMAGE_BYTES:
            raise PreviewLimit("The image exceeds the local preview file limit.")
        if scanner is None or not scanner.scan(target).get("clean"):
            raise ValueError("Preview blocked by file admission scanner")
        preview, dimensions, original_bytes = thumbnail(target, (640, 480))
        png, (width, height) = png_payload(preview)
        return {"path": str(target), "png": png, "width": width, "height": height,
                "original_dimensions": dimensions, "original_bytes": original_bytes}

    def missing(path):
        """A record whose file is gone. Anything the permission check refuses
        is left for image_preview to report, so a refusal is never hidden as
        a missing file."""
        try:
            return not permissions.validate_project_path(path).exists()
        except Exception:
            return False

    def image_gallery(query="", page=1):
        rows = gallery_records(images, memory, query[:500])
        offset = (max(1, min(int(page), 100)) - 1) * 12
        # Records outlive the files they name. Marking a deleted file here lets
        # the gallery skip previewing it, instead of every such card being
        # logged as an image_preview failure and the tool looking unreliable.
        page_rows = [{**row, "missing": missing(row["path"])} for row in rows[offset:offset + 12]]
        return {"images": page_rows, "has_more": len(rows) > offset + 12}

    registry.register("image_preview", "Create a bounded local preview of an admitted image file.",
        {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"], "additionalProperties": False},
        "low", "filesystem_read", image_preview)
    registry.register("image_gallery", "Browse generated and previously attached images, with search and pagination.",
        {"type": "object", "properties": {"query": {"type": "string", "maxLength": 500},
         "page": {"type": "integer", "minimum": 1, "maximum": 100}}, "additionalProperties": False},
        "low", "filesystem_read", image_gallery)
