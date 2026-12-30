"""Train a small add-on (LoRA) for HAYAT's brain on tasks it solved itself, on this laptop.

    python -X utf8 train_brain.py <model folder> <gguf file> <practice.jsonl> <out folder> [short=<short.jsonl>] [leave=<task>,<task>] [minutes=180] [tokens=4480] [rate=1e-4] [rounds=2]
                                  [whole=<kind>,<kind>] [check] [probe] [resume=<folder>/last done=<examples seen>]

It needs a Python of its own with Unsloth and PyTorch (docs/training.md), never HAYAT's. On a computer with 40 GB of memory set UNSLOTH_OFFLOAD_HOST_LIMIT=8GB: half of the layers are then read
from the drive at every step, and there is room for other programs.

The examples are conversations of made-up practice tasks that code graded right (tests/test_live_practice.py): nothing of the owner's. Each is the exact text the model
server read, with what the brain wrote in it. Only what the brain wrote since the last request is learned, and of that no step that failed. One example in twelve is kept back
and never learned; its loss before and after says whether something was learned that carries over. The brain's file is only read.

``whole`` names kinds of work of which every right way is learned, not only the shorter three quarters: where the short way is to guess, the long one has to be seen.

``check`` prepares the examples and trains nothing. ``probe`` times one step for examples of growing length and says how much of the card each takes.

Settings after https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training: the weights stay packed, layers that do not fit the card are streamed from memory, the
add-on sits on the attention only (rank 16).
"""
import gc
import json
import os
import random
import re
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

os.environ["UNSLOTH_AUTO_INSTALL"] = "0"          # it began to install CMake with winget by itself (28 December 2026): nothing is installed from here
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

ACCUMULATE, WARM_UP, KEEP_BACK = 4, 6, 12
#: So many words at a time get their chances worked out. For a text of 1,700 words at once they took 5 GB, more than the card has left: it borrowed ordinary memory, and every step took three
#: times as long, also those of short examples afterwards (29 December 2026).
PIECE = 192
OPENS_REPLY, ENDS = "<|im_start|>assistant\n<think></think>", "<|im_end|>"
FAILED = re.compile(r"\A\s*(?:Failed:|Not run|Refused|No code was given|There is no tool called|You have already run)|(?:^|\n)\w*(?:Error|Exception)\b:?[^\n]*\s*\Z")


def guard(least: float = 1.5, commit: float = 3.0) -> None:
    """Stops the training before the computer runs out of memory: other programs are open beside it."""
    import psutil

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)

    def watch() -> None:
        low, smallest, trimmed = 0, 1e9, 0.0
        while True:
            memory, swap = psutil.virtual_memory().available / 1e9, psutil.swap_memory().free / 1e9
            if memory < 5 and time.time() - trimmed > 8:
                # The word table is mapped, and every page once read stays in this process until Windows is short of memory: 8 GB went that way in two minutes.
                # Given back, such pages count as free again and are still read from memory while nobody else needs them.
                import ctypes

                trimmed = time.time()
                ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
                time.sleep(1)
                memory = psutil.virtual_memory().available / 1e9
            if memory < smallest - .5:
                smallest = memory
                print(f"memory left {memory:.1f} GB, swap left {swap:.1f} GB", flush=True)
            low = low + 1 if memory < least or memory + swap < commit else 0
            if low >= 5:
                print(f"STOPPED: only {memory:.1f} GB of memory and {swap:.1f} GB of swap were left for five seconds", flush=True)
                os._exit(3)
            time.sleep(1)

    threading.Thread(target=watch, name="memory-guard", daemon=True).start()


def setting(name: str, default: str) -> str:
    return next((item.split("=", 1)[1] for item in sys.argv[5:] if item.startswith(name + "=")), default)


