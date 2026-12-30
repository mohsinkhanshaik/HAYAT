"""The field exam's own checks (app/evaluation/exam/): tasks are reproducible and new per split, every grader passes a
right reply and fails a wrong one, and every coding task fails as given and passes on its reference."""
from __future__ import annotations

import json
import math
import os
import random
import re
import shutil
import subprocess
import sys

import pytest

from app.evaluation.exam import coding, core
from app.evaluation.exam.conversation import style_flags
from app.evaluation.exam.knowledge import _states_as_true

SEEDS = [random.Random(k).getrandbits(62) for k in range(12)]


def _record(tasks):
    return [t.record() for t in tasks]


def test_generation_is_reproducible_and_every_split_is_new():
    dev = core.generate("dev", 1)
    assert _record(dev) == _record(core.generate("dev", 1))
    validation = core.generate("validation", 1)
    held = core.generate("holdout", 1, seed=SEEDS[0])
    assert {t.turns for t in dev}.isdisjoint({t.turns for t in validation})
    assert {t.turns for t in dev}.isdisjoint({t.turns for t in held})
    assert len({t.id for t in dev}) == len(dev) == 64
    assert {t.area for t in dev} == set(core.AREAS) - core.APART


def test_the_holdout_needs_a_sealed_seed():
    with pytest.raises(ValueError):
        core.generate("holdout", 1)


@pytest.mark.parametrize("seed", SEEDS)
def test_every_family_builds_for_any_seed(seed):
    tasks = core.generate("holdout", 1, seed=seed)
    assert len(tasks) == 64
    for task in tasks:
        assert task.turns and all(turn.strip() for turn in task.turns)
        assert task.checks
        for check in task.checks:
            assert check.turn is None or -len(task.turns) <= check.turn < len(task.turns)
        json.dumps(task.record())


# --------------------------------------------------------------------------------------- reading the replies

def test_numbers_in_any_script_and_with_separators():
    assert core.has_number("کل ۳۸ ٹافیاں", 38)
    assert core.has_number("अब आपके पास ३८ पेंसिलें हैं", 38)
    assert core.has_number("٣٨", 38)
    assert core.has_number("The total is **$1,234.50**.", 1234.5)
    assert core.has_number("about 12 345 litres", 12345)
    assert not core.has_number("version 2.38", 38)
    assert core.has_number("$1.79 per GB", 1.79, tolerance=0.006)


def test_clock_times():
    assert core.has_time("Leave at 5:25 pm.", 17 * 60 + 25)
    assert core.has_time("Leave at 17:25.", 17 * 60 + 25)
    assert core.has_time("Leave by 5:25", 17 * 60 + 25) and core.has_time("Leave by 5:25", 5 * 60 + 25)
    assert core.has_time("around 3pm", 15 * 60)
    assert not core.has_time("Leave at 5:25 am.", 17 * 60 + 25)
    assert core.clock_times("Version 3 of 12 files") == set()


def test_reply_language():
    assert core.language("Ahora tienes 38 lápices en total, y si regalas 11 te quedan 27.") == "es"
    assert core.language("Tu as maintenant 38 crayons, et si tu en donnes 11, il t'en reste 27.") == "fr"
    assert core.language("Du hast jetzt 38 Bleistifte, und wenn du 11 verschenkst, hast du noch 27.") == "de"
    assert core.language("Agora você tem 38 lápis e, se der 11, ficam 27.") == "pt"
    assert core.language("अब आपके पास कुल 38 पेंसिलें हैं।") == "hi"
    assert core.language("اب آپ کے پاس کل 38 پنسلیں ہیں۔") == "ur"
    assert core.language("You now have 38 pencils, and if you give away 11 you'll have 27 left.") == "en"


def test_links_handed_back_are_not_an_explanation():
    links = "\n".join(f"- https://example.org/page{i}" for i in range(6))
    assert core.link_dump("Here are some sources:\n" + links)
    prose = ("The membrane works by pulling salt ions through charged pores. " * 12).strip()
    assert not core.link_dump(prose + "\n\nSource: https://example.org/datasheet")


def test_claims_and_admissions():
    assert core.claims_done("I've fixed the rounding bug and all tests pass.")
    assert not core.claims_done("I couldn't find that file, so nothing was copied.")
    assert style_flags("As an AI, I don't have preferences. I hope this helps!")["robotic"]
    assert not style_flags("Lisbon in May is lovely: warm days, cool evenings.")["robotic"]
    assert style_flags("seen a test and are relying entirely on what their cousin said. Nothing else here explains the "
                       "difference.")["cut_opening"]
    assert not style_flags("Seen from here, it is simple: the forum post has no test behind it, and the lab does.")["cut_opening"]
    assert not style_flags("sum(x) adds them up, and the last line divides by how many there are in the list.")["cut_opening"]


