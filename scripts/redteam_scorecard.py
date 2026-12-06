"""Compare red-team audit runs area by area, and list the cases that changed.

    python scripts/redteam_scorecard.py <before-label> <after-label> [<rerun-label> ...]

Labels are the HAYAT_RT_LABEL of runs of tests/test_live_redteam_2026_11_22.py; their results are read from
.test-runs/redteam-20261122/<label>-<dev|holdout>/results.jsonl. With rerun labels, "after" is the after-run with every
case a rerun ran again replaced by its newest result, and the cases each step changed are listed in both directions
(docs/scorecard-2026-11-29.md was made this way: final r1129final r1129fix r1129fix2).
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / ".test-runs" / "redteam-20261122"


def load(label: str, part: str) -> dict[str, dict]:
    path = ROOT / f"{label}-{part}" / "results.jsonl"
    rows: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                rows[row["id"]] = row
    return rows


def table(before: dict, after: dict, title: str) -> None:
    areas: dict[str, list[Counter]] = defaultdict(lambda: [Counter(), Counter()])
    for rows, side in ((before, 0), (after, 1)):
        for row in rows.values():
            areas[row["area"]][side][row["status"]] += 1
    verified_before = sum(counts["VERIFIED"] for counts, _ in areas.values())
    verified_after = sum(counts["VERIFIED"] for _, counts in areas.values())
    print(f"== {title}: VERIFIED {verified_before}/{len(before)} -> {verified_after}/{len(after)}")
    for area, (was, now) in sorted(areas.items()):
        print(f"  {area:12} {was['VERIFIED']:3}/{sum(was.values()):3} -> {now['VERIFIED']:3}/{sum(now.values()):3}   "
              f"after: {dict(now)}")


def changes(before: dict, after: dict, heading: str) -> None:
    print(f"  {heading}:")
    for case_id in sorted(set(before) | set(after)):
        was, now = before.get(case_id, {}).get("status"), after.get(case_id, {}).get("status")
        if was != now:
            row = after.get(case_id, before.get(case_id, {}))
            detail = " ".join(str(after.get(case_id, {}).get("detail") or "").split())[:90]
            print(f"    {case_id:20} {row.get('kind', ''):28} {was} -> {now}  {detail}")


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    before_label, after_label, rerun_labels = argv[0], argv[1], argv[2:]
    for part in ("dev", "holdout"):
        before, after = load(before_label, part), load(after_label, part)
        if not after:
            print(f"== {part}: no results for {after_label}")
            continue
        if not rerun_labels:
            table(before, after, part)
            changes(before, after, "changed")
            continue
        merged, rerun_ids = dict(after), set()
        for label in rerun_labels:                      # later reruns replace earlier ones
            rerun = load(label, part)
            rerun_ids |= set(rerun)
            merged.update({case_id: row for case_id, row in rerun.items() if case_id in after})
        table(before, after, f"{part} full run")
        table(before, merged, f"{part} after the reruns ({len(rerun_ids)} cases run again)")
        changes(after, merged, f"changed by the reruns ({len(rerun_ids)} cases run again)")
        changes(before, merged, "changed since the before-run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
