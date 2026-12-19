"""HAYAT's field exam: preview its tasks, report a run, compare two runs, seal and retire a holdout.

    python scripts/exam.py preview --split dev [--per 1] [--areas conversation] [--families correction] [--show 5]
    python scripts/exam.py report .test-runs/exam/branch-dev [--json]
    python scripts/exam.py compare .test-runs/exam/base-dev .test-runs/exam/branch-dev [--json]
    python scripts/exam.py seal --base <commit> --branch <commit> --note "round 1"
    python scripts/exam.py retire --seed <seed> .test-runs/exam/base-holdout .test-runs/exam/branch-holdout

A run itself goes through tests/test_live_exam.py (HAYAT_LIVE=1). The holdout seed comes only from ``seal``, drawn
after the code under test is frozen; each side runs it once, then ``retire`` records the comparison and the seed is
refused from then on. Two runs compare only when they graded with the same exam code (``exam_hash``), split and seed.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.evaluation.exam import core, results, runner  # noqa: E402


def _names(text: str | None) -> list[str] | None:
    return [name.strip() for name in (text or "").split(",") if name.strip()] or None


def _info(folder: Path) -> dict:
    path = Path(folder) / "run-info.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _ledger(args) -> Path:
    return Path(args.ledger) if args.ledger else ROOT / core.LEDGER


def preview(args) -> None:
    tasks = core.generate(args.split, args.per, seed=args.seed, families=_names(args.families),
                          areas=_names(args.areas))
    print(f"{len(tasks)} tasks:", dict(Counter(task.area for task in tasks)))
    for task in tasks[: args.show]:
        print("=" * 100)
        print(task.id, f"({task.area})", f"folder={task.folder or '-'}", sorted(task.files))
        for number, turn in enumerate(task.turns, 1):
            print(f"  turn {number}: {turn}")
        for check in task.checks:
            print(f"  check{'' if check.turn is None else f' (turn {check.turn + 1})'}: {check.says}")


def report(args) -> None:
    rows = runner.load_rows(Path(args.run))
    summary = results.report(rows)
    if args.json:
        print(json.dumps(summary, indent=2))
        return
    info = _info(Path(args.run))
    print(results.markdown(summary, title=f"{info.get('label', args.run)} on {info.get('split', '?')} "
                                          f"(commit {str(info.get('commit', ''))[:9]}, exam {info.get('exam_hash')})"))
    for row in rows:
        if not row["correct"]:
            print(f"- {row['task']}: {row.get('why', '')[:160]}")


def compare(args) -> dict:
    base, new = Path(args.base), Path(args.new)
    if not args.force:
        results.check_same_exam(_info(base), _info(new))
    comparison = results.compare(runner.load_rows(base), runner.load_rows(new))
    if getattr(args, "json", False):
        print(json.dumps(comparison, indent=2))
        return comparison
    if not comparison.get("paired"):
        print("no task appears in both runs")
        return comparison

    def line(name: str, c: dict) -> str:
        return (f"| {name} | {c['paired']} | {c['base']} | {c['new']} | {c['difference']:+.3f} "
                f"[{c['ci95'][0]:+.3f}, {c['ci95'][1]:+.3f}] | {c['p']} | {c['verdict']} | "
                f"{c['invented'][0]} -> {c['invented'][1]} |")

    print("| | tasks | base | new | difference [95%] | McNemar p | verdict | invented |")
    print("|---|---|---|---|---|---|---|---|")
    print(line("**all**", comparison))
    for name, c in comparison["areas"].items():
        print(line(name, c))
    print("gained:", ", ".join(comparison["gained"]) or "none")
    print("lost:", ", ".join(comparison["lost"]) or "none")
    return comparison


def seal(args) -> None:
    frozen = {"base": args.base, "branch": args.branch, "exam_hash": core.frozen_hash(ROOT)}
    seed = core.seal(frozen, ledger=_ledger(args), note=args.note)
    print(f"sealed holdout seed {seed} in {_ledger(args)} (exam {frozen['exam_hash']}); run each side once with "
          f"HAYAT_EXAM_SPLIT=holdout HAYAT_EXAM_SEED={seed}, then retire it")


def retire(args) -> None:
    for folder in (args.base, args.new):
        info = _info(Path(folder))
        if info.get("split") != "holdout" or info.get("seed") != args.seed:
            raise SystemExit(f"{folder} is not a run of holdout seed {args.seed}")
    args.force = False
    comparison = compare(args)
    summary = {key: comparison.get(key) for key in ("paired", "base", "new", "difference", "ci95", "p", "verdict")}
    core.retire(args.seed, summary, ledger=_ledger(args))
    print(f"retired holdout seed {args.seed}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("preview")
    p.add_argument("--split", default="dev", choices=core.SPLITS)
    p.add_argument("--per", type=int, default=1)
    p.add_argument("--seed", type=int)
    p.add_argument("--areas")
    p.add_argument("--families")
    p.add_argument("--show", type=int, default=5)
    p.set_defaults(func=preview)
    p = sub.add_parser("report")
    p.add_argument("run")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=report)
    p = sub.add_parser("compare")
    p.add_argument("base")
    p.add_argument("new")
    p.add_argument("--json", action="store_true")
    p.add_argument("--force", action="store_true", help="compare runs made with different exam code")
    p.set_defaults(func=compare)
    p = sub.add_parser("seal")
    p.add_argument("--base", required=True, help="the commit measured as the baseline")
    p.add_argument("--branch", required=True, help="the commit measured as the candidate")
    p.add_argument("--note", default="")
    p.add_argument("--ledger")
    p.set_defaults(func=seal)
    p = sub.add_parser("retire")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("base")
    p.add_argument("new")
    p.add_argument("--ledger")
    p.set_defaults(func=retire)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
