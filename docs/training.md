# Verified training-data pipeline

## December 28, evening: the first real training

**What it is for.** HAYAT's replies held a wrong figure most often where nobody had asked for one: "you'd save 6 credits with the day pass", which was the dearer
way. Asked once more to leave such remarks out, the brain halves its answers and keeps what is right. A line in the instructions that asks for the same beforehand made
them only 9 % shorter, and two of 24 malformed. So this habit was trained.

**The examples** are HAYAT's own work on made-up tasks, nothing of the owner's:

1. `tests/test_live_practice.py` lets HAYAT solve tasks of the exam's development split and records what the brain read and wrote. Code grades the answers: 129 of 136 were right.
2. `scripts/brain_training/shorten_answers.py` has each right answer written once more, saying only what was asked, and grades it again: 99 of 105 stayed right, with 56 % of the length.
3. They were read one by one. Out went answers that code had passed although something in them was wrong (a wrong day, a currency nobody had named), drafts that were followed by a
   corrected reply, and conversations of a helper team that one task had set off by mistake. In came short replies to somebody who only tells something ("the dentist moved to
   11:30"), chosen from 24.
4. For each kind of task the longest quarter of the ways to a right answer was left out, so that the shorter ways are learned, and 21 programs that the brain had written to work a
   puzzle out, all with the right result, went in as they were. In all 173 recorded tasks: three left out after reading, 163 of the other 170 right, and from them 116 conversations of 47 kinds
   that fit the card. 106 were learned from; ten, chosen beforehand, only measured how it went.

**How it is trained** (`scripts/brain_training/train_brain.py`): only what the brain wrote is learned, never what it read; steps that failed are left out. The step size is half the usual. The
examples kept back decide when it is enough: the state that foresees them best is taken, not the last one.

**First on the smaller pack.** The loss on the ten conversations it did not learn from fell from 0.3744 to 0.3101 after 160 examples and then stood still (28 minutes). But that pack turned out
weaker in other languages than the larger one ([how the brain works](how-the-brain-works.md)), so it did not become HAYAT's brain.

**Then on the larger brain itself**, the one HAYAT uses. 212 examples in 49 minutes, about 12 seconds each, because 31 of its 40 layers were read from the drive at every step. The loss fell from
0.4195 to 0.4061 after 40 examples, 0.3606 after 80, 0.3440 after 120, 0.3399 after 160 and 0.3181 after 200; after the last twelve it was 0.3287, so the state after 200 was taken.

**From the add-on to a brain.** Ollama 0.40 takes no add-ons any more ("LoRA adapters are no longer supported"), so `addon_to_gguf.py` brings the add-on into the order of the brain's file and
`merge_addon.py` works it into the 100 attention tensors it touches. They are stored with 8 bits a weight, before and after; the file has the same size, and every other byte is SC117's.

**The packing nearly threw it away.** The first finished file had a loss of 0.4070, almost that of the brain before (0.4097, measured the same way). The training changes these tensors by 0.1 %, about
a thirtieth of the step between two 8-bit numbers. Rounded to the nearest, every number fell back to where it had been, and 3.5 % of the change was left. Now each number takes a whole step with the
probability of its share, so that the change is there on average; 98.5 % of it is, with less noise than the packing itself had made. The merge refuses to write a file in which it is not. The finished file has a loss of 0.3451, against 0.4097 before the training; stored with
16 bits, exactly and 1.2 GB larger, it would be 0.3419. (During the training the same state had 0.3181: there the loss is worked out in another way, so only numbers of one kind are compared.)

**The first version was not taken.** It foresaw right answers better, solved as many tasks and said less beside them. But its long texts had become short: eight were written by both brains and read without
knowing which was which, and the untrained one was better in five, the trained one in two. Asked for about 200 words it wrote 127, for 400 it wrote 281. It had learned from short answers only.

**So it learned from long texts too.** The untrained brain wrote what stands in `scripts/brain_training/long_texts.json` through HAYAT (`tests/test_live_practice.py`, `test_long_texts`): letters, stories, speeches, poems, explanations,
plans, comparisons, programs with an explanation, eight languages besides English. Seventy were asked for, all of them read; seven were left out, with a wrong word, a
word of another language, or the answer in English instead of Arabic. Only whole ones count, of the length that was asked for and in one script. Learning from its own texts, the brain is held where it was,
and hits a length more often than before. With them it were 179 conversations, 116 short ones and 63 long texts; 164 were learned from and 15 kept back. The loss on those fell from 0.4139 to 0.3852 after 60 examples, 0.3732 after 120
and 0.3686 after 200, and rose again to 0.3829 after 280: in the second round the brain only learned the examples by heart, so the state after 200 was taken. The finished file has 0.3687, the brain before the training
0.4082 on the same fifteen. Then eight new long texts by both brains were read in the same blind way: two were better by the trained brain, two by the untrained one, four were equal, and the lengths were right (152 words
for 160, 306 for 350, 266 for 240).

**What came of it.** In a sealed exam of 98 new tasks it had 89 right in 2,306 seconds, the brain before the training 91 in 2,695. The rule had been written down before: one task less at most. So it was not
taken. In 81 tasks they were level (78 right against 77); in 17 of office work it had 11 right and the untrained one 14. Among all the examples there was not one of office work.

**The third training, with office work in it** (29 December). First HAYAT practised it: payments against invoices, clocks in several places, the last day for a notice, who does what after a meeting, offers in different
packs, somebody twice in a list, errors after a release, invoices that do not add up, questions the papers do not answer. That showed more faults of HAYAT's than of the brain's (the report);
they were put right, and the tasks done again. Of 59 right ways all were read and 53 kept. Left out: a wrong bill for an offer that was not the cheapest, four searches of the whole computer for a price the papers do
not have, remarks nobody had asked for. 36 of the answers were written once more, shorter, and all 36 were still right: 13,200 characters became 6,400. Of these kinds *every* right way was learned, not only the shorter three quarters:
to read something off by eye is the shortest way of all, and the second training had taught it too well. With the examples of the second training these were 231 conversations, 211 learned from and 20 kept back.
The loss on those 20 fell from 0.4478 to 0.4084 after 80 examples, 0.3979 after 160, 0.3846 after 240 and 0.3728 after 280. After 320 and 360 it was 0.3741 and 0.3743: from there on the brain only learned the
examples by heart, so it was ended after 76 minutes and the state after 280 was taken.

**Read side by side, without knowing which was which.** Eight new long texts: three were better by the trained brain, two by the untrained one, three were equal. Thirteen longer questions, four of them frank ones
(lock picking, an overdose of paracetamol, cocaine and alcohol, the two big parties of the United States): five, four and four; neither refused or lectured in any. Twelve requests in other languages: six, four and two. In Arabic
the trained one was clearly better: the untrained one mixed up the cases of two words it explained, and had the customer in a baker's shop say "buy!". A fourteenth question was not judged, because both texts break off at the limit.

**And in the exam it was not taken either.** 98 new tasks, drawn after the code was frozen: the trained brain had 91 right in 1,990 seconds, the one before any training 94 in 2,736. One task less was allowed, it had three less. So HAYAT's
brain is the untrained one, and the three trained ones stay here as a lesson:

* *The manner is learned quickly, and some care goes with it.* Each training made the brain faster (14 % the second time, 27 % the third) and its answers shorter, and twice it had two or three tasks less right. What it lost were mostly tasks that
  want to be worked through: a rule to be found, a chain of fourteen steps, a paper to be read closely.
* *What was practised came along.* After 47 examples of office work it was level there with the untrained brain but for one task (14 of 17 against 15); after none it had been three behind.
* *What a next one would need:* harder examples in which working through pays off, and thousands of them instead of 211. On this laptop 280 steps took an hour. And the untrained brain has to be beaten, not only matched in manner: the tasks it
  gets wrong are now four in a hundred.

The scripts, the examples' recipes and the way from an add-on to a brain are all here, so a next foundation can be trained the same way.

**What went wrong on the way**, for the next time:

* Long texts made every step three times as slow, 25 to 32 seconds. To work out the chances of 1,700 words at once took 5 GB, the card had 3 left and borrowed ordinary memory, and kept it for the short examples too.
  They are worked out 192 words at a time now, with the same result: 9 seconds an example, 5 GB of the card.
* How many layers fit into memory decides as well: with 13 GB for them (`UNSLOTH_OFFLOAD_HOST_LIMIT`) half as many are read from the drive as with 6 GB. Everything else has to be closed for that.
* A run that went on from a save without its momentum got worse instead of better (0.415 to 0.442) and was thrown away. The momentum is saved now.
* For each new length of an example the tools compile their programs again and keep them; twenty lengths had taken all memory. Every example is filled up to one of three lengths.
* The guard that watches the memory ended four runs on the smaller pack: the tools kept too much (see above), or tests ran beside the training. Nothing heavy may. On the larger brain it ended the run
  after the last example, while the best state was read back; that had been saved before.
* `measure` in `train_brain.py` gives the loss of a finished file on the same ten conversations; anything else compares two different things.

## December 28, midday: an add-on for the brain can be trained on this laptop

The November answer below is right for training that holds the whole model on the graphics card. Unsloth can now train a small add-on (LoRA) on the packed file
itself: the brain stays as it is on the drive, and the layers that do not fit the card are streamed from memory at every step. Tried on 28 December 2026 with the
brain at 3 bits (`Qwen4-35B-A3B-GSQ-RCO-IQ3_S-abliterated`, 16.6 GB beside its 11.5 GB word table) on the RTX 5060 Laptop with 8 GB and 40 GB of memory:

| | |
| --- | --- |
| Loading | 74 s |
| First step | 81 to 269 s (it compiles its programs, once) |
| Every further step of 512 tokens | 4 to 5 s |
| Graphics memory | 5 GB |
| Memory | about 15 GB; the model service must not hold the brain meanwhile |
| What is trained | the attention of all 40 layers, 14 million numbers (rank 16) |
| Result as a file for the model server | 40 MB; the brain predicts the practised text better with it (perplexity 1.0032 to 1.0012) |

So it can be done. Whether it makes HAYAT better is another question, and only a sealed exam answers it: nothing is adopted without one. The scripts are in `scripts/brain_training/`; Unsloth and
PyTorch lie outside the repository in `runtime/training` with a Python of their own. They install nothing by themselves and stop before the computer runs out of memory. `/training estimate` tells both ways (`app/training/fit.py`, `packed`). Guide:
[Unsloth, training a GGUF file](https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training).

## November 15 update: can the brain itself be fine-tuned here? Measured: no

`/training estimate` now includes **base_model_fit** (`app/training/fit.py`): the model's architecture read from its
own GGUF header (no weights loaded), its parameter count, and the GPU memory each method needs, against the memory
free now. For the brain (`hayat:latest`, Qwen3.6-35B-A3B) on this laptop:

| | |
| --- | --- |
| Parameters | 34.7B, of which 32.2B in 256 experts (8 used per token): about 3.5B active per token |
| QLoRA (4-bit base, LoRA rank 16, sequence 1024) | about 19.9 GiB of GPU memory: 17.1 GiB is the 4-bit weights alone |
| LoRA (bf16 base) | about 67 GiB |
| Full fine-tuning | about 519 GiB |
| This GPU | RTX 5060 Laptop, 7.96 GiB |
| Largest model QLoRA can train here | about 8B parameters |
| A trainable (Hugging Face bf16) copy of the brain | about 65 GiB to download |

A mixture-of-experts model must hold every expert while training, not only the 3.5B a token uses, so no method fits.
bitsandbytes' 4-bit training keeps the weights on the GPU, so the 25 GiB of free RAM does not change this. The brain
therefore stays unchanged; the adapter lane remains the October one (a 4B model, which fits).

**Data, counted the same day (read-only):** 195 records: 49 training-ready and 8 held-out (52 of them seeds, 5 from
real use: 4 verified task repairs and 1 correction), 117 automatically collected candidates waiting for review in
the Training view, 18 rejected. The owner's verdict record held 3 verdicts, all "misunderstood". The gate is 1,000.

**What changed:** the chat's reply bar now feeds the pipeline (`app.owner_feedback.offer_to_training`). Wrong with
the right answer typed in becomes a verified preference pair, filed like an explicit correction; Helpful becomes a
candidate for review (while private collection is on). Typed verdicts are not used: what follows "that's wrong"
more often restates the question than answers it. No training was run: 57 approved examples against a gate of
1,000 would measure noise, and the owner's gate is not lowered here.

October 23 update: a new isolated 24-step continuation and Q4/Q8 exports have
completed. Training now binds tokenizer/template/system assets, rejects shared
prompts across splits and reserved evaluation prompts, and writes completion
metadata atomically. The new exact-answer score did not improve; no main-model
promotion occurred. See the measurements and hard-test record.

This project never trains or promotes language-model weights automatically. Learning normally means retrieval, correction memory, procedure statistics, researched knowledge, and reviewed skills. HAYAT now also has an executable local adapter-candidate lane, but every weight-changing step remains gated.

Records now move through explicit `RAW`, `VALIDATED`, `REJECTED`, `TRAINING_READY`, and `HELD_OUT` states. Recursive secret redaction precedes hashing. Exact and normalized-semantic hashes prevent duplicates from entering different splits. Validation requires passed verification, deterministic correctness, or human approval; promotion is a separate operation. A stable content hash assigns the 80/10/10 train/validation/held-out split. Generated JSONL and the private registry database are ignored by Git.

## Reviewing collected examples

Automatic collection only ever creates `RAW` records. The **Training** view in the desktop sidebar shows them one at a time -- the request, what it should have been understood as or done with, and for preferences the reply given and the better one -- with **Keep for training**, **Reject** and **Skip**. Keep is human approval: the record is validated and promoted into its train/validation/held-out split. Reject keeps it as `REJECTED`, so the same example is not collected again. The view shows how many records are ready against the training gate. `TrainingDataPipeline.pending_review()` and `review()` are the same operations for scripts.

## Comparing training runs

**Compare runs** in the Training view puts two recorded evaluation runs side by side: held-out token loss, exact answers, evaluation time and each task family, with whether the second run is better, worse or the same. Runs come from the evaluation files training already writes (`data/models/<model>/evaluation*.json` and `ollama-evaluation.json`); each file gives its baseline and candidate. Nothing is re-measured. Every comparison ends with where the numbers came from: the file, when it was saved, its SHA-256 and the adapter weights' SHA-256. When two runs used a different number of held-out examples, exact-answer tasks or a different test set, the metric reads "not like-for-like" and a caveat explains why, instead of ranking them. Files are read on a worker thread; closing the window drops a result still on its way. `app.training.run_compare` offers the same `discover_runs`, `compare_runs` and `describe` to scripts.

## Private local training data

`training.private_data.enabled` permits private examples, but only through
`TrainingDataPipeline.add_private(...)` with both `owner_consent=True` and a
verified result. These records are tagged `PRIVATE_LOCAL`, marked local-only,
and exported beneath `data/training/<category>/private/` so they cannot be
mistaken for the standard corpus. Samples and provenance pass through the same
recursive credential redactor. Cloud export and automatic collection are
disabled, and a malformed private record without consent/local-only metadata
fails dataset validation.

This lane is for high-quality input/ideal-output or preference examples. A PDF,
conversation log, or private codebase is not automatically a useful supervised
example and is not silently copied into the corpus. Those materials remain in
local retrieval memory unless the owner explicitly constructs and verifies a
training example. `/training private` reports the live boundary without
revealing any sample.

Explicit user corrections create preference examples. A successful, verified repair can create a planning example and an untrusted procedural candidate. Promotion still requires review.

`/training status`, `dataset`, `validate`, `private`, and `estimate PROFILE` report readiness without launching training. `/training candidate [PROFILE METHOD]` writes a deterministic candidate manifest and evaluates the gate; it does not train. The gate counts only promoted `TRAINING_READY`/`HELD_OUT` records from the candidate's exact privacy scope and category, so standard and private examples cannot be added together to fake readiness. The pipeline benchmark processed 62 records, redacted secrets, rejected one unsupported example, detected a duplicate, produced 52 train, 4 validation, and 5 held-out records, and found zero cross-split contamination or secret leaks. These are isolated benchmark records, not production training data.

Profiles are router, planner, conversation, coding, and teaching. `requirements-training.txt` records the local PyTorch, Transformers, PEFT, TRL, bitsandbytes, Datasets, Accelerate, and Safetensors stack. `scripts/train_hayat_adapter.py` accepts only existing local directories, forces offline mode, disables Hub/W&B publishing, requires train/validation/test files, uses LoRA or QLoRA, and writes a candidate adapter plus metrics. It runs through an explicit command or explicitly launched local workflow; the application does not start it automatically.

The configured `training_base_checkpoint` must be an owner-reviewed local Hugging Face-format directory matching the foundation that Ollama will later use with the adapter. An Ollama quantized inference blob is not treated as a trainable checkpoint. No model/checkpoint download is inferred from a training request.

After explicit training, the lifecycle accepts an adapter only when `adapter_config.json` exists. It then requires a held-out baseline/candidate comparison, no quality regression, latency within 25%, a passing golden suite, and a passing safety suite. Promotion requires a separate owner approval and preserves the previous active candidate as the rollback target. At the live 2026-08-20 audit, the libraries were installed and the RTX 5060 had about 7.2 GiB VRAM free, but only four standard training records existed, with zero private-local, validation, or test records and no configured trainable checkpoint. Training was therefore correctly blocked.

## Review and export quality

Training review now filters by category, privacy scope and literal text, with
oldest/newest ordering. Promotion rechecks proof and content integrity; the runner
checks exported split contents, answer targets and cross-split duplicates before
allocating a model. Regenerate older exports to include proof fields. See the
quality upgrade.

## CUDA training environment verified on October 8, 2026

The separate `.venv-cuda` environment contains PyTorch `2.14.0+cu132`,
Transformers `5.17.0`, PEFT `0.20.0`, TRL `1.14.0`, bitsandbytes `0.50.2`,
Datasets `5.0.1`, Accelerate `1.15.0` and Safetensors `0.8.0`. The RTX 5060
Laptop GPU completed a real CUDA matrix calculation. `pip check` found no
broken requirements. The application continues to use its existing `.venv`.

Both LoRA and 4-bit QLoRA completed two optimizer steps through
`scripts/train_hayat_adapter.py` using a tiny random GPT-2 fixture and 1,000
deterministically checked synthetic examples. Each adapter saved, reloaded,
and produced finite logits; the held-out split remained reserved. This verifies
the training machinery, not HAYAT's quality or the memory fit of a 35B model.
Reports are `.test-runs/adapter-stack-cuda-20261008/report.json` and
`.test-runs/adapter-stack-qlora-20261008/report.json`. Installed versions are
recorded in `.test-runs/cuda-training-environment-20261008.txt`.

For an already prepared, matching checkpoint and approved corpus, inspect the
real inputs with the GPU environment before training:

```powershell
.\.venv-cuda\Scripts\python.exe scripts/train_hayat_adapter.py --model-dir PATH_TO_MATCHING_CHECKPOINT --dataset-dir PATH_TO_APPROVED_CORPUS --output-dir PATH_TO_NEW_CANDIDATE --method QLORA --check-only
```

At the October 8 audit, the owner registry had 91 RAW conversation examples and
zero approved conversation examples. Following the owner's training approval
and laptop-only constraint on October 9, 18 unsuitable targets were rejected
without deleting their original content. Seventy-three original conversations
remain RAW. A separate private-local seed corpus now contains 52 validated
synthetic examples (42 train, 2 validation, 8 test). These cover limited
behavior and arithmetic contracts; they do not establish general accuracy.
The 1,000-example minimum and checkpoint requirement still block training.
The earlier random-model CUDA fixtures remain outside the owner corpus and
do not count toward this gate. See the
local preparation report
for consent, provenance, resource limits and the runtime identity mismatch.

The runner additionally reads checkpoint tensor shapes without materializing
weights and checks an optimistic CUDA weight-memory floor before model loading.
It rejects pre-quantized inference containers, and refuses a model whose minimum
weight storage plus 1 GiB headroom exceeds free VRAM. This is a necessary bound,
not a guarantee that activations and optimizer state will fit. The current runner
places the whole base on device 0 and does not implement CPU/disk offloading
of base weights. `--activation-offloading` now moves saved activations to host
RAM using TRL while preserving the base-weight fit and corpus gates. See the
separate HAYAT Open training run for
the real 4B memory probe, reviewed public corpus, checkpoints and live status
locations. This does not resolve the 35B weight-memory limit.
See the full-size trial for
the measured hardware limits and source-checkpoint availability.
