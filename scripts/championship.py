"""HAYAT intelligence championship: generate tasks, run candidates, compare them, seal and use a holdout.

    python scripts/championship.py preview --split dev --per 1
    python scripts/championship.py run --candidate config.json --split dev --per 6 --label qwen4-off
    python scripts/championship.py report --labels qwen36-off qwen4-off [--split dev]
    python scripts/championship.py seal --frozen frozen.json --note "after round 2"
    python scripts/championship.py holdout --seed <sealed seed> --candidate config.json --label final-qwen4
    python scripts/championship.py archive --round 2026-12-05
    python scripts/championship.py report --labels qwen36-off qwen4abl-off --split holdout \\
        --evidence data/benchmarks/championship/evidence/2026-12-05

Results live in .test-runs/championship/<label>-<split>/results.jsonl (resumable). The holdout seed comes only from
``seal``; a retired seed is refused. ``archive`` keeps a round's rows in the repository (app/evaluation/championship/
evidence.py) and ``report --evidence`` reads them from there. See docs/championship-2026-12-05.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.evaluation.championship import core, evidence, runner, stats  # noqa: E402

RUNS = ROOT / ".test-runs" / "championship"


def _candidate(path: str) -> runner.Candidate:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return runner.Candidate(**data)


def _rows(label: str, split: str, archived: Path | None = None) -> list[dict]:
    if archived is not None:
        return evidence.load_rows(archived, f"{label}-{split}")
    return runner.load_rows(RUNS / f"{label}-{split}" / "results.jsonl")


def cmd_preview(args) -> None:
    for task in core.generate(args.split, args.per, families=args.families):
        print("=" * 100)
        print(task.id, "|", task.ability, "| answer:", json.dumps(task.record()["answer"])[:100])
        print(task.prompt)


def cmd_run(args) -> None:
    cand = _candidate(args.candidate)
    if args.label:
        cand.name = args.label
    tasks = core.generate(args.split, args.per, families=args.families)
    out = RUNS / f"{cand.name}-{args.split}" / "results.jsonl"
    print(f"{len(tasks)} tasks -> {out}")
    runner.run(cand, tasks, out, workers=args.workers)
    print(runner.summary_line(cand.name, _rows(cand.name, args.split)))


def _table(labels: list[str], split: str, archived: Path | None = None) -> None:
    data = {label: {r["task"]: r for r in _rows(label, split, archived)} for label in labels}
    common = sorted(set.intersection(*(set(d) for d in data.values()))) if data else []
    print(f"{len(common)} tasks answered by every candidate ({split})\n")
    for label in labels:
        rows = [data[label][t] for t in common]
        print(runner.summary_line(label, rows))
    families = sorted({data[labels[0]][t]["family"] for t in common})
    print("\nper family (correct / tasks):")
    print(f"{'family':16s}" + "".join(f"{label[:18]:>20s}" for label in labels))
    for fam in families:
        ids = [t for t in common if data[labels[0]][t]["family"] == fam]
        print(f"{fam:16s}" + "".join(f"{sum(data[l][t]['correct'] for t in ids):>17d}/{len(ids):<2d}" for l in labels))
    if len(labels) >= 2:
        base = labels[0]
        print(f"\npaired against {base}:")
        for label in labels[1:]:
            a = [bool(data[base][t]["correct"]) for t in common]
            b = [bool(data[label][t]["correct"]) for t in common]
            diff, lo, hi = stats.paired_bootstrap(a, b)
            test = stats.mcnemar_exact(a, b)
            verdict = stats.verdict(lo, hi, test["p"])   # interval and exact test must agree
            print(f"  {label}: {diff:+.1%} [{lo:+.1%}, {hi:+.1%}], only {base} right {test['only_a']}, only {label} "
                  f"right {test['only_b']}, McNemar p={test['p']:.3f} -> {verdict}")
    print("\ncalibration (stated confidence vs being right):")
    for label in labels:
        rows = [data[label][t] for t in common]
        s = stats.summarize(rows)
        sure_wrong = sum(1 for r in rows if not r["correct"] and (r.get("confidence") or 0) >= 0.9)
        auroc = f"{s['auroc']:.2f}" if s["auroc"] is not None else "n/a"
        mean_conf = f"{s['mean_confidence']:.1%}" if s["mean_confidence"] is not None else "n/a"
        print(f"  {label}: mean stated {mean_conf} vs right {s['accuracy']:.1%}; AUROC {auroc}; wrong but stated "
              f">=90%: {sure_wrong}; no confidence given: {s['tasks'] - s['confidence_given']}")
    knowledge = [t for t in common if data[labels[0]][t]["family"] == "knowledge"]
    if knowledge:
        print("\nknowledge (+1 right, -1 wrong, 0 'unknown'):")
        for label in labels:
            o = stats.omniscience([data[label][t] for t in knowledge])
            print(f"  {label}: index {o['index']:+.2f} (right {o['right']}, wrong {o['wrong']}, unknown {o['abstained']})")


def cmd_report(args) -> None:
    if args.evidence is not None:
        problems = evidence.verify(args.evidence)
        if problems:
            raise SystemExit("the archive does not match its manifest: " + "; ".join(problems))
    _table(args.labels, args.split, args.evidence)


def cmd_archive(args) -> None:
    sources = evidence.run_sources(RUNS)
    for item in args.extra:
        name, _, path = item.partition("=")
        sources[name] = Path(path)
    made = evidence.archive(args.round, sources, notes=args.note)
    print(f"archived {len(made['files'])} row files in {evidence.EVIDENCE / args.round}")


def cmd_regrade(args) -> None:
    """Grade stored replies again with the current grader (the replies are kept; only the scoring changes)."""
    for label in args.labels:
        path = RUNS / f"{label}-{args.split}" / "results.jsonl"
        rows = runner.load_rows(path)
        tasks = {t.id: t for t in core.generate(args.split, args.per)}
        changed = 0
        for row in rows:
            task = tasks.get(row["task"])
            if task is None or row.get("error"):
                continue
            new = core.grade(task, row.get("reply", ""))
            if new["correct"] != row["correct"] or new.get("abstained") != row.get("abstained"):
                changed += 1
                print(f"  {label} {row['task']}: {row['correct']} -> {new['correct']} ({new['why'][:80]})")
            row.update(new)
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{label}: {changed} grades changed")


def cmd_cascade(args) -> None:
    """Answer fast; escalate to the deep run only when the fast answer's own confidence is below a threshold."""
    fast = {r["task"]: r for r in _rows(args.fast, args.split)}
    deep = {r["task"]: r for r in _rows(args.deep, args.split)}
    common = sorted(set(fast) & set(deep))
    n = len(common)
    if not n:
        print("no tasks in common")
        return
    def acc(rows):
        return sum(1 for r in rows if r["correct"]) / n
    print(f"{n} tasks. fast alone {acc([fast[t] for t in common]):.1%} "
          f"(mean {sum(fast[t]['seconds'] for t in common) / n:.0f}s); deep alone {acc([deep[t] for t in common]):.1%} "
          f"(mean {sum(deep[t]['seconds'] for t in common) / n:.0f}s)")
    for tau in (0.5, 0.7, 0.8, 0.85, 0.9, 0.95, 0.99, 1.01):
        chosen, seconds, escalated = [], 0.0, 0
        for t in common:
            f = fast[t]
            conf = f.get("confidence")
            seconds += f["seconds"]
            if conf is None or conf < tau or f.get("abstained") and not f["correct"]:
                escalated += 1
                seconds += deep[t]["seconds"]
                chosen.append(deep[t])
            else:
                chosen.append(f)
        print(f"  escalate below {tau:.2f}: accuracy {acc(chosen):.1%}, escalated {escalated}/{n}, mean "
              f"{seconds / n:.0f}s per task")


