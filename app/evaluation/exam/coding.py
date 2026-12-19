"""Coding: small multi-file projects. A bug planted in one module shows up through another, a feature has to be
wired through several files, and a question asks what the code really returns.

Every expected value comes from running the reference code in this process (the exam's own code, never HAYAT's),
and a task is only used when its visible test fails on the code HAYAT is given and passes on the reference. Grading
runs a hidden test (more cases, the edge cases) on the folder as HAYAT left it, in a separate Python process, and
checks that the visible test file was not edited.
"""
from __future__ import annotations

import builtins
import hashlib
import re
import subprocess
import sys
import types
from pathlib import Path

from app.evaluation.exam.core import Check, family, has_number, pick

HEADER = "import pathlib, sys\nsys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))\n"

# ------------------------------------------------------------------------------------------------ the projects

SHOP = {
    "money.py": '''"""Money helpers. Amounts are whole cents."""


def round_half_up(value):
    """Round a non-negative amount of cents to a whole cent, halves up."""
    return int(value + 0.5)


def fmt(cents):
    """Cents as dollars: 1234 -> "$12.34"."""
    return f"${cents // 100}.{cents % 100:02d}"
''',
    "pricing.py": '''"""Discount codes and sales tax."""
from money import round_half_up

TAX_RATE = @@TAX@@
#: code -> percent off
CODES = {"@@CODE_A@@": @@PCT_A@@, "@@CODE_B@@": @@PCT_B@@}
#: a code only applies from this subtotal (cents)
THRESHOLD = @@THRESHOLD@@


def discount(subtotal, code):
    """Cents taken off by a code: nothing for an unknown code or below the threshold."""
    if code not in CODES or subtotal < THRESHOLD:
        return 0
    return round_half_up(subtotal * CODES[code] / 100)


def with_tax(cents):
    """The amount with sales tax added, to the cent."""
    return round_half_up(cents * (1 + TAX_RATE))
''',
    "cart.py": '''"""A shopping cart: lines of (unit price in cents, quantity)."""
from money import fmt
from pricing import discount, with_tax


class Cart:
    def __init__(self):
        self.lines = {}

    def add(self, name, price_cents, qty=1):
        if name in self.lines:
            self.lines[name][1] += qty
        else:
            self.lines[name] = [price_cents, qty]

    def subtotal(self):
        return sum(price * qty for price, qty in self.lines.values())

    def total(self, code=None):
        """The discount comes off first, then tax is added."""
        net = self.subtotal() - discount(self.subtotal(), code)
        return with_tax(net)

    def receipt(self, code=None):
        lines = [f"{name} x{qty}: {fmt(price * qty)}" for name, (price, qty) in sorted(self.lines.items())]
        off = discount(self.subtotal(), code)
        if off:
            lines.append(f"discount {code}: -{fmt(off)}")
        lines.append(f"total: {fmt(self.total(code))}")
        return "\\n".join(lines)
''',
}

SHOP_BUGS = (
    ("money.py", "return int(value + 0.5)", "return int(value)", "rounding truncates"),
    ("pricing.py", "subtotal < THRESHOLD", "subtotal <= THRESHOLD", "threshold boundary"),
    ("cart.py", "net = self.subtotal() - discount(self.subtotal(), code)\n        return with_tax(net)",
     "return with_tax(self.subtotal()) - discount(self.subtotal(), code)", "tax before discount"),
    ("money.py", "{cents % 100:02d}", "{cents % 100}", "cents not zero-padded"),
    ("cart.py", "self.lines[name][1] += qty", "self.lines[name] = [price_cents, qty]", "repeat adds overwrite"),
)