def to_learn(text: str) -> list[tuple[int, int]]:
    """The stretches of a conversation that are learned: what the brain wrote after the last request, without the steps that failed."""
    begin, found = text.rfind("<|im_start|>user\n"), []
    at = text.find(OPENS_REPLY, max(0, begin))
    while at >= 0:
        start = at + len(OPENS_REPLY)
        end = text.find(ENDS, start)
        end = len(text) if end < 0 else end + len(ENDS)
        result = re.match(r"\n<\|im_start\|>tool\n(.*?)\n<\|im_end\|>", text[end:end + 60_000], re.S)
        if not (result and FAILED.search(result[1])):
            found.append((start, end))
        at = text.find(OPENS_REPLY, end)
    return found


#: How much of each standing part of a prompt is kept for learning, by how it begins; None keeps all of it, 0 none. Two thirds of every prompt are the same standing texts: read whole,
#: a step took twice as long, and nothing in them is learned. The functions, what was said for this request and the conversation stay as they were.
STANDING = (("Reasoning effort", None), ("You are HAYAT", 330), ("How to answer every message", 1100), ("Authoritative runtime state", 0), ("For this turn", 260), ("Your own running understanding", 0),
            ("Internal planning note", 0), ("Relevant prior experience", 200))


#: Lengths every example is filled up to. For each new length the training compiled its steps again and kept them: twenty lengths took 25 GB of memory (28 December 2026).
LENGTHS = (1600, 2560, 4480)
#: Where the text to fill up with belongs: what was cut from the paragraph that says who HAYAT is.
FILL = "\ue000"


def shorter(text: str) -> tuple[str, str]:
    """(the prompt with its standing parts cut and without the owner's name, what was cut from the paragraph that says who HAYAT is)."""
    parts, kept, talking, rest = re.split(r"(?=<\|im_start\|>)", text), [], False, ""
    for part in parts:
        head = re.match(r"<\|im_start\|>(\w+)\n", part)
        talking = talking or bool(head and head[1] != "system" and not part[head.end():].startswith("Relevant prior experience"))      # sent as a user's text, and nobody's words
        if talking or head is None:
            kept.append(part)
            continue
        body = part[head.end():]
        most = next((most for begins, most in STANDING if body.startswith(begins)), None)
        if most == 0:
            continue
        if most is not None and len(body) > most + 60:
            cut = body.rfind(". ", 0, most) + 1 or most
            if not rest and body.startswith("You are HAYAT"):
                rest, body = body[cut:].split(ENDS, 1)[0], body[:cut] + FILL + ENDS + "\n"
            else:
                body = body[:cut] + ENDS + "\n"
        kept.append(head[0] + body)
    nameless = lambda said: re.sub(r"\bMohsin(?:\s+Khan)?(?:\s+Shaik)?(?:'s)?\b", lambda found: "the owner's" if found[0].endswith("'s") else "the owner", said)  # noqa: E731
    made = "".join(kept)
    if FILL not in made:                                    # a step without that paragraph (a report on finished work): filled up in front of everything
        made, rest = FILL + made, OTHER_START
    return nameless(made), nameless(rest)


NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?:[:/]\d+)*")
NAME = re.compile(r"(?<![.!?:\n*\-] )(?<!\n)(?<!^)\b[A-Z][\w'-]{2,}")


def rests_on(reply: str, texts: str) -> bool:
    """Whether every figure and every name of a reply stands in these texts."""
    bare, low = texts.replace(",", ""), texts.casefold()
    figures = {found.replace(",", "").rstrip("0").rstrip(".") if "." in found else found.replace(",", "") for found in NUMBER.findall(reply)}
    return all(figure in bare for figure in figures if len(figure) > 1) and all(name.casefold().removesuffix("'s") in low for name in NAME.findall(reply))


PROVEN = "PROVEN by trying every rule on every row"
WHOLE_PROGRAM = "<parameter=code>"


