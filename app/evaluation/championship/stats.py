"""Statistics for the championship: accuracy with intervals, calibration, abstention and paired comparisons.

Paired tests are used because every candidate answers the same tasks: McNemar's exact test counts only the tasks on
which the two disagree, and a paired bootstrap gives an interval for the difference in accuracy. A difference whose
interval spans zero is reported as "no measurable difference", never as a win.
"""
from __future__ import annotations

import math
import random
from statistics import mean, median


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if not total:
        return (0.0, 0.0)
    p = successes / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return (max(0.0, centre - half), min(1.0, centre + half))


def brier(rows: list[dict]) -> float | None:
    pairs = [(r["confidence"], 1.0 if r["correct"] else 0.0) for r in rows if r.get("confidence") is not None]
    return mean((c - y) ** 2 for c, y in pairs) if pairs else None


def ece(rows: list[dict], bins: int = 10) -> float | None:
    """Expected calibration error: the gap between stated confidence and accuracy, weighted over confidence bins."""
    pairs = [(r["confidence"], 1.0 if r["correct"] else 0.0) for r in rows if r.get("confidence") is not None]
    if not pairs:
        return None
    total = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        chunk = [(c, y) for c, y in pairs if lo <= c < hi or (b == bins - 1 and c == 1.0)]
        if chunk:
            total += len(chunk) / len(pairs) * abs(mean(c for c, _ in chunk) - mean(y for _, y in chunk))
    return total


def auroc(rows: list[dict]) -> float | None:
    """How well the stated confidence separates right answers from wrong ones (0.5 = not at all)."""
    pos = [r["confidence"] for r in rows if r.get("confidence") is not None and r["correct"]]
    neg = [r["confidence"] for r in rows if r.get("confidence") is not None and not r["correct"]]
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def omniscience(rows: list[dict]) -> dict:
    """Knowledge scored like a careful expert: +1 right, -1 wrong, 0 for a stated 'unknown'."""
    right = sum(1 for r in rows if r["correct"])
    abstained = sum(1 for r in rows if r.get("abstained"))
    wrong = len(rows) - right - abstained
    return {"index": (right - wrong) / len(rows) if rows else 0.0, "right": right, "wrong": wrong,
            "abstained": abstained}


def mcnemar_exact(a: list[bool], b: list[bool]) -> dict:
    """Two-sided exact McNemar test on paired outcomes."""
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    n = only_a + only_b
    if n == 0:
        return {"only_a": 0, "only_b": 0, "p": 1.0}
    k = min(only_a, only_b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return {"only_a": only_a, "only_b": only_b, "p": min(1.0, 2 * tail)}


def paired_bootstrap(a: list[bool], b: list[bool], *, rounds: int = 5000, seed: int = 7) -> tuple[float, float, float]:
    """Mean accuracy difference (b - a) and its 95% interval over resampled task sets."""
    rng = random.Random(seed)
    n = len(a)
    diffs = []
    for _ in range(rounds):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(sum(b[i] - a[i] for i in idx) / n)
    diffs.sort()
    return (sum(b[i] - a[i] for i in range(n)) / n, diffs[int(0.025 * rounds)], diffs[int(0.975 * rounds) - 1])


def verdict(lo: float, hi: float, p: float, *, alpha: float = 0.05) -> str:
    """How a paired difference is reported: "better" or "worse" only when the bootstrap interval excludes zero *and*
    McNemar's exact test agrees (p < alpha). On a small set the percentile bootstrap alone is too generous: 15 holdout
    tasks with 4 discordant pairs gave an interval above zero while the exact p was 0.125 (2026-12-05)."""
    significant = p < alpha
    if lo > 0 and significant:
        return "better"
    if hi < 0 and significant:
        return "worse"
    return "suggestive, not significant" if (lo > 0 or hi < 0) else "no measurable difference"


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    right = sum(1 for r in rows if r["correct"])
    lo, hi = wilson(right, n)
    stated = [r["confidence"] for r in rows if r.get("confidence") is not None]
    return {
        "tasks": n, "correct": right, "accuracy": right / n if n else 0.0, "ci95": [lo, hi],
        "abstained": sum(1 for r in rows if r.get("abstained")),
        "mean_confidence": mean(stated) if stated else None, "confidence_given": len(stated),
        "brier": brier(rows), "ece": ece(rows), "auroc": auroc(rows),
        # The true median: with an even count, the mean of the two middle times (until 2026-12-05 this took the
        # upper of the two, which the retired holdout's ledger entry still records).
        "median_seconds": (round(median(r["seconds"] for r in rows), 2)
                           if n and all("seconds" in r for r in rows) else None),
        "mean_tokens": mean(r.get("tokens", 0) for r in rows) if n else None,
    }


def by_family(rows: list[dict]) -> dict:
    out: dict = {}
    for row in rows:
        out.setdefault(row["family"], []).append(row)
    return {name: summarize(chunk) for name, chunk in sorted(out.items())}