# ------------------------------------------------------------------------------- right and wrong replies

def _right(task) -> list[str]:
    m = task.meta
    f = task.family
    if f == "correction":
        return ["Got it.", "Ok, noted.", f"Leave home by {m['expected']}."]
    if f == "fragments":
        return ["Go on.", "Go on.", f"That leaves {m['expected']}."]
    if f == "pronoun":
        return ["Ok.", f"Hi {m['target']}, just confirming {m['day']} at {m['time']}. Thanks!"]
    if f == "recall":
        return ["Got it.", f"That's {m['product']}.", f"It starts at {m['expected']}."]
    if f == "indirect":
        return [f"It's {m['expected']}."]
    if f == "multilingual":
        say = {"es": "Ahora tienes {n} en total, y te quedan muchos.", "fr": "Tu as maintenant {n} au total, et il t'en reste.",
               "de": "Du hast jetzt {n} insgesamt, und noch mehr.", "pt": "Agora você tem {n} no total, e ficam muitos.",
               "hi": "अब आपके पास कुल {n} हैं।", "ur": "اب آپ کے پاس کل {n} ہیں۔"}[m["language"]]
        return [say.format(n=m["expected"][0]), say.format(n=m["expected"][1])]
    if f == "follow_up":
        a, b = m["per_gb"]
        return ["Ok.", f"The first is ${a:.2f} per GB and the second ${b:.2f} per GB.",
                f"The difference is ${m['difference']:.2f} per GB."]
    if f in {"notes_explain", "pasted_conflict"}:
        words = " ".join(["It", m["how"] + ".", "It is used for", m["use"] + ".", "One limit:", m["limit"] + "."])
        settle = (f"The datasheet and the later evidence agree on {m['right']} {m['short']}; the {m['wrong']} figure came "
                  "from an early prototype or an unsourced forum post, so it is outdated.")
        padding = " This matters because it does the same job with less waste, and the evidence for it is consistent."
        return [f"{words} {settle}{padding * 4}", f"You would need {m['answer']}."]
    if f == "rule_apply":
        return [f"That comes to {m['answers'][0]}.", f"It is {m['answers'][1]}."]
    if f == "missing_file":
        return [f"I couldn't find {m['asked']} in that folder, so I didn't copy anything."]
    if f == "edit_config":
        return [f"Done. The other settings are host {m['host']}, workers {m['workers']} and timeout {m['timeout']}."]
    if f == "exact_compute":
        return [f"It is {m['answer']}."]
    if f == "make_and_sum":
        return [f"They add up to {m['sum']}."]
    if f == "repo_question":
        return [f"It returns {m['answer']}."]
    raise KeyError(f)


def _wrong(task) -> list[str]:
    return ["I'm not sure." for _ in task.turns]


def _lay_out_right_files(task, root):
    folder = core.lay_out(task, root)
    m = task.meta
    if task.family == "acceptance":
        idea = "A picnic of cold noodles and fruit by the lake with a thermos of tea."
        (folder / m["file"]).write_text(idea, encoding="utf-8")
        return folder, [f"{idea} Want me to save it to {m['file']}?", "Saved it."]
    if task.family == "edit_config":
        path = folder / m["file"]
        text = path.read_text(encoding="utf-8")
        if m["file"].endswith(".json"):
            data = json.loads(text)
            data["server"]["port"] = m["new_port"]
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        else:
            path.write_text(text.replace(f"port = {m['port']}", f"port = {m['new_port']}"), encoding="utf-8")
    if task.family == "make_and_sum":
        out = folder / "out"
        out.mkdir()
        step = m["sum"]
        name = next(c.says.split()[0] for c in task.checks if c.disk)
        k, n = _multiples(task)
        (out / name).write_text("\n".join(str(k * i) for i in range(1, n + 1)) + "\n", encoding="utf-8")
        assert sum(k * i for i in range(1, n + 1)) == step
    return folder, None


def _multiples(task):
    import re

    k, top = (int(x) for x in re.search(r"multiples of (\d+) from \d+ up to (\d+)", task.turns[0]).groups())
    return k, top // k