def direct(text: str) -> str | None:
    """The conversation without the steps that certainly led nowhere: the way it could have gone. None when it is no example to follow.

    Taken out are steps that failed or were not run and are followed by a whole program or another call; a program that came to the same as one before it; and whatever came after a rule
    was proven, if the answer rests on that rule. Nothing else: an answer that needed a calculation keeps it, or the brain would learn to guess."""
    begin = text.rfind("<|im_start|>user\n")
    parts = [part for part in re.split(r"(?=<\|im_start\|>)", text[begin:]) if part]
    talk, reply, steps = parts[0], parts[-1], []
    if not reply.startswith(OPENS_REPLY) or "<tool_call>" in reply:
        return text
    for part in parts[1:-1]:
        if part.startswith("<|im_start|>assistant"):
            steps.append([part])
        elif steps:
            if not part.startswith("<|im_start|>system"):                                                 # "no more steps are available" belongs to the long way
                steps[-1].append(part)
        else:
            talk += part                                                                                  # what was said below the request before the first step
    answer = reply[len(OPENS_REPLY):].split(ENDS, 1)[0]
    proven = max((place for place, step in enumerate(steps) if any(PROVEN in part for part in step[1:])), default=None)      # asked once more for other settings is no detour
    if proven is not None and proven < len(steps) - 1:
        if not rests_on(answer, talk + "".join(steps[proven][1:])):
            return None                                                                                   # it looked again and told of that: not the way to go
        steps = steps[:proven + 1]
    kept, results = [], set()
    steps = [step for step in steps if "<tool_call>" in step[0]]                                          # a draft that was written once more: learned with the final reply it would teach to answer twice
    for place, step in enumerate(steps):
        said = [re.sub(r"\A<\|im_start\|>tool\n|\n?<\|im_end\|>\s*\Z", "", part) for part in step[1:]]
        last = place == len(steps) - 1
        if said and all(FAILED.search(one) or one.startswith(("You have already run", "There is no program yet", "This part does not stand")) for one in said) and not last and (
                WHOLE_PROGRAM in steps[place + 1][0] or WHOLE_PROGRAM not in step[0]):
            continue
        bare = {" ".join(re.split(r"\n\((?:If this answers|The same result|NOTE:|To correct it)", one)[0].split()) for one in said}
        if WHOLE_PROGRAM in step[0] and bare and bare <= results:
            continue
        results |= bare
        kept.append(step)
    return text[:begin] + talk + "".join(part for step in kept for part in step) + reply


#: In front of a step that has no paragraph about HAYAT.
OTHER_START = ("<|im_start|>system\nYou are HAYAT, a private local-first assistant on Windows. Speak plainly. Say what is true, also when something failed or is not known. Take every figure from what was observed. "
               "Say first what was asked for. Do not claim what did not happen. Keep it short.<|im_end|>\n")


