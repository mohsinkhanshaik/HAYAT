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

| Build | For | Size | Memory |
| --- | --- | --- | --- |
| **`Qwen4-35B-A3B-abliterated-UD-Q4_K_XL.gguf`** | HAYAT's brain since v1.3.0 | 36.2 GB | about 30 GB and more |
| `Qwen4-35B-A3B-abliterated-GSQ-RCO-IQ3_S.gguf` | The same model in a smaller pack: HAYAT since v1.6.1 on computers with less memory | 28.1 GB | about 23 to 30 GB |

**The weights are unchanged.** The larger model file is the two shards of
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
| `Qwen4-35B-A3B-abliterated-GSQ-RCO-IQ3_S.gguf` | 28.1 GB | `79436589c8df835bcc28cc5a4a9bdefa88bf8d75e584af11cf2b18e76a5e2385` | The smaller pack (see below) |
| `mmproj-F16.gguf` | 0.9 GB | `3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6` | Vision projector (image input), for both |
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

For the smaller pack write `:IQ3_S`. [HAYAT's setup](https://github.com/mohsinkhanshaik/HAYAT) does exactly this, chooses by the
computer's memory, then builds HAYAT on it.

**New settings since 29 December 2026.** The `Modelfile` and `params` have no repetition penalty any more (`repeat_penalty 1.0`) and leave out what is
less than a twentieth as likely as the best choice (`min_p 0.05`). The penalty pushed the model into letters of neighbouring scripts: 5 of 15
Telugu texts had some, with the new settings 1 of 15, and it writes 6 to 8 % faster. Qwen advises 1.0 as well.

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

**HAYAT around it** (29 December 2026): on 98 tasks drawn after the code was frozen, HAYAT 1.6.1 had 94 right and 1.6.0 had 73, with these same weights
([how the brain works, and the exam](https://github.com/mohsinkhanshaik/HAYAT/blob/main/docs/how-the-brain-works.md)). Three trained versions of the model were tried on the way and not taken: none was
better ([how](https://github.com/mohsinkhanshaik/HAYAT/blob/main/docs/training.md)).

**What the smaller pack costs.** It is ISTA-DASLab's GSQ-RCO at 3 bits, edited by SC117. Its experts take 16.6 GB of memory instead of 24.7, and it writes about 44 tokens a
second instead of 37. Its makers measured about 0.7 % more perplexity and call it a research release, not a replacement for general-purpose or multilingual serving. In HAYAT's English
exam it was as right as the larger one (74 of 81 tasks against 72). In Arabic, Urdu and Telugu it fell into English or Latin letters more often: 86 of 1,118 Arabic words, the
larger one none of 459. If you have the memory, take the larger one.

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

The instructions in the `Modelfile` were written for one person's own assistant and address that person by name. Edit
the `SYSTEM` block to make it your own.

## Newer upstream weights

On 7 December 2026 Qwen updated Qwen4-35B-A3B's multi-token-prediction weights, and SC117 synced them into its files
(revision `4f7ba3b90aeb175c9594c3e3e21c76ee3b4bec3f`). This package keeps the weights of 5 December that HAYAT runs
and was measured with. The multi-token-prediction head only drafts tokens for the main model to check, so the update
can change speed, not answers.

## Licence

Apache-2.0, inherited from Qwen4-35B-A3B (Qwen), Unsloth's and ISTA-DASLab's quantisations and SC117's abliteration; `LICENSE` is the
file published with Qwen4-35B-A3B. The one change made here: the shards of each build were joined into one file (the smaller one is
[SC117/Qwen4-35B-A3B-abliterated-GSQ-RCO-GGUF](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-GSQ-RCO-GGUF), revision `6e9fe5b0`); no weight was
changed. HAYAT's `Modelfile` is also offered under Apache-2.0.
