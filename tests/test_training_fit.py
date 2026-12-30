"""Fine-tuning fit from a model's GGUF header, and owner verdicts reaching the training pipeline."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from app.training import fit

U32, F32, STR, ARR, U64 = 4, 6, 8, 9, 10
FORMATS = {U32: "<I", F32: "<f", U64: "<Q"}


def write_gguf(path: Path, meta: dict, tensors: list[tuple[str, tuple[int, ...], int]]) -> Path:
    def text(handle, value: str) -> None:
        data = value.encode()
        handle.write(struct.pack("<Q", len(data)) + data)

    with open(path, "wb") as handle:
        handle.write(b"GGUF" + struct.pack("<I", 3) + struct.pack("<QQ", len(tensors), len(meta)))
        for key, (kind, value) in meta.items():
            text(handle, key)
            handle.write(struct.pack("<I", kind))
            if kind == STR:
                text(handle, value)
            elif kind == ARR:
                element, items = value
                handle.write(struct.pack("<IQ", element, len(items)))
                for item in items:
                    text(handle, item) if element == STR else handle.write(struct.pack(FORMATS[element], item))
            else:
                handle.write(struct.pack(FORMATS[kind], value))
        for offset, (name, dims, kind) in enumerate(tensors):
            text(handle, name)
            handle.write(struct.pack("<I", len(dims)) + struct.pack(f"<{len(dims)}Q", *dims) + struct.pack("<IQ", kind, offset * 64))
        handle.write(b"\0" * 64)                     # where tensor data would start; never read
    return path


def moe_model(tmp_path: Path) -> Path:
    meta = {"general.architecture": (STR, "toymoe"), "general.name": (STR, "Toy MoE"), "general.size_label": (STR, "1B-A0.2B"),
            "toymoe.block_count": (U32, 2), "toymoe.embedding_length": (U32, 64), "toymoe.expert_count": (U32, 8),
            "toymoe.expert_used_count": (U32, 2), "toymoe.expert_feed_forward_length": (U32, 32),
            "toymoe.context_length": (U32, 4096), "toymoe.rope.freq_base": (F32, 10000.0),
            "tokenizer.ggml.tokens": (ARR, (STR, ["<s>", "a", "b", "hello world"])),
            "tokenizer.ggml.scores": (ARR, (F32, [0.0, 0.1, 0.2, 0.3]))}
    tensors = [("token_embd.weight", (64, 4), 0), ("blk.0.attn_q.weight", (64, 64), 12),
               ("blk.0.ffn_gate_exps.weight", (64, 32, 8), 12), ("blk.1.ffn_down_exps.weight", (32, 64, 8), 12),
               ("output_norm.weight", (64,), 0)]
    return write_gguf(tmp_path / "toy.gguf", meta, tensors)


def test_the_header_gives_the_shape_and_counts_every_weight_without_reading_them(tmp_path):
    shape = fit.read_gguf(moe_model(tmp_path))
    assert (shape.architecture, shape.name, shape.size_label) == ("toymoe", "Toy MoE", "1B-A0.2B")
    assert (shape.blocks, shape.hidden, shape.feed_forward, shape.context) == (2, 64, 32, 4096)
    assert (shape.experts, shape.experts_used, shape.vocabulary) == (8, 2, 4)
    experts = 64 * 32 * 8 * 2
    assert shape.parameters == 64 * 4 + 64 * 64 + experts + 64
    assert shape.expert_parameters == experts
    assert shape.active_parameters == shape.parameters - experts + experts // 4      # 2 of 8 experts per token
    assert shape.quantisation == "Q4_K"


def test_files_that_are_not_gguf_are_refused(tmp_path):
    other = tmp_path / "weights.bin"
    other.write_bytes(b"PK\x03\x04 not a model")
    with pytest.raises(ValueError, match="not a GGUF"):
        fit.read_gguf(other)


def test_an_ollama_name_leads_to_its_model_file(tmp_path):
    blob = tmp_path / "blobs" / "sha256-abc"
    blob.parent.mkdir()
    blob.write_bytes(b"GGUF")
    manifest = tmp_path / "manifests" / "registry.ollama.ai" / "library" / "hayat" / "latest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.projector", "digest": "sha256:x"},
                                               {"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:abc"}]}),
                        encoding="utf-8")
    assert fit.ollama_model_file("hayat:latest", tmp_path) == blob
    assert fit.ollama_model_file("hayat", tmp_path) == blob
    assert fit.ollama_model_file("missing:latest", tmp_path) is None


def brain_like(parameters=34_660_610_688, experts=32_212_254_720) -> fit.ModelShape:
    """The owner's brain as its header reads (Qwen3.6-35B-A3B, measured 2026-11-15)."""
    return fit.ModelShape("brain", architecture="qwen35moe", blocks=40, hidden=2048, feed_forward=512,
                          vocabulary=248320, experts=256, experts_used=8, parameters=parameters,
                          expert_parameters=experts)


