"""scripts/gguf_merge.py joins a split GGUF into one file with the same tensors, byte for byte, and no split keys."""
from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("gguf_merge", Path(__file__).resolve().parents[1] / "scripts" / "gguf_merge.py")
gguf_merge = importlib.util.module_from_spec(SPEC)
sys.modules["gguf_merge"] = gguf_merge          # dataclasses look their module up while the class is built
SPEC.loader.exec_module(gguf_merge)


def _string(text: str) -> bytes:
    raw = text.encode()
    return struct.pack("<Q", len(raw)) + raw


def _kv_string(key: str, value: str) -> bytes:
    return _string(key) + struct.pack("<I", 8) + _string(value)


def _kv_u32(key: str, value: int) -> bytes:
    return _string(key) + struct.pack("<I", 4) + struct.pack("<I", value)


def _kv_u16(key: str, value: int) -> bytes:
    return _string(key) + struct.pack("<I", 2) + struct.pack("<H", value)


def _kv_strings(key: str, values: list[str]) -> bytes:
    return _string(key) + struct.pack("<IIQ", 9, 8, len(values)) + b"".join(_string(v) for v in values)


def _write(path: Path, kvs: list[bytes], tensors: list[tuple[str, bytes]], alignment: int = 32) -> None:
    infos, offset, blobs = [], 0, []
    for name, data in tensors:
        infos.append(_string(name) + struct.pack("<I", 1) + struct.pack("<Q", len(data)) + struct.pack("<I", 0)
                     + struct.pack("<Q", offset))
        blobs.append((offset, data))
        offset += (len(data) + alignment - 1) // alignment * alignment
    body = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kvs)) + b"".join(kvs) + b"".join(infos)
    body += b"\0" * ((-len(body)) % alignment)
    data_start = len(body)
    out = bytearray(body)
    for offset, data in blobs:
        out += b"\0" * (data_start + offset - len(out))
        out += data
    path.write_bytes(bytes(out))


@pytest.fixture
def split_model(tmp_path):
    first = tmp_path / "toy-00001-of-00002.gguf"
    second = tmp_path / "toy-00002-of-00002.gguf"
    _write(first, [_kv_string("general.architecture", "toy"), _kv_u32("general.alignment", 32),
                   _kv_strings("tokenizer.ggml.tokens", ["a", "bb", "ccc"]), _kv_u16("split.no", 0),
                   _kv_u16("split.count", 2)],
           [("tok_embd.weight", bytes(range(37))), ("blk.0.attn.weight", b"\x07" * 64)])
    _write(second, [_kv_u16("split.no", 1), _kv_u16("split.count", 2)],
           [("per_layer_token_embd.weight", b"\xab" * 100)])
    return first, tmp_path / "toy-merged.gguf"


def test_merging_keeps_every_tensor_byte_for_byte_and_drops_split_keys(split_model):
    first, out = split_model
    result = gguf_merge.merge(first, out, progress=None)
    assert result == {"tensors": 3, "metadata": 3, "shards": 2, "bytes": out.stat().st_size}
    merged = gguf_merge.read_shard(out)
    assert [key for key, _ in merged.kv_raw] == ["general.architecture", "general.alignment", "tokenizer.ggml.tokens"]
    assert {t.name for t in merged.tensors} == {"tok_embd.weight", "blk.0.attn.weight", "per_layer_token_embd.weight"}
    assert all(t.offset % 32 == 0 for t in merged.tensors)
    assert gguf_merge.verify(first, out) == {"tensors_checked": 3, "tensors_in_merged": 3}
    data = out.read_bytes()
    table = {t.name: t for t in merged.tensors}
    start = merged.data_start
    assert data[start + table["tok_embd.weight"].offset:][:37] == bytes(range(37))
    assert data[start + table["per_layer_token_embd.weight"].offset:][:100] == b"\xab" * 100


def test_shard_names_are_found_from_the_first(tmp_path):
    names = [p.name for p in gguf_merge.shard_paths(tmp_path / "m-00001-of-00003.gguf")]
    assert names == ["m-00001-of-00003.gguf", "m-00002-of-00003.gguf", "m-00003-of-00003.gguf"]
    assert gguf_merge.shard_paths(tmp_path / "single.gguf") == [tmp_path / "single.gguf"]


def test_a_file_that_is_not_gguf_is_refused(tmp_path):
    bad = tmp_path / "x-00001-of-00001.gguf"
    bad.write_bytes(b"NOPE" + b"\0" * 40)
    with pytest.raises(ValueError):
        gguf_merge.read_shard(bad)
