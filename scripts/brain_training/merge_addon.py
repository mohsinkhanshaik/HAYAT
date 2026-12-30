"""A trained add-on worked into the brain's file: the model server (Ollama 0.40) takes no add-ons any more.

    python -X utf8 merge_addon.py <brain.gguf> <add-on.gguf, by addon_to_gguf.py> <out.gguf> [strength=1.0] [as=Q8_0] [check]

Only the tensors the add-on touches are written anew, all other bytes and the whole description of the model stay as they are. A touched tensor is stored with 8 bits a weight (Q8_0)
afterwards, as it may be already: with fewer the packing would swallow so small a change. Its packed numbers move by one where the change asks for it (``nudged``). ``check`` writes nothing and says how large the changes are and how much of them is in the packed numbers.
"""
import struct
import sys
import time
from pathlib import Path

import numpy as np

PIECE = 64 << 20
#: How much of the change has to be in the packed numbers of every tensor: 1 is all of it.
THERE = (0.9, 1.1)


def nudged(data: np.ndarray, change: np.ndarray, chance: np.random.Generator) -> np.ndarray:
    """A tensor packed with 8 bits, its change worked into the packed numbers themselves; the scales stay.

    What a training changes is about a thirtieth of a step between two such numbers. Rounded to the nearest, every number fell back to where it had been: 3.5 % of the change was left,
    and a brain that had learned (0.4195 to 0.3181) was the old one again once it was packed (0.4070). So a number takes the whole step with the probability of its share. On average the
    change is there, and the noise is less than the packing had made in the first place."""
    blocks = np.ascontiguousarray(data).reshape(-1, 34)                             # 32 numbers of 8 bits behind the scale they share
    scale = np.frombuffer(blocks[:, :2].tobytes(), "<f2").astype(np.float32)[:, None]
    numbers = blocks[:, 2:].view(np.int8).astype(np.float32)
    wanted = np.divide(change.reshape(-1, 32), scale, out=np.zeros_like(numbers), where=scale != 0)
    made = blocks.copy()
    made[:, 2:] = np.clip(numbers + np.floor(wanted + chance.random(numbers.shape, dtype=np.float32)), -127, 127).astype(np.int8).view(np.uint8)
    return made.reshape(data.shape)


def main() -> int:
    import gguf
    from gguf.constants import GGMLQuantizationType
    from gguf.quants import dequantize, quantize

    base, addon, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    strength = float(next((item.split("=", 1)[1] for item in sys.argv[4:] if item.startswith("strength=")), "1"))
    kind_new = GGMLQuantizationType[next((item.split("=", 1)[1] for item in sys.argv[4:] if item.startswith("as=")), "Q8_0")]          # F16 to prove the arithmetic: twice as large
    began = time.time()
    brain, extra = gguf.GGUFReader(str(base)), gguf.GGUFReader(str(addon))
    alpha = float(extra.fields["adapter.lora.alpha"].contents())
    parts: dict[str, dict[str, np.ndarray]] = {}
    for tensor in extra.tensors:
        name, _, half = tensor.name.rpartition(".lora_")
        parts.setdefault(name, {})[half] = np.asarray(tensor.data, dtype=np.float32)
    names = {tensor.name for tensor in brain.tensors}
    assert parts and set(parts) <= names, sorted(set(parts) - names)[:5]
    align = int(brain.fields["general.alignment"].contents()) if "general.alignment" in brain.fields else 32
    changed: dict[str, np.ndarray] = {}
    sizes, types, moved, before = [], [], [], 0
    chance = np.random.default_rng(1)                                               # the same file every time
    for tensor in brain.tensors:
        if tensor.name not in parts:
            sizes.append(int(tensor.n_bytes))
            types.append(int(tensor.tensor_type))
            continue
        a, b = parts[tensor.name]["a"], parts[tensor.name]["b"]
        weights = dequantize(tensor.data, tensor.tensor_type).astype(np.float32)
        change = (b @ a) * (alpha / a.shape[0]) * strength
        assert weights.shape == change.shape, (tensor.name, weights.shape, change.shape)
        wide = tensor.tensor_type in (GGMLQuantizationType.BF16, GGMLQuantizationType.F16, GGMLQuantizationType.F32)
        kind = GGMLQuantizationType.F16 if wide else kind_new                       # what stood there with 16 bits keeps them
        if kind == GGMLQuantizationType.Q8_0:
            packed = nudged(tensor.data if tensor.tensor_type == kind else quantize(weights, kind), change, chance)
        else:
            packed = quantize(weights + change, kind)
        difference = dequantize(packed, kind) - weights
        there = float((difference * change).sum() / max(1e-12, float((change * change).sum())))
        assert THERE[0] < there < THERE[1], f"{tensor.name}: {there:.2f} of its change is in the packed numbers"
        moved.append((float(np.linalg.norm(change) / np.linalg.norm(weights)), float(np.linalg.norm(difference - change) / np.linalg.norm(weights)), there))
        changed[tensor.name] = packed
        before += int(tensor.n_bytes)
        sizes.append(int(packed.nbytes))
        types.append(int(kind))
    print(f"{len(changed)} of {len(names)} tensors change, by {100 * np.mean([one for one, _, _ in moved]):.3f} % on average (at most {100 * max(one for one, _, _ in moved):.3f} %); "
          f"{np.mean([there for _, _, there in moved]):.3f} of the change is there (at least {min(there for _, _, there in moved):.3f}), beside {100 * np.mean([noise for _, noise, _ in moved]):.2f} % of rounding; they grow from {before / 1e6:.0f} to {sum(one.nbytes for one in changed.values()) / 1e6:.0f} MB; {time.time() - began:.0f} s", flush=True)
    if "check" in sys.argv[4:]:
        return 0
    with base.open("rb") as source, out.open("wb") as target:
        head = int(brain.tensors[0].field.offset)                                   # everything before the list of tensors: magic, counts and the model's description
        target.write(source.read(head))
        place, places = 0, []
        for size in sizes:
            places.append(place)
            place += size + (-size) % align
        for tensor, kind, start in zip(brain.tensors, types, places):
            name = tensor.name.encode()
            shape = [int(one) for one in tensor.shape]
            target.write(struct.pack("<Q", len(name)) + name + struct.pack("<I", len(shape)) + struct.pack(f"<{len(shape)}Q", *shape) + struct.pack("<IQ", kind, start))
        target.write(b"\0" * (-target.tell() % align))
        first = target.tell()
        for tensor, size, start in zip(brain.tensors, sizes, places):
            assert target.tell() == first + start, tensor.name
            if tensor.name in changed:
                target.write(changed[tensor.name].tobytes())
            else:
                source.seek(int(tensor.data_offset))
                left = size
                while left:
                    piece = source.read(min(PIECE, left))
                    assert piece
                    target.write(piece)
                    left -= len(piece)
            target.write(b"\0" * (-size % align))
    made = gguf.GGUFReader(str(out))
    assert [tensor.name for tensor in made.tensors] == [tensor.name for tensor in brain.tensors]
    for old, new in list(zip(brain.tensors, made.tensors))[::97]:                   # a sample of the tensors, byte for byte
        if old.name not in changed:
            assert old.tensor_type == new.tensor_type and np.array_equal(old.data, new.data), old.name
    print(f"written: {out.stat().st_size / 1e9:.2f} GB in {time.time() - began:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
