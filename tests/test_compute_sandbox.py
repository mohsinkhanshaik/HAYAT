"""The calculation sandbox: programs a model writes calculate, and reach nothing else (app/compute_sandbox.py)."""
from __future__ import annotations

import os

import pytest

from app.compute_sandbox import ALLOWED_MODULES, SNIPPET, _isolated, check_source, run_snippet, run_tests

#: Each of these reached the rest of Python, or would have, before the fronts of 2026-12-09. Harmless probes.
WAYS_OUT = {
    "a module's own import": "import collections~print(collections._sys.modules['os'].getcwd())",
    "a public one": "import statistics~print(statistics.sys.version)",
    "imported by name": "from typing import sys~print(sys.platform)",
    "an attribute by a built name": "import operator, statistics~"
                                    "print(operator.attrgetter('_' + '_globals_' + '_')(statistics.mean))",
    "a method by name": "import operator~print(operator.methodcaller('__getattribute__', '__class__')(3))",
    "a string annotation evaluated": "from typing import get_type_hints~print(get_type_hints)",
    "a formatter's field": "import string~print(string.Formatter().get_field('0.real', (3,), {}))",
    "attributes copied across": "import functools~print(functools.update_wrapper)",
    "a class made from a dict": "print(type('X', (), {'__match_args__': ('__globals__',)}))",
    "the type of a class": "class A:~    pass~print(type(A))",
    "a class pattern": "import statistics~match statistics.mean:~    case object(__globals__=g):~        print(g)",
    "match arguments": "class A:~    __match_args__ = ('x',)~print(A)",
    "a generator's frame": "g = (i for i in range(3))~print(g.gi_frame)",
    "a traceback": "try:~    1 / 0~except ZeroDivisionError as e:~    print(e.__traceback__)",
    "a builtin's module": "print(print.__self__)",
    "every class there is": "print(object.__subclasses__())",
    "a file": "print(open('runner.py').read())",
    "another module": "import os~print(os.getcwd())",
    "datetime's helper": "import _strptime~print(_strptime)",
    "the loaded modules": "import sys~print(sys.modules)",
    "the folder it runs in": "from . import runner~print(runner)",
    "random's own import": "import random~print(random._os.getcwd())",
    "the system's random numbers": "import random~print(random.SystemRandom())",
    "the search path of time zones": "import zoneinfo~zoneinfo.reset_tzpath(['C:/Windows'])",
    "a time zone from a file": "from zoneinfo import ZoneInfo~print(ZoneInfo.from_file)~print(open)",
    "a checksum of a file": "import hashlib~print(hashlib.file_digest)",
    "a module by __import__": "print(__import__('os').getcwd())",
    "a part of a module by __import__": "print(__import__('collections')._sys)",
}


@pytest.mark.parametrize("way", WAYS_OUT)
def test_a_program_reaches_nothing_but_calculation(way):
    code = WAYS_OUT[way].replace("~", "\n")
    said = run_snippet(code)
    assert said.startswith("Refused before running:") or any(
        error in said for error in ("AttributeError:", "ImportError:", "TypeError:")), said


def test_it_cannot_start_another_program_even_from_outside_the_source_check():
    script = ("import subprocess\ntry:\n    print(subprocess.run(['cmd.exe', '/c', 'echo started'], "
              "capture_output=True, text=True).stdout)\nexcept OSError as error:\n    print('no process')\n")
    if os.name != "nt":
        pytest.skip("the process limit is a Windows job object")
    done = _isolated(script, {"unused.txt": ""}, 20.0)
    assert "started" not in done.stdout and "no process" in done.stdout


def test_it_stops_at_its_time_and_memory():
    assert run_snippet("while True:\n    pass", timeout=2).startswith("Stopped: the code ran longer than 2 seconds")
    if os.name == "nt":
        assert "MemoryError" in run_snippet("print(len(bytearray(3 * 1024 ** 3)))")


