"""The rule behind a few examples, found by trying every short sequence of ordinary operations.

"[6, 6, 5, 6, 0] -> [6, 5, 0], [8, 1, 1, 2, 9, 8, 7] -> [1, 2, 9, 8, 7], ..." hides "drop the first item, then drop
repeats". Asked for such a rule, HAYAT's brain wrote five that each failed an example (field exam, 2026-12-09); trying
every sequence of one, two and three simple operations finds it in about a second, and shows when a second rule fits
the examples just as well.

``search`` is plain Python with no state, so HAYAT runs this file in its calculation sandbox (app/exact_working.py):
a separate, low-priority process, where a long search cannot slow the window down. What is tried is counted, not timed:
the same question always gets the same answer.
"""
import math
from collections import Counter

#: Operations tried at most before the search gives up.
LIMIT = 4_000_000
VOWELS = frozenset("aeiouAEIOU")
ALPHABET = "abcdefghijklmnopqrstuvwxyz"


class _No(Exception):
    """The operation does not apply to this value."""


def _need(condition, value=None):
    if not condition:
        raise _No
    return value


# ------------------------------------------------------------------------------------------------------- lists


def _without_repeats(x):
    return list(dict.fromkeys(x))


def _squeezed(x):
    return [v for i, v in enumerate(x) if i == 0 or v != x[i - 1]]


def _runs(x):
    runs = []
    for v in x:
        if runs and runs[-1][1] == v:
            runs[-1][0] += 1
        else:
            runs.append([1, v])
    return runs


def _pairs_swapped(x):
    out = list(x)
    for i in range(0, len(out) - 1, 2):
        out[i], out[i + 1] = out[i + 1], out[i]
    return out


def _swapped(x, i, j):
    _need(len(x) > max(i, j if j >= 0 else -j - 1))
    out = list(x)
    out[i], out[j] = out[j], out[i]
    return out


def _interleaved(x):
    half = (len(x) + 1) // 2
    left, right = x[:half], x[half:]
    return [v for i, a in enumerate(left) for v in ([a, right[i]] if i < len(right) else [a])]


def _ends_first(x):
    out, left, right = [], 0, len(x) - 1
    while left <= right:
        out.append(x[left])
        if left != right:
            out.append(x[right])
        left, right = left + 1, right - 1
    return out


def _without_at(x, i):
    _need(len(x) > i)
    return x[:i] + x[i + 1:]


def _s(k, word="item"):
    return f"{word}" if k == 1 else f"{k} {word}s"


