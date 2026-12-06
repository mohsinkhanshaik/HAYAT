"""Merge a split GGUF model (model-00001-of-0000N.gguf ...) into one file that Ollama can import.

Ollama's ``FROM`` takes a single GGUF file; Hugging Face uploads of large models are often split by llama.cpp's
gguf-split. This joins the shards without any new dependency: the first shard's metadata (minus the ``split.*`` keys)
and every shard's tensor table are written once, the tensor bytes are copied unchanged, and each tensor's offset is
recomputed for the joined data section. Nothing is re-quantised, so the weights are bit-for-bit the same.

    python scripts/gguf_merge.py <first shard> <output.gguf> [--verify]

``--verify`` re-reads the result and compares every tensor's bytes with its source shard (reads both files once).
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"GGUF"
SCALARS = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
STRING, ARRAY = 8, 9


@dataclass
class TensorInfo:
    name: str
    raw_info: bytes            # name, dims and type exactly as stored (the offset is written separately)
    offset: int                # relative to the shard's data section
    size: int = 0              # bytes until the next tensor (or the end of the data section)
    shard: int = 0


@dataclass
class Shard:
    path: Path
    version: int
    kv_raw: list[tuple[str, bytes]]
    alignment: int
    tensors: list[TensorInfo]
    data_start: int


def _read_string(f) -> tuple[str, bytes]:
    raw_len = f.read(8)
    (n,) = struct.unpack("<Q", raw_len)
    raw = f.read(n)
    return raw.decode("utf-8", "replace"), raw_len + raw


def _skip_value(f, kind: int) -> bytes:
    if kind in SCALARS:
        return f.read(SCALARS[kind])
    if kind == STRING:
        return _read_string(f)[1]
    if kind == ARRAY:
        head = f.read(12)
        elem, count = struct.unpack("<IQ", head)
        if elem in SCALARS:
            return head + f.read(SCALARS[elem] * count)
        parts = [head] + [_skip_value(f, elem) for _ in range(count)]
        return b"".join(parts)
    raise ValueError(f"unknown GGUF value type {kind}")


def read_shard(path: Path) -> Shard:
    with path.open("rb") as f:
        if f.read(4) != MAGIC:
            raise ValueError(f"{path} is not a GGUF file")
        version, n_tensors, n_kv = struct.unpack("<IQQ", f.read(20))
        kv_raw: list[tuple[str, bytes]] = []
        alignment = 32
        for _ in range(n_kv):
            key, key_raw = _read_string(f)
            kind_raw = f.read(4)
            (kind,) = struct.unpack("<I", kind_raw)
            start = f.tell()
            value_raw = _skip_value(f, kind)
            if key == "general.alignment":
                f.seek(start)
                (alignment,) = struct.unpack("<I", f.read(4))
                f.seek(start + len(value_raw))
            kv_raw.append((key, key_raw + kind_raw + value_raw))
        tensors = []
        for _ in range(n_tensors):
            name, name_raw = _read_string(f)
            dims_raw = f.read(4)
            (n_dims,) = struct.unpack("<I", dims_raw)
            rest = f.read(8 * n_dims + 4)
            (offset,) = struct.unpack("<Q", f.read(8))
            tensors.append(TensorInfo(name, name_raw + dims_raw + rest, offset))
        here = f.tell()
        data_start = (here + alignment - 1) // alignment * alignment
        end = path.stat().st_size - data_start
    ordered = sorted(tensors, key=lambda t: t.offset)
    for current, following in zip(ordered, ordered[1:] + [None]):
        current.size = (following.offset if following else end) - current.offset
    return Shard(path, version, kv_raw, alignment, tensors, data_start)


def shard_paths(first: Path) -> list[Path]:
    match = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", first.name)
    if not match:
        return [first]
    count = int(match.group(2))
    return [first.with_name(first.name[: match.start()] + f"-{i:05d}-of-{count:05d}.gguf") for i in range(1, count + 1)]


def merge(first: Path, out: Path, *, chunk: int = 64 * 1024 * 1024, progress=print) -> dict:
    shards = [read_shard(p) for p in shard_paths(first)]
    head = shards[0]
    alignment = head.alignment
    kv = [(key, raw) for key, raw in head.kv_raw if not key.startswith("split.")]
    tensors = []
    for index, shard in enumerate(shards):
        for tensor in shard.tensors:
            tensor.shard = index
            tensors.append(tensor)
    names = [t.name for t in tensors]
    if len(set(names)) != len(names):
        raise ValueError("a tensor name appears in more than one shard")
    new_offsets, cursor = [], 0
    for tensor in tensors:
        new_offsets.append(cursor)
        cursor += (tensor.size + alignment - 1) // alignment * alignment
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(out.suffix + ".partial")
    with partial.open("wb") as w:
        w.write(MAGIC + struct.pack("<IQQ", head.version, len(tensors), len(kv)))
        for _, raw in kv:
            w.write(raw)
        for tensor, offset in zip(tensors, new_offsets):
            w.write(tensor.raw_info + struct.pack("<Q", offset))
        w.write(b"\0" * ((-w.tell()) % alignment))
        data_start = w.tell()
        handles = [s.path.open("rb") for s in shards]
        try:
            for k, (tensor, offset) in enumerate(zip(tensors, new_offsets)):
                target = data_start + offset
                w.write(b"\0" * (target - w.tell()))
                src = handles[tensor.shard]
                src.seek(shards[tensor.shard].data_start + tensor.offset)
                left = tensor.size
                while left:
                    block = src.read(min(chunk, left))
                    if not block:
                        raise ValueError(f"{tensor.name}: source ended early")
                    w.write(block)
                    left -= len(block)
                if progress and k % 200 == 0:
                    progress(f"  {k}/{len(tensors)} tensors")
        finally:
            for handle in handles:
                handle.close()
    partial.replace(out)
    return {"tensors": len(tensors), "metadata": len(kv), "shards": len(shards), "bytes": out.stat().st_size}


def verify(first: Path, out: Path) -> dict:
    """Every tensor of the merged file has exactly the bytes of its source tensor."""
    merged = read_shard(out)
    by_name = {t.name: t for t in merged.tensors}
    checked = 0
    with out.open("rb") as m:
        for index, path in enumerate(shard_paths(first)):
            shard = read_shard(path)
            with path.open("rb") as s:
                for tensor in shard.tensors:
                    mine = by_name[tensor.name]
                    s.seek(shard.data_start + tensor.offset)
                    m.seek(merged.data_start + mine.offset)
                    a, b = hashlib.sha256(), hashlib.sha256()
                    left = tensor.size
                    while left:
                        n = min(64 * 1024 * 1024, left)
                        a.update(s.read(n))
                        b.update(m.read(n))
                        left -= n
                    if a.digest() != b.digest():
                        raise ValueError(f"tensor {tensor.name} differs after merging")
                    checked += 1
    return {"tensors_checked": checked, "tensors_in_merged": len(merged.tensors)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("first", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(merge(args.first, args.out))
    if args.verify:
        print(verify(args.first, args.out))


if __name__ == "__main__":
    sys.exit(main())
