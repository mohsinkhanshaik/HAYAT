"""Train the tool chooser (app/tools/chooser.py) on this computer, and measure it on sentences it has never seen.

    .\\.venv\\Scripts\\python.exe scripts\\train_tool_chooser.py                    # measure, then write app/tools/chooser.npz
    .\\.venv\\Scripts\\python.exe scripts\\train_tool_chooser.py --measure-only

It learns from app/tools/chooser-requests.jsonl.gz: messages HAYAT's own brain made up for each tool ("mixed"), and more of them by a
small model ("small"), kept where the first set agrees on the tool and counted less (scripts/make_tool_requests.py). It is measured on
messages held back from training, one a tool, and on sentences people wrote by hand into HAYAT's tests (``--real``, a JSON list of
{"said", "tools"}), which it never learns from. Needs the embedding model HAYAT uses (nomic-embed-text on HAYAT's own model service).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUESTS = ROOT / "app" / "tools" / "chooser-requests.jsonl.gz"


def read_requests(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def rows_of(requests: list[dict]) -> list[tuple[str, str, str]]:
    """(message, tool, style), each message once: one written for two tools teaches neither."""
    from app.tools.chooser import tidy

    said: dict[str, set[str]] = {}
    rows = []
    for entry in requests:
        for message in entry["said"]:
            text = tidy(message)
            said.setdefault(text.casefold(), set()).add(entry["tool"])
            rows.append((text, entry["tool"], entry["style"]))
    seen: set[str] = set()
    return [row for row in rows if len(said[row[0].casefold()]) == 1 and not (row[0].casefold() in seen or seen.add(row[0].casefold()))]


def vectors_for(texts: list[str], provider, cache: Path, prefix: str) -> "object":
    """The texts' vectors, from the cache where they are known (one file, keyed by model and text)."""
    import numpy as np

    key = lambda text: hashlib.sha256(f"{provider.model}\0{prefix}{text}".encode()).hexdigest()[:20]  # noqa: E731
    known: dict[str, np.ndarray] = {}
    if cache.is_file():
        with np.load(cache) as kept:
            known = dict(zip((str(item) for item in kept["keys"]), kept["vectors"]))
    missing = sorted({text for text in texts if key(text) not in known})
    started = time.perf_counter()
    for start in range(0, len(missing), 64):
        batch = missing[start:start + 64]
        for text, vector in zip(batch, provider.embed([prefix + item for item in batch]), strict=True):
            known[key(text)] = np.asarray(vector, dtype=np.float16)
    if missing:
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(cache, keys=np.array(list(known)), vectors=np.stack(list(known.values())))
        print(f"{len(missing)} new vectors in {time.perf_counter() - started:.0f} s")
    return np.stack([known[key(text)] for text in texts]).astype(np.float32)


def hits(model: dict, vectors, wanted: list[set[str]], offered: set[str] | None = None) -> dict[str, float]:
    """How often a right tool is first, among the first three and the first eight."""
    import numpy as np

    from app.tools.chooser import _normalized

    scores = (_normalized(vectors) - model["centre"]) @ model["w"] + model["b"]
    if offered is not None:
        scores[:, [index for index, name in enumerate(model["names"]) if name not in offered]] = -1e9
    order = np.argsort(-scores, axis=1)[:, :8]
    found = {1: 0, 3: 0, 8: 0}
    for row, right in zip(order, wanted):
        named = [model["names"][index] for index in row]
        for depth in found:
            found[depth] += bool(right & set(named[:depth]))
    return {f"top{depth}": round(count / max(1, len(wanted)), 3) for depth, count in found.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--requests", type=Path, default=REQUESTS)
    parser.add_argument("--real", type=Path, default=None, help="hand-written sentences: a JSON list of {said, tools}")
    parser.add_argument("--cache", type=Path, default=ROOT / "data" / "embeddings" / "chooser-vectors.npz")
    parser.add_argument("--url", default="http://127.0.0.1:11435")
    parser.add_argument("--embedding", default="nomic-embed-text:latest")
    parser.add_argument("--steps", type=int, default=200)
    parser.add_argument("--measure-only", action="store_true")
    arguments = parser.parse_args()

    from app.memory.embeddings import OllamaEmbeddingProvider
    from app.tools.chooser import PREFIX, TALK, ToolChooser, fit, sharpness

    provider = OllamaEmbeddingProvider(arguments.url, arguments.embedding)
    rows = rows_of(read_requests(arguments.requests))
    print(len(rows), "messages for", len({tool for _, tool, _ in rows}), "tools")
    vectors = vectors_for([text for text, _, _ in rows], provider, arguments.cache, PREFIX)
    labels, weight = [row[1] for row in rows], [1.0 if row[2] == "mixed" else 0.4 for row in rows]
    report: dict[str, object] = {"messages": len(rows), "tools": len(set(labels) - {TALK}), "embedding": arguments.embedding}
    rng, own = random.Random(3), {}
    for index, row in enumerate(rows):
        if row[2] == "mixed":
            own.setdefault(row[1], []).append(index)
    held = {index for tool, found in own.items() if len(found) > 2 for index in (rng.sample(found, 60) if tool == TALK and len(found) > 200 else [rng.choice(found)])}
    kept, back = [index for index in range(len(rows)) if index not in held], sorted(held)
    model = fit(vectors[kept], [labels[index] for index in kept], weight=[weight[index] for index in kept], steps=arguments.steps)
    report["held_back"] = {"messages": len(back), **hits(model, vectors[back], [{labels[index]} for index in back])}
    print("messages held back from training:", report["held_back"])
    report["stretched"] = stretched = sharpness(model, vectors[back], [labels[index] for index in back])
    started = time.perf_counter()
    model = fit(vectors, labels, weight=weight, steps=arguments.steps)
    model["w"], model["b"] = model["w"] * stretched, model["b"] * stretched        # so that "90 % sure" means it
    print(f"trained on everything in {time.perf_counter() - started:.0f} s; scores stretched by {stretched}")
    if arguments.real is not None:
        real = [entry for entry in json.loads(arguments.real.read_text(encoding="utf-8")) if set(entry["tools"]) & set(model["names"])]
        spoken = vectors_for([entry["said"] for entry in real], provider, arguments.cache, PREFIX)
        report["hand_written"] = {"messages": len(real), **hits(model, spoken, [set(entry["tools"]) for entry in real], set(model["names"]) - {TALK})}
        print("hand-written sentences it never learned from:", report["hand_written"])
    if not arguments.measure_only:
        chooser = ToolChooser(None)
        chooser.save(model, report)
        print("written:", chooser.path, chooser.path.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
