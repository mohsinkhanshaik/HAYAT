"""Practice answers written once more, saying only what was asked, and graded again (docs/training.md, "The brain learns from its own right answers").

    python scripts/brain_training/shorten_answers.py <practice.jsonl> <short.jsonl> [model] [seconds]

Remarks nobody had asked for were where the wrong figures stood ("you'd save 6 credits with the day pass", which was dearer). Asked once more to leave them out, the brain keeps what is right
and halves the length; asked for the same beforehand, it does not. That is what training is for. Every shortened answer is graded by the code that graded the first; read them before
you train on them: what code does not check (a day of the week, a currency) can still be wrong.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.evaluation.exam import core  # noqa: E402
from app.given_currency import as_given  # noqa: E402

SAY_LESS = ("Write this reply once more, as short as a good answer can be. First what was asked for, then only what somebody needs to follow it. Leave out every remark, comparison, saving, piece "
            "of advice, warning, offer and question back that was not asked for. Take every figure, name and day from the request or the results above; a currency only when it is named there. "
            "No emoji. Keep the form and the closing lines the request asks for, and code whole. Write only the reply.")
OPENS, ENDS = "<|im_start|>assistant\n<think></think>", "<|im_end|>"


def ask(model: str, prompt: str) -> str:
    base = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    if not re.match(r"http://(?:127\.0\.0\.1|localhost)(?::\d+)?/?$", base):
        raise SystemExit("The brain is asked on this computer only (OLLAMA_BASE_URL).")
    body = {"model": model, "prompt": prompt, "raw": True, "stream": False, "keep_alive": "10m", "options": {"num_ctx": 32768, "temperature": 0.1, "num_predict": 1500, "stop": [ENDS]}}
    request = urllib.request.Request(f"{base}/api/generate", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as answered:
        return str(json.loads(answered.read()).get("response") or "").strip()


def last_reply(text: str) -> tuple[str, str]:
    """(the conversation up to the last reply, that reply). "OK" to a question about its figures is not the reply; the one before it is."""
    at = text.rfind(OPENS) + len(OPENS)
    if len(text[at:].split(ENDS, 1)[0]) <= 3:
        text = text[:text.rfind("<|im_start|>system")].rstrip()
        at = text.rfind(OPENS) + len(OPENS)
    return text[:at], text[at:].split(ENDS, 1)[0]


def main() -> int:
    source, out, model = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "hayat:latest"
    until, before, after, right = time.time() + float(sys.argv[4] if len(sys.argv) > 4 else 1500), 0, 0, 0
    done = {json.loads(line)["task"] for line in out.read_text(encoding="utf-8").splitlines()} if out.exists() else set()
    with out.open("a", encoding="utf-8") as handle:
        for row in map(json.loads, source.read_text(encoding="utf-8").splitlines()):
            talks = [sample for sample in row["samples"] if sample["tools"]] if row["correct"] and row["task"] not in done else []
            if not talks or time.time() > until:
                continue
            asked, reply = last_reply(talks[-1]["text"])
            task = core.one_task(row["task"])
            if "<tool_call>" in reply or any(check.disk or check.turn is None for check in task.checks):
                continue
            new = reply
            if len(reply) >= 60 and not reply.startswith("ANSWER:"):
                # The request, the steps and their results are enough for it: with HAYAT's whole prompt before them each took half a minute to read, for two seconds of writing.
                talk = asked[asked.rfind("<|im_start|>user\n"):]
                new = ask(model, f"{talk}{reply}{ENDS}\n<|im_start|>system\n{SAY_LESS}{ENDS}\n{OPENS}")
                results = "\n".join(re.findall(r"(?s)<\|im_start\|>tool\n(.*?)<\|im_end\|>", asked))
                new = as_given(new, "\n".join([*task.turns, *map(str, task.files.values()), results]))
            with tempfile.TemporaryDirectory() as folder:
                good = bool(core.grade(task, core.Seen([*row["replies"][:-1], new], core.lay_out(task, Path(folder)), []))["correct"])
            right, before, after = right + good, before + len(reply) * good, after + len(new) * good
            handle.write(json.dumps({"task": row["task"], "kind": row["kind"], "correct": good, "text": asked + new + ENDS, "before": reply, "after": new}, ensure_ascii=False) + "\n")
            print(f"{'ok' if good else '--'} {row['task']:<20} {len(reply):>5} -> {len(new):>5}  {new[:110]!r}", flush=True)
    print(f"{right} right again; {before} -> {after} characters")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