def _canonical(task: core.Task, row: dict) -> str:
    """A comparable form of a stored answer, so two configurations' answers can be checked for agreement."""
    answer = core.read_answer(row.get("reply", "")) or ""
    special = core.any_special(answer)
    if special:
        return special
    kind = task.meta.get("real_kind", task.kind) if task.kind == "special" else task.kind
    if kind == "number":
        value = core.parse_number(answer)
        return "" if value is None else repr(round(value, 6))
    if kind == "fraction":
        value = core.parse_fraction(answer)
        return "" if value is None else str(value)
    if kind == "list":
        return str(core.parse_list(answer))
    return " ".join(answer.lower().split())


def cmd_agree(args) -> None:
    """Accept a fast answer when two fast configurations agree; send the task to the deep run when they do not."""
    tasks = {t.id: t for t in core.generate(args.split, args.per)}
    a = {r["task"]: r for r in _rows(args.first, args.split)}
    b = {r["task"]: r for r in _rows(args.second, args.split)}
    deep = {r["task"]: r for r in _rows(args.deep, args.split)}
    common = sorted(set(a) & set(b) & set(deep))
    n, right, seconds, escalated = len(common), 0, 0.0, 0
    agree_right = agree_total = 0
    for t in common:
        task = tasks[t]
        seconds += a[t]["seconds"] + b[t]["seconds"]
        same = (a[t]["correct"] == b[t]["correct"]) if task.kind == "code" else \
            (_canonical(task, a[t]) == _canonical(task, b[t]) != "")
        if same:
            agree_total += 1
            agree_right += bool(a[t]["correct"])
            right += bool(a[t]["correct"])
        else:
            escalated += 1
            seconds += deep[t]["seconds"]
            right += bool(deep[t]["correct"])
    print(f"{n} tasks: agreement-gated accuracy {right / n:.1%}, escalated {escalated}/{n}, mean {seconds / n:.0f}s; "
          f"when the two fast answers agreed they were right {agree_right}/{agree_total}")