def test_the_brain_cannot_be_fine_tuned_on_an_8_gib_gpu_by_any_method():
    hardware = {"vram_total_gib": 7.96, "vram_free_gib": 7.71, "ram_total_gib": 39.7, "ram_free_gib": 25.0}
    plan = fit.plan(brain_like(), hardware)
    need = {row["method"]: row["total_gib"] for row in plan["methods"]}
    assert need["QLORA"] < need["LORA"] < need["SFT"]
    assert need["QLORA+DPO"] > need["QLORA"] and need["LORA+DPO"] > need["LORA"]
    assert 17 < need["QLORA"] < 25                       # 4-bit weights of all 34.7B parameters alone are ~17 GiB
    assert plan["feasible_methods"] == [] and "Not trainable on this computer" in plan["verdict"]
    assert plan["model"]["active_parameters"] < 4e9       # only ~3.5B work per token, but all must be in memory
    assert 60 < plan["hf_checkpoint_gib"] < 70
    assert 4 <= plan["largest_qlora_model_billions"] <= 12


def test_a_small_model_fits_and_more_memory_never_shrinks_what_fits():
    small = fit.ModelShape("small", blocks=28, hidden=1536, feed_forward=8960, vocabulary=151936, parameters=1_500_000_000)
    plan = fit.plan(small, {"vram_total_gib": 7.96, "vram_free_gib": 7.7})
    assert {"QLORA", "LORA", "QLORA+DPO"} <= set(plan["feasible_methods"]) and "SFT" not in plan["feasible_methods"]
    sizes = [fit.largest_qlora_model(gib) for gib in (6, 8, 12, 24)]
    assert sizes == sorted(sizes) and sizes[-1] > sizes[0]


def test_the_pipeline_estimate_reports_the_fit_of_the_configured_model(tmp_path):
    from app.training.pipeline import TrainingDataPipeline

    blob = moe_model(tmp_path)
    (tmp_path / "blobs").mkdir()
    blob.rename(tmp_path / "blobs" / "sha256-toy")
    manifest = tmp_path / "manifests" / "registry.ollama.ai" / "library" / "toy" / "latest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:toy"}]}),
                        encoding="utf-8")
    pipeline = TrainingDataPipeline.__new__(TrainingDataPipeline)
    pipeline.config = {"fit_model": "toy:latest", "ollama_models_root": str(tmp_path)}
    report = pipeline.base_model_fit()
    assert report["model_name"] == "toy:latest" and report["model"]["architecture"] == "toymoe"
    assert report["methods"] and "verdict" in report
    pipeline.config = {"fit_model": "absent:latest", "ollama_models_root": str(tmp_path)}
    assert pipeline.base_model_fit() is None


class Training:
    def __init__(self, collect=True):
        self.automatic_collection = self.private_data_enabled = collect
        self.calls = []

    def add(self, category, sample, provenance=None, verified=False):
        self.calls.append(("add", category, sample, provenance, verified))

    def ingest(self, category, sample, provenance=None):
        self.calls.append(("ingest", category, sample, provenance))


def test_a_wrong_reply_with_his_answer_becomes_a_verified_preference_pair():
    from app.owner_feedback import offer_to_training

    training = Training()
    assert offer_to_training(training, 7, -1, "capital of Australia?", "Sydney.", "Canberra.") == "preference"
    kind, category, sample, provenance, verified = training.calls[0]
    assert (kind, category, verified) == ("add", "preference", True)
    assert sample["bad_response"] == "Sydney." and sample["good_response"] == "Canberra."
    assert provenance == {"source": "owner_verdict", "feedback_id": 7}


def test_a_helpful_reply_is_only_a_candidate_and_only_while_collection_is_on():
    from app.owner_feedback import offer_to_training

    training = Training()
    assert offer_to_training(training, 8, 1, "how do magnets work?", "Moving charges...") == "candidate"
    assert training.calls[0][:2] == ("ingest", "conversation")
    assert training.calls[0][3]["source"] == "owner_verdict_helpful"
    off = Training(collect=False)
    assert offer_to_training(off, 9, 1, "q", "a") is None and off.calls == []


def test_nothing_is_filed_without_something_to_learn_from():
    from app.owner_feedback import offer_to_training

    training = Training()
    assert offer_to_training(training, 1, -1, "q", "a reply") is None             # wrong, but no right answer given
    assert offer_to_training(training, 2, -1, "q", "same", "same") is None        # the "answer" is the reply itself
    assert offer_to_training(training, 3, 1, "", "a reply") is None               # no request on record
    assert offer_to_training(None, 4, 1, "q", "a") is None
    assert training.calls == []

    class Broken(Training):
        def add(self, *args, **kwargs):
            raise RuntimeError("registry locked")

    assert offer_to_training(Broken(), 5, -1, "q", "bad", "good") is None         # never breaks the chat


def test_an_add_on_on_the_packed_file_fits_where_the_whole_model_does_not():
    """Tried on this laptop on 28 December 2026: 5 GB of the card, about 15 GB of memory, 5 seconds a step (docs/training.md)."""
    brain = brain_like()
    brain.file_bytes = int(28.1e9)
    here = {"vram_total_gib": 7.96, "vram_free_gib": 7.71, "ram_total_gib": 39.7, "ram_free_gib": 25.0}
    plan = fit.plan(brain, here)
    assert plan["packed"]["fits"] and 3 < plan["packed"]["card_gib"] < 7 and plan["feasible_methods"] == []
    assert "Too big for this GPU as a whole" in plan["verdict"] and "small add-on" in plan["verdict"] and "Not trainable" not in plan["verdict"]
    for smaller in ({**here, "vram_total_gib": 4.0}, {**here, "ram_total_gib": 15.0}):
        plan = fit.plan(brain, smaller)
        assert not plan["packed"]["fits"] and "Not trainable on this computer" in plan["verdict"]
