"""Reasoning: the championship's 18 generated families, one task each, through the whole assistant.

The championship's own generator and grader are used unchanged (app/evaluation/championship/), seeded from the exam's
split, so these tasks are new even where the families are familiar.
"""
from __future__ import annotations

from app.evaluation.exam.core import Check, family


def _championship():
    from app.evaluation.championship import core as champ
    from app.evaluation.championship import families  # noqa: F401  (registers the generators)
    return champ


@family("reasoning", "reasoning", 18)
def reasoning(rng, folder, index):
    champ = _championship()
    name = sorted(champ.FAMILIES)[index % len(champ.FAMILIES)]
    ability, generator = champ.FAMILIES[name]
    data = generator(rng, "en")
    task = champ.Task(id=f"exam-{name}-{index}", family=name, ability=ability,
                      prompt=data["prompt"] + (champ.CODE_FORMAT if data["kind"] == "code" else champ.FORMAT),
                      kind=data["kind"], answer=data["answer"], accept=tuple(data.get("accept", ())),
                      special=data.get("special", ""), language=data.get("language", "en"),
                      meta=data.get("meta", {}))
    expected = task.record()["answer"]
    return {"turns": [task.prompt], "meta": {"championship_family": name, "expected": str(expected)[:200]},
            "checks": [Check(0, f"{name}: {str(expected)[:60]}",
                             lambda s: champ.grade(task, s.replies[0] if s.replies else "")["correct"])]}