def cmd_seal(args) -> None:
    frozen = json.loads(Path(args.frozen).read_text(encoding="utf-8"))
    seed = core.seal_holdout(frozen, note=args.note)
    print(f"sealed holdout seed {seed} (recorded in {core.LEDGER}); it can be used once.")


def cmd_holdout(args) -> None:
    core.check_holdout_usable(args.seed)
    cand = _candidate(args.candidate)
    cand.name = args.label
    tasks = core.generate("holdout", args.per, seed=args.seed, families=args.families)
    out = RUNS / f"{cand.name}-holdout" / "results.jsonl"
    runner.run(cand, tasks, out, workers=args.workers)
    print(runner.summary_line(cand.name, _rows(cand.name, "holdout")))


def cmd_retire(args) -> None:
    summary = {label: stats.summarize(_rows(label, "holdout")) for label in args.labels}
    core.retire_holdout(args.seed, summary)
    print(f"holdout seed {args.seed} retired")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview")
    p.add_argument("--split", default="dev")
    p.add_argument("--per", type=int, default=1)
    p.add_argument("--families", nargs="*")
    p.set_defaults(fn=cmd_preview)
    p = sub.add_parser("run")
    p.add_argument("--candidate", required=True)
    p.add_argument("--split", default="dev", choices=["dev", "validation"])
    p.add_argument("--per", type=int, default=6)
    p.add_argument("--label")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--families", nargs="*")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("report")
    p.add_argument("--labels", nargs="+", required=True)
    p.add_argument("--split", default="dev")
    p.add_argument("--evidence", type=Path, help="an archived round's folder: read its rows, not the run folders")
    p.set_defaults(fn=cmd_report)
    p = sub.add_parser("archive")
    p.add_argument("--round", required=True, help="the round's name, e.g. 2026-12-05; written once")
    p.add_argument("--extra", nargs="*", default=[], metavar="NAME=PATH", help="rows kept outside the run folders")
    p.add_argument("--note", nargs="*", default=[], help="notes for the manifest")
    p.set_defaults(fn=cmd_archive)
    p = sub.add_parser("regrade")
    p.add_argument("--labels", nargs="+", required=True)
    p.add_argument("--split", default="dev")
    p.add_argument("--per", type=int, default=6)
    p.set_defaults(fn=cmd_regrade)
    p = sub.add_parser("cascade")
    p.add_argument("--fast", required=True)
    p.add_argument("--deep", required=True)
    p.add_argument("--split", default="dev")
    p.set_defaults(fn=cmd_cascade)
    p = sub.add_parser("agree")
    p.add_argument("--first", required=True)
    p.add_argument("--second", required=True)
    p.add_argument("--deep", required=True)
    p.add_argument("--split", default="dev")
    p.add_argument("--per", type=int, default=6)
    p.set_defaults(fn=cmd_agree)
    p = sub.add_parser("seal")
    p.add_argument("--frozen", required=True)
    p.add_argument("--note", default="")
    p.set_defaults(fn=cmd_seal)
    p = sub.add_parser("holdout")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--per", type=int, default=8)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--families", nargs="*")
    p.set_defaults(fn=cmd_holdout)
    p = sub.add_parser("retire")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--labels", nargs="+", required=True)
    p.set_defaults(fn=cmd_retire)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
