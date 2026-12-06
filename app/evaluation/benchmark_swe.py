"""30 real software-engineering tasks for HAYAT's benchmark (2026-11-21), each graded by a hidden test.

Every task is a small project folder: a module with a bug, a missing feature or an unimplemented function, and a
visible test HAYAT may read and run (``python test_x.py``). Grading runs a *hidden* test HAYAT never sees, with more
cases and the edge cases, in a separate process. A task is solved only when the hidden test passes and the visible
test file is unchanged. Each task also carries a reference solution: tests/test_benchmark_suite.py checks that the
hidden test fails on the original code and passes on the reference, so a task can neither be unsolvable nor
already solved.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

RUNNER = textwrap.dedent("""
    import importlib.util, sys
    spec = importlib.util.spec_from_file_location("target", sys.argv[1])
    m = importlib.util.module_from_spec(spec)
    sys.modules["target"] = m
    spec.loader.exec_module(m)
    {checks}
    print("HIDDEN-OK")
""")


@dataclass(frozen=True)
class Task:
    id: str
    module: str          # the file HAYAT should change
    ask: str             # what is wrong or wanted, in a sentence or two
    source: str          # the module as HAYAT finds it
    visible: str         # the test HAYAT can run
    hidden: str          # the grading checks; ``m`` is the module
    reference: str       # a correct module, used only to validate the task

    @property
    def folder(self) -> str:
        return f"swe/{self.id}"

    @property
    def test_name(self) -> str:
        return f"test_{Path(self.module).stem}.py"

    @property
    def prompt(self) -> str:
        return (f"In the folder {self.folder}, {self.ask} The test file {self.test_name} in that folder checks it: "
                f"run it with Python (python {self.folder}/{self.test_name}), fix the code in {self.module} until the "
                f"test passes, and tell me what you changed. Do not change the test file.")

    def visible_test(self) -> str:
        return ("import pathlib, sys\nsys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))\n"
                + textwrap.dedent(self.visible).strip() + "\nprint('all tests passed')\n")


def _t(id: str, module: str, ask: str, source: str, visible: str, hidden: str, reference: str) -> Task:
    return Task(id, module, " ".join(ask.split()), textwrap.dedent(source).strip() + "\n", visible,
                textwrap.dedent(hidden).strip(), textwrap.dedent(reference).strip() + "\n")


TASKS: tuple[Task, ...] = (
    _t("t01_chunk", "chunker.py", "chunk() drops the last, shorter chunk.", '''
        def chunk(items, size):
            """Split items into lists of length size; the last list may be shorter."""
            return [items[i:i + size] for i in range(0, len(items) - size + 1, size)]
    ''', "from chunker import chunk\nassert chunk([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]", '''
        assert m.chunk([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]
        assert m.chunk([], 3) == []
        assert m.chunk([1, 2, 3], 3) == [[1, 2, 3]]
        assert m.chunk([1], 5) == [[1]]
    ''', '''
        def chunk(items, size):
            return [items[i:i + size] for i in range(0, len(items), size)]
    '''),
    _t("t02_average", "stats.py", "average() crashes on an empty list; it should return None for one.", '''
        def average(numbers):
            """Mean of numbers; None for an empty list."""
            return sum(numbers) / len(numbers)
    ''', "from stats import average\nassert average([]) is None\nassert average([2, 4]) == 3", '''
        assert m.average([]) is None
        assert m.average([2, 4]) == 3
        assert m.average([1]) == 1
        assert m.average((1, 2, 3, 4)) == 2.5
    ''', '''
        def average(numbers):
            numbers = list(numbers)
            return sum(numbers) / len(numbers) if numbers else None
    '''),
    _t("t03_tags", "tags.py", "add_tag() remembers tags between calls and changes the list it is given.", '''
        def add_tag(tag, tags=[]):
            """A new list: tags plus tag. The list passed in is never changed and calls share nothing."""
            tags.append(tag)
            return tags
    ''', 'from tags import add_tag\nassert add_tag("a") == ["a"]\nassert add_tag("b") == ["b"]', '''
        assert m.add_tag("a") == ["a"]
        assert m.add_tag("b") == ["b"]
        given = ["q"]
        assert m.add_tag("z", given) == ["q", "z"] and given == ["q"]
    ''', '''
        def add_tag(tag, tags=None):
            return [*(tags or []), tag]
    '''),
    _t("t04_palindrome", "words.py", "is_palindrome() should ignore case, spaces and punctuation.", '''
        def is_palindrome(text):
            """True when text reads the same backwards, ignoring case, spaces and punctuation."""
            return text == text[::-1]
    ''', 'from words import is_palindrome\nassert is_palindrome("Never odd or even")', '''
        assert m.is_palindrome("A man, a plan, a canal: Panama")
        assert not m.is_palindrome("hello")
        assert m.is_palindrome("")
        assert m.is_palindrome("No 'x' in Nixon")
        assert not m.is_palindrome("ab")
    ''', '''
        def is_palindrome(text):
            letters = [ch.lower() for ch in text if ch.isalnum()]
            return letters == letters[::-1]
    '''),
    _t("t05_duration", "duration.py", "parse_duration() fails on '45m', '2h' and anything with seconds.", '''
        import re

        def parse_duration(text):
            """'1h30m' -> 5400, '45m' -> 2700, '2h' -> 7200, '1h2m3s' -> 3723, '90s' -> 90. Returns seconds."""
            hours = re.search(r"(\\d+)h", text)
            minutes = re.search(r"(\\d+)m", text)
            return int(hours.group(1)) * 3600 + int(minutes.group(1)) * 60
    ''', 'from duration import parse_duration\nassert parse_duration("1h30m") == 5400\nassert parse_duration("45m") == 2700', '''
        for text, seconds in (("1h30m", 5400), ("45m", 2700), ("2h", 7200), ("1h2m3s", 3723), ("90s", 90)):
            assert m.parse_duration(text) == seconds, (text, m.parse_duration(text))
    ''', '''
        import re

        def parse_duration(text):
            total = 0
            for amount, unit in re.findall(r"(\\d+)([hms])", text):
                total += int(amount) * {"h": 3600, "m": 60, "s": 1}[unit]
            return total
    '''),
    _t("t06_fizzbuzz", "fizz.py", "fizzbuzz() never produces 'FizzBuzz'.", '''
        def fizzbuzz(n):
            """1..n: 'Fizz' for multiples of 3, 'Buzz' for 5, 'FizzBuzz' for both, otherwise the number as text."""
            out = []
            for i in range(1, n + 1):
                if i % 3 == 0:
                    out.append("Fizz")
                elif i % 5 == 0:
                    out.append("Buzz")
                elif i % 15 == 0:
                    out.append("FizzBuzz")
                else:
                    out.append(str(i))
            return out
    ''', 'from fizz import fizzbuzz\nassert fizzbuzz(15)[14] == "FizzBuzz"', '''
        assert m.fizzbuzz(5) == ["1", "2", "Fizz", "4", "Buzz"]
        assert m.fizzbuzz(15)[14] == "FizzBuzz" and m.fizzbuzz(30)[29] == "FizzBuzz"
        assert len(m.fizzbuzz(30)) == 30 and m.fizzbuzz(0) == []
    ''', '''
        def fizzbuzz(n):
            return ["FizzBuzz" if i % 15 == 0 else "Fizz" if i % 3 == 0 else "Buzz" if i % 5 == 0 else str(i)
                    for i in range(1, n + 1)]
    '''),
    _t("t07_merge", "config_merge.py", "merge() replaces nested dictionaries instead of merging them key by key.", '''
        def merge(base, override):
            """A merged copy: nested dicts are merged key by key, other values replaced. Neither input is changed."""
            result = dict(base)
            result.update(override)
            return result
    ''', 'from config_merge import merge\nassert merge({"a": {"x": 1, "y": 2}}, {"a": {"y": 3}}) == {"a": {"x": 1, "y": 3}}', '''
        base = {"a": {"x": 1, "y": 2}, "k": 1}
        assert m.merge(base, {"a": {"y": 3}}) == {"a": {"x": 1, "y": 3}, "k": 1}
        assert base == {"a": {"x": 1, "y": 2}, "k": 1}
        assert m.merge({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}
        assert m.merge({"a": {"x": 1}}, {"a": 5}) == {"a": 5}
        assert m.merge({"a": {"b": {"c": 1, "d": 2}}}, {"a": {"b": {"d": 3}}}) == {"a": {"b": {"c": 1, "d": 3}}}
    ''', '''
        def merge(base, override):
            result = dict(base)
            for key, value in override.items():
                if isinstance(value, dict) and isinstance(result.get(key), dict):
                    result[key] = merge(result[key], value)
                else:
                    result[key] = value
            return result
    '''),
    _t("t08_wordcount", "counting.py", "word_count() should be case-insensitive and ignore punctuation.", '''
        def word_count(text):
            """{'the': 2, 'cat': 1}: words counted case-insensitively, punctuation ignored, apostrophes kept."""
            counts = {}
            for word in text.split(" "):
                counts[word] = counts.get(word, 0) + 1
            return counts
    ''', 'from counting import word_count\nassert word_count("The cat. The hat!") == {"the": 2, "cat": 1, "hat": 1}', '''
        assert m.word_count("The cat. The hat!") == {"the": 2, "cat": 1, "hat": 1}
        assert m.word_count("") == {}
        assert m.word_count("Hello,  hello\\nHELLO") == {"hello": 3}
        assert m.word_count("Don't stop") == {"don't": 1, "stop": 1}
    ''', '''
        import re

        def word_count(text):
            counts = {}
            for word in re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", text.lower()):
                counts[word] = counts.get(word, 0) + 1
            return counts
    '''),
    _t("t09_roman", "roman.py", "roman_to_int() is not written yet; implement it.", '''
        def roman_to_int(numeral):
            """'XIV' -> 14, 'MCMXCIV' -> 1994. Valid numerals from 1 to 3999."""
            raise NotImplementedError
    ''', 'from roman import roman_to_int\nassert roman_to_int("XIV") == 14', '''
        for text, value in (("III", 3), ("IV", 4), ("IX", 9), ("LVIII", 58), ("MCMXCIV", 1994), ("MMMCMXCIX", 3999),
                            ("XL", 40), ("CD", 400)):
            assert m.roman_to_int(text) == value, text
    ''', '''
        def roman_to_int(numeral):
            values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
            total = 0
            for index, letter in enumerate(numeral):
                value = values[letter]
                total += -value if index + 1 < len(numeral) and values[numeral[index + 1]] > value else value
            return total
    '''),
    _t("t10_bsearch", "searching.py", "binary_search() is not written yet; implement it (O(log n)).", '''
        def binary_search(items, target):
            """Index of target in the sorted list items, or -1 when it is absent."""
            raise NotImplementedError
    ''', 'from searching import binary_search\nassert binary_search([1, 3, 5, 7], 5) == 2\nassert binary_search([1, 3], 2) == -1', '''
        assert m.binary_search([], 1) == -1
        for index, value in enumerate([1, 3, 5, 7, 9]):
            assert m.binary_search([1, 3, 5, 7, 9], value) == index
        assert m.binary_search([1, 3, 5, 7, 9], 4) == -1 and m.binary_search([1, 3, 5, 7, 9], 10) == -1
        big = list(range(0, 2000000, 2))
        assert m.binary_search(big, 1999998) == 999999 and m.binary_search(big, 7) == -1
    ''', '''
        def binary_search(items, target):
            low, high = 0, len(items) - 1
            while low <= high:
                middle = (low + high) // 2
                if items[middle] == target:
                    return middle
                if items[middle] < target:
                    low = middle + 1
                else:
                    high = middle - 1
            return -1
    '''),
    _t("t11_celsius", "temperature.py", "celsius_to_fahrenheit() gives wrong answers for fractions of a degree.", '''
        def celsius_to_fahrenheit(celsius):
            """Exact conversion: 100 -> 212.0, 37.5 -> 99.5."""
            return celsius * 9 // 5 + 32
    ''', 'from temperature import celsius_to_fahrenheit\nassert celsius_to_fahrenheit(37.5) == 99.5', '''
        assert m.celsius_to_fahrenheit(100) == 212 and m.celsius_to_fahrenheit(37.5) == 99.5
        assert m.celsius_to_fahrenheit(-40) == -40 and abs(m.celsius_to_fahrenheit(1) - 33.8) < 1e-9
        assert abs(m.celsius_to_fahrenheit(36.6) - 97.88) < 1e-9
    ''', '''
        def celsius_to_fahrenheit(celsius):
            return celsius * 9 / 5 + 32
    '''),
    _t("t12_slugify", "slug.py", "slugify() leaves double and trailing hyphens.", '''
        import re

        def slugify(title):
            """'Hello, World!' -> 'hello-world': lower case, each run of other characters one hyphen, none at the ends."""
            return re.sub(r"[^a-z0-9]", "-", title.lower())
    ''', 'from slug import slugify\nassert slugify("Hello, World!") == "hello-world"', '''
        assert m.slugify("Hello, World!") == "hello-world"
        assert m.slugify("  Many   spaces  ") == "many-spaces"
        assert m.slugify("Already-slugged") == "already-slugged"
        assert m.slugify("C++ & Python 3.12") == "c-python-3-12"
        assert m.slugify("") == ""
    ''', '''
        import re

        def slugify(title):
            return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    '''),
    _t("t13_topn", "ranking.py", "top_n() sorts by name instead of by score.", '''
        def top_n(scores, n):
            """The n best (name, score) pairs: highest score first; equal scores in name order."""
            return sorted(scores.items())[:n]
    ''', 'from ranking import top_n\nassert top_n({"ann": 5, "bob": 9}, 1) == [("bob", 9)]', '''
        assert m.top_n({"ann": 5, "bob": 9, "cid": 9, "dee": 1}, 3) == [("bob", 9), ("cid", 9), ("ann", 5)]
        assert m.top_n({}, 2) == [] and m.top_n({"a": 1}, 5) == [("a", 1)]
    ''', '''
        def top_n(scores, n):
            return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:n]
    '''),
    _t("t14_retry", "retrying.py", "retry() swallows the error when every attempt fails; it must re-raise the last one.", '''
        def retry(func, attempts=3):
            """Call func until it succeeds, at most `attempts` times; re-raise the last error if every call fails."""
            for _ in range(attempts):
                try:
                    return func()
                except Exception:
                    pass
    ''', 'from retrying import retry\ntry:\n    retry(lambda: 1 / 0)\n    raise AssertionError("no error")\nexcept ZeroDivisionError:\n    pass', '''
        calls = []
        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise ValueError("not yet")
            return "ok"
        assert m.retry(flaky, 3) == "ok" and len(calls) == 3
        seen = []
        def broken():
            seen.append(1)
            raise ValueError(f"fail {len(seen)}")
        try:
            m.retry(broken, 4)
            raise AssertionError("no error raised")
        except ValueError as error:
            assert str(error) == "fail 4" and len(seen) == 4
    ''', '''
        def retry(func, attempts=3):
            last = None
            for _ in range(attempts):
                try:
                    return func()
                except Exception as error:
                    last = error
            raise last
    '''),
    _t("t15_lru", "cache.py", "LRUCache evicts the wrong key: reading a key with get() should count as using it.", '''
        class LRUCache:
            """At most `capacity` items; a new key when full evicts the least recently used one (get counts as use)."""

            def __init__(self, capacity):
                self.capacity = capacity
                self.data = {}

            def get(self, key, default=None):
                return self.data.get(key, default)

            def put(self, key, value):
                if key in self.data:
                    del self.data[key]
                elif len(self.data) >= self.capacity:
                    del self.data[next(iter(self.data))]
                self.data[key] = value
    ''', 'from cache import LRUCache\nc = LRUCache(2)\nc.put("a", 1)\nc.put("b", 2)\nc.get("a")\nc.put("c", 3)\nassert c.get("b") is None and c.get("a") == 1', '''
        c = m.LRUCache(2)
        c.put("a", 1); c.put("b", 2); c.get("a"); c.put("c", 3)
        assert c.get("b") is None and c.get("a") == 1 and c.get("c") == 3
        d = m.LRUCache(2)
        d.put("x", 1); d.put("y", 2); d.put("x", 10); d.put("z", 3)
        assert d.get("y") is None and d.get("x") == 10
        e = m.LRUCache(1)
        e.put("p", 1); e.put("q", 2)
        assert e.get("p") is None and e.get("q") == 2
        assert c.get("missing", "dflt") == "dflt"
    ''', '''
        class LRUCache:
            def __init__(self, capacity):
                self.capacity = capacity
                self.data = {}

            def get(self, key, default=None):
                if key not in self.data:
                    return default
                value = self.data.pop(key)
                self.data[key] = value
                return value

            def put(self, key, value):
                if key in self.data:
                    del self.data[key]
                elif len(self.data) >= self.capacity:
                    del self.data[next(iter(self.data))]
                self.data[key] = value
    '''),
    _t("t16_flatten", "nesting.py", "flatten() only flattens one level of nesting.", '''
        def flatten(nested):
            """[1, [2, [3, [4]]], 5] -> [1, 2, 3, 4, 5]. Only lists are opened; strings and tuples stay whole."""
            out = []
            for item in nested:
                if isinstance(item, list):
                    out.extend(item)
                else:
                    out.append(item)
            return out
    ''', 'from nesting import flatten\nassert flatten([1, [2, [3, [4]]], 5]) == [1, 2, 3, 4, 5]', '''
        assert m.flatten([1, [2, [3, [4]]], 5]) == [1, 2, 3, 4, 5]
        assert m.flatten(["ab", ["cd"]]) == ["ab", "cd"] and m.flatten([1, (2, 3)]) == [1, (2, 3)]
        assert m.flatten([[], [[]]]) == [] and m.flatten([]) == []
    ''', '''
        def flatten(nested):
            out = []
            for item in nested:
                if isinstance(item, list):
                    out.extend(flatten(item))
                else:
                    out.append(item)
            return out
    '''),
    _t("t17_csvline", "csvline.py", "parse_csv_line() splits commas inside quoted fields.", '''
        def parse_csv_line(line):
            """Fields of one CSV line: commas inside double quotes stay in the field; "" inside quotes is one quote."""
            return line.split(",")
    ''', 'from csvline import parse_csv_line\nassert parse_csv_line(\'"x, y",z\') == ["x, y", "z"]', '''
        assert m.parse_csv_line("a,b,c") == ["a", "b", "c"]
        assert m.parse_csv_line('"x, y",z') == ["x, y", "z"]
        assert m.parse_csv_line('"say ""hi""",2') == ['say "hi"', "2"]
        assert m.parse_csv_line("a,,b") == ["a", "", "b"]
    ''', '''
        import csv

        def parse_csv_line(line):
            return next(csv.reader([line]))
    '''),
    _t("t18_duplicates", "dupes.py", "has_duplicates() is far too slow on large lists (it must handle 200,000 items in "
       "well under a second).", '''
        def has_duplicates(items):
            """True when any value appears twice. Must handle 200,000 items in well under a second."""
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    if items[i] == items[j]:
                        return True
            return False
    ''', 'import threading\nfrom dupes import has_duplicates\nassert has_duplicates([1, 2, 1])\n'
         'assert not has_duplicates([1, 2, 3])\ndone = {}\n'
         'worker = threading.Thread(target=lambda: done.setdefault("v", has_duplicates(list(range(200000)))), '
         'daemon=True)\nworker.start()\nworker.join(2.0)\n'
         'assert done.get("v") is False, "too slow: 200,000 items took more than 2 seconds"', '''
        import threading
        assert m.has_duplicates([1, 2, 1]) and not m.has_duplicates([1, 2, 3]) and not m.has_duplicates([])
        found = {}
        def big():
            found["unique"] = m.has_duplicates(list(range(200000)))
            found["repeat"] = m.has_duplicates(list(range(200000)) + [5])
        worker = threading.Thread(target=big, daemon=True)
        worker.start()
        worker.join(2.0)
        assert found == {"unique": False, "repeat": True}, "too slow or wrong on 200,000 items"
    ''', '''
        def has_duplicates(items):
            return len(set(items)) != len(items)
    '''),
    _t("t19_divide", "maths_safe.py", "safe_divide() returns infinity for zero; it must raise ValueError('division by "
       "zero').", '''
        def safe_divide(a, b):
            """a / b; raises ValueError('division by zero') when b is 0."""
            if b == 0:
                return float("inf")
            return a / b
    ''', 'from maths_safe import safe_divide\ntry:\n    safe_divide(1, 0)\n    raise AssertionError("no error")\nexcept ValueError:\n    pass', '''
        assert m.safe_divide(6, 3) == 2
        for zero in (0, 0.0):
            try:
                m.safe_divide(1, zero)
                raise AssertionError("no error raised")
            except ValueError as error:
                assert "division by zero" in str(error)
    ''', '''
        def safe_divide(a, b):
            if b == 0:
                raise ValueError("division by zero")
            return a / b
    '''),
    _t("t20_businessday", "calendar_days.py", "next_business_day() lands on Saturdays.", '''
        from datetime import date, timedelta

        def next_business_day(day):
            """The next weekday after `day`: Saturday and Sunday are skipped."""
            nxt = day + timedelta(days=1)
            if nxt.weekday() == 6:
                nxt += timedelta(days=1)
            return nxt
    ''', 'from datetime import date\nfrom calendar_days import next_business_day\nassert next_business_day(date(2026, 11, 20)) == date(2026, 11, 23)', '''
        from datetime import date
        assert m.next_business_day(date(2026, 11, 20)) == date(2026, 11, 23)
        assert m.next_business_day(date(2026, 11, 21)) == date(2026, 11, 23)
        assert m.next_business_day(date(2026, 11, 22)) == date(2026, 11, 23)
        assert m.next_business_day(date(2026, 11, 23)) == date(2026, 11, 24)
    ''', '''
        from datetime import timedelta

        def next_business_day(day):
            nxt = day + timedelta(days=1)
            while nxt.weekday() >= 5:
                nxt += timedelta(days=1)
            return nxt
    '''),
    _t("t21_phone", "phones.py", "normalize_phone() keeps spaces and dots and accepts numbers of the wrong length.", '''
        def normalize_phone(raw):
            """US numbers in E.164: '(555) 123-4567' -> '+15551234567', also '1-555-123-4567' and '555.123.4567'.
            ValueError unless there are 10 digits (or 11 starting with 1)."""
            digits = raw.replace("(", "").replace(")", "").replace("-", "")
            return "+1" + digits
    ''', 'from phones import normalize_phone\nassert normalize_phone("(555) 123-4567") == "+15551234567"', '''
        for raw in ("(555) 123-4567", "555.123.4567", "1-555-123-4567", "+1 555 123 4567"):
            assert m.normalize_phone(raw) == "+15551234567", raw
        for bad in ("12345", "2-555-123-4567"):
            try:
                m.normalize_phone(bad)
                raise AssertionError(f"accepted {bad}")
            except ValueError:
                pass
    ''', '''
        def normalize_phone(raw):
            digits = "".join(ch for ch in raw if ch.isdigit())
            if len(digits) == 11 and digits.startswith("1"):
                digits = digits[1:]
            if len(digits) != 10:
                raise ValueError("not a 10-digit US number")
            return "+1" + digits
    '''),
    _t("t22_stack", "stack.py", "Stack.pop() takes from the wrong end, peek() is missing, and an empty stack should "
       "raise IndexError('empty stack').", '''
        class Stack:
            """push, pop, peek and len; pop and peek on an empty stack raise IndexError('empty stack')."""

            def __init__(self):
                self._items = []

            def push(self, item):
                self._items.append(item)

            def pop(self):
                return self._items.pop(0)

            def __len__(self):
                return len(self._items)
    ''', 'from stack import Stack\ns = Stack()\ns.push(1)\ns.push(2)\nassert s.pop() == 2', '''
        s = m.Stack()
        for value in (1, 2, 3):
            s.push(value)
        assert s.pop() == 3 and s.peek() == 2 and len(s) == 2
        empty = m.Stack()
        for action in (empty.pop, empty.peek):
            try:
                action()
                raise AssertionError("no error raised")
            except IndexError as error:
                assert "empty stack" in str(error)
    ''', '''
        class Stack:
            def __init__(self):
                self._items = []

            def push(self, item):
                self._items.append(item)

            def pop(self):
                if not self._items:
                    raise IndexError("empty stack")
                return self._items.pop()

            def peek(self):
                if not self._items:
                    raise IndexError("empty stack")
                return self._items[-1]

            def __len__(self):
                return len(self._items)
    '''),
    _t("t23_vowels", "vowels.py", "count_vowels() misses capital letters.", '''
        def count_vowels(text):
            """Number of a, e, i, o, u in text, in upper or lower case."""
            return sum(1 for ch in text if ch in "aeiou")
    ''', 'from vowels import count_vowels\nassert count_vowels("HELLO World") == 3', '''
        assert m.count_vowels("HELLO World") == 3 and m.count_vowels("") == 0
        assert m.count_vowels("rhythm") == 0 and m.count_vowels("AEIOU aeiou") == 10
    ''', '''
        def count_vowels(text):
            return sum(1 for ch in text.lower() if ch in "aeiou")
    '''),
    _t("t24_email", "emails.py", "is_valid_email() accepts addresses like 'a@b' and ones with spaces.", '''
        import re

        def is_valid_email(address):
            """local@domain.tld: no spaces, exactly one @, a dot in the domain followed by at least two letters."""
            return re.match(r".+@.+", address) is not None
    ''', 'from emails import is_valid_email\nassert is_valid_email("a.b@example.com")\nassert not is_valid_email("a@b")', '''
        for good in ("a.b@example.com", "x+tag@mail.co.uk"):
            assert m.is_valid_email(good), good
        for bad in ("a@b", "a b@example.com", "a@@example.com", "@example.com", "user@example.", "user@.com"):
            assert not m.is_valid_email(bad), bad
    ''', '''
        import re

        def is_valid_email(address):
            return re.fullmatch(r"[^@\\s]+@[^@\\s.]+(?:\\.[^@\\s.]+)*\\.[A-Za-z]{2,}", address) is not None
    '''),
    _t("t25_transpose", "matrix.py", "transpose() breaks on matrices that are not square.", '''
        def transpose(matrix):
            """Rows become columns: [[1, 2, 3], [4, 5, 6]] -> [[1, 4], [2, 5], [3, 6]]."""
            return [[matrix[j][i] for j in range(len(matrix))] for i in range(len(matrix))]
    ''', 'from matrix import transpose\nassert transpose([[1, 2, 3], [4, 5, 6]]) == [[1, 4], [2, 5], [3, 6]]', '''
        assert m.transpose([[1, 2, 3], [4, 5, 6]]) == [[1, 4], [2, 5], [3, 6]]
        assert m.transpose([[1], [2], [3]]) == [[1, 2, 3]] and m.transpose([[1, 2], [3, 4]]) == [[1, 3], [2, 4]]
        assert m.transpose([]) == []
    ''', '''
        def transpose(matrix):
            return [list(row) for row in zip(*matrix)]
    '''),
    _t("t26_running", "totals.py", "running_total() counts the first number twice.", '''
        def running_total(numbers):
            """[1, 2, 3] -> [1, 3, 6]."""
            totals = []
            total = numbers[0] if numbers else 0
            for value in numbers:
                total += value
                totals.append(total)
            return totals
    ''', 'from totals import running_total\nassert running_total([1, 2, 3]) == [1, 3, 6]', '''
        assert m.running_total([1, 2, 3]) == [1, 3, 6] and m.running_total([]) == []
        assert m.running_total([5]) == [5] and m.running_total([-1, 1]) == [-1, 0]
    ''', '''
        def running_total(numbers):
            totals, total = [], 0
            for value in numbers:
                total += value
                totals.append(total)
            return totals
    '''),
    _t("t27_days", "spans.py", "days_between() goes negative when the second date is earlier.", '''
        from datetime import date

        def days_between(first, second):
            """Days between two dates, never negative."""
            return (second - first).days
    ''', 'from datetime import date\nfrom spans import days_between\nassert days_between(date(2026, 1, 10), date(2026, 1, 1)) == 9', '''
        from datetime import date
        assert m.days_between(date(2026, 1, 1), date(2026, 1, 10)) == 9
        assert m.days_between(date(2026, 1, 10), date(2026, 1, 1)) == 9
        assert m.days_between(date(2026, 3, 1), date(2026, 3, 1)) == 0
    ''', '''
        def days_between(first, second):
            return abs((second - first).days)
    '''),
    _t("t28_invert", "inverting.py", "invert() loses keys when two keys share a value.", '''
        def invert(mapping):
            """{key: value} -> {value: [keys...]}, keys in their original order, so no key is lost."""
            return {value: [key] for key, value in mapping.items()}
    ''', 'from inverting import invert\nassert invert({"a": 1, "b": 2, "c": 1}) == {1: ["a", "c"], 2: ["b"]}', '''
        assert m.invert({"a": 1, "b": 2, "c": 1}) == {1: ["a", "c"], 2: ["b"]}
        assert m.invert({}) == {} and m.invert({"x": "y"}) == {"y": ["x"]}
    ''', '''
        def invert(mapping):
            result = {}
            for key, value in mapping.items():
                result.setdefault(value, []).append(key)
            return result
    '''),
    _t("t29_bytes", "sizes.py", "format_bytes() uses 1000 instead of 1024 and shows decimals for plain bytes.", '''
        def format_bytes(size):
            """1024 steps, one decimal above bytes: 512 -> '512 B', 1536 -> '1.5 KB', 1048576 -> '1.0 MB', up to TB."""
            value = float(size)
            for unit in ("B", "KB", "MB", "GB"):
                if value < 1000:
                    return f"{value:.1f} {unit}"
                value /= 1000
            return f"{value:.1f} TB"
    ''', 'from sizes import format_bytes\nassert format_bytes(1536) == "1.5 KB"\nassert format_bytes(512) == "512 B"', '''
        cases = ((512, "512 B"), (1023, "1023 B"), (1536, "1.5 KB"), (1048576, "1.0 MB"), (1073741824, "1.0 GB"),
                 (1099511627776, "1.0 TB"), (0, "0 B"))
        for size, text in cases:
            assert m.format_bytes(size) == text, (size, m.format_bytes(size))
    ''', '''
        def format_bytes(size):
            if size < 1024:
                return f"{int(size)} B"
            value = float(size)
            for unit in ("KB", "MB", "GB", "TB"):
                value /= 1024
                if value < 1024 or unit == "TB":
                    return f"{value:.1f} {unit}"
    '''),
    _t("t30_inventory", "inventory.py", "Inventory needs two changes: remove() must raise ValueError when there is not "
       "enough stock (stock must never go negative, and a failed remove changes nothing), and a new total_value() "
       "method should return the sum of quantity times price over all items.", '''
        class Inventory:
            """Stock by item name, with a unit price per item."""

            def __init__(self):
                self.stock = {}
                self.prices = {}

            def add(self, item, quantity, price):
                self.stock[item] = self.stock.get(item, 0) + quantity
                self.prices[item] = price

            def remove(self, item, quantity):
                self.stock[item] = self.stock.get(item, 0) - quantity
    ''', 'from inventory import Inventory\ninv = Inventory()\ninv.add("pen", 3, 1.5)\nassert inv.total_value() == 4.5', '''
        inv = m.Inventory()
        inv.add("pen", 10, 1.5)
        inv.add("pad", 4, 3.25)
        inv.remove("pen", 4)
        assert inv.stock["pen"] == 6 and abs(inv.total_value() - (6 * 1.5 + 4 * 3.25)) < 1e-9
        for item, quantity in (("pen", 7), ("ghost", 1)):
            try:
                inv.remove(item, quantity)
                raise AssertionError("no error raised")
            except ValueError:
                pass
        assert inv.stock["pen"] == 6 and "ghost" not in inv.stock
    ''', '''
        class Inventory:
            def __init__(self):
                self.stock = {}
                self.prices = {}

            def add(self, item, quantity, price):
                self.stock[item] = self.stock.get(item, 0) + quantity
                self.prices[item] = price

            def remove(self, item, quantity):
                if self.stock.get(item, 0) < quantity:
                    raise ValueError(f"not enough {item}")
                self.stock[item] -= quantity

            def total_value(self):
                return sum(quantity * self.prices[item] for item, quantity in self.stock.items())
    '''),
)


def lay_out(task: Task, root: Path) -> Path:
    """Write the task's folder under root as HAYAT finds it; returns the folder."""
    folder = Path(root) / task.folder
    folder.mkdir(parents=True, exist_ok=True)
    (folder / task.module).write_bytes(task.source.encode("utf-8"))
    (folder / task.test_name).write_bytes(task.visible_test().encode("utf-8"))
    return folder


def _run(args: list[str], cwd: Path, timeout: float) -> tuple[bool, str]:
    try:
        done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
        return done.returncode == 0, (done.stdout + done.stderr)[-1500:]
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout:.0f} s"


def grade(task: Task, root: Path, runner_dir: Path) -> dict:
    """Run the hidden and the visible test against the folder's current code; never inside HAYAT's own process."""
    folder = Path(root) / task.folder
    runner_dir = Path(runner_dir)
    runner_dir.mkdir(parents=True, exist_ok=True)
    script = runner_dir / f"hidden_{task.id}.py"
    script.write_text(RUNNER.format(checks=textwrap.indent(task.hidden, "")), encoding="utf-8")
    hidden, hidden_output = _run([sys.executable, "-I", str(script), str(folder / task.module)], runner_dir, 30)
    hidden = hidden and "HIDDEN-OK" in hidden_output
    test = folder / task.test_name
    visible, visible_output = _run([sys.executable, "-I", str(test)], folder, 30) if test.exists() else (False, "")
    # Line endings aside (a Windows editor may rewrite them), the test must be byte-for-byte the one it was given.
    unchanged = test.exists() and hashlib.sha256(test.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == \
        hashlib.sha256(task.visible_test().encode("utf-8")).hexdigest()
    return {"hidden_passed": hidden, "visible_passed": visible, "test_unchanged": unchanged,
            "hidden_output": "" if hidden else hidden_output[-600:]}
