"""Can this computer fine-tune a model? Answered from the model's own file and the memory that is free now.

The training gate lists "trainable base model" and "hardware estimate", but the estimate used to report only the
GPU's name and free memory, never whether a given model fits. This module reads a model's architecture from its
GGUF header (no weights are loaded: the reader stops before the tensor data), counts its parameters (for a
mixture-of-experts model, all of them and the share active per token), and works out the memory each fine-tuning
method needs:

* full fine-tuning (SFT of every weight): bf16 weights and gradients, fp32 master weights and two Adam moments;
* LoRA: the base frozen in bf16, small trainable adapters;
* QLoRA: the base frozen in 4-bit NF4 (double-quantised), the same adapters;
* preference optimisation (DPO) on top of LoRA/QLoRA: a chosen and a rejected answer per step (about twice the
  activations), the reference model being the base with the adapter switched off (no second copy).

Activations assume gradient checkpointing, batch 1, and full-vocabulary logits (bf16 and fp32 for the loss), which
is what scripts/train_hayat_adapter.py does. The numbers are estimates to decide feasibility, rounded up on purpose;
every input is reported with them so the reasoning can be checked.

Those methods hold the whole model on the card. Since December 2026 there is another way, for an add-on only: the model stays packed as in its GGUF file and the
layers that do not fit the card are streamed from memory at every step (``packed``; measured on HAYAT's own brain, docs/training.md).
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

GIB = 1024 ** 3
#: Bytes per parameter of the frozen base, by method.
WEIGHT_BYTES = {"SFT": 16.0, "LORA": 2.0, "QLORA": 0.53}
#: Bytes per trainable parameter: bf16 weight and gradient, fp32 master copy, two fp32 Adam moments.
TRAINABLE_BYTES = 16.0
#: CUDA context, allocator slack and library workspaces.
OVERHEAD_GIB = 0.9
ARRAY = 9
_SCALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


@dataclass
class ModelShape:
    """What fine-tuning needs to know about a model, read from its GGUF header."""

    path: str
    architecture: str = ""
    name: str = ""
    size_label: str = ""
    blocks: int = 0
    hidden: int = 0
    feed_forward: int = 0
    vocabulary: int = 0
    context: int = 0
    experts: int = 0
    experts_used: int = 0
    parameters: int = 0                 # every weight
    expert_parameters: int = 0          # weights inside the experts of a mixture-of-experts model
    file_bytes: int = 0
    quantisation: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def active_parameters(self) -> int:
        """Weights used for one token: all but the experts, and the share of experts the router picks."""
        if not self.experts or not self.expert_parameters:
            return self.parameters
        share = self.experts_used / self.experts
        return int(self.parameters - self.expert_parameters + self.expert_parameters * share)

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["active_parameters"] = self.active_parameters
        return out


def _string(handle: BinaryIO) -> str:
    (length,) = struct.unpack("<Q", handle.read(8))
    return handle.read(length).decode("utf-8", "replace")


def _skip_or_read(handle: BinaryIO, kind: int, keep: bool):
    if kind == 8:
        if keep:
            return _string(handle)
        (length,) = struct.unpack("<Q", handle.read(8))
        handle.seek(length, 1)
        return None
    if kind == ARRAY:
        element, count = struct.unpack("<IQ", handle.read(12))
        if element in _SCALAR:
            size = struct.calcsize(_SCALAR[element])
            handle.seek(size * count, 1)
        else:
            for _ in range(count):
                _skip_or_read(handle, element, False)
        return {"array_of": element, "count": count}
    if kind not in _SCALAR:
        raise ValueError(f"Unknown GGUF value type {kind}")
    fmt = _SCALAR[kind]
    (value,) = struct.unpack(fmt, handle.read(struct.calcsize(fmt)))
    return value


#: GGUF tensor types by number (ggml.h); the name of the file's main quantisation is reported, nothing depends on it.
_TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 6: "Q5_0", 7: "Q5_1", 8: "Q8_0", 9: "Q8_1", 10: "Q2_K", 11: "Q3_K",
          12: "Q4_K", 13: "Q5_K", 14: "Q6_K", 15: "Q8_K", 30: "BF16"}


def read_gguf(path: str | Path) -> ModelShape:
    """A model's shape from its GGUF header. Reads metadata and tensor descriptions only, never the weights."""
    path = Path(path)
    shape = ModelShape(str(path), file_bytes=path.stat().st_size)
    with open(path, "rb") as handle:
        if handle.read(4) != b"GGUF":
            raise ValueError(f"{path.name} is not a GGUF file")
        (version,) = struct.unpack("<I", handle.read(4))
        if version < 2:
            raise ValueError(f"GGUF version {version} is too old to read")
        tensors, kv_count = struct.unpack("<QQ", handle.read(16))
        meta: dict[str, Any] = {}
        for _ in range(kv_count):
            key = _string(handle)
            (kind,) = struct.unpack("<I", handle.read(4))
            meta[key] = _skip_or_read(handle, kind, keep=True)
        type_bytes: dict[str, int] = {}
        for _ in range(tensors):
            name = _string(handle)
            (dims,) = struct.unpack("<I", handle.read(4))
            sizes = struct.unpack(f"<{dims}Q", handle.read(8 * dims))
            (kind,) = struct.unpack("<I", handle.read(4))
            handle.seek(8, 1)                                          # data offset
            count = math.prod(sizes)
            shape.parameters += count
            if "_exps" in name:                                        # blk.N.ffn_{gate,up,down}_exps
                shape.expert_parameters += count
            label = _TYPES.get(kind, str(kind))
            type_bytes[label] = type_bytes.get(label, 0) + count
    arch = str(meta.get("general.architecture", ""))
    shape.architecture, shape.name = arch, str(meta.get("general.name", ""))
    shape.size_label = str(meta.get("general.size_label", ""))
    get = lambda key: int(meta.get(f"{arch}.{key}", 0) or 0)  # noqa: E731
    shape.blocks, shape.hidden = get("block_count"), get("embedding_length")
    shape.feed_forward = get("expert_feed_forward_length") or get("feed_forward_length")
    shape.context, shape.experts, shape.experts_used = get("context_length"), get("expert_count"), get("expert_used_count")
    tokens = meta.get("tokenizer.ggml.tokens")
    shape.vocabulary = int(tokens["count"]) if isinstance(tokens, dict) else 0
    shape.quantisation = max(type_bytes, key=type_bytes.get) if type_bytes else ""
    shape.extra = {"gguf_version": version, "tensors": tensors}
    return shape