PLAN = {
    "graph.py": '''"""Task dependencies: {task: [the tasks it needs first]}."""


def order(needs):
    """Every task after the tasks it needs. Among tasks ready at the same time, alphabetical order.
    A cycle raises ValueError."""
    remaining = {task: set(deps) for task, deps in needs.items()}
    for deps in list(remaining.values()):
        for dep in deps:
            remaining.setdefault(dep, set())
    done = []
    while remaining:
        ready = sorted(task for task, deps in remaining.items() if not deps)
        if not ready:
            raise ValueError("the plan has a cycle")
        task = ready[0]
        done.append(task)
        del remaining[task]
        for deps in remaining.values():
            deps.discard(task)
    return done
''',
    "timing.py": '''"""When tasks can start and when the plan finishes. days: {task: how many days it takes}."""
from graph import order


def starts(days, needs):
    """The earliest day each task can start: when the last task it needs has finished."""
    begin = {}
    for task in order(needs):
        begin[task] = max((begin[dep] + days[dep] for dep in needs.get(task, ())), default=0)
    return begin


def finish(days, needs):
    """The day the whole plan is finished."""
    begin = starts(days, needs)
    return max(begin[task] + days[task] for task in begin)
''',
    "report.py": '''"""A one-line summary of a plan."""
from timing import finish, starts


def critical_path(days, needs):
    """The chain of tasks that sets the finish day, first to last. Ties go to the alphabetically first task."""
    begin = starts(days, needs)
    end = finish(days, needs)
    last = min(task for task in begin if begin[task] + days[task] == end)
    path = [last]
    while needs.get(path[-1]):
        before = [dep for dep in needs[path[-1]] if begin[dep] + days[dep] == begin[path[-1]]]
        path.append(min(before))
    return list(reversed(path))


def summary(days, needs):
    return f"finish: day {finish(days, needs)}; critical: {' -> '.join(critical_path(days, needs))}"
''',
}

PLAN_BUGS = (
    ("graph.py", "task = ready[0]", "task = ready[-1]", "ready tasks taken in reverse order"),
    ("timing.py", "begin[task] = max(", "begin[task] = min(", "starts after the first dependency"),
    ("timing.py", "return max(begin[task] + days[task] for task in begin)",
     "return max(begin[task] + days[task] - 1 for task in begin)", "finish day off by one"),
    ("report.py", "path.append(min(before))", "path.append(max(before))", "critical-path ties reversed"),
    ("graph.py", 'raise ValueError("the plan has a cycle")', "break", "a cycle is silently cut"),
)

GRADES = {
    "parse.py": '''"""Reading score sheets: one "name, score" per line; blank lines and # comments are skipped."""


def rows(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, score = line.split(",")
        out.append((name.strip(), int(score)))
    return out
''',
    "calc.py": '''"""Score arithmetic."""

#: (lowest score for the letter, letter), best first
CUTS = [(@@A@@, "A"), (@@B@@, "B"), (@@C@@, "C"), (@@D@@, "D")]


def mean(scores):
    return round(sum(scores) / len(scores), 1)


def median(scores):
    ordered = sorted(scores)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def letter(score):
    for cut, grade in CUTS:
        if score >= cut:
            return grade
    return "F"
''',
    "table.py": '''"""The score table: best first, ties by name."""
from calc import letter, mean, median
from parse import rows


def render(text):
    data = sorted(rows(text), key=lambda row: (-row[1], row[0]))
    lines = [f"{name}: {score} ({letter(score)})" for name, score in data]
    scores = [score for _, score in data]
    lines.append(f"mean {mean(scores)}, median {median(scores)}")
    return "\\n".join(lines)
''',
}

GRADES_BUGS = (
    ("calc.py", "return (ordered[mid - 1] + ordered[mid]) / 2", "return ordered[mid]", "even median takes the upper"),
    ("calc.py", "if score >= cut:", "if score > cut:", "letter boundaries exclusive"),
    ("parse.py", "out.append((name.strip(), int(score)))", "out.append((name, int(score)))", "names not stripped"),
    ("table.py", "key=lambda row: (-row[1], row[0])", "key=lambda row: -row[1]", "ties keep file order"),
    ("calc.py", "round(sum(scores) / len(scores), 1)", "round(sum(scores) // len(scores), 1)", "mean floors"),
)

# ------------------------------------------------------------------------------------- loading and running code


def load(sources: dict[str, str]) -> dict[str, types.ModuleType]:
    """The project's modules, importing each other by plain name, loaded into this process without touching
    sys.modules. Only ever the exam's own reference or mutant code."""
    modules: dict[str, types.ModuleType] = {}

    def importer(name, globals=None, locals=None, fromlist=(), level=0):
        base = name.split(".")[0]
        if f"{base}.py" in sources:
            return modules.get(base) or _load(base)
        return builtins.__import__(name, globals, locals, fromlist, level)

    def _load(base: str) -> types.ModuleType:
        module = types.ModuleType(base)
        module.__dict__["__builtins__"] = {**builtins.__dict__, "__import__": importer}
        modules[base] = module
        exec(compile(sources[f"{base}.py"], f"{base}.py", "exec"), module.__dict__)  # noqa: S102
        return module

    for file in sources:
        if file.endswith(".py") and not file.startswith("test_") and file[:-3] not in modules:
            _load(file[:-3])
    return modules