def _list_operations():
    ops = [
        ("reverse the list", 1, lambda x: x[::-1]),
        ("sort it, smallest first", 1, lambda x: sorted(x)),
        ("sort it, largest first", 1, lambda x: sorted(x, reverse=True)),
        ("drop repeats, keeping the first of each", 1, _without_repeats),
        ("drop repeats, keeping the last of each", 2, lambda x: _without_repeats(x[::-1])[::-1]),
        ("drop an item equal to the one right before it", 2, _squeezed),
        ("keep only the items that occur once", 2, lambda x: [v for v in x if x.count(v) == 1]),
        ("keep only the items that occur more than once", 2, lambda x: [v for v in x if x.count(v) > 1]),
        ("swap the first and the last item", 1, lambda x: _swapped(x, 0, -1)),
        ("swap the first two items", 2, lambda x: _swapped(x, 0, 1)),
        ("swap the last two items", 2, lambda x: _swapped(x, -1, -2) if len(x) > 1 else _need(False)),
        ("swap the items in pairs (1st with 2nd, 3rd with 4th, ...)", 2, _pairs_swapped),
        ("keep every other item, starting with the 1st", 1, lambda x: x[::2]),
        ("keep every other item, starting with the 2nd", 1, lambda x: x[1::2]),
        ("keep every third item, starting with the 1st", 2, lambda x: x[::3]),
        ("keep every third item, starting with the 3rd", 3, lambda x: x[2::3]),
        ("drop every third item", 3, lambda x: [v for i, v in enumerate(x) if i % 3 != 2]),
        ("write each item twice", 1, lambda x: [v for v in x for _ in (0, 1)]),
        ("write the list twice", 1, lambda x: x + x),
        ("add the reversed list at the end", 2, lambda x: x + x[::-1]),
        ("add the reversed list at the front", 3, lambda x: x[::-1] + x),
        ("mirror the list around its last item", 3, lambda x: x + x[:-1][::-1]),
        ("keep the first half (rounded down)", 2, lambda x: x[:len(x) // 2]),
        ("keep the first half (rounded up)", 2, lambda x: x[:(len(x) + 1) // 2]),
        ("keep the second half (rounded down)", 2, lambda x: x[(len(x) + 1) // 2:]),
        ("keep the second half (rounded up)", 2, lambda x: x[len(x) // 2:]),
        ("swap the two halves", 2, lambda x: x[(len(x) + 1) // 2:] + x[:(len(x) + 1) // 2]),
        ("swap the two halves, the middle item going last", 3, lambda x: x[len(x) // 2:] + x[:len(x) // 2]),
        ("interleave the two halves", 3, _interleaved),
        ("take the items from both ends in turn", 3, _ends_first),
        ("drop the middle item", 2, lambda x: _without_at(x, len(x) // 2)),
        ("keep only the middle item", 3, lambda x: [_need(x, x)[len(x) // 2]]),
        ("repeat the first item at the front", 2, lambda x: x[:1] + x),
        ("repeat the first item at the end", 2, lambda x: x + x[:1]),
        ("repeat the last item at the end", 2, lambda x: x + x[-1:]),
        ("repeat the last item at the front", 2, lambda x: x[-1:] + x),
        ("write each run of equal items as its length and the item", 3, lambda x: [v for run in _runs(x) for v in run]),
        ("write the length of each run of equal items", 2, lambda x: [run[0] for run in _runs(x)]),
        ("replace each item by how often it occurs", 2, lambda x: [x.count(v) for v in x]),
        ("sort by how often each item occurs, most often first", 3,
         lambda x: sorted(x, key=lambda v: -x.count(v))),
        ("count the items", 1, len),
        ("count the different items", 2, lambda x: len(set(x))),
        ("take the first item", 1, lambda x: _need(x, x)[0]),
        ("take the last item", 1, lambda x: _need(x, x)[-1]),
        ("add the number of items at the end", 2, lambda x: x + [len(x)]),
        ("add the number of items at the front", 2, lambda x: [len(x)] + x),
        ("take the item that occurs most often", 2, lambda x: Counter(_need(x, x)).most_common(1)[0][0]),
    ]
    for k in (1, 2, 3, 4):
        price = 1 if k == 1 else 2
        ops += [
            (f"drop the first {_s(k)}", price, lambda x, k=k: x[k:]),
            (f"drop the last {_s(k)}", price, lambda x, k=k: x[:-k]),
            (f"keep only the first {_s(k)}", price + (k == 1), lambda x, k=k: x[:k]),
            (f"keep only the last {_s(k)}", price + (k == 1), lambda x, k=k: x[-k:]),
        ]
        if k < 4:
            ops += [
                (f"move the first {_s(k)} to the end", price, lambda x, k=k: x[k % len(x):] + x[:k % len(x)] if x else x),
                (f"move the last {_s(k)} to the front", price,
                 lambda x, k=k: x[-(k % len(x)):] + x[:-(k % len(x))] if x and k % len(x) else x),
            ]
        if k > 1:
            place = {2: "2nd", 3: "3rd", 4: "4th"}[k]
            ops += [(f"drop the {place} item", 3, lambda x, k=k: _without_at(x, k - 1)),
                    (f"take the {place} item", 2, lambda x, k=k: _need(len(x) >= k, x)[k - 1])]
    ops += [("keep only the first 5 items", 2, lambda x: x[:5]), ("keep only the last 5 items", 2, lambda x: x[-5:])]
    return ops


# -------------------------------------------------------------------------------------------- lists of numbers


def _running(x, join):
    out = []
    for v in x:
        out.append(join(out[-1], v) if out else v)
    return out


def _neighbours(x, join):
    return [join(a, b) for a, b in zip(x, x[1:])]


def _prime(n):
    return n > 1 and all(n % d for d in range(2, math.isqrt(n) + 1))


def _number_list_operations():
    ops = [
        ("keep the even numbers", 1, lambda x: [v for v in x if v % 2 == 0]),
        ("keep the odd numbers", 1, lambda x: [v for v in x if v % 2]),
        ("put the even numbers first, then the odd ones", 2, lambda x: sorted(x, key=lambda v: v % 2)),
        ("put the odd numbers first, then the even ones", 2, lambda x: sorted(x, key=lambda v: 1 - v % 2)),
        ("move the zeros to the end", 2, lambda x: sorted(x, key=lambda v: v == 0)),
        ("drop the largest number", 2, lambda x: [v for v in x if v != max(x)]),
        ("drop the smallest number", 2, lambda x: [v for v in x if v != min(x)]),
        ("drop the first of the largest numbers", 3, lambda x: _without_at(x, x.index(max(x)))),
        ("drop the first of the smallest numbers", 3, lambda x: _without_at(x, x.index(min(x)))),
        ("keep the numbers above the average", 2, lambda x: [v for v in x if v * len(x) > sum(x)]),
        ("keep the numbers below the average", 2, lambda x: [v for v in x if v * len(x) < sum(x)]),
        ("keep the numbers larger than the one before them", 2,
         lambda x: [b for a, b in zip(x, x[1:]) if b > a]),
        ("keep the first number and each one larger than the one before it", 3,
         lambda x: x[:1] + [b for a, b in zip(x, x[1:]) if b > a]),
        ("keep the numbers smaller than the one before them", 3, lambda x: [b for a, b in zip(x, x[1:]) if b < a]),
        ("keep each number that is larger than all before it", 3,
         lambda x: [v for i, v in enumerate(x) if all(v > u for u in x[:i])]),
        ("keep the numbers larger than the first one", 3, lambda x: [v for v in x if v > x[0]]),
        ("keep the numbers smaller than the first one", 3, lambda x: [v for v in x if v < x[0]]),
        ("keep the prime numbers", 2, lambda x: [v for v in x if _prime(v)]),
        ("square every number", 1, lambda x: [v * v for v in x]),
        ("change the sign of every number", 2, lambda x: [-v for v in x]),
        ("make every number positive", 2, lambda x: [abs(v) for v in x]),
        ("halve every number, rounding down", 2, lambda x: [v // 2 for v in x]),
        ("replace the numbers by their running total", 1, lambda x: _running(x, lambda a, b: a + b)),
        ("replace the numbers by their running total, last digit only", 1,
         lambda x: [v % 10 for v in _running(x, lambda a, b: a + b)]),
        ("replace the numbers by their running product", 2, lambda x: _running(x, lambda a, b: a * b)),
        ("replace the numbers by their running maximum", 2, lambda x: _running(x, max)),
        ("replace the numbers by their running minimum", 2, lambda x: _running(x, min)),
        ("take the differences between neighbours (next minus this)", 1, lambda x: _neighbours(x, lambda a, b: b - a)),
        ("take the differences between neighbours (this minus next)", 3, lambda x: _neighbours(x, lambda a, b: a - b)),
        ("take the distances between neighbours", 2, lambda x: _neighbours(x, lambda a, b: abs(a - b))),
        ("take the differences between neighbours, modulo 10", 2, lambda x: _neighbours(x, lambda a, b: (b - a) % 10)),
        ("add neighbours together", 2, lambda x: _neighbours(x, lambda a, b: a + b)),
        ("add neighbours together, last digit only", 2, lambda x: _neighbours(x, lambda a, b: (a + b) % 10)),
        ("multiply neighbours", 2, lambda x: _neighbours(x, lambda a, b: a * b)),
        ("take the larger of each two neighbours", 3, lambda x: _neighbours(x, max)),
        ("add the next number to each, the first after the last, last digit only", 3,
         lambda x: [(v + x[(i + 1) % len(x)]) % 10 for i, v in enumerate(x)]),
        ("add to each number its position, counting from 1", 2, lambda x: [v + i for i, v in enumerate(x, 1)]),
        ("add to each number its position, counting from 0", 2, lambda x: [v + i for i, v in enumerate(x)]),
        ("add to each number its position (from 1), last digit only", 2, lambda x: [(v + i) % 10 for i, v in enumerate(x, 1)]),
        ("add to each number its position (from 0), last digit only", 2, lambda x: [(v + i) % 10 for i, v in enumerate(x)]),
        ("subtract from each number its position (from 1)", 3, lambda x: [v - i for i, v in enumerate(x, 1)]),
        ("subtract from each number its position (from 0)", 3, lambda x: [v - i for i, v in enumerate(x)]),
        ("multiply each number by its position, counting from 1", 2, lambda x: [v * i for i, v in enumerate(x, 1)]),
        ("multiply each number by its position (from 1), last digit only", 3,
         lambda x: [v * i % 10 for i, v in enumerate(x, 1)]),
        ("multiply each number by its position, counting from 0", 3, lambda x: [v * i for i, v in enumerate(x)]),
        ("add the first number to every number", 3, lambda x: [v + x[0] for v in x]),
        ("add the first number to every number, last digit only", 3, lambda x: [(v + x[0]) % 10 for v in x]),
        ("add the last number to every number, last digit only", 3, lambda x: [(v + x[-1]) % 10 for v in x]),
        ("add the number of items to every number", 3, lambda x: [v + len(x) for v in x]),
        ("add the number of items to every number, last digit only", 3, lambda x: [(v + len(x)) % 10 for v in x]),
        ("subtract the smallest number from every number", 3, lambda x: [v - min(x) for v in x]),
        ("subtract every number from the largest", 3, lambda x: [max(x) - v for v in x]),
        ("replace each number by its rank (smallest = 1)", 3, lambda x: [sorted(set(x)).index(v) + 1 for v in x]),
        ("write each number as often as it says", 3, lambda x: [v for v in x for _ in range(_need(0 <= v < 30, v))]),
        ("take the numbers from 0 up to each number's value", 4, lambda x: [u for v in x for u in range(_need(0 <= v < 30, v))]),
        ("split every number into its digits", 2, lambda x: [int(d) for v in x for d in str(_need(v >= 0, v))]),
        ("replace every number by the sum of its digits", 2, lambda x: [sum(map(int, str(abs(v)))) for v in x]),
        ("keep only the last digit of every number", 2, lambda x: [v % 10 for v in x]),
        ("sort by last digit", 3, lambda x: sorted(x, key=lambda v: v % 10)),
        ("add them all up", 1, lambda x: sum(_need(x, x))),
        ("add them all up and keep the last digit", 2, lambda x: sum(_need(x, x)) % 10),
        ("multiply them all", 2, lambda x: math.prod(_need(x, x))),
        ("take the largest", 1, lambda x: max(_need(x, x))),
        ("take the smallest", 1, lambda x: min(_need(x, x))),
        ("take the largest minus the smallest", 2, lambda x: max(_need(x, x)) - min(x)),
        ("take the first minus the last", 3, lambda x: _need(x, x)[0] - x[-1]),
        ("add the first and the last", 2, lambda x: _need(x, x)[0] + x[-1]),
        ("take the middle value after sorting", 2, lambda x: sorted(_need(len(x) % 2, x))[len(x) // 2]),
        ("count the even numbers", 2, lambda x: sum(v % 2 == 0 for v in x)),
        ("count the odd numbers", 2, lambda x: sum(v % 2 for v in x)),
        ("add every other number up, starting with the 1st, and subtract the rest", 3,
         lambda x: sum(_need(x, x)[::2]) - sum(x[1::2])),
        ("count how often the number rises", 3, lambda x: sum(b > a for a, b in zip(x, x[1:]))),
        ("give the position of the largest, counting from 1", 3, lambda x: _need(x, x).index(max(x)) + 1),
        ("give the position of the largest, counting from 0", 3, lambda x: _need(x, x).index(max(x))),
        ("give the position of the smallest, counting from 1", 3, lambda x: _need(x, x).index(min(x)) + 1),
        ("read the items as the digits of one number", 2,
         lambda x: int("".join(str(_need(0 <= v <= 9, v)) for v in _need(x, x)))),
    ]
    for name, price, value in (("sum", 1, lambda x: sum(x)), ("last digit of the sum", 1, lambda x: sum(x) % 10),
                               ("largest number", 2, lambda x: max(x)), ("smallest number", 2, lambda x: min(x)),
                               ("number of different items", 3, lambda x: len(set(x))),
                               ("number of even numbers", 3, lambda x: sum(v % 2 == 0 for v in x))):
        ops += [(f"add the {name} at the end", price, lambda x, value=value: x + [value(_need(x, x))]),
                (f"add the {name} at the front", price + 1, lambda x, value=value: [value(_need(x, x))] + x)]
    for k in range(10):
        ops += [(f"add a {k} at the end", 2, lambda x, k=k: x + [k]), (f"add a {k} at the front", 2, lambda x, k=k: [k] + x),
                (f"drop every {k}", 2, lambda x, k=k: [v for v in x if v != k]),
                (f"keep the numbers above {k}", 2, lambda x, k=k: [v for v in x if v > k]),
                (f"keep the numbers below {k}", 2, lambda x, k=k: [v for v in x if v < k])]
    for k in range(1, 11):
        ops += [(f"add {k} to every number", 1, lambda x, k=k: [v + k for v in x]),
                (f"subtract {k} from every number", 1, lambda x, k=k: [v - k for v in x])]
    for k in range(1, 10):
        ops.append((f"add {k} to every number, last digit only", 1, lambda x, k=k: [(v + k) % 10 for v in x]))
    for k in range(2, 11):
        ops += [(f"multiply every number by {k}", 1, lambda x, k=k: [v * k for v in x]),
                (f"take the remainder of every number after dividing by {k}", 2, lambda x, k=k: [v % k for v in x])]
    for k in range(2, 10):
        ops.append((f"multiply every number by {k}, last digit only", 2, lambda x, k=k: [v * k % 10 for v in x]))
    for k in (3, 4, 5):
        ops += [(f"keep the multiples of {k}", 2, lambda x, k=k: [v for v in x if v % k == 0]),
                (f"drop the multiples of {k}", 3, lambda x, k=k: [v for v in x if v % k])]
    for k in (9, 10):
        ops.append((f"subtract every number from {k}", 2, lambda x, k=k: [k - v for v in x]))
    ops.append(("subtract every number from 10, last digit only", 2, lambda x: [(10 - v) % 10 for v in x]))
    return ops


# --------------------------------------------------------------------------------------------------- one number


def _divisors(n):
    return [d for d in range(1, n + 1) if n % d == 0]


def _fibonacci(n):
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


def _nth_prime(n):
    found, candidate = 0, 1
    while found < n:
        candidate += 1
        found += _prime(candidate)
    return candidate


def _number_operations():
    ops = [
        ("square it", 1, lambda n: n * n), ("cube it", 1, lambda n: n ** 3), ("change its sign", 2, lambda n: -n),
        ("add up the numbers from 1 to it", 2, lambda n: n * (n + 1) // 2), ("halve it, rounding down", 1, lambda n: n // 2),
        ("add up its digits", 1, lambda n: sum(map(int, str(abs(n))))),
        ("multiply its digits", 2, lambda n: math.prod(map(int, str(abs(n))))),
        ("reverse its digits", 1, lambda n: int(str(_need(n >= 0, n))[::-1])),
        ("sort its digits, smallest first", 2, lambda n: int("".join(sorted(str(_need(n >= 0, n)))))),
        ("sort its digits, largest first", 2, lambda n: int("".join(sorted(str(_need(n >= 0, n)), reverse=True)))),
        ("add up the squares of its digits", 2, lambda n: sum(int(d) ** 2 for d in str(abs(n)))),
        ("count its digits", 2, lambda n: len(str(abs(n)))),
        ("take the product of the numbers from 1 to it", 2, lambda n: math.factorial(_need(0 <= n <= 20, n))),
        ("take 2 to the power of it", 2, lambda n: 2 ** _need(0 <= n <= 64, n)),
        ("count its divisors", 2, lambda n: len(_divisors(_need(0 < n < 5000, n)))),
        ("add up its divisors", 2, lambda n: sum(_divisors(_need(0 < n < 5000, n)))),
        ("add up its divisors except itself", 3, lambda n: sum(_divisors(_need(0 < n < 5000, n))[:-1])),
        ("take the Fibonacci number at that place", 3, lambda n: _fibonacci(_need(0 <= n <= 60, n))),
        ("take the prime number at that place", 3, lambda n: _nth_prime(_need(0 < n <= 200, n))),
        ("say whether it is even", 2, lambda n: n % 2 == 0), ("say whether it is odd", 2, lambda n: n % 2 == 1),
        ("say whether it is prime", 2, lambda n: _prime(_need(n < 10 ** 7, n))),
        ("write it in binary", 2, lambda n: bin(_need(n >= 0, n))[2:]),
        ("multiply it by the number after it", 2, lambda n: n * (n + 1)),
        ("put it in a list", 1, lambda n: [n]), ("write its digits as a list", 1, lambda n: [int(d) for d in str(abs(n))]),
        ("list the numbers from 1 to it", 2, lambda n: list(range(1, _need(0 <= n <= 60, n) + 1))),
        ("list its divisors", 2, lambda n: _divisors(_need(0 < n < 5000, n))),
    ]
    for k in range(1, 11):
        ops += [(f"add {k}", 1, lambda n, k=k: n + k), (f"subtract {k}", 1, lambda n, k=k: n - k)]
    for k in range(2, 11):
        ops += [(f"multiply by {k}", 1, lambda n, k=k: n * k), (f"take the remainder after dividing by {k}", 2, lambda n, k=k: n % k),
                (f"divide by {k}, rounding down", 2, lambda n, k=k: n // k)]
    return ops


# --------------------------------------------------------------------------------------------------------- text


def _shifted(text, k):
    return "".join(
        ALPHABET[(ALPHABET.index(c.lower()) + k) % 26].upper() if c.isupper() else ALPHABET[(ALPHABET.index(c) + k) % 26]
        if c.lower() in ALPHABET else c for c in text)


def _mirrored(text):
    return "".join(
        (ALPHABET[25 - ALPHABET.index(c.lower())].upper() if c.isupper() else ALPHABET[25 - ALPHABET.index(c)])
        if c.lower() in ALPHABET else c for c in text)


def _text_operations():
    ops = [
        ("write it backwards", 1, lambda t: t[::-1]), ("write it in capitals", 1, lambda t: t.upper()),
        ("write it in small letters", 1, lambda t: t.lower()), ("capitalise its first letter", 1, lambda t: t[:1].upper() + t[1:]),
        ("capitalise its last letter", 2, lambda t: t[:-1] + t[-1:].upper()),
        ("swap capitals and small letters", 2, lambda t: t.swapcase()),
        ("drop the vowels", 1, lambda t: "".join(c for c in t if c not in VOWELS)),
        ("keep only the vowels", 2, lambda t: "".join(c for c in t if c in VOWELS)),
        ("write the vowels in capitals", 2, lambda t: "".join(c.upper() if c in VOWELS else c for c in t)),
        ("replace the vowels by *", 2, lambda t: "".join("*" if c in VOWELS else c for c in t)),
        ("write every letter twice", 1, lambda t: "".join(c * 2 for c in t)),
        ("write every vowel twice", 2, lambda t: "".join(c * 2 if c in VOWELS else c for c in t)),
        ("write it twice", 1, lambda t: t + t), ("write it twice with a hyphen between", 2, lambda t: f"{t}-{t}"),
        ("sort its letters", 1, lambda t: "".join(sorted(t))),
        ("sort its letters, last of the alphabet first", 2, lambda t: "".join(sorted(t, reverse=True))),
        ("drop repeated letters, keeping the first of each", 2, lambda t: "".join(dict.fromkeys(t))),
        ("drop a letter equal to the one right before it", 2, lambda t: "".join(_squeezed(t))),
        ("swap its first and last letter", 2, lambda t: _need(len(t) > 1, t)[-1] + t[1:-1] + t[0]),
        ("swap the letters in pairs", 2, lambda t: "".join(_pairs_swapped(t))),
        ("keep every other letter, starting with the 1st", 2, lambda t: t[::2]),
        ("keep every other letter, starting with the 2nd", 2, lambda t: t[1::2]),
        ("replace each letter by its mirror in the alphabet (a-z, b-y, ...)", 2, _mirrored),
        ("count its letters", 1, len), ("count its vowels", 1, lambda t: sum(c in VOWELS for c in t)),
        ("count its words", 2, lambda t: len(t.split())), ("write its words in reverse order", 1, lambda t: " ".join(t.split()[::-1])),
        ("take the first letter of each word", 1, lambda t: "".join(w[0] for w in _need(" " in t, t).split())),
        ("take its first word", 2, lambda t: _need(" " in t, t).split()[0]),
        ("take its last word", 2, lambda t: _need(" " in t, t).split()[-1]),
        ("sort its words", 2, lambda t: " ".join(sorted(_need(" " in t, t).split()))),
        ("capitalise each word", 2, lambda t: " ".join(w[:1].upper() + w[1:] for w in t.split(" "))),
        ("drop the spaces", 2, lambda t: _need(" " in t, t).replace(" ", "")),
        ("replace the spaces by hyphens", 2, lambda t: _need(" " in t, t).replace(" ", "-")),
        ("replace the spaces by underscores", 2, lambda t: _need(" " in t, t).replace(" ", "_")),
        ("add up the places of its letters in the alphabet", 3,
         lambda t: sum(ALPHABET.index(_need(c.lower() in ALPHABET, c.lower())) + 1 for c in t)),
        ("take its first letter", 1, lambda t: _need(t, t)[0]), ("take its last letter", 1, lambda t: _need(t, t)[-1]),
        ("take its middle letter", 3, lambda t: _need(len(t) % 2, t)[len(t) // 2]),
        ("write its letters as a list", 3, lambda t: list(t)),
        ("add its length at the end", 2, lambda t: f"{t}{len(t)}"),
        ("replace what is between its first and last letter by how many letters that is", 3,
         lambda t: f"{_need(len(t) > 2, t)[0]}{len(t) - 2}{t[-1]}"),
    ]
    for k in (1, 2, 3):
        price = 1 if k == 1 else 2
        ops += [(f"drop its first {_s(k, 'letter')}", price, lambda t, k=k: t[k:]),
                (f"drop its last {_s(k, 'letter')}", price, lambda t, k=k: t[:-k]),
                (f"keep its first {_s(k, 'letter')}", 2, lambda t, k=k: t[:k]),
                (f"keep its last {_s(k, 'letter')}", 2, lambda t, k=k: t[-k:]),
                (f"move its first {_s(k, 'letter')} to the end", price, lambda t, k=k: t[k:] + t[:k]),
                (f"move its last {_s(k, 'letter')} to the front", price, lambda t, k=k: t[-k:] + t[:-k])]
    for k in [*range(1, 14), *range(-12, 0)]:
        places = f"{abs(k)} place{'s' if abs(k) > 1 else ''} {'on' if k > 0 else 'back'}"
        ops.append((f"move every letter {places} in the alphabet", 1 if abs(k) <= 3 else 2, lambda t, k=k: _shifted(t, k)))
    return ops


def _each(operations):
    """Text operations on every item of a list of texts."""
    return [(f"for each item: {name}", price + 1, lambda x, function=function: [function(v) for v in x])
            for name, price, function in operations]


LISTS, NUMBER_LISTS, NUMBERS, TEXTS = (_list_operations(), _number_list_operations(), _number_operations(),
                                       _text_operations())
TEXT_LISTS = _each(TEXTS)


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def operations_for(values):
    """The operations that can apply to these values: all lists, all texts or all whole numbers."""
    if all(isinstance(value, list) for value in values):
        items = [item for value in values for item in value]
        if all(_whole(item) for item in items):
            return LISTS + NUMBER_LISTS
        return LISTS + TEXT_LISTS if all(isinstance(item, str) for item in items) else LISTS
    if all(isinstance(value, str) for value in values):
        return TEXTS
    return NUMBERS if all(_whole(value) for value in values) else []


# ------------------------------------------------------------------------------------- a last step read off the examples


def _last_steps(values, wanted):
    """Last steps whose own constant is read off the examples: "add 'ing' at the end", "multiply by 37, then add 4"."""
    count = len(wanted)
    found = []
    if count < 2:
        return found
    now = values[:count]
    if all(isinstance(v, str) and isinstance(w, str) for v, w in zip(now, wanted)):
        ends = {w[len(v):] for v, w in zip(now, wanted) if w.startswith(v)}
        if len(ends) == 1 and all(w.startswith(v) for v, w in zip(now, wanted)) and (end := ends.pop()):
            found.append((f"add {end!r} at the end", 2, lambda t, end=end: t + end))
        starts = {w[:len(w) - len(v)] for v, w in zip(now, wanted) if w.endswith(v)}
        if len(starts) == 1 and all(w.endswith(v) for v, w in zip(now, wanted)) and (start := starts.pop()):
            found.append((f"add {start!r} at the front", 2, lambda t, start=start: start + t))
    elif all(isinstance(v, list) and isinstance(w, list) for v, w in zip(now, wanted)):
        more = len(wanted[0]) - len(now[0])
        if more > 0 and all(len(w) - len(v) == more for v, w in zip(now, wanted)):
            end = wanted[0][-more:]
            if all(w == v + end for v, w in zip(now, wanted)):
                found.append((f"add {', '.join(map(str, end))} at the end", 2, lambda x, end=end: x + end))
            start = wanted[0][:more]
            if all(w == start + v for v, w in zip(now, wanted)):
                found.append((f"add {', '.join(map(str, start))} at the front", 2, lambda x, start=start: start + x))
        if more == 0 and all(_whole(a) for v in [*now, *wanted] for a in v):
            first = next(((a, b) for v, w in zip(now, wanted) if len(v) == len(w) for a, b in zip(v, w)), None)
            if first is not None and first[1] - first[0]:
                k = first[1] - first[0]
                if all(w == [a + k for a in v] for v, w in zip(now, wanted)):
                    found.append((f"{'add' if k > 0 else 'subtract'} {abs(k)} {'to' if k > 0 else 'from'} every number", 2,
                                  lambda x, k=k: [a + k for a in x]))
    elif all(_whole(v) and _whole(w) for v, w in zip(now, wanted)):
        points = sorted(set(zip(now, wanted)))
        if len(points) >= 2 and len({v for v, _ in points}) == len(points):
            (x0, y0), (x1, y1) = points[0], points[1]
            # Two points always lie on a line: a rule needs a third, or only one constant to fit.
            if (y1 - y0) % (x1 - x0) == 0:
                k = (y1 - y0) // (x1 - x0)
                c = y0 - k * x0
                if all(w == k * v + c for v, w in points) and (len(points) > 2 or not k in (0, 1) and c == 0 or k == 1) and k:
                    parts = ([f"multiply by {k}"] if k != 1 else []) + ([f"{'add' if c > 0 else 'subtract'} {abs(c)}"] if c else [])
                    if parts:
                        found.append((", then ".join(parts), 1 + len(parts), lambda n, k=k, c=c: k * n + c))
    return found


# --------------------------------------------------------------------------------------------------- the search


def _frozen(value):
    return (isinstance(value, bool), tuple(value) if isinstance(value, list) else value)


def _key(values):
    """What these values are remembered by; lists inside lists are remembered by how they are written."""
    key = tuple(map(_frozen, values))
    try:
        hash(key)
    except TypeError:
        return tuple(map(repr, values))
    return key


def _right(got, wanted):
    return got == wanted and isinstance(got, bool) == isinstance(wanted, bool) and isinstance(got, list) == isinstance(
        wanted, list)


def _fine(value):
    if isinstance(value, int):
        return abs(value) < 10 ** 15
    if isinstance(value, list):
        return len(value) <= 120 and all(not isinstance(v, int) or abs(v) < 10 ** 15 for v in value)
    return not isinstance(value, str) or len(value) <= 300


def apply(function, value):
    """The operation on one value, or _No where it makes no sense there."""
    try:
        got = function(value)
    except _No:
        raise
    except Exception as error:
        raise _No from error
    if not _fine(got):
        raise _No
    return got


def search(pairs, asked=None, *, longest=3, limit=LIMIT):
    """The rules that fit every example, shortest and simplest first: [{"steps", "answer", "cost", "shown"}].

    ``shown`` follows each input through the steps, the asked one last. Rules are compared by their answer for
    ``asked``: one entry per answer, at most four. Empty when no sequence of ``longest`` operations fits."""
    wanted = [out for _, out in pairs]
    inputs = [given for given, _ in pairs] + ([asked] if asked is not None else [])
    if len(pairs) < 2 or all(_right(given, out) for given, out in pairs) or not operations_for(inputs):
        return []
    count, tried = len(wanted), 0
    level = [((), 0, inputs)]
    seen = {_key(inputs)}
    for length in range(1, longest + 1):
        fits, following = {}, []
        for steps, cost, values in level:
            table = [*_last_steps(values, wanted), *operations_for(values)]
            for name, price, function in table:
                tried += 1
                if tried > limit:
                    return _ranked(fits, inputs)
                try:
                    first = apply(function, values[0])
                except _No:
                    continue
                fit = _right(first, wanted[0])
                if not fit and length == longest:
                    continue
                try:
                    results = [apply(function, value) for value in values]
                except _No:
                    continue
                if fit and all(_right(got, out) for got, out in zip(results, wanted)):
                    answer = _key(results[-1:]) if asked is not None else None
                    rule = (cost + price, len(fits), (*steps, (name, function)))
                    if answer not in fits or rule[0] < fits[answer][0]:
                        fits[answer] = rule
                    continue
                if length == longest:
                    continue
                key = _key(results)
                if key in seen:
                    continue
                seen.add(key)
                # Nothing is left to tell the examples apart: every further step gives them all the same output.
                if count > 1 and len(set(key[:count])) == 1 and len({str(out) for out in wanted}) > 1:
                    continue
                following.append(((*steps, (name, function)), cost + price, results))
        if fits:
            return _ranked(fits, inputs)
        # The cheapest first: when the search has to stop, it has tried the most ordinary rules.
        level = sorted(following, key=lambda item: item[1])
    return []


def _ranked(fits, inputs):
    out = []
    for cost, _, steps in sorted(fits.values(), key=lambda rule: rule[:2])[:4]:
        shown = []
        for value in inputs:
            path = [value]
            for _, function in steps:
                path.append(function(path[-1]))
            shown.append(path)
        out.append({"steps": [name for name, _ in steps], "cost": cost, "answer": shown[-1][-1], "shown": shown})
    return out