def ollama_model_file(name: str, root: str | Path) -> Path | None:
    """The GGUF file an Ollama model name points to, from its local manifest; None when it is not installed."""
    model, _, tag = name.partition(":")
    manifest = Path(root) / "manifests" / "registry.ollama.ai" / "library" / model / (tag or "latest")
    try:
        layers = json.loads(manifest.read_text(encoding="utf-8")).get("layers", [])
    except (OSError, ValueError):
        return None
    for layer in layers:
        if layer.get("mediaType") == "application/vnd.ollama.image.model":
            blob = Path(root) / "blobs" / str(layer.get("digest", "")).replace(":", "-")
            return blob if blob.is_file() else None
    return None


def adapter_parameters(shape: ModelShape, rank: int = 16) -> int:
    """LoRA weights for rank `rank` on each block's attention (q, k, v, o) and dense or shared MLP projections."""
    h, f = shape.hidden, shape.feed_forward or 4 * shape.hidden
    per_block = rank * (4 * (h + h)) + rank * (2 * (h + f) + (f + h))
    return int(shape.blocks * per_block)


def requirements(shape: ModelShape, method: str, seq_len: int = 1024, rank: int = 16, preference: bool = False) -> dict:
    """GiB of GPU memory one training step needs, part by part."""
    method = method.upper()
    trainable = shape.parameters if method == "SFT" else adapter_parameters(shape, rank)
    weights = shape.parameters * WEIGHT_BYTES[method] if method != "SFT" else 0.0
    states = trainable * TRAINABLE_BYTES
    h, f, v = shape.hidden, shape.feed_forward or 4 * shape.hidden, shape.vocabulary or 32000
    # checkpointed block inputs, one block recomputed in full, and the logits for the loss
    activations = shape.blocks * seq_len * h * 2 + seq_len * (16 * h + 3 * f) * 2 + seq_len * v * 6
    if preference:
        activations *= 2
    parts = {"frozen_weights": weights / GIB, "trainable_and_optimizer": states / GIB, "activations": activations / GIB,
             "overhead": OVERHEAD_GIB}
    return {"method": method + ("+DPO" if preference else ""), "seq_len": seq_len, "rank": rank,
            "trainable_parameters": trainable, "parts_gib": {k: round(x, 2) for k, x in parts.items()},
            "total_gib": round(sum(parts.values()), 2)}