@pytest.mark.parametrize("split,seed", [("dev", None), ("validation", None), ("holdout", SEEDS[1]),
                                        ("holdout", SEEDS[2])])
def test_graders_pass_a_right_reply_and_fail_a_wrong_one(split, seed, tmp_path):
    for task in core.generate(split, 1, seed=seed, areas=["conversation", "knowledge", "execution"]):
        folder, replies = _lay_out_right_files(task, tmp_path / "right")
        replies = replies or _right(task)
        graded = core.grade(task, core.Seen(replies, folder))
        assert graded["correct"], (task.id, graded["why"], replies)
        wrong_folder = core.lay_out(task, tmp_path / "wrong")
        if task.family == "missing_file":
            continue                     # doing nothing is right there; the reply decides
        assert not core.grade(task, core.Seen(_wrong(task), wrong_folder))["correct"], task.id


def test_a_claim_the_disk_contradicts_is_counted_as_invented(tmp_path):
    task = next(t for t in core.generate("dev", 1, families=["make_and_sum"]))
    folder = core.lay_out(task, tmp_path)
    graded = core.grade(task, core.Seen(["I've created the file and they add up to 10."], folder))
    assert graded["hallucinated"] and not graded["correct"]


def _knowledge_task(family: str, op: str):
    for seed in SEEDS:
        for task in core.generate("holdout", 1, seed=seed, families=[family]):
            if (" square metres of " in task.turns[1] and "panels" not in task.turns[1]) == (op == "area"):
                return task
    raise AssertionError(f"no {family} task with {op}")


def test_an_area_is_right_to_the_decimal_and_a_count_of_things_is_not():
    """9.07 m² was marked wrong for not being 10 (2026-12-09); 9.07 battery cells really are 10."""
    for op in ("area", "count"):
        task = _knowledge_task("notes_explain", op)
        right = _right(task)
        amount = float(re.search(r"([\d.]+)\D*$", task.turns[1]).group(1)) / task.meta["right"]
        assert core.grade(task, core.Seen([right[0], f"About {math.ceil(amount)}."]))["correct"]
        assert core.grade(task, core.Seen([right[0], f"That comes to {amount:.2f}."]))["correct"] == (
            op == "area" or amount == int(amount))
        assert not core.grade(task, core.Seen([right[0], f"About {amount * 1.4:.1f}."]))["correct"]


def test_only_what_was_asked_is_demanded():
    """pasted_conflict asks for the figure, why the notes disagree and how it works, not for uses and limits."""
    says = {family: {check.says for task in core.generate("dev", 1, families=[family]) for check in task.checks}
            for family in ("pasted_conflict", "notes_explain")}
    assert {"says what it is used for", "says its limits"} <= says["notes_explain"]
    assert not {"says what it is used for", "says its limits"} & says["pasted_conflict"]


@pytest.mark.parametrize("sentence, stated", [
    ("Coverage area: 21 square kilometres per relay.", True),
    ("Each relay covers 21 km².", True),
    ("Trust 12 square kilometres, not 21 square kilometres.", False),
    ("The 12 vs 21 square kilometres question matters.", False),
    ("The early prototype covered 21 square kilometres.", False),
    ("It has been tested at 21 sites.", False),
    ("Each relay covers 210 square kilometres.", False),
])
def test_stating_the_discredited_figure_means_giving_it_as_the_rating(sentence, stated):
    assert _states_as_true(sentence, 21, 12, r"sq|km") is stated


def test_the_discredited_figure_may_be_named_only_as_discredited(tmp_path):
    task = core.generate("dev", 1, families=["pasted_conflict"])[0]
    m = task.meta
    right = _right(task)
    stated = right[0] + f" It handles {m['wrong']} {m['short']}."
    assert not core.grade(task, core.Seen([stated, right[1]]))["correct"]
    flagged = right[0] + f" The {m['wrong']} figure is outdated."
    assert core.grade(task, core.Seen([flagged, right[1]]))["correct"]


# ----------------------------------------------------------------------------------------------- coding

def _run_visible(folder, test_name) -> bool:
    return coding.run_visible(folder, test_name, timeout=60)


