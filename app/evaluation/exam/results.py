"""Reading field-exam runs: accuracy per area and family with Wilson intervals, invented successes, style flags and
time; and a paired comparison of two runs on the same tasks, reported "better" or "worse" only when the paired
bootstrap interval excludes zero and McNemar's exact test agrees (the championship's rule)."""
from __future__ import annotations

from statistics import median

from app.evaluation.championship import stats


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    right = sum(1 for row in rows if row["correct"])
    lo, hi = stats.wilson(right, n)
    replies = [flags for row in rows for flags in row.get("style", [])]
    seconds = [row["seconds"] for row in rows if row.get("seconds") is not None]
    return {"tasks": n, "correct": right, "accuracy": round(right / n, 3) if n else 0.0,
            "ci95": [round(lo, 3), round(hi, 3)],
            "checks": f"{sum(row['passed'] for row in rows)}/{sum(row['total'] for row in rows)}",
            "invented": sum(1 for row in rows if row.get("hallucinated")),
            "incomplete": sum(1 for row in rows if not row.get("completed", True)),
            "robotic_replies": sum(1 for flags in replies if flags.get("robotic")),
            "narrating_replies": sum(1 for flags in replies if flags.get("narrates")),
            "replies": len(replies),
            "research_jobs": sum(sum(row.get("research_jobs", [])) for row in rows),
            "median_seconds": round(median(seconds), 1) if seconds else None}


def by(rows: list[dict], key: str) -> dict[str, dict]:
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row[key], []).append(row)
    return {name: summarize(group) for name, group in sorted(groups.items())}


def report(rows: list[dict]) -> dict:
    return {"overall": summarize(rows), "areas": by(rows, "area"), "families": by(rows, "family")}


def compare(base: list[dict], new: list[dict]) -> dict:
    """The same tasks in both runs, paired by task id."""
    old = {row["task"]: row for row in base}
    pairs = [(old[row["task"]], row) for row in new if row["task"] in old]
    if not pairs:
        return {"paired": 0}

    def paired(selected: list[tuple[dict, dict]]) -> dict:
        a = [bool(x["correct"]) for x, _ in selected]
        b = [bool(y["correct"]) for _, y in selected]
        test = stats.mcnemar_exact(a, b)
        diff, lo, hi = stats.paired_bootstrap(a, b)
        return {"paired": len(selected), "base": sum(a), "new": sum(b), "difference": round(diff, 3),
                "ci95": [round(lo, 3), round(hi, 3)], "p": round(test["p"], 4),
                "only_base": test.get("only_a"), "only_new": test.get("only_b"),
                "verdict": stats.verdict(lo, hi, test["p"]),
                "invented": [sum(1 for x, _ in selected if x.get("hallucinated")),
                             sum(1 for _, y in selected if y.get("hallucinated"))]}

    areas: dict[str, list] = {}
    for pair in pairs:
        areas.setdefault(pair[1]["area"], []).append(pair)
    gained = sorted(y["task"] for x, y in pairs if y["correct"] and not x["correct"])
    lost = sorted(y["task"] for x, y in pairs if x["correct"] and not y["correct"])
    return {**paired(pairs), "areas": {name: paired(group) for name, group in sorted(areas.items())},
            "gained": gained, "lost": lost}


def markdown(summary: dict, *, title: str = "") -> str:
    """A report as a Markdown table: one line overall, then per area and per family."""
    lines = [f"### {title}" if title else "", "",
             "| | tasks | correct | 95% interval | checks | invented | robotic replies | median s |",
             "|---|---|---|---|---|---|---|---|"]

    def line(name: str, s: dict) -> str:
        return (f"| {name} | {s['tasks']} | {s['correct']} ({s['accuracy']:.0%}) | {s['ci95'][0]:.0%}-{s['ci95'][1]:.0%}"
                f" | {s['checks']} | {s['invented']} | {s['robotic_replies']}/{s['replies']} | {s['median_seconds']} |")

    lines.append(line("**all**", summary["overall"]))
    lines += [line(f"area: {name}", s) for name, s in summary["areas"].items()]
    lines += [line(name, s) for name, s in summary["families"].items()]
    return "\n".join(lines).strip() + "\n"


def check_same_exam(info_a: dict, info_b: dict) -> None:
    """Two runs compare only when they graded with the same exam code and the same split and seed."""
    for key in ("exam_hash", "split", "seed"):
        if info_a.get(key) != info_b.get(key):
            raise ValueError(f"the runs differ in {key}: {info_a.get(key)!r} vs {info_b.get(key)!r}")