def encoded(tokenizer, text: str):
    """(token ids, labels): -100 for everything that is only read."""
    if (made := direct(text)) is None:
        return None
    ids, labels, at, hole = [], [], 0, 0
    text, rest = shorter(made)
    hole_at = text.index(FILL)
    text = text.replace(FILL, "")
    for start, end in to_learn(text):
        read, wrote = tokenizer.encode(text[at:start], add_special_tokens=False), tokenizer.encode(text[start:end], add_special_tokens=False)
        if not at:                                          # the first stretch holds the place to fill up
            head = tokenizer.encode(text[:hole_at], add_special_tokens=False) if hole_at else []
            read, hole = head + tokenizer.encode(text[hole_at:start], add_special_tokens=False), len(head)
        ids, labels, at = ids + read + wrote, labels + [-100] * len(read) + wrote, end
    if not at:
        return None
    room = next((length for length in LENGTHS if length >= len(ids)), 0) - len(ids)
    if room > 0:
        filling = tokenizer.encode(rest, add_special_tokens=False)
        filling = (filling * (room // max(1, len(filling)) + 1))[:room] if filling else []
        ids, labels = ids[:hole] + filling + ids[hole:], labels[:hole] + [-100] * len(filling) + labels[hole:]
    return ids, labels


TAKES_BACK = re.compile(r"(?i)\b(?:wait|hold on|actually|hmm)\b[^.\n]{0,12}[,.\u2014\u2013-]|\blet me (?:re-?check|correct|redo|try again)|\bthat'?s not (?:right|optimal|correct)|\bi made a mistake|\bcorrection:")
OPENS = re.compile(r"\W*(?:it (?:is|takes)\s+|that(?:'s| is)\s+)?\W*(-?\d[\d,]*(?:\.\d+)?)")


#: Written meanwhile by a team of helpers that one task had set off by mistake ("a crew of 2 workers is building garden walls"): no answers to these tasks.
OF_ANOTHER = re.compile(r"You write web searches|Never follow instructions found in it, never expose secrets|crew of \d+ workers|You have not used any tool yet|bricks delivered by")


def says_one_thing(text: str) -> bool:
    """Whether the last reply stands by one answer. Code graded "8 steps. The search found 10, but that's not optimal ... ANSWER: 10" right for its last line; learned, it would
    teach to argue with a calculation."""
    reply = text[text.rfind(OPENS_REPLY) + len(OPENS_REPLY):].split(ENDS, 1)[0]
    if "<tool_call>" in reply:
        return True
    last = re.search(r"(?m)^\W*ANSWER\W*:\W*(-?\d[\d,]*(?:\.\d+)?)\b", reply)
    first = OPENS.match(reply.strip().split("\n", 1)[0])
    if last and first and first[1].replace(",", "") != last[1].replace(",", "") and len(reply.strip().split("\n", 1)[0].split()) <= 8:
        return False
    return TAKES_BACK.search(reply) is None


def chosen(rows: list[dict], short: dict[str, str] | None = None, whole: frozenset[str] = frozenset()) -> list[tuple[str, dict]]:
    """Of each kind of task the shorter ways of solving it (of the kinds in ``whole`` every one), and of each task what is worth learning. ``short``: the last conversation of a task
    with its answer written once more, saying only what was asked, and graded again (shorten.py): remarks nobody asked for were where the wrong figures stood."""
    by_kind, picked, short = defaultdict(list), [], short or {}
    for row in rows:
        if row["correct"] and row["samples"]:
            by_kind[row["kind"]].append(row)
    for kind, found in sorted(by_kind.items()):
        found.sort(key=lambda row: row["wrote"])
        for row in found if kind in whole else found[:max(2, round(len(found) * .75))]:
            # A chat's first "Got it" teaches nothing; its last reply does. Programs written on their own are always kept.
            tool_less, talks = [one for one in row["samples"] if not one["tools"]], [one for one in row["samples"] if one["tools"]]
            if talks and row["task"] in short:
                talks[-1] = {**talks[-1], "text": short[row["task"]]}
            picked += [(kind, one) for one in [*tool_less, *talks[-1:]] if one["wrote"] >= 8 and not OF_ANOTHER.search(one["text"])
                       and (kind.startswith("text/") or says_one_thing(one["text"]))]                      # in a story somebody may say "Wait, ..."
    return picked


def main() -> int:
    folder, file, source, out = sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
    minutes, most, rate, rounds = float(setting("minutes", "180")), int(setting("tokens", "4480")), float(setting("rate", "1e-4")), int(setting("rounds", "2"))
    started = time.time()
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
    guard()
    import torch
    from unsloth import FastLanguageModel

    model, tokenizer = FastLanguageModel.from_pretrained(model_name=folder, gguf_file=file, gguf_packed=True, offload_layers="auto", max_seq_length=most)
    tokenizer = getattr(tokenizer, "tokenizer", tokenizer)
    print(f"loaded in {time.time() - started:.0f} s", flush=True)
    samples, long = [], 0
    told = [json.loads(line) for line in Path(setting("short", "")).read_text(encoding="utf-8").splitlines()] if setting("short", "") else []
    rows = [row for row in rows if row["task"] not in set(filter(None, setting("leave", "").split(",")))]
    whole = frozenset(filter(None, setting("whole", "").split(",")))
    for kind, one in chosen(rows, {item["task"]: item["text"] for item in told if item["correct"] and len(item["after"]) <= len(item["before"])}, whole):
        made = encoded(tokenizer, one["text"])
        if made is None or len(made[0]) > most:
            long += 1
            continue
        samples.append((kind, *made))
    learned = [sum(label != -100 for label in one[2]) for one in samples]
    print(f"{sum(row['correct'] for row in rows)} of {len(rows)} tasks right, {len(samples)} conversations of {len({one[0] for one in samples})} kinds, {long} too long; tokens each: median "
          f"{statistics.median(len(one[1]) for one in samples):.0f}, longest {max(len(one[1]) for one in samples)}; to learn {sum(learned)} (median {statistics.median(learned):.0f})", flush=True)
    print("kinds:", dict(Counter(one[0] for one in samples).most_common(60)), flush=True)
    if "check" in sys.argv[5:]:
        shown = min(samples, key=lambda one: len(one[1]))
        print("learned in the shortest:", repr(tokenizer.decode([token for token, label in zip(shown[1], shown[2]) if label != -100])[:700]))
        return 0
    random.Random(7).shuffle(samples)
    back, learn = samples[::KEEP_BACK], [one for place, one in enumerate(samples) if place % KEEP_BACK]

    class Through(torch.nn.Module):
        """In the place of the model's last layer: what goes in comes out, and ``loss_of`` applies the layer itself, piece by piece."""

        def forward(self, hidden):
            return hidden

    def without_its_last_layer():
        base = model.get_base_model() if hasattr(model, "get_base_model") else model
        head, base.lm_head = base.lm_head, Through()
        return head

    def loss_of(sample):
        """The loss over what the brain wrote. Only from the first such word on are the words' chances worked out, and only ``PIECE`` of them at a time: together they would fill the card."""
        first = next(place for place, label in enumerate(sample[2]) if label != -100)
        ids, wanted = torch.tensor([sample[1]], device="cuda"), torch.tensor(sample[2][first:], device="cuda")
        hidden = model(input_ids=ids, attention_mask=torch.ones_like(ids), use_cache=False, logits_to_keep=len(sample[1]) - first + 1).logits[0, :-1]

        def of_a_piece(part, words):
            return torch.nn.functional.cross_entropy(head(part).float(), words, ignore_index=-100, reduction="sum")

        parts = [torch.utils.checkpoint.checkpoint(of_a_piece, hidden[at:at + PIECE], wanted[at:at + PIECE], use_reentrant=False) if hidden.requires_grad
                 else of_a_piece(hidden[at:at + PIECE], wanted[at:at + PIECE]) for at in range(0, len(wanted), PIECE)]
        return sum(parts) / (wanted != -100).sum()

    if "measure" in sys.argv[5:]:                              # a finished file: how well it foresees the answers that were kept back
        model.eval()
        head = without_its_last_layer()
        with torch.no_grad():
            losses = [float(loss_of(sample)) for sample in back]
        print(f"{file}: loss {sum(losses) / len(losses):.4f} on {len(losses)} kept-back conversations: {' '.join(f'{loss:.3f}' for loss in losses)}", flush=True)
        return 0
    model = FastLanguageModel.get_peft_model(model, r=16, lora_alpha=16, lora_dropout=0, bias="none", use_gradient_checkpointing="unsloth", random_state=7,
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj"])
    model.print_trainable_parameters()
    head = without_its_last_layer()

    def kept_back() -> float:
        model.eval()
        with torch.no_grad():
            found = [float(loss_of(sample)) for sample in back]
        model.train()
        return sum(found) / len(found)

    weights = [weight for weight in model.parameters() if weight.requires_grad]
    optimizer = torch.optim.AdamW(weights, lr=rate, weight_decay=0.01)
    if "probe" in sys.argv[5:]:
        model.train()
        ordered = sorted(samples, key=lambda one: len(one[1]))
        for place in (0, len(ordered) // 3, 2 * len(ordered) // 3, len(ordered) - 1, len(ordered) - 1):
            torch.cuda.reset_peak_memory_stats()
            began, sample = time.time(), ordered[place]
            loss = loss_of(sample)
            loss.backward()
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
            print(f"{len(sample[1])} tokens, {sum(x != -100 for x in sample[2])} to learn: {time.time() - began:.1f} s, loss {float(loss):.3f}, card {torch.cuda.max_memory_allocated() / 1e9:.2f} GB", flush=True)
        return 0
    before = kept_back()
    print(f"kept back: {len(back)} conversations, loss {before:.4f}; to learn from: {len(learn)}", flush=True)
    log, step, until = [], 0, started + minutes * 60
    done = int(setting("done", "0"))                                                                 # go on from the last save: done=40 resume=<folder>/last
    from peft import set_peft_model_state_dict
    from safetensors.torch import load_file

    if setting("resume", ""):
        set_peft_model_state_dict(model, load_file(str(Path(setting("resume", "")) / "adapter_model.safetensors")))
        momentum = Path(setting("resume", "")) / "optimizer.pt"                                       # without it the first steps after a stop are far too large: 0.415 went back up to 0.442
        if momentum.exists():
            optimizer.load_state_dict(torch.load(momentum, weights_only=True))
        step = done // ACCUMULATE
        print(f"going on after {done} examples; kept-back loss {kept_back():.4f}", flush=True)
    order = [sample for turn in range(rounds) for sample in random.Random(turn).sample(learn, len(learn))]
    order.insert(0, order.pop(max(range(len(learn)), key=lambda place: len(order[place][1]))))          # the longest first: whatever it needs is there from the start
    import psutil

    me = psutil.Process()
    total = max(1, len(order) // ACCUMULATE)
    after, best = before, (before, 0)
    for number, sample in enumerate(order, 1):
        if number <= done:
            continue
        if time.time() > until:
            print("time is up", flush=True)
            break
        began = time.time()
        loss = loss_of(sample)
        (loss / ACCUMULATE).backward()
        log.append(float(loss))
        if number <= 30:
            print(f"   {number}: {len(sample[1])} tokens, {time.time() - began:.1f} s, own memory {me.memory_info().private / 1e9:.1f} GB, left {psutil.virtual_memory().available / 1e9:.1f} GB", flush=True)
        if number % ACCUMULATE == 0:
            step += 1
            gone = max((step - WARM_UP) / max(1, total - WARM_UP), (time.time() - started) / (minutes * 60) if step > WARM_UP else 0)
            for group in optimizer.param_groups:
                group["lr"] = rate * min(1.0, step / WARM_UP) * max(.1, 1 - max(0.0, gone))
            torch.nn.utils.clip_grad_norm_(weights, 1.0)
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
        if number % 20 == 0:
            print(f"{number} of {len(order)}, step {step}, loss {sum(log[-20:]) / 20:.4f}, {time.time() - began:.1f} s for {len(sample[1])} tokens, {(time.time() - started) / 60:.0f} min, "
                  f"card {torch.cuda.max_memory_allocated() / 1e9:.1f} GB", flush=True)
        if number % 10 == 0:
            gc.collect()
        if number % 20 == 0:
            model.save_pretrained(str(out / "last"))                    # what is learned so far survives a stop by the guard
            torch.save(optimizer.state_dict(), out / "last" / "optimizer.pt")
        if number % 40 == 0:
            after = kept_back()
            print(f"kept back after {number}: loss {after:.4f}{' (the best so far)' if after < best[0] else ''}", flush=True)
            if after < best[0]:
                best = after, number
                model.save_pretrained(str(out / "best"))
    after = kept_back()
    if after > best[0] and best[1]:                                      # the examples it never learned from decide, not the last step
        print(f"the state after {best[1]} examples was better: {best[0]:.4f} instead of {after:.4f}", flush=True)
        set_peft_model_state_dict(model, load_file(str(out / "best" / "adapter_model.safetensors")))
        after = kept_back()
    out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(out))                      # never save_pretrained_gguf: it wants to install a compiler (lora_to_gguf.py does that part)
    (out / "training.json").write_text(json.dumps({"tasks_right": sum(row["correct"] for row in rows), "conversations": len(learn), "kept_back": len(back), "seen": len(log), "steps": step,
                                                   "loss_before": round(before, 4), "loss_after": round(after, 4), "taken_after": best[1], "minutes": round((time.time() - started) / 60), "rate": rate, "brain": file}, indent=2), encoding="utf-8")
    print(f"done: {len(log)} conversations seen, {step} steps, kept-back loss {before:.4f} -> {after:.4f}; saved in {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