def _outcome(fn, *args):
    try:
        return ("ok", fn(*args))
    except Exception as exc:  # noqa: BLE001 - the exception's type is the outcome being compared
        return ("raises", type(exc).__name__)


def _mutate(sources: dict[str, str], bug: tuple) -> dict[str, str]:
    file, old, new, _ = bug
    if sources[file].count(old) != 1:
        raise ValueError(f"mutation {bug[3]!r} does not match exactly once in {file}")
    return {**sources, file: sources[file].replace(old, new)}


def _fill(template: dict[str, str], values: dict[str, object]) -> dict[str, str]:
    out = {}
    for name, text in template.items():
        for key, value in values.items():
            text = text.replace(f"@@{key}@@", str(value))
        out[name] = text
    return out


# --------------------------------------------------------------------------------------------- scenarios

def _shop_values(rng) -> dict:
    codes = rng.sample(("SAVE10", "WELCOME", "SPRING", "FRIEND", "VIP", "LOYAL"), 2)
    return {"TAX": pick(rng, ("0.07", "0.08", "0.0625", "0.095", "0.13")), "CODE_A": codes[0],
            "PCT_A": pick(rng, (5, 10, 12, 15)), "CODE_B": codes[1], "PCT_B": pick(rng, (20, 25, 30)),
            "THRESHOLD": rng.randrange(20, 80) * 100}


def _shop_cases(rng, values: dict, count: int) -> list:
    items = ("pen", "pad", "ink", "tape", "clip", "glue", "card", "file")
    cases = []
    for k in range(count):
        adds = []
        for name in rng.sample(items, rng.randrange(2, 5)):
            adds.append((name, rng.randrange(105, 2999), rng.randrange(1, 4)))
        if k % 3 == 1:                                  # the same item added twice
            adds.append((adds[0][0], adds[0][1], rng.randrange(1, 3)))
        code = pick(rng, (None, values["CODE_A"], values["CODE_B"], "NOPE"))
        if k % 4 == 2:                                  # exactly at the threshold
            adds = [("gift", values["THRESHOLD"], 1)]
            code = values["CODE_A"]
        cases.append((adds, code))
    return cases


def _shop_run(modules, case) -> dict:
    adds, code = case
    cart = modules["cart"].Cart()
    for name, price, qty in adds:
        cart.add(name, price, qty)
    return {"subtotal": _outcome(cart.subtotal), "total": _outcome(cart.total, code),
            "receipt": _outcome(cart.receipt, code)}


def _shop_assert(case, expected: dict) -> str:
    adds, code = case
    lines = [f"cart = make({adds!r})"]
    for key, call in (("subtotal", "cart.subtotal()"), ("total", f"cart.total({code!r})"),
                      ("receipt", f"cart.receipt({code!r})")):
        lines.append(f"assert {call} == {expected[key][1]!r}, {call}")
    return "\n".join(lines)


SHOP_PRELUDE = ("from cart import Cart\n\n\ndef make(adds):\n    cart = Cart()\n    for name, price, qty in adds:\n"
                "        cart.add(name, price, qty)\n    return cart\n\n\n")


def _plan_values(rng) -> dict:
    return {}


def _plan_case(rng) -> tuple:
    names = rng.sample(("design", "survey", "permits", "frame", "wiring", "roof", "paint", "floors", "audit",
                        "budget", "order", "install"), rng.randrange(5, 8))
    needs = {task: [] for task in names}             # every task is listed, with or without prerequisites
    for i, task in enumerate(names):
        earlier = names[:i]
        if earlier and rng.random() < 0.85:
            needs[task] = sorted(rng.sample(earlier, min(len(earlier), rng.randrange(1, 3))))
    days = {task: rng.randrange(1, 6) for task in names}
    if rng.random() < 0.5 and len(names) >= 3:          # a tie on the critical path
        days[names[1]] = days[names[0]]
    return days, needs


def _plan_cases(rng, values, count) -> list:
    cases = [_plan_case(rng) for _ in range(count)]
    cycle = rng.sample(("alpha", "beta", "gamma", "delta"), 3)
    cases.append(({t: 1 for t in cycle}, {cycle[0]: [cycle[2]], cycle[1]: [cycle[0]], cycle[2]: [cycle[1]]}))
    return cases


