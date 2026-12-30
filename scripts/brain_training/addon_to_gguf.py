"""A trained add-on (LoRA, as Unsloth saves it) in the form the model server reads, without llama.cpp's sources or a compiler.

    python -X utf8 addon_to_gguf.py <folder with adapter_model.safetensors> <first file of the brain> <out.gguf>

The brain's file orders two things differently from the model that was trained (transformers/integrations/gguf/gguf_conversion_mapping.py, ``_qwen35``):

* the value heads of the linear attention stand tiled in the file and grouped in the model: the rows of ``in_proj_qkv`` (its value part) and ``in_proj_z``, and the
  columns of ``out_proj``;
* ``in_proj_qkv`` and ``in_proj_z`` are one tensor there, ``attn_qkv_gate``. Two add-ons of rank 16 become one of rank 32. The server multiplies by alpha / rank,
  so its second half is made larger by as much as the rank grew.

Every shape is compared with the brain's own tensors before anything is written.
"""
import json
import sys
from pathlib import Path

import gguf
import numpy as np
from safetensors.numpy import load_file

PLAIN = {"self_attn.q_proj": "attn_q", "self_attn.k_proj": "attn_k", "self_attn.v_proj": "attn_v", "self_attn.o_proj": "attn_output"}


def main() -> int:
    source, base, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    config = json.loads((source / "adapter_config.json").read_text(encoding="utf-8"))
    rank, alpha = int(config["r"]), float(config["lora_alpha"])
    reader = gguf.GGUFReader(base)
    arch = bytes(reader.fields["general.architecture"].parts[-1]).decode()
    shapes = {tensor.name: tuple(int(one) for one in tensor.shape) for tensor in reader.tensors}          # (inputs, outputs)
    pairs: dict[int, dict[str, dict[str, np.ndarray]]] = {}
    for name, value in load_file(source / "adapter_model.safetensors").items():
        parts = name.split(".layers.")[1].split(".")
        pairs.setdefault(int(parts[0]), {}).setdefault(".".join(parts[1:3]), {})[parts[3]] = value.astype(np.float32)
    done: list[tuple[str, np.ndarray, np.ndarray]] = []
    for layer, modules in sorted(pairs.items()):
        for module, target in PLAIN.items():
            if module in modules:
                done.append((f"blk.{layer}.{target}.weight", modules[module]["lora_A"], modules[module]["lora_B"]))
        if "linear_attn.in_proj_qkv" in modules:
            qkv, gate, last = (modules[f"linear_attn.{one}"] for one in ("in_proj_qkv", "in_proj_z", "out_proj"))
            values = gate["lora_B"].shape[0]                                                    # one row per value element
            key_heads, per_key, width = heads(reader, arch, values)
            tiled = np.arange(values).reshape(key_heads, per_key, width).transpose(1, 0, 2).reshape(-1)          # the file's row -> the model's row
            fixed = qkv["lora_B"].shape[0] - values                                             # queries and keys stay where they are
            upper = np.concatenate([qkv["lora_B"][:fixed], qkv["lora_B"][fixed:][tiled]])
            lower = gate["lora_B"][tiled]
            grown = 2.0                                                                         # alpha / (2 * rank) on the server
            b = np.block([[upper * grown, np.zeros((upper.shape[0], rank), np.float32)], [np.zeros((lower.shape[0], rank), np.float32), lower * grown]])
            done.append((f"blk.{layer}.attn_qkv_gate.weight", np.concatenate([qkv["lora_A"], gate["lora_A"]]), b.astype(np.float32)))
            done.append((f"blk.{layer}.ssm_out.weight", last["lora_A"][:, tiled], last["lora_B"]))
    writer = gguf.GGUFWriter(out, arch)
    writer.add_type("adapter")
    writer.add_string("adapter.type", "lora")
    writer.add_float32("adapter.lora.alpha", alpha)
    for name, a, b in done:
        inputs, outputs = shapes[name][:2]
        assert a.shape[1] == inputs and b.shape[0] == outputs and a.shape[0] == b.shape[1], (name, a.shape, b.shape, shapes[name])
        writer.add_tensor(name + ".lora_a", a.astype(np.float16))
        writer.add_tensor(name + ".lora_b", b.astype(np.float16))
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()
    print(f"{arch}: {len(done)} parts of {len(pairs)} layers, rank {rank}, alpha {alpha:g}; {Path(out).stat().st_size / 1e6:.0f} MB in {out}")
    return 0


def heads(reader, arch: str, values: int) -> tuple[int, int, int]:
    """(key heads, value heads per key head, width of a value head) of the linear attention. ``ssm_dt.bias`` has one number per value head, and queries and keys
    are as wide together as the values."""
    for name in reader.fields:
        if "linear" in name or "ssm" in name:
            print("  ", name, reader.fields[name].contents(), flush=True)
    count = next(int(tensor.shape[0]) for tensor in reader.tensors if tensor.name.endswith("ssm_dt.bias"))
    width = values // count
    keys = next(int(tensor.shape[1]) for tensor in reader.tensors if tensor.name.endswith("attn_qkv_gate.weight")) - 2 * values          # queries + keys
    norm = next(int(tensor.shape[0]) for tensor in reader.tensors if tensor.name.endswith("ssm_norm.weight"))
    assert norm == width, (norm, width)
    key_heads = keys // 2 // width
    return key_heads, count // key_heads, width


if __name__ == "__main__":
    raise SystemExit(main())
