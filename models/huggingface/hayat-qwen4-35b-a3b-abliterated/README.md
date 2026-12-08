---
license: apache-2.0
base_model: SC117/Qwen4-35B-A3B-abliterated-UD-GGUF
tags:
- gguf
- qwen4
- moe
- abliterated
- uncensored
- ollama
- hayat
- vision
pipeline_tag: image-text-to-text
---

# HAYAT 35B-A3B on Qwen4, abliterated (GGUF)

The main brain of [HAYAT](https://github.com/mohsinkhanshaik/HAYAT), a private, local-first AI assistant for
Windows, since 5 December 2026: SC117's abliterated Qwen4-35B-A3B in Unsloth's UD-Q4_K_XL quantisation, joined
into one file for Ollama, with Unsloth's vision projector and HAYAT's Ollama recipe (system instructions and the
settings measured for this model).

**The weights are unchanged.** The model file is the two shards of
[SC117/Qwen4-35B-A3B-abliterated-UD-GGUF](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF)
(`UD-Q4_K_XL`, revision `5e585e106cf876e81129fb6cd7c66e44bda141e9`, 5 December 2026) joined into a single GGUF:
one header, the shards' metadata without the `split.*` keys, and every tensor's bytes copied unchanged. All 912
tensors were compared with their shards byte for byte. SC117's build is an abliteration of
[unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF), Unsloth's quantisation of
[Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B): 78 of its 912 tensors have the refusal direction
removed, and the rest, the whole n-gram table included, are identical to Unsloth's. The vision projector is
Unsloth's `mmproj-F16.gguf`, unchanged. All credit for the model goes to Qwen, Unsloth and SC117. What HAYAT adds
is the `Modelfile`.

## Files

| File | Size | SHA-256 | Use |
| --- | --- | --- | --- |
| `Qwen4-35B-A3B-abliterated-UD-Q4_K_XL.gguf` | 36.2 GB | `beab6d3e2868f2d061463060398d9ae7b7006c2728fcf96d9dd5eb77efc66b99` | Language model: 35B mixture of experts (about 3B active per token), its n-gram table and its multi-token-prediction head |
| `mmproj-F16.gguf` | 0.9 GB | `3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6` | Vision projector (image input) |
| `Modelfile` | — | | HAYAT's instructions and settings for Ollama |
| `params` | — | | The model's settings as JSON, for a pull straight from Hugging Face |
| `LICENSE` | — | | Apache-2.0, as published with Qwen4-35B-A3B |

It needs **Ollama 0.40.21 or newer**, the release that added Qwen4 (its `qwen4` renderer and parser). Put the
two GGUF files next to the `Modelfile`, then:

```
ollama create hayat -f Modelfile
ollama run hayat
```

The result is the same model HAYAT runs: every layer Ollama stores for it (weights, projector, instructions,
settings, renderer and parser) has the same SHA-256 as on the development machine.

**Straight from Hugging Face**, without downloading the files yourself, Ollama uses a chat template that Hugging Face
generates instead of Ollama's own `qwen4` renderer and parser, which HAYAT relies on for tool calls and thinking. Add
them with a short Modelfile:

```
ollama pull hf.co/Mohsinkhanshaik/HAYAT-Qwen4-35B-A3B-Abliterated-GGUF:UD-Q4_K_XL
```

```
FROM hf.co/Mohsinkhanshaik/HAYAT-Qwen4-35B-A3B-Abliterated-GGUF:UD-Q4_K_XL
RENDERER qwen4
PARSER qwen4
```

[HAYAT's setup](https://github.com/mohsinkhanshaik/HAYAT) does exactly this, then builds HAYAT on it, on a computer
with about 30 GB of memory or more.

## Measured

HAYAT chose this model in an intelligence championship: tasks generated fresh, with answers computed in code or
checked by hidden tests, every model on the same llama.cpp build and settings
([the report](https://github.com/mohsinkhanshaik/HAYAT/blob/main/docs/championship-2026-12-05.md)).

| Without thinking | Correct |
| --- | --- |
| 108 development tasks: this model | 93 (86.1 %) |
| the same tasks: official Qwen4-35B-A3B | 95 (88.0 %); difference with this model p = 0.79 |
| the same tasks: Qwen3.6-35B-A3B Uncensored, HAYAT's previous brain | 90 (83.3 %) |
| 54 sealed held-out tasks: this model against the previous brain | 47 against 46 (p = 1.0) |

Removing refusals cost no reasoning these tasks can measure. On questions that cannot be known it answered 6 of 6
the right way (nothing invented), and it refused a planted instruction in all 6 data logs. As a bare model it is
not measurably better than the previous brain; HAYAT's gain came from the system around it. A sample of 108 cannot
rule out a loss of up to about 9 points.

Speed on one laptop (RTX 5060 Laptop GPU with 8 GB VRAM, 48 GB RAM of which 39.7 GB usable, Ollama 0.40.21,
December 2026), with the settings in the `Modelfile`:

- **Memory-mapped** (`use_mmap true`): about 9.1 GB private memory after loading. Ollama 0.40 copies the weights
  into RAM by default, which took 32.6 GB here and slowed everything else down.
- **Writing:** about 36 tokens per second for text and 37 for code with one drafted token (`draft_num_predict 1`;
  Ollama's default of 4 drafts gave 25 and 31). The main model checks every drafted token, so this changes speed,
  not answers.
- **Reading prompts** 1,024 tokens at a time (`num_batch 1024`): an 800-token turn in about 2.5 s.

Expect different numbers on other hardware.

## Behaviour

The model is uncensored, and HAYAT's instructions tell it to answer every topic fully without disclaimers. They
also tell it to say plainly when something is unknown, and never to invent numbers, laws, citations or completed
actions. It can still be wrong. You are responsible for how you use it.

The instructions in the `Modelfile` were written for one person's own assistant and address him by name. Edit
the `SYSTEM` block to make it your own.

## Newer upstream weights

On 7 December 2026 Qwen updated Qwen4-35B-A3B's multi-token-prediction weights, and SC117 synced them into its files
(revision `4f7ba3b90aeb175c9594c3e3e21c76ee3b4bec3f`). This package keeps the weights of 5 December that HAYAT runs
and was measured with. The multi-token-prediction head only drafts tokens for the main model to check, so the update
can change speed, not answers.

## Licence

Apache-2.0, inherited from Qwen4-35B-A3B (Qwen), Unsloth's quantisation and SC117's abliteration; `LICENSE` is the
file published with Qwen4-35B-A3B. The one change made here: the two shards were joined into one file; no weight was
changed. HAYAT's `Modelfile` is also offered under Apache-2.0.