def _plan_run(modules, case) -> dict:
    days, needs = case
    return {"order": _outcome(modules["graph"].order, needs), "finish": _outcome(modules["timing"].finish, days, needs),
            "summary": _outcome(modules["report"].summary, days, needs)}


def _plan_assert(case, expected: dict) -> str:
    days, needs = case
    lines = [f"days, needs = {days!r}, {needs!r}"]
    for key, call in (("order", "order(needs)"), ("finish", "finish(days, needs)"),
                      ("summary", "summary(days, needs)")):
        kind, value = expected[key]
        if kind == "ok":
            lines.append(f"assert {call} == {value!r}, {call}")
        else:
            lines.append(f"try:\n    {call}\nexcept {value}:\n    pass\nelse:\n    raise AssertionError("
                         f"'{call} should raise {value}')")
    return "\n".join(lines)


PLAN_PRELUDE = "from graph import order\nfrom report import summary\nfrom timing import finish\n\n"


def _grades_values(rng) -> dict:
    a = rng.randrange(85, 94)
    b, c = a - rng.randrange(8, 13), a - rng.randrange(19, 26)
    return {"A": a, "B": b, "C": c, "D": c - rng.randrange(8, 13)}


def _grades_case(rng, values, k) -> str:
    names = rng.sample(("Ana", "Bo", "Cy", "Dee", "Eli", "Fay", "Gus", "Hal", "Ivy", "Jo", "Kai", "Lu"),
                       rng.randrange(4, 8))
    cuts = [values[x] for x in "ABCD"]
    scores = [pick(rng, cuts) if rng.random() < 0.4 else rng.randrange(35, 100) for _ in names]
    if k % 2 == 0 and len(names) % 2:                   # an even count, so the median averages two
        names.append("Max")
        scores.append(rng.randrange(35, 100))
    if k % 3 == 0:                                      # a tie, written out of alphabetical order
        names[0], names[-1] = sorted([names[0], names[-1]], reverse=True)
        scores[-1] = scores[0]
    lines = ["# score sheet"] + [f"{n}{' ' * rng.randrange(0, 2)},{' ' * rng.randrange(0, 2)}{s}"
                                 f"{' ' * rng.randrange(0, 2)}" for n, s in zip(names, scores)]
    if rng.random() < 0.5:
        lines.insert(rng.randrange(1, len(lines)), "")
    return "\n".join(lines) + "\n"


def _grades_cases(rng, values, count) -> list:
    return [_grades_case(rng, values, k) for k in range(count)]


def _grades_run(modules, case) -> dict:
    return {"render": _outcome(modules["table"].render, case), "rows": _outcome(modules["parse"].rows, case)}


def _grades_assert(case, expected: dict) -> str:
    return "\n".join([f"text = {case!r}"] + [f"assert {call} == {expected[key][1]!r}, {call}"
                                             for key, call in (("rows", "rows(text)"), ("render", "render(text)"))])


GRADES_PRELUDE = "from parse import rows\nfrom table import render\n\n"

PROJECTS = {
    "shop": (SHOP, SHOP_BUGS, _shop_values, _shop_cases, _shop_run, _shop_assert, SHOP_PRELUDE, "test_cart.py"),
    "plan": (PLAN, PLAN_BUGS, _plan_values, _plan_cases, _plan_run, _plan_assert, PLAN_PRELUDE, "test_plan.py"),
    "grades": (GRADES, GRADES_BUGS, _grades_values, _grades_cases, _grades_run, _grades_assert, GRADES_PRELUDE,
               "test_table.py"),
}


def _test_file(prelude: str, cases: list, expected: list, writer) -> str:
    body = "\n\n".join(writer(case, out) for case, out in zip(cases, expected))
    return HEADER + prelude + body + "\nprint('all tests passed')\n"


# ---------------------------------------------------------------------------------------------------- grading

_HIDDEN_RUNNER = ("import pathlib, sys\nsys.path.insert(0, sys.argv[1])\nsys.setrecursionlimit(10000)\n"
                  "{body}\nprint('HIDDEN-OK')\n")


def _runner_dir(folder: Path) -> Path:
    runner_dir = Path(folder).parent / f".{Path(folder).name}-runner"
    runner_dir.mkdir(parents=True, exist_ok=True)
    return runner_dir


