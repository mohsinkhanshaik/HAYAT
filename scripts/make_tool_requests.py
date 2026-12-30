"""Have HAYAT's own brain write what people say when they need one of its tools: the examples the tool chooser learns from.

    .\\.venv\\Scripts\\python.exe scripts\\make_tool_requests.py              # only for tools that have no examples yet
    .\\.venv\\Scripts\\python.exe scripts\\make_tool_requests.py --tool weather_forecast
    .\\.venv\\Scripts\\python.exe scripts\\train_tool_chooser.py               # then train

Everything runs on this computer and everything in the messages is made up: names, places and files. A tool the chooser has no examples of is
still found by its description. The first set (28 December 2026) was written this way for 734 tools, six messages each, with a faster build of
the same brain; a small model wrote more, of which those were kept that the chooser trained on the first set agreed with.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUESTS = ROOT / "app" / "tools" / "chooser-requests.jsonl.gz"
SYSTEM = ("You write realistic example messages to a personal assistant that runs on the user's own computer. Never name the function itself. One message per line, "
          "no numbers, no quotation marks, nothing else.")
ASK = ("Write 6 different things people would type or say to their assistant when exactly this is what they need: a short command, a question, one in casual lower case "
       "with a small typo, one that only tells the situation and never says what to do, one with other words than the description, and one a little longer. At most 20 "
       "words each. Use made-up names, places and files where one is needed.")


def request_for(tool: dict, areas: list[str]) -> str:
    arguments = ", ".join(((tool.get("input_schema") or tool.get("schema") or {}).get("properties") or {}))[:160]
    return (f"The assistant's function \"{tool['name'].replace('_', ' ')}\": {' '.join(str(tool.get('description') or '').split())[:420]}\n"
            + (f"Belongs to {'; '.join(areas[:2])}\n" if areas else "") + (f"It can be given: {arguments}\n" if arguments else "") + f"\n{ASK}")


def messages_in(text: str) -> list[str]:
    found = (re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip().strip("\"'") for line in str(text or "").splitlines())
    return [line for line in found if 4 <= len(line) <= 260 and not line.endswith(":")]


def write(tools: dict[str, dict], names: list[str], brain) -> int:
    """Messages for these tools (for those without any when none is named), added to the examples; how many tools got some."""
    from app.capabilities import CATALOG
    from app.models.base import Message

    with gzip.open(REQUESTS, "rt", encoding="utf-8") as lines:
        kept = [json.loads(line) for line in lines if line.strip()]
    known = {entry["tool"] for entry in kept}
    todo, began, done = names or [name for name in sorted(tools) if name not in known], time.time(), 0
    print(len(tools), "tools,", len(todo), "to write for")
    for name in todo:
        if name not in tools:
            print("no such tool:", name)
            continue
        areas = [f"{area.title}: {area.summary}" for area in CATALOG if any(name == pattern or pattern.endswith("*") and name.startswith(pattern[:-1]) for pattern in area.tools)]
        said = messages_in(brain.generate([Message("system", SYSTEM), Message("user", request_for(tools[name], areas))], temperature=0.9, max_tokens=220).content)
        print(f"{name}: {len(said)} messages, {time.time() - began:.0f} s")
        if len(said) >= 3:
            kept = [entry for entry in kept if not (entry["tool"] == name and entry["style"] == "mixed")] + [{"tool": name, "style": "mixed", "said": said}]
            done += 1
    with gzip.open(REQUESTS, "wt", encoding="utf-8", compresslevel=9) as out:
        for entry in kept:
            out.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print("written:", REQUESTS)
    return done


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tool", action="append", default=[], help="write (again) for this tool; can be given several times")
    parser.add_argument("--url", default="http://127.0.0.1:11435")
    parser.add_argument("--model", default="hayat:latest")
    arguments = parser.parse_args()
    # The list of tools comes from a HAYAT with stores of its own, as the tests build one: nothing of the owner's data is opened for it.
    return subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider", "--timeout=0", "tests/test_live_tool_requests.py"], cwd=ROOT,
                          env={**os.environ, "HAYAT_LIVE": "1", "HAYAT_REQUESTS_FOR": ",".join(arguments.tool), "HAYAT_REQUESTS_URL": arguments.url, "HAYAT_REQUESTS_MODEL": arguments.model}).returncode


if __name__ == "__main__":
    raise SystemExit(main())