def machine() -> dict[str, float]:
    """Free and total GPU memory (nvidia-smi) and RAM (psutil) now, in GiB."""
    out = {"vram_total_gib": 0.0, "vram_free_gib": 0.0, "ram_total_gib": 0.0, "ram_free_gib": 0.0, "gpu": ""}
    try:
        line = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=5, check=True).stdout.strip().splitlines()[0]
        name, total, free = (part.strip() for part in line.split(","))
        out.update(gpu=name, vram_total_gib=int(total) / 1024, vram_free_gib=int(free) / 1024)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass
    try:
        import psutil

        memory = psutil.virtual_memory()
        out.update(ram_total_gib=memory.total / GIB, ram_free_gib=memory.available / GIB)
    except Exception:  # noqa: BLE001 - psutil missing or refusing: report zeros, never guess
        out.setdefault("ram_note", "RAM could not be read")
    return {k: (round(x, 2) if isinstance(x, float) else x) for k, x in out.items()}


def largest_qlora_model(free_gib: float, seq_len: int = 1024) -> float:
    """Billions of parameters of the largest dense model whose QLoRA step fits `free_gib` (Qwen-like shape)."""
    best = 0.0
    for billions in [x / 10 for x in range(5, 1000, 5)]:
        hidden = int(1024 * math.sqrt(billions) * 2.2) // 128 * 128 or 1024
        shape = ModelShape("", blocks=max(16, int(24 + billions)), hidden=hidden, feed_forward=int(hidden * 2.7),
                           vocabulary=151936, parameters=int(billions * 1e9))
        if requirements(shape, "QLORA", seq_len)["total_gib"] <= free_gib:
            best = billions
        else:
            break
    return best


def packed(shape: ModelShape, hardware: dict[str, float], seq_len: int = 1024) -> dict[str, Any]:
    """Whether a small add-on can be trained on the packed file itself, layer after layer streamed from memory.

    The card holds two layers, the add-on, the activations and the libraries; the rest waits in memory, or on the drive where that is not enough. On 28 December
    2026 the brain at 3 bits took 5 GB of the card and about 15 GB of memory, and 5 seconds a step of 512 tokens."""
    need = requirements(shape, "QLORA", seq_len)["parts_gib"]
    layers = 2 * shape.file_bytes / max(1, shape.blocks) / GIB
    card = round(layers + need["trainable_and_optimizer"] + need["activations"] + need["overhead"], 2)
    memory = round(min(shape.file_bytes / GIB, 16.0) + 4, 1)
    fits = bool(shape.file_bytes) and card <= .95 * float(hardware.get("vram_total_gib") or 0) and memory <= float(hardware.get("ram_total_gib") or 0)
    return {"method": "add-on on the packed file", "card_gib": card, "memory_gib": memory, "fits": fits}


def plan(shape: ModelShape, hardware: dict[str, float], seq_len: int = 1024) -> dict[str, Any]:
    """Which methods could fine-tune this model here, and why not where they cannot."""
    usable = 0.95 * float(hardware.get("vram_total_gib") or 0)
    free_now = float(hardware.get("vram_free_gib") or 0)
    rows = []
    for method, preference in (("SFT", False), ("LORA", False), ("QLORA", False), ("LORA", True), ("QLORA", True)):
        need = requirements(shape, method, seq_len, preference=preference)
        fits = need["total_gib"] <= usable
        rows.append({**need, "fits_gpu": fits, "fits_gpu_now": need["total_gib"] <= free_now,
                     "short_by_gib": round(max(0.0, need["total_gib"] - usable), 2)})
    feasible = [row["method"] for row in rows if row["fits_gpu"]]
    checkpoint_gib = shape.parameters * 2 / GIB
    streamed = packed(shape, hardware, seq_len)
    if feasible:
        verdict = f"Fits this GPU with: {', '.join(feasible)}."
    else:
        smallest = min(rows, key=lambda row: row["total_gib"])
        verdict = (f"{'Too big for this GPU as a whole' if streamed['fits'] else 'Not trainable on this computer'}: the lightest method ({smallest['method']}) needs "
                   f"{smallest['total_gib']} GiB of GPU memory and the GPU has {hardware.get('vram_total_gib', 0)} GiB. "
                   f"A {shape.parameters / 1e9:.1f}B-parameter model holds all its weights in memory while training, "
                   "even the experts a token does not use.")
        if streamed["fits"]:
            verdict += (f" What does fit is a small add-on trained on the packed file, its layers streamed from memory: about {streamed['card_gib']} GiB of the GPU and "
                        f"{streamed['memory_gib']} GiB of memory (docs/training.md).")
    return {"model": shape.to_dict(), "hardware": hardware, "methods": rows, "feasible_methods": feasible, "packed": streamed,
            "verdict": verdict, "hf_checkpoint_gib": round(checkpoint_gib, 1),
            "largest_qlora_model_billions": largest_qlora_model(usable, seq_len),
            "assumptions": f"batch 1, sequence {seq_len}, LoRA rank 16 on attention and dense MLP, gradient "
                           "checkpointing, full-vocabulary logits; estimates rounded up"}