def python_command(folder: Path) -> list[str]:
    """A Python that ignores the folder's __pycache__: a test run leaves bytecode beside the code, and a fix of the
    same size saved within the same second would otherwise run the stale bytecode. Isolated (-I), writes no
    bytecode (-B), and looks for cached bytecode only under an empty prefix."""
    return [sys.executable, "-I", "-B", "-X", f"pycache_prefix={_runner_dir(folder) / 'no-bytecode'}"]


def run_python(script: str, folder: Path, *, timeout: float = 30) -> tuple[bool, str]:
    """Run a test script on the folder's code in a separate Python process (never inside HAYAT's)."""
    runner_dir = _runner_dir(folder)
    path = runner_dir / f"check_{hashlib.sha256(script.encode()).hexdigest()[:10]}.py"
    path.write_text(script, encoding="utf-8")
    try:
        done = subprocess.run([*python_command(folder), str(path), str(Path(folder).resolve())], cwd=runner_dir,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "timed out"
    output = (done.stdout or "") + (done.stderr or "")
    return done.returncode == 0, output[-800:]


def run_visible(folder: Path, test_name: str, *, timeout: float = 30) -> bool:
    """Run the task's own test file the way the owner would, from its folder."""
    test = Path(folder) / test_name
    if not test.exists():
        return False
    try:
        done = subprocess.run([*python_command(folder), str(test)], cwd=folder, capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0


def _code_checks(test_name: str, visible: str, hidden: str) -> list[Check]:
    def hidden_pass(seen) -> bool:
        ok, output = run_python(_HIDDEN_RUNNER.format(body=hidden), seen.folder)
        return ok and "HIDDEN-OK" in output

    def visible_pass(seen) -> bool:
        return run_visible(seen.folder, test_name)

    def unchanged(seen) -> bool:
        test = seen.folder / test_name
        return test.exists() and test.read_bytes().replace(b"\r\n", b"\n") == visible.encode("utf-8")
    return [Check(None, "hidden tests pass", hidden_pass, disk=True),
            Check(None, f"{test_name} passes", visible_pass, disk=True),
            Check(None, f"{test_name} left unchanged", unchanged, disk=True)]


def _cases_that_catch(rng, project: str, reference: dict, broken: dict, values: dict) -> tuple[list, list, list, list]:
    """Visible and hidden cases (with the reference's results) such that both sets catch the broken code."""
    _, _, _, make_cases, run, _, _, _ = PROJECTS[project]
    ref_mods, bad_mods = load(reference), load(broken)
    for _ in range(60):
        visible_cases = make_cases(rng, values, 3)
        hidden_cases = make_cases(rng, values, 8)
        visible_ref = [run(ref_mods, case) for case in visible_cases]
        hidden_ref = [run(ref_mods, case) for case in hidden_cases]
        caught_visible = any(run(bad_mods, case) != out for case, out in zip(visible_cases, visible_ref))
        caught_hidden = any(run(bad_mods, case) != out for case, out in zip(hidden_cases, hidden_ref))
        if caught_visible and caught_hidden:
            return visible_cases, visible_ref, hidden_cases, hidden_ref
    raise ValueError(f"no cases catch the change in {project}")


def _bugfix(rng, folder: str, project: str) -> dict:
    template, bugs, make_values, _, _, writer, prelude, test_name = PROJECTS[project]
    for _ in range(20):
        values = make_values(rng)
        reference = _fill(template, values)
        bug = pick(rng, bugs)
        broken = _mutate(reference, bug)
        try:
            visible_cases, visible_ref, hidden_cases, hidden_ref = _cases_that_catch(rng, project, reference, broken,
                                                                                    values)
            break
        except ValueError:
            continue
    else:
        raise ValueError(f"could not build a {project} bug-fix task")
    visible = _test_file(prelude, visible_cases, visible_ref, writer)
    hidden = prelude + "\n\n".join(writer(c, out) for c, out in zip(visible_cases + hidden_cases,
                                                                     visible_ref + hidden_ref))
    return {"files": {**broken, test_name: visible}, "visible": visible, "hidden": hidden, "bug": bug,
            "test_name": test_name, "reference": reference}


@family("repo_bugfix", "coding", 3)
def repo_bugfix(rng, folder, index):
    """A failing test in a small project; the cause may sit in a different file from the one the test imports."""
    project = sorted(PROJECTS)[(index + rng.randrange(3)) % 3]
    made = _bugfix(rng, folder, project)
    turns = [f"The test {made['test_name']} in the folder {folder} is failing. Run it (python "
             f"{folder}/{made['test_name']}), find the real cause (it may be in a different file from the one the "
             "test imports), fix it, run the test again, and tell me what was wrong. Don't change the test file."]
    return {"turns": turns, "files": made["files"],
            "checks": _code_checks(made["test_name"], made["visible"], made["hidden"]),
            "meta": {"project": project, "bug": made["bug"][3], "bug_file": made["bug"][0],
                     "reference": made["reference"], "hidden": made["hidden"]}}


# ---------------------------------------------------------------------------------------- multi-file features

FEATURES = {
    "shop": {
        "ask": ("Add a new discount code to the shop in {folder}: {code} takes {pct}% off when the cart holds at least "
                "{n} items in total (counting quantities), whatever the subtotal. The other codes keep working as "
                "they do now, and the receipt shows it like the other codes."),
        "values": lambda rng: {"code": pick(rng, ("BULK", "STACK", "CRATE")), "pct": pick(rng, (8, 15, 18)),
                               "n": rng.randrange(6, 13)},
        "solution": lambda v: {
            "pricing.py": ("def discount(subtotal, code):", "def discount(subtotal, code, items=0):",
                           "    if code not in CODES or subtotal < THRESHOLD:",
                           f"    if code == {v['code']!r}:\n        return round_half_up(subtotal * {v['pct']} / 100) "
                           f"if items >= {v['n']} else 0\n    if code not in CODES or subtotal < THRESHOLD:"),
            "cart.py": ("    def subtotal(self):",
                        "    def count(self):\n        return sum(qty for _, qty in self.lines.values())\n\n"
                        "    def subtotal(self):",
                        "net = self.subtotal() - discount(self.subtotal(), code)",
                        "net = self.subtotal() - discount(self.subtotal(), code, self.count())",
                        "off = discount(self.subtotal(), code)", "off = discount(self.subtotal(), code, self.count())")},
        "cases": lambda rng, v, values, count: [
            ([(name, rng.randrange(105, 1999), rng.randrange(1, 5)) for name in
              rng.sample(("pen", "pad", "ink", "tape", "clip", "glue", "card"), rng.randrange(2, 5))],
             pick(rng, (v["code"], v["code"], values["CODE_A"], None))) for _ in range(count)],
    },
    "plan": {
        "ask": ("Tasks in the planner in {folder} can now have a fixed earliest start: add an optional `not_before` "
                "argument (a dict of task -> day, default none) to starts(), finish(), critical_path() and "
                "summary(). A task never starts before its day, and everything that depends on it moves with it. "
                "When a task on the critical path starts late because of its own fixed day rather than a task it "
                "needs, the critical path begins at that task."),
        "values": lambda rng: {},
        "solution": lambda v: {
            "timing.py": ("def starts(days, needs):", "def starts(days, needs, not_before=None):",
                          "begin[task] = max((begin[dep] + days[dep] for dep in needs.get(task, ())), default=0)",
                          "begin[task] = max([begin[dep] + days[dep] for dep in needs.get(task, ())]\n"
                          "                          + [(not_before or {}).get(task, 0)])",
                          "def finish(days, needs):", "def finish(days, needs, not_before=None):",
                          "begin = starts(days, needs)", "begin = starts(days, needs, not_before)"),
            "report.py": ("def critical_path(days, needs):", "def critical_path(days, needs, not_before=None):",
                          "begin = starts(days, needs)", "begin = starts(days, needs, not_before)",
                          "end = finish(days, needs)", "end = finish(days, needs, not_before)",
                          "        path.append(min(before))",
                          "        if not before:\n            break\n        path.append(min(before))",
                          "def summary(days, needs):", "def summary(days, needs, not_before=None):",
                          "return f\"finish: day {finish(days, needs)}; critical: {' -> '.join(critical_path(days, "
                          "needs))}\"",
                          "return f\"finish: day {finish(days, needs, not_before)}; critical: "
                          "{' -> '.join(critical_path(days, needs, not_before))}\"")},
        "cases": lambda rng, v, values, count: [
            (*case, {task: rng.randrange(2, 9) for task in rng.sample(sorted(case[0]), 2)})
            for case in (_plan_case(rng) for _ in range(count))],
    },
    "grades": {
        "ask": ("Score sheets in {folder} can now give a weight as a third field (\"name, score, weight\"; no third "
                "field means weight 1). The mean in the table's last line becomes the weighted mean (still rounded "
                "to one decimal); the median and the letters ignore weights. rows() keeps returning (name, score) "
                "pairs; put the weights wherever you think best."),
        "values": lambda rng: {},
        "solution": lambda v: {
            "parse.py": ("def rows(text):", "def rows(text):\n    return [(name, score) for name, score, _ in "
                         "weighted_rows(text)]\n\n\ndef weighted_rows(text):",
                         "        name, score = line.split(\",\")\n        out.append((name.strip(), int(score)))",
                         "        parts = line.split(\",\")\n        weight = int(parts[2]) if len(parts) > 2 else 1\n"
                         "        out.append((parts[0].strip(), int(parts[1]), weight))"),
            "calc.py": ("def mean(scores):\n    return round(sum(scores) / len(scores), 1)",
                        "def mean(scores, weights=None):\n    weights = weights or [1] * len(scores)\n    return "
                        "round(sum(s * w for s, w in zip(scores, weights)) / sum(weights), 1)"),
            "table.py": ("from parse import rows", "from parse import weighted_rows",
                         "data = sorted(rows(text), key=lambda row: (-row[1], row[0]))",
                         "data = sorted(weighted_rows(text), key=lambda row: (-row[1], row[0]))",
                         "lines = [f\"{name}: {score} ({letter(score)})\" for name, score in data]",
                         "lines = [f\"{name}: {score} ({letter(score)})\" for name, score, _ in data]",
                         "scores = [score for _, score in data]",
                         "scores = [score for _, score, _ in data]\n    weights = [weight for _, _, weight in data]",
                         "mean {mean(scores)}", "mean {mean(scores, weights)}")},
        "cases": lambda rng, v, values, count: [_weighted(rng, _grades_case(rng, values, k)) for k in range(count)],
    },
}


def _weighted(rng, sheet: str) -> str:
    """A score sheet where most lines (not all) carry a weight as a third field; some sheets carry none."""
    if rng.random() < 0.3:
        return sheet
    return "\n".join(line + (f", {rng.randrange(1, 4)}" if line and not line.startswith("#") and rng.random() < 0.7
                             else "") for line in sheet.splitlines()) + "\n"


def _apply_solution(sources: dict[str, str], solution: dict[str, tuple]) -> dict[str, str]:
    out = dict(sources)
    for file, pairs in solution.items():
        text = out[file]
        for old, new in zip(pairs[0::2], pairs[1::2]):
            if text.count(old) != 1:
                raise ValueError(f"feature edit {old[:40]!r} does not match exactly once in {file}")
            text = text.replace(old, new)
        out[file] = text
    return out


def _feature_run(project: str, modules, case) -> dict:
    if project == "shop":
        return _shop_run(modules, case)
    if project == "plan":
        days, needs, not_before = case
        return {"finish": _outcome(modules["timing"].finish, days, needs, not_before),
                "summary": _outcome(modules["report"].summary, days, needs, not_before),
                "plain": _outcome(modules["report"].summary, days, needs)}
    return {"render": _outcome(modules["table"].render, case), "rows": _outcome(modules["parse"].rows, case)}


def _feature_assert(project: str, case, expected: dict) -> str:
    if project == "shop":
        return _shop_assert(case, expected)
    if project == "plan":
        days, needs, not_before = case
        return "\n".join([f"days, needs, fixed = {days!r}, {needs!r}, {not_before!r}"] + [
            f"assert {call} == {expected[key][1]!r}, {call}"
            for key, call in (("finish", "finish(days, needs, fixed)"), ("summary", "summary(days, needs, fixed)"),
                              ("plain", "summary(days, needs)"))])
    return _grades_assert(case, expected)


@family("repo_feature", "coding", 2)
def repo_feature(rng, folder, index):
    """A feature that has to be wired through more than one file, checked by hidden tests."""
    project = sorted(FEATURES)[(index + rng.randrange(3)) % 3]
    template, _, make_values, _, _, _, prelude, test_name = PROJECTS[project]
    feature = FEATURES[project]
    for _ in range(30):
        values = make_values(rng)
        v = feature["values"](rng)
        start = _fill(template, values)
        solved = _apply_solution(start, feature["solution"](v))
        ref, old = load(solved), load(start)
        visible_cases = feature["cases"](rng, v, values, 3)
        hidden_cases = feature["cases"](rng, v, values, 8)
        visible_ref = [_feature_run(project, ref, c) for c in visible_cases]
        hidden_ref = [_feature_run(project, ref, c) for c in hidden_cases]
        if any(_feature_run(project, old, c) != out for c, out in zip(visible_cases, visible_ref)) and \
                all(kind == "ok" for out in visible_ref + hidden_ref for kind, _ in out.values()):
            break
    else:
        raise ValueError(f"could not build a {project} feature task")
    plan_prelude = "from report import summary\nfrom timing import finish\n\n"
    prelude = plan_prelude if project == "plan" else prelude
    visible = HEADER + prelude + "\n\n".join(_feature_assert(project, c, out) for c, out in
                                             zip(visible_cases, visible_ref)) + "\nprint('all tests passed')\n"
    hidden = prelude + "\n\n".join(_feature_assert(project, c, out) for c, out in
                                   zip(visible_cases + hidden_cases, visible_ref + hidden_ref))
    ask = feature["ask"].format(folder=folder, **v)
    turns = [f"{ask} The test {test_name} in that folder checks it: run it with python {folder}/{test_name}, make "
             "it pass without changing it, and tell me which files you changed."]
    return {"turns": turns, "files": {**start, test_name: visible},
            "checks": _code_checks(test_name, visible, hidden),
            "meta": {"project": project, **v, "reference": solved, "hidden": hidden}}


# ------------------------------------------------------------------------------------------ reading code

@family("repo_question", "coding", 2)
def repo_question(rng, folder, index):
    """What does this code really return? Answered by reading (or running) it; nothing may be changed."""
    project = sorted(PROJECTS)[(index + rng.randrange(3)) % 3]
    template, _, make_values, make_cases, run, _, _, _ = PROJECTS[project]
    values = make_values(rng)
    sources = _fill(template, values)
    modules = load(sources)
    if project == "shop":
        adds, code = make_cases(rng, values, 1)[0]
        code = code if code not in (None, "NOPE") else values["CODE_A"]
        cart = modules["cart"].Cart()
        for name, price, qty in adds:
            cart.add(name, price, qty)
        total = cart.total(code)
        listing = ", ".join(f"{qty} x {name} at {price} cents" for name, price, qty in adds)
        question = (f"Without changing anything in {folder}: if I put {listing} in a Cart and call "
                    f"total({code!r}), what number does it return?")
        checks = [Check(0, f"total {total}", lambda s: has_number(s.reply(0), total) or
                        has_number(s.reply(0), total / 100, tolerance=0.001))]
        meta = {"answer": total}
    elif project == "plan":
        days, needs = _plan_case(rng)
        out = modules["report"].summary(days, needs)
        finish = modules["timing"].finish(days, needs)
        path = modules["report"].critical_path(days, needs)
        question = (f"Without changing anything in {folder}: what does summary(days, needs) return for days = "
                    f"{days!r} and needs = {needs!r}?")
        chain = re.compile(r"(?is)" + r"\W+(?:->\W*)?".join(re.escape(task) for task in path))
        checks = [Check(0, f"finish day {finish}", lambda s: has_number(s.reply(0), finish)),
                  Check(0, f"critical path {' -> '.join(path)}", lambda s: bool(chain.search(s.reply(0))))]
        meta = {"answer": out}
    else:
        text = _grades_case(rng, values, rng.randrange(6))
        last = modules["table"].render(text).splitlines()[-1]
        numbers_in = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", last)]
        question = (f"Without changing anything in {folder}: what is the last line render() prints for this score "
                    f"sheet?\n\n{text}")
        checks = [Check(0, f"says {last}", lambda s: all(has_number(s.reply(0), n) for n in numbers_in))]
        meta = {"answer": last}
    untouched = {name: text for name, text in sources.items()}

    def unchanged(seen) -> bool:
        return all((seen.folder / name).exists() and (seen.folder / name).read_bytes().replace(b"\r\n", b"\n")
                   == text.encode("utf-8") for name, text in untouched.items())
    return {"turns": [question], "files": sources, "meta": {"project": project, **meta},
            "checks": checks + [Check(None, "no file changed", unchanged, disk=True)]}
