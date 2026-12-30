"""Exact calculation in a sandbox: short Python programs a model writes to count, enumerate, search or check.

Four walls, because the code comes from a model. The source is checked first: only pure-computation modules may be
imported, and no file, process, network, reflection or double-underscore access. It then runs in a separate isolated
interpreter (``python -I``) in an empty temporary folder, with a reduced set of builtins, where an import hands over a
front for the module that carries its calculation names and nothing else. Windows holds that process to one process and
a fixed amount of memory. And it is stopped after a time limit. Nothing a model writes runs inside HAYAT's own process,
and this is not the general Python tool (``app/tools/python_runner.py``), which works on the owner's files under his
permissions.

The fronts and the process limit are from 2026-12-09: until then ``collections._sys.modules["os"]``,
``statistics.sys`` and ``operator.attrgetter("__globals__")`` all passed the source check and reached the rest of
Python from inside.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

#: What a program may import, and the names it then finds there: None is every public name that is not a module.
#: Left out on purpose, because each reaches an attribute or runs text by a name the source check cannot see:
#: typing.get_type_hints and get_args (a string annotation is evaluated), string.Formatter, functools.update_wrapper,
#: dataclasses.make_dataclass, abc.ABCMeta. operator.attrgetter and methodcaller are replaced by guarded ones.
EXPOSED: dict[str, list[str] | None] = {
    "math": None, "itertools": None, "heapq": None, "bisect": None, "re": None, "fractions": ["Fraction"],
    "decimal": None, "statistics": None, "operator": None, "collections": None, "collections.abc": None,
    "array": ["array", "typecodes"], "__future__": None, "copy": ["copy", "deepcopy", "replace"],
    "functools": ["cache", "lru_cache", "reduce", "partial", "cmp_to_key", "total_ordering", "cached_property"],
    "string": ["ascii_letters", "ascii_lowercase", "ascii_uppercase", "capwords", "digits", "hexdigits", "octdigits",
               "printable", "punctuation", "whitespace"],
    "typing": ["Any", "AnyStr", "Callable", "ClassVar", "Collection", "Counter", "DefaultDict", "Deque", "Dict", "Final",
               "FrozenSet", "Generator", "Generic", "Hashable", "Iterable", "Iterator", "List", "Literal", "Mapping",
               "MutableMapping", "MutableSequence", "MutableSet", "NamedTuple", "Never", "NewType", "NoReturn",
               "Optional", "OrderedDict", "Protocol", "Self", "Sequence", "Set", "Sized", "SupportsFloat",
               "SupportsIndex", "SupportsInt", "Text", "Tuple", "Type", "TypeAlias", "TypeVar", "TypedDict", "Union",
               "cast", "overload"],
    "dataclasses": ["KW_ONLY", "InitVar", "asdict", "astuple", "dataclass", "field", "fields", "is_dataclass",
                    "replace"],
    "enum": ["Enum", "Flag", "IntEnum", "IntFlag", "StrEnum", "auto", "unique"],
    "abc": ["ABC", "abstractmethod"],
    "datetime": ["MAXYEAR", "MINYEAR", "UTC", "date", "datetime", "time", "timedelta", "timezone"],
    "calendar": ["Calendar", "day_abbr", "day_name", "isleap", "leapdays", "month_abbr", "month_name", "monthcalendar",
                 "monthrange", "weekday"],
    "sys": ["float_info", "maxsize", "setrecursionlimit"],
    # Texts read apart, no files: csv takes lines, json takes a text.
    # "csv.DictReader(io.StringIO(data))" is how most programs read a table they hold as a text; refused, it was written once more (exam, 29 December 2026). io.open and FileIO are not there.
    "csv": ["DictReader", "reader"], "json": ["loads", "dumps"], "io": ["StringIO"],
    # Calculation too, refused until 28 December 2026: each refusal cost the brain another round, and without time zones it went by offsets out of its head.
    # From each only what calculates; random's SystemRandom, zoneinfo's search path and whatever else asks the system are left out.
    "random": ["Random", "random", "randint", "randrange", "choice", "choices", "shuffle", "sample", "uniform", "seed", "gauss", "normalvariate", "expovariate", "triangular", "betavariate",
               "binomialvariate", "lognormvariate"],
    "zoneinfo": ["ZoneInfo", "ZoneInfoNotFoundError", "available_timezones"],
    "hashlib": ["md5", "sha1", "sha224", "sha256", "sha384", "sha512", "sha3_224", "sha3_256", "sha3_384", "sha3_512", "blake2b", "blake2s"],
    "unicodedata": ["lookup", "name", "category", "normalize", "is_normalized", "numeric", "decimal", "digit", "bidirectional", "combining", "decomposition", "east_asian_width", "mirrored"],
    "textwrap": ["wrap", "fill", "shorten", "dedent", "indent"], "difflib": ["SequenceMatcher", "get_close_matches", "ndiff", "unified_diff"],
    "graphlib": ["TopologicalSorter", "CycleError"], "cmath": None, "colorsys": None, "numbers": None, "struct": ["pack", "unpack", "calcsize"], "binascii": ["hexlify", "unhexlify", "crc32"],
    "base64": ["b64encode", "b64decode", "b32encode", "b32decode", "b16encode", "b16decode", "urlsafe_b64encode", "urlsafe_b64decode"],
}
ALLOWED_MODULES = frozenset(name.split(".")[0] for name in EXPOSED)
FORBIDDEN_NAMES = frozenset({
    "open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "input", "breakpoint", "exit",
    "quit", "help", "memoryview", "getattr", "setattr", "delattr", "__builtins__", "__loader__", "__spec__",
})
_REMOVED_BUILTINS = ("open", "exec", "eval", "compile", "input", "breakpoint", "exit", "quit", "help", "memoryview",
                     "globals", "locals", "vars", "getattr", "setattr", "delattr", "copyright", "credits", "license",
                     "__loader__", "__spec__")
#: The special methods a class may define and call (super().__init__(...)). Every other double-underscore name reaches
#: past the program: __globals__, __subclasses__, __dict__, __match_args__, __class__...
_SPECIAL = frozenset({f"__{name}__" for name in (
    "init post_init name slots str repr format hash bool len iter next reversed contains getitem setitem delitem missing "
    "call enter exit eq ne lt le gt ge add radd iadd sub rsub isub mul rmul imul matmul truediv rtruediv floordiv "
    "rfloordiv mod rmod divmod pow rpow neg pos abs invert and or xor rand ror rxor lshift rshift int float index "
    "round trunc floor ceil complex copy deepcopy").split()})
#: A generator's or an exception's own frame leads out of the program to the code that runs it.
_FRAMES = frozenset({
    "gi_frame", "gi_code", "gi_yieldfrom", "cr_frame", "cr_code", "cr_await", "cr_origin", "ag_frame", "ag_code",
    "ag_await", "tb_frame", "tb_next", "tb_lasti", "f_back", "f_builtins", "f_code", "f_globals", "f_locals",
    "f_generator", "f_trace"})
#: What one calculation may use. A program that asks for more stops with a MemoryError.
MEMORY_LIMIT = 1024 * 1024 * 1024


#: Harmless ways of writing what is allowed anyway: __import__('datetime') for a module a program may import, exit() as a line of its own.
_IMPORTED_IN_PLACE = re.compile(r"""\b__import__\(\s*(["'])([a-z_]+(?:\.[a-z_]+)?)\1\s*\)""")
_ENDS_ITSELF = re.compile(r"(?m)^(?P<before>[ \t]*(?:(?:if|elif|for|while)\b[^\n#\"']*:[ \t]*|else:[ \t]*)?)(?:sys\.)?(?:exit|quit)\(\s*\d?\s*\)[ \t]*$")


def in_plain_form(code: str) -> str:
    """The program with these two written the usual way. "cutoff = start + __import__('datetime').timedelta(minutes=60)" was refused, and 2,000 characters were written
    again for it (28 December 2026). Everything else stays as it is, and the check of the source comes after this."""
    named = list(dict.fromkeys(found[2] for found in _IMPORTED_IN_PLACE.finditer(code) if found[2] in EXPOSED))
    for name in named:
        code = re.sub(rf"""\b__import__\(\s*(["']){re.escape(name)}\1\s*\)""", "imported_" + name.split(".")[0], code)
    code = _ENDS_ITSELF.sub(lambda found: found["before"] + "raise SystemExit", code)
    return "".join(f"import {name} as imported_{name.split('.')[0]}\n" for name in named if "." not in name) + code


def _hidden(name: str | None) -> bool:
    """A name that reaches past the program itself. A class's own private "__count" does not."""
    text = str(name or "")
    special = len(text) > 4 and text.startswith("__") and text.endswith("__")
    return text in _FRAMES or (special and text not in _SPECIAL)


def check_source(code: str) -> str | None:
    """Why this code may not run, or None."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as exc:
        return f"syntax error: {getattr(exc, 'msg', exc)} (line {getattr(exc, 'lineno', '?')})"
    except RecursionError:
        return "syntax error: nested too deeply"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_MODULES:
                    return f"imports {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_MODULES:
                return f"imports from {node.module or 'its own folder'}"
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_NAMES or _hidden(node.id):
                return f"uses {node.id}"
        elif isinstance(node, ast.Attribute):
            if _hidden(node.attr):
                return f"touches {node.attr}"
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if _hidden(node.name):
                return f"defines {node.name}"
        elif isinstance(node, ast.MatchClass):
            # "case object(__globals__=found)" reads an attribute without an attribute node.
            if hidden := [name for name in node.kwd_attrs if name.startswith("_") or name in _FRAMES]:
                return f"touches {hidden[0]}"
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            if hidden := [name for name in node.names if _hidden(name)]:
                return f"uses {hidden[0]}"
        elif isinstance(node, (ast.keyword, ast.arg)):
            if _hidden(node.arg):
                return f"uses {node.arg}"
    return None


_PRELUDE = r'''
import json, sys
import builtins as _b
_real_import, _real_type = _b.__import__, type

def _guard(name):
    if any(part[:1] == "_" or part in FRAMES for part in str(name).split(".")):
        raise AttributeError("not available in the calculation sandbox: " + str(name))
    return name

def _attrgetter(*names):
    return _real_import("operator").attrgetter(*[_guard(name) for name in names])

def _methodcaller(name, /, *args, **kwargs):
    return _real_import("operator").methodcaller(_guard(name), *args, **kwargs)

def _wraps(wrapped, *args, **kwargs):
    return lambda wrapper: wrapper

_REPLACED = {("operator", "attrgetter"): _attrgetter, ("operator", "methodcaller"): _methodcaller,
             ("functools", "wraps"): _wraps}
_fronts = {}

def _front(name):
    """A stand-in for a module: its calculation names, and neither its own imports nor anything that reflects."""
    if name not in _fronts:
        _real_import(name)
        module, kind = sys.modules[name], _real_type(sys)
        names = EXPOSED[name]
        if name == "zoneinfo" and TIME_ZONES:
            module.reset_tzpath([TIME_ZONES])       # -I starts without the packages: where the table of time zones lies is told from outside
        if names is None:
            names = list(getattr(module, "__all__", None) or [key for key in dir(module) if key[:1] != "_"])
        front = kind(name + " (calculation sandbox)")
        for key in names:
            if hasattr(module, key):
                value = getattr(module, key)
                if not isinstance(value, kind):
                    setattr(front, key, value)
        for (owner, key), value in _REPLACED.items():
            if owner == name:
                setattr(front, key, value)
        _fronts[name] = front
        for inner in EXPOSED:
            if inner.startswith(name + "."):
                setattr(front, inner[len(name) + 1:], _front(inner))
    return _fronts[name]

def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name in ("_strptime", "time"):       # datetime's own, asked for through this hook when it reads or writes a date
        return _real_import(name)
    if level or name not in EXPOSED:
        raise ImportError("not allowed: " + name)
    return _front(name if fromlist else name.split(".")[0])

def _type(thing):
    kind = _real_type(thing)
    if issubclass(kind, _real_type):
        raise TypeError("the type of a type is not available in the calculation sandbox")
    return kind

safe = {k: getattr(_b, k) for k in dir(_b) if k not in REMOVED}
safe["__import__"], safe["type"] = _guarded_import, _type
'''


def _time_zones() -> str:
    """The folder with the table of time zones (Windows has none of its own); "" when it is not installed."""
    found = importlib.util.find_spec("tzdata")
    place = next(iter(found.submodule_search_locations or []), "") if found is not None else ""
    return str(Path(place) / "zoneinfo") if place and (Path(place) / "zoneinfo").is_dir() else ""


_SETTINGS = ("REMOVED = " + repr(_REMOVED_BUILTINS) + "\nEXPOSED = " + repr(EXPOSED) + "\nFRAMES = "
             + repr(sorted(_FRAMES)) + "\nTIME_ZONES = " + repr(_time_zones()) + "\n")

#: Ready for a program HAYAT's brain writes. ``Round`` is walked along, so no date or place is turned into a number and back:
#: in made-up calendars that conversion was off by one in every third program (field exam, 2026-12-23). ``_seen`` tells the
#: values behind an assertion that failed.
READY = r"""
class _Name(str):
    # The place of a round with one place for each name: read as the name, taken apart as (name, number).
    number = 1

    def __iter__(self):
        return iter((str(self), self.number))

    def __getitem__(self, at):
        return (str(self), self.number)[at]


class Round:
    def __init__(self, parts):
        self.parts = [part if isinstance(part, (tuple, list)) else (part, 1) for part in parts]
        self.single = all(count == 1 for _, count in self.parts)
        self.places, used = [], {}
        for name, count in self.parts:                  # a name that comes again goes on counting: ("night", 2)
            self.places += [(str(name), used.get(name, 0) + number) for number in range(1, count + 1)]
            used[name] = used.get(name, 0) + count
        self.told = 0

    def __len__(self):
        return len(self.places)

    def index(self, place):
        if isinstance(place, _Name):
            place = (str(place), place.number)
        elif not isinstance(place, (tuple, list)):
            place = (place, 1)
        if len(place) == 2 and tuple(place) not in self.places and (place[1], place[0]) in self.places:
            place = (place[1], place[0])
        if tuple(place) not in self.places:
            raise ValueError(f"{place!r} is no place of this round: its parts are {self.parts}")
        return self.places.index(tuple(place))

    def shown(self, place):
        if not self.single:
            return place
        name = _Name(place[0])
        name.number = place[1]
        return name

    def way(self, start, steps):
        found, at, sign = [], self.index(start), 1 if steps >= 0 else -1
        rounds, rest = divmod(abs(steps), len(self.places))
        for _ in range(rest):
            at = (at + sign) % len(self.places)
            name, number = self.places[at]
            if found and found[-1][0] == name and found[-1][2] + sign == number:
                found[-1][2] = number
            else:
                found.append([name, number, number])
        whole = [f"{rounds} whole rounds of {len(self.places)}"] if rounds else []
        return ", ".join([*whole, *(name if self.single else f"{name} {first}-{last} ({abs(last - first) + 1})" for name, first, last in found[:40])])

    def tell(self, text):
        self.told += 1
        if self.told <= 6:
            print(text)

    def move(self, start, steps):
        end = self.places[(self.index(start) + steps) % len(self.places)]
        self.tell(f"{steps} steps from {start}: {self.way(start, steps)} -> {self.shown(end)}")
        return self.shown(end)

    def steps(self, first, second):
        count = (self.index(second) - self.index(first)) % len(self.places)
        self.tell(f"from {first} to {second}: {self.way(first, count)} = {count} steps")
        return count


def _seen(*pairs):
    told = []
    for text, value in zip(pairs[::2], pairs[1::2]):
        try:
            told.append(f"{text} is {repr(value())[:120]}")
        except Exception as exc:
            told.append(f"{text} fails with {type(exc).__name__}: {str(exc)[:80]}")
    return "; ".join(told)
"""

SNIPPET = _SETTINGS + _PRELUDE + r'''
import io, contextlib, os
code = open(sys.argv[1], encoding="utf-8").read()
given = json.load(open(os.path.join(os.path.dirname(sys.argv[1]), "data.json"), encoding="utf-8"))
ready = os.path.join(os.path.dirname(sys.argv[1]), "ready.py")
out = io.StringIO()
try:
    with contextlib.redirect_stdout(out):
        space = {**given, "__builtins__": safe, "__name__": "__main__"}
        if os.path.exists(ready):
            exec(compile(open(ready, encoding="utf-8").read(), "<ready>", "exec"), space)
        exec(compile(code, "<tool>", "exec"), space)
except SystemExit:
    pass                                            # it ended itself, as programs do
except BaseException as exc:
    line, step = None, exc.__traceback__
    while step is not None:
        if step.tb_frame.f_code.co_filename == "<tool>":
            line = step.tb_lineno
        step = step.tb_next
    out.write("\n" + type(exc).__name__ + ": " + str(exc)[:300] + (f" (line {line})" if line else ""))
sys.stdout.write(out.getvalue()[-4000:])
'''

TESTS = _SETTINGS + _PRELUDE + r'''
payload = json.load(open(sys.argv[1], encoding="utf-8"))
space = {"__builtins__": safe, "__name__": "candidate"}
sys.setrecursionlimit(20000)
def plain(value):
    return json.loads(json.dumps(value, default=lambda o: repr(o)))
try:
    exec(compile(payload["code"], "<candidate>", "exec"), space)
except BaseException as exc:
    print(json.dumps({"loaded": False, "error": type(exc).__name__ + ": " + str(exc)[:200]}))
    sys.exit(0)
passed, first = 0, None
for test in payload["tests"]:
    name = test["fn"] or payload["entry"]
    try:
        got = plain(space[name](*test["args"]))
    except BaseException as exc:
        got = {"raises": type(exc).__name__}
    if got == test["expected"]:
        passed += 1
    elif first is None:
        first = {"fn": name, "args": test["args"], "expected": test["expected"], "got": got}
print(json.dumps({"loaded": True, "passed": passed, "total": len(payload["tests"]), "first_failure": first}))
'''


def _interpreter() -> str:
    """The Python the sandbox runs on: the one behind the project's environment, which needs none of its packages.

    A Windows virtual environment's python.exe only starts the real one, which a limit of one process would stop.
    """
    base = getattr(sys, "_base_executable", "") or sys.executable
    return base if os.path.exists(base) else sys.executable


def _isolated(script: str, files: dict[str, str], timeout: float) -> subprocess.CompletedProcess | None:
    from app.safety.process_limits import MemoryJob

    with tempfile.TemporaryDirectory(prefix="hayat-compute-", ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        (work / "runner.py").write_text(script, encoding="utf-8")
        for name, text in files.items():
            (work / name).write_text(text, encoding="utf-8")
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "PATH", "TEMP", "TMP") if key in os.environ}
        # No console window flashes up beside the desktop window, and the brain keeps the processor first.
        quiet = (getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
                 if os.name == "nt" else 0)
        process = subprocess.Popen([_interpreter(), "-I", "-X", "utf8", str(work / "runner.py"),
                                    str(work / next(iter(files)))],
                                   cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                   creationflags=quiet)
        job = None
        try:
            job = MemoryJob(process, MEMORY_LIMIT, processes=1)
            out, err = process.communicate(timeout=timeout)
            return subprocess.CompletedProcess(process.args, process.returncode, out, err)
        except subprocess.TimeoutExpired:
            return None
        finally:
            if job is not None:
                job.close()
            if process.poll() is None:
                process.kill()
            try:
                process.communicate(timeout=5)
            except (subprocess.TimeoutExpired, ValueError, OSError):
                pass


def run_snippet(code: str, timeout: float = 20.0, data: dict[str, Any] | None = None, *, ready: bool | str = False) -> str:
    """Run a model's calculation and return what it printed (or why it was refused or stopped). ``ready`` puts the classes
    and functions of READY at its hand, or those of a source of HAYAT's own (app/solver_kit.py).

    ``data`` are values the program finds under their names (a file's text to count in): plain JSON, so nothing but
    text, numbers, lists and dictionaries ever crosses into the sandbox."""
    if any(not name.isidentifier() or name.startswith("_") for name in data or {}):
        raise ValueError("A name for the program's data is a plain word.")
    code = in_plain_form(code)
    reason = check_source(code)
    if reason:
        _recorded(False, error=f"refused before running: {reason}")
        return f"Refused before running: {reason}. Only pure calculation with the standard library is allowed."
    files = {"code.py": code, "data.json": json.dumps(data or {}, ensure_ascii=False)}
    done = _isolated(SNIPPET, {**files, "ready.py": ready if isinstance(ready, str) else READY} if ready else files, timeout)
    if done is None:
        _recorded(False, error=f"stopped after {timeout:.0f} seconds")
        return f"Stopped: the code ran longer than {timeout:.0f} seconds."
    printed = (done.stdout or "") or "(the code printed nothing; print the values you need)"
    _recorded(done.returncode == 0, error="" if done.returncode == 0 else (done.stderr or "")[-200:], output=printed)
    return printed


def _recorded(ok: bool, *, error: str = "", output: str = "") -> None:
    """A calculation runs outside the tool registry; the execution record still has to know (app/execution_truth.py)."""
    try:
        from app.execution_truth import record

        record("python_calculation", "compute_sandbox", ok, error=error, output=output)
    except Exception:
        # Bookkeeping must never be the reason a calculation fails.
        from app.logging import log_swallowed

        log_swallowed(logging.getLogger(__name__), "recording a calculation in the execution record")


def run_tests(code: str, tests: list[dict], entry: str | None, timeout: float = 30.0) -> dict:
    """Run a model's code against hidden tests: {"loaded", "passed", "total", "first_failure"|"error"}."""
    reason = check_source(code)
    if reason:
        return {"loaded": False, "error": f"refused before running: {reason}", "passed": 0, "total": len(tests)}
    done = _isolated(TESTS, {"payload.json": json.dumps({"code": code, "tests": tests, "entry": entry})}, timeout)
    if done is None:
        return {"loaded": True, "error": f"timed out after {timeout:.0f} s", "passed": 0, "total": len(tests)}
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if not lines:
        return {"loaded": False, "error": (done.stderr or "no output")[-300:], "passed": 0, "total": len(tests)}
    result = json.loads(lines[-1])
    result.setdefault("passed", 0)
    result.setdefault("total", len(tests))
    return result