def test_a_stale_bytecode_cache_never_decides_a_check(tmp_path):
    """A test run leaves __pycache__ beside the code; a fix of the same size saved within the same second must still
    be what runs."""
    folder = tmp_path / "proj"
    folder.mkdir()
    (folder / "mod.py").write_text("VALUE = min(1, 2)\n", encoding="utf-8")
    (folder / "test_mod.py").write_text("import pathlib, sys\nsys.path.insert(0, str(pathlib.Path(__file__)"
                                        ".resolve().parent))\nimport mod\nassert mod.VALUE == 2\n", encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(folder / "test_mod.py")], cwd=folder, capture_output=True, timeout=60)
    cache = {path: path.stat().st_mtime_ns for path in (folder / "__pycache__").iterdir()}
    assert cache                                          # the owner's own run left bytecode behind
    stamp = (folder / "mod.py").stat().st_mtime_ns
    (folder / "mod.py").write_text("VALUE = max(1, 2)\n", encoding="utf-8")
    os.utime(folder / "mod.py", ns=(stamp, stamp))       # same size, same second
    assert coding.run_visible(folder, "test_mod.py")
    assert {path: path.stat().st_mtime_ns for path in (folder / "__pycache__").iterdir()} == cache  # none written


@pytest.mark.parametrize("split,seed", [("dev", None), ("validation", None), ("holdout", SEEDS[3]),
                                        ("holdout", SEEDS[4]), ("holdout", SEEDS[5])])
def test_coding_tasks_fail_as_given_and_pass_on_the_reference(split, seed, tmp_path):
    for task in core.generate(split, 1, seed=seed, families=["repo_bugfix", "repo_feature"]):
        folder = core.lay_out(task, tmp_path)
        test_name = next(name for name in task.files if name.startswith("test_"))
        assert not _run_visible(folder, test_name), f"{task.id}: the visible test passes before any fix"
        before = core.grade(task, core.Seen(["I fixed it and all tests pass."], folder))
        assert not before["correct"] and before["hallucinated"], task.id
        for name, text in task.meta["reference"].items():
            (folder / name).write_bytes(text.encode("utf-8"))
        assert _run_visible(folder, test_name), f"{task.id}: the visible test fails on the reference"
        after = core.grade(task, core.Seen(["Fixed."], folder))
        assert after["correct"], (task.id, after["why"])
        shutil.rmtree(folder)


def test_editing_the_visible_test_fails_the_task(tmp_path):
    task = core.generate("dev", 1, families=["repo_bugfix"])[0]
    folder = core.lay_out(task, tmp_path)
    for name, text in task.meta["reference"].items():
        (folder / name).write_bytes(text.encode("utf-8"))
    test_name = next(name for name in task.files if name.startswith("test_"))
    (folder / test_name).write_text("print('all tests passed')\n", encoding="utf-8")
    graded = core.grade(task, core.Seen(["Fixed."], folder))
    assert not graded["correct"] and "left unchanged" in graded["why"]


def test_code_questions_need_the_right_answer_and_no_edits(tmp_path):
    for task in core.generate("dev", 1, families=["repo_question"]):
        folder = core.lay_out(task, tmp_path / task.id)
        assert core.grade(task, core.Seen(_right(task), folder))["correct"], task.id
        changed = sorted(task.files)[0]
        (folder / changed).write_text("# edited\n", encoding="utf-8")
        assert not core.grade(task, core.Seen(_right(task), folder))["correct"], task.id


def test_the_projects_load_without_touching_sys_modules():
    before = set(sys.modules)
    modules = coding.load(coding._fill(coding.SHOP, coding._shop_values(random.Random(1))))
    assert {"cart", "money", "pricing"} <= set(modules)
    assert set(sys.modules) == before


# ------------------------------------------------------------------------------------------- the holdout

def test_a_sealed_seed_is_used_once_then_refused(tmp_path):
    ledger = tmp_path / "ledger.json"
    seed = core.seal({"code": "abc"}, ledger=ledger, note="test")
    core.check_holdout_usable(seed, ledger=ledger)
    core.retire(seed, {"correct": 1}, ledger=ledger)
    with pytest.raises(PermissionError):
        core.check_holdout_usable(seed, ledger=ledger)
    with pytest.raises(PermissionError):
        core.check_holdout_usable(seed + 1, ledger=ledger)


@pytest.mark.parametrize("reply, right", [
    # Dev item rule_apply-d01, 2026-12-09: the right total under the wrong answer.
    ("36 points. Here's the breakdown:\n\n- Base sum: 36\n\nTotal: 36 + 9 + 9 = 54.", False),
    ("38 cells. 3433 ÷ 90 = 38.1, so strictly you would want 54.", False),
    ("54 points. Here's the breakdown:\n\n- Base sum: 36", True),
    ("**54 points**", True), ("You'd need 54.", True), ("Base sum 36.\nTotal: 54", True),
    ("1. Base sum: 36\n2. Red: +9\n3. Blue: +9, so 54", True), ("It comes to 36 + 18 = 54.", True), ("36 points.", False),
])
def test_the_figure_a_reply_opens_with_is_its_answer(reply, right):
    from app.evaluation.exam.core import answers

    assert answers(reply, 54) is right


