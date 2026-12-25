"""How well HAYAT sees, on pictures with known answers drawn from a seed (app/evaluation/vision_set.py). Opt-in: it needs the real brain.

    HAYAT_LIVE=1 OLLAMA_BASE_URL=http://127.0.0.1:11434 pytest -s tests/test_live_vision.py
    HAYAT_VISION_SEED=505 HAYAT_VISION_PER=4 HAYAT_VISION_KINDS=count,far HAYAT_VISION_OUT=C:/some/folder

Every seed makes new pictures. Asked the way version 1.5.2 asked, 42 of 52 were read rightly (seed 404, 22 December 2026).
"""
from __future__ import annotations

import json
import os
import statistics
import time
from collections import defaultdict
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="set HAYAT_LIVE=1 and point OLLAMA_BASE_URL at a server with HAYAT's brain")

#: The least share that is accepted; the measured one is in docs/vision.md.
LEAST = .85


def test_pictures_with_known_answers_are_read_rightly(tmp_path):
    from app.evaluation.vision_set import KINDS, pictures
    from app.models.local import OllamaProvider
    from app.tools.vision import VisionTools

    seed, per = int(os.environ.get("HAYAT_VISION_SEED", "606")), int(os.environ.get("HAYAT_VISION_PER", "2"))
    kinds = tuple(filter(None, os.environ.get("HAYAT_VISION_KINDS", "").split(","))) or KINDS
    out = Path(os.environ.get("HAYAT_VISION_OUT") or tmp_path)
    out.mkdir(parents=True, exist_ok=True)
    brain = OllamaProvider(os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"), os.environ.get("HAYAT_VISION_MODEL", "hayat:latest"))

    class Eyes:
        permissions = None

        def analyze(self, path, prompt, *, shown=None, most=None):
            reply = brain.generate_vision(prompt, shown or path, temperature=.1, max_tokens=most)
            return {"path": str(path), "interpretation": reply.content, "provider": reply.provider, "model": reply.model}

    tools, rows, score = VisionTools(None, Eyes()), [], defaultdict(list)
    for picture in pictures(seed, per, kinds):
        file = out / f"{seed}-{picture.name}.png"
        picture.image.save(file)
        began = time.perf_counter()
        told = tools.describe_image(str(file), picture.question)
        took, right = time.perf_counter() - began, bool(picture.right(told["interpretation"]))
        score[picture.kind].append(right)
        rows.append({"name": picture.name, "kind": picture.kind, "question": picture.question, "answer": picture.answer, "said": told["interpretation"], "right": right, "seconds": round(took, 1), "looks": told.get("looks")})
        print("ok  " if right else "MISS", picture.name, f"{took:.1f} s |", picture.answer, "|", " ".join(told["interpretation"].split())[:200], flush=True)
    good = sum(row["right"] for row in rows)
    print({kind: f"{sum(found)}/{len(found)}" for kind, found in score.items()})
    print(f"{good} of {len(rows)} right; median {statistics.median(row['seconds'] for row in rows)} s, {sum(row['seconds'] for row in rows):.0f} s in all")
    (out / f"vision-{seed}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    assert good >= LEAST * len(rows)