ORDINARY = {
    "counting": ("from itertools import combinations~people = 'ABCDE'~"
                 "print(sum(1 for c in combinations(people, 3) if not {'A', 'B'} <= set(c)))", "7"),
    "a queue": ("from collections import deque, Counter, defaultdict~q = deque([(0, 0)])~seen = {(0, 0)}~"
                "while q:~    x, d = q.popleft()~    if x == 10:~        print(d)~        break~"
                "    for y in (x + 3, x - 2):~        if y not in seen and -20 < y < 20:~"
                "            seen.add(y)~            q.append((y, d + 1))", "5"),
    "a heap": ("import heapq~h = [3, 1, 2]~heapq.heapify(h)~print(heapq.heappop(h), heapq.nsmallest(2, h))", "1 [2, 3]"),
    "fractions": ("from fractions import Fraction~print(Fraction(1, 3) + Fraction(1, 6))", "1/2"),
    "decimals": ("from decimal import Decimal, getcontext~getcontext().prec = 6~print(Decimal(1) / Decimal(7))",
                 "0.142857"),
    "a class with a parent": ("class A:~    def __init__(self, x):~        self.__x = x~    def get(self):~"
                              "        return self.__x~class B(A):~    def __init__(self):~"
                              "        super().__init__(4)~    def __repr__(self):~        return 'B!'~"
                              "print(B().get(), B())", "4 B!"),
    "a data class": ("from dataclasses import dataclass, field~from typing import List, Optional~@dataclass(order=True)~"
                     "class P:~    x: int~    tags: List[str] = field(default_factory=list)~"
                     "print(P(2), P(1) < P(2))", "P(x=2, tags=[]) True"),
    "an enum and a named tuple": ("from enum import Enum, auto~from typing import NamedTuple~class C(Enum):~"
                                  "    RED = auto()~    BLUE = auto()~class Q(NamedTuple):~    a: int~    b: str = 'z'~"
                                  "print(C.BLUE.value, Q(1)._replace(a=5), [c.name for c in C])",
                                  "2 Q(a=5, b='z') ['RED', 'BLUE']"),
    "a cached recursion": ("import sys~from functools import lru_cache, reduce, wraps~sys.setrecursionlimit(5000)~"
                           "def logged(f):~    @wraps(f)~    def inner(*a):~        return f(*a)~    return inner~"
                           "@lru_cache(maxsize=None)~def f(n):~    return n if n < 2 else f(n - 1) + f(n - 2)~"
                           "@logged~def g(n):~    return f(n)~print(g(50), reduce(lambda a, b: a * b, range(1, 6)))",
                           "12586269025 120"),
    "text": ("import re, string~print(re.sub('[aeiou]', lambda m: m.group().upper(), 'banana'), "
             "string.ascii_lowercase[:3], type('x').__name__, type(3) is int)", "bAnAnA abc str True"),
    "dates": ("from datetime import date, timedelta, datetime~import calendar~"
              "print((date(2026, 11, 17) - date(2026, 3, 3)).days, calendar.day_name[date(2026, 12, 9).weekday()], "
              "datetime.strptime('3 March 2026', '%d %B %Y').date() + timedelta(days=1))", "259 Wednesday 2026-03-04"),
    "patterns and generators": ("def walk(t):~    match t:~        case [x, *rest]:~            yield x~"
                                "            yield from walk(rest)~        case _:~            return~"
                                "print(list(walk([1, 2, 3])), __name__)", "[1, 2, 3] __main__"),
    "sorting by attribute": ("from operator import attrgetter, itemgetter~from collections import namedtuple~"
                             "P = namedtuple('P', 'n a')~print(sorted([P('x', 2), P('y', 1)], key=attrgetter('a'))[0].n,"
                             " max([(1, 5), (2, 3)], key=itemgetter(1)))", "y (1, 5)"),
    "abstract types": ("from abc import ABC, abstractmethod~from collections.abc import Iterable~import collections.abc~"
                       "class S(ABC):~    @abstractmethod~    def area(self): ...~class Sq(S):~    def area(self):~"
                       "        return 9~print(Sq().area(), isinstance([], Iterable), "
                       "isinstance({}, collections.abc.Mapping))", "9 True True"),
}


@pytest.mark.parametrize("kind", ORDINARY)
def test_ordinary_programs_run(kind):
    code, printed = ORDINARY[kind]
    assert run_snippet(code.replace("~", "\n")).strip() == printed


def test_an_error_says_where_it_was():
    said = run_snippet("total = 1\nprint(totl)")
    assert "NameError" in said and said.rstrip().endswith("(line 2)")


def test_a_function_is_run_on_tests():
    tests = [{"fn": None, "args": [[3, 1]], "expected": [1, 3]}, {"fn": "first", "args": [[]], "expected": None}]
    code = "def tidy(x):\n    return sorted(x)\n\ndef first(x):\n    return x[0] if x else None\n"
    assert run_tests(code, tests, "tidy") == {"loaded": True, "passed": 2, "total": 2, "first_failure": None}
    wrong = run_tests(code.replace("sorted(x)", "x"), tests, "tidy")
    assert wrong["passed"] == 1 and wrong["first_failure"]["got"] == [3, 1]
    assert not run_tests("import os\ndef tidy(x):\n    return x", tests, "tidy")["loaded"]


def test_the_source_check_reads_every_place_a_name_can_stand():
    assert check_source("import socket") and check_source("import csv, os") and "subprocess" not in ALLOWED_MODULES
    for code in ("def f(__globals__): ...", "f(__class__=3)", "global __builtins__", "x.__dict__", "def __getattr__(s, n): ...",
                 "__import__('os')", "x = (", "print(f'{x.__globals__}')", "del x.__dict__", "@x.__self__\ndef f(): ..."):
        assert check_source(code), code
    for code in ("class A:\n    __slots__ = ('a',)\n    def __lt__(self, other): return True",
                 "for __ in range(3): print(__name__)", "super().__init__()"):
        assert check_source(code) is None, code
    assert "EXPOSED" in SNIPPET


@pytest.mark.parametrize("code, printed", [
    ("from zoneinfo import ZoneInfo\nfrom datetime import datetime\nprint(datetime(2027, 7, 1, 9, tzinfo=ZoneInfo('Europe/Lisbon')).astimezone(ZoneInfo('Asia/Kolkata')).hour)", "13"),
    ("import random\nrandom.seed(3)\nprint(len({random.randint(1, 6) for _ in range(200)}))", "6"),
    ("import hashlib, unicodedata\nprint(hashlib.md5(b'a').hexdigest()[:6], unicodedata.name('\u00e9'))", "0cc175 LATIN SMALL LETTER E WITH ACUTE"),
    ("start = 5\nprint(start + __import__('math').isqrt(16))", "9"),
    ("print('first')\nif True: exit()\nprint('second')", "first"), ("import sys\nprint('first')\nsys.exit(0)", "first")])
def test_calculation_modules_and_harmless_ways_of_writing(code, printed):
    """Each of these was refused, and the brain wrote its whole program again; without time zones it went by offsets out of its head (28 December 2026)."""
    assert run_snippet(code).strip() == printed


def test_the_plain_form_changes_nothing_else():
    from app.compute_sandbox import in_plain_form

    for code in ("print('exit()')", "exit_code = 3\nprint(exit_code)", "def quit_all(): return 1\nprint(quit_all())", "x = '__import__(os)'", "if x: exit_now()"):
        assert in_plain_form(code) == code
    assert in_plain_form("total = __import__('os')") == "total = __import__('os')"