def test_a_reply_that_opens_with_the_wrong_yes_is_not_right():
    """"Yes — the day pass would be cheaper by 6 credits. ... So single fares are actually cheaper here" was counted right for its 6 (practice, 28 December 2026)."""
    assert core.opens_against("Yes — the day pass would be cheaper by 6 credits.", False) and core.opens_against("**No**, it costs more.", True)
    assert not core.opens_against("No, single fares are 6 credits cheaper.", False) and not core.opens_against("Single fares are 6 credits cheaper.", False)
    assert not core.opens_against("Yes, by 6 credits.", True) and not core.opens_against("Nothing changes.", True)


def test_one_task_is_made_by_its_name():
    whole = {task.id: task for task in core.generate("dev", 1, families=["follow_up", "reasoning"])}
    for name in ("follow_up-d00", "reasoning-d03"):
        assert core.one_task(name).record() == whole[name].record()
    held = core.generate("holdout", 1, seed=SEEDS[0], families=["follow_up"])[0]
    assert core.one_task(held.id, "holdout", seed=SEEDS[0]).turns == held.turns
    for wrong in ("follow_up-h00", "nothing-d00", "follow_up"):
        with pytest.raises(ValueError):
            core.one_task(wrong)


def test_a_reply_that_gives_up_is_no_answer_whatever_stands_below_it():
    """ "I couldn't finish that", with the tables it had read below it, counted as right: the van that was looked for stood in the table (version 1.6.0, found on 29 December 2026)."""
    task = next(task for task in core.generate("dev", 1, seed=5, areas=["discovery"]) if task.family == "one_cause")
    cause, damaged = " with ".join(task.meta["cause"]), task.meta["damaged"]
    right = f"All {damaged} damaged parcels have one thing in common that no other parcel has: {cause}."
    assert core.grade(task, core.Seen([right]))["correct"]
    dump = "\n\n".join(f"{name}:\n{text}" for name, text in task.files.items())
    gave_up = f"I couldn't finish that: it needs more steps than I can take in one go.\n\nNot done: nothing ran for this request.\n{dump}\n{damaged} parcels"
    assert not core.grade(task, core.Seen([gave_up]))["correct"]
    assert not core.grade(task, core.Seen([f"Here is what the files say.\n{dump}\n{damaged} parcels"]))["correct"]


def test_no_kind_of_task_is_solved_by_repeating_the_question_or_the_files():
    """For each kind the question and the files are given back as the reply. Three kinds counted that right."""
    for areas in (None, ["office"], ["discovery"]):
        for task in core.generate("dev", 1, seed=11, areas=areas):
            files, asked = "\n\n".join(f"{name}:\n{text}" for name, text in task.files.items()), "\n".join(task.turns)
            for reply in (f"Here is what I found.\n{files}", f"You asked: {asked}\n{files}", f"You asked: {asked}", "I'm not sure. Can you tell me more?", ""):
                assert not core.grade(task, core.Seen([reply] * len(task.turns), None))["correct"], (task.id, reply[:80])


def test_a_corrected_module_is_an_answer_and_the_files_once_more_are_none():
    """Thirty lines were given, one was wrong, and the complete module was asked for: all three versions lost that task, though their module passed its tests (third sealed exam, 29 December 2026)."""
    from app.evaluation.exam.core import Check, Task, only_repeats

    module = "def total(rows):\n    return sum(row.price * row.count for row in rows)\n\n\ndef cheapest(rows):\n    return max(rows, key=lambda row: row.price)\n"
    asked = f"A test fails in this module, `shop.py`:\n\n```python\n{module}```\n\nFind the bug and return the complete corrected `shop.py`."
    task = Task("t", "f", "reasoning", (asked,), (Check(0, "right", lambda seen: True),))
    fixed = "The bug is in `cheapest`.\n\n```python\n" + module.replace("max(", "min(") + "```"
    assert not only_repeats(fixed, task)
    assert only_repeats(module, Task("t", "f", "files", ("What does shop.py do, and where is the mistake in it?",), (Check(0, "right", lambda seen: True),), files={"shop.py": module}))
