"""Whether a settings or data file's text is well-formed, said plainly when it is not.

"What port is set in settings.json?" was answered "80" from '{"port": 80, "host": "x",, "debug": tru' -- a file no
program could load -- without a word about it being damaged (red-team audit 2026-11-22, A30). The readers now check
the formats whose structure is checkable (JSON, JSON Lines, YAML, TOML, INI) and report what is wrong and where, and
the reply says so. Only whole files are checked: a slice or a cut-off read cannot be judged. XML is left alone rather
than parsed from untrusted text.
"""
from __future__ import annotations

import configparser
import json
import tomllib
from pathlib import Path

import yaml

#: The formats checked, by file suffix.
CHECKED = {".json": "JSON", ".jsonl": "JSON Lines", ".ndjson": "JSON Lines", ".yaml": "YAML", ".yml": "YAML",
           ".toml": "TOML", ".ini": "INI"}


def format_problem(path: str | Path, content: str) -> str | None:
    """"is not valid JSON (line 1, column 27: expecting property name ...)" -- or None when it parses or is not checked."""
    kind = CHECKED.get(Path(str(path)).suffix.lower())
    if kind is None:
        return None
    text = str(content or "")
    if not text.strip():
        return None if kind in {"YAML", "INI", "TOML"} else f"is empty, so it holds no {kind}"
    try:
        if kind == "JSON":
            json.loads(text)
        elif kind == "JSON Lines":
            for number, line in enumerate(text.splitlines(), 1):
                if line.strip():
                    try:
                        json.loads(line)
                    except json.JSONDecodeError as exc:
                        return f"is not valid JSON Lines (line {number}: {_lower(exc.msg)})"
        elif kind == "YAML":
            for _document in yaml.safe_load_all(text):
                pass
        elif kind == "TOML":
            tomllib.loads(text)
        else:
            configparser.ConfigParser(interpolation=None, strict=True).read_string(text)
    except json.JSONDecodeError as exc:
        return f"is not valid JSON (line {exc.lineno}, column {exc.colno}: {_lower(exc.msg)})"
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"line {mark.line + 1}, column {mark.column + 1}: " if mark is not None else ""
        return f"is not valid YAML ({where}{_lower(getattr(exc, 'problem', None) or str(exc).splitlines()[0])})"
    except tomllib.TOMLDecodeError as exc:
        return f"is not valid TOML ({_lower(str(exc))})"
    except configparser.Error as exc:
        return f"is not a valid INI file ({_lower(str(exc).splitlines()[0])})"
    return None


def damaged_note(name: str, problem: str) -> str:
    """The sentence a reply adds about a damaged file it read."""
    return (f"Note: {name} {problem}, so a program that reads it would fail; what I read from it may not be what "
            "that program sees.")


def _lower(message: str) -> str:
    text = " ".join(str(message or "").split()).rstrip(".")
    return text[:1].lower() + text[1:] if text else "it does not parse"
