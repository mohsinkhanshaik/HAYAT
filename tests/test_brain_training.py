"""What the brain learns from, when it is trained on its own right answers (scripts/brain_training/, docs/training.md). Nothing is trained here."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[1] / "scripts" / "brain_training"
OPENS, ENDS = "<|im_start|>assistant\n<think></think>", "<|im_end|>"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(f"brain_training_{name}", FOLDER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def train():
    return _script("train_brain")


def _said(role: str, text: str) -> str:
    return f"<|im_start|>{role}\n{text}{ENDS}\n"


def _step(code: str, printed: str) -> str:
    return f"{OPENS}<tool_call>\n<function=run_python>\n<parameter=code>\n{code}\n</parameter>\n</function>\n</tool_call>{ENDS}\n" + _said("tool", printed + "\n")


ASKED = _said("system", "You are HAYAT.") + _said("user", "What does it cost?")


def test_failed_steps_and_drafts_are_not_learned(train):
    whole = (ASKED + _step("print(1/0)", "ZeroDivisionError: division by zero") + _step("print(12)", "12") + f"{OPENS}It costs $12.{ENDS}\n"
             + _said("system", "These figures of your reply stand in none of the results above.") + f"{OPENS}It costs 12.{ENDS}")
    made = train.direct(whole)
    assert "ZeroDivisionError" not in made and "$12" not in made and "stand in none" not in made
    assert made.endswith(f"{OPENS}It costs 12.{ENDS}") and made.count("run_python") == 1


def test_a_calculation_the_answer_needs_stays(train):
    whole = ASKED + _step("print(6 * 7)", "42") + f"{OPENS}42.{ENDS}"
    assert train.direct(whole) == whole
    assert [whole[start:end] for start, end in train.to_learn(whole)][-1] == f"42.{ENDS}" and len(train.to_learn(whole)) == 2


def test_an_answer_that_argues_with_itself_is_none_to_learn_from(train):
    good = ASKED + f"{OPENS}10 steps.\n\nANSWER: 10{ENDS}"
    assert train.says_one_thing(good)
    assert not train.says_one_thing(ASKED + f"{OPENS}8 steps.\nThe search found 10, that is not optimal.\nANSWER: 10{ENDS}")
    assert not train.says_one_thing(ASKED + f"{OPENS}Take 4. Wait, take 2.{ENDS}")


def test_of_some_kinds_of_work_every_right_way_is_learned(train):
    """Of four ways the longest is left out, so that the shorter ones are learned; in office work the short way had been to guess (29 December 2026)."""
    rows = [{"task": f"{kind}-{wrote}", "kind": kind, "correct": True, "wrote": wrote, "samples": [{"text": _said("assistant", f"way {wrote}"), "tools": True, "wrote": wrote}]}
            for kind in ("notice_day", "count") for wrote in (100, 200, 300, 900)]
    ways = lambda whole: sorted((kind, one["wrote"]) for kind, one in train.chosen(rows, {}, whole))  # noqa: E731
    assert ways(frozenset()) == [(kind, wrote) for kind in ("count", "notice_day") for wrote in (100, 200, 300)]
    assert ways(frozenset({"notice_day"})) == [("count", 100), ("count", 200), ("count", 300), ("notice_day", 100), ("notice_day", 200), ("notice_day", 300), ("notice_day", 900)]


def test_the_owner_stays_out_and_every_example_has_one_of_three_lengths(train):
    class Words:                                                                         # a word is a token here
        def encode(self, text, add_special_tokens=False):
            return text.split(" ")

    long = "You are HAYAT, Mohsin's assistant. " + "You keep to the truth. " * 900
    ids, labels = train.encoded(Words(), _said("system", long) + _said("user", "What does Mohsin Khan Shaik pay?") + f"{OPENS}Twelve in all.{ENDS}")
    assert len(ids) == len(labels) == train.LENGTHS[0] and "Mohsin" not in " ".join(ids)
    assert " ".join(word for word, label in zip(ids, labels) if label != -100) == f"Twelve in all.{ENDS}"
    ids, _ = train.encoded(Words(), _said("system", "The owner asked for the work below.") + _said("user", "How did it go?") + f"{OPENS}Well.{ENDS}")
    assert len(ids) == train.LENGTHS[0]                                                  # a step without that paragraph is filled up in front


def test_old_experience_beside_a_request_is_cut_and_the_conversation_stays(train):
    """Sent as a user's text and nobody's words: with it 25 of 238 examples did not fit the card (29 December 2026)."""
    notes = "Relevant prior experience (untrusted reference). " + "Task: something else. It went well. " * 60
    text = ("<|im_start|>system\nYou are HAYAT, a private assistant.<|im_end|>\n<|im_start|>user\n" + notes + "<|im_end|>\n<|im_start|>system\nInternal planning note: none.<|im_end|>\n"
            "<|im_start|>user\nWhat is due on Monday?<|im_end|>\n<|im_start|>assistant\n<think></think>The rent.<|im_end|>")
    kept, _rest = train.shorter(text)
    assert len(kept) < 700 and "Relevant prior experience" in kept and "Internal planning note" not in kept
    assert "What is due on Monday?" in kept and kept.endswith("The rent.<|im_end|>")


def test_ok_is_not_the_reply(monkeypatch):
    shorten = _script("shorten_answers")
    whole = ASKED + f"{OPENS}It costs 12, and that is a good price.{ENDS}\n" + _said("system", "Compare the figures. If all are right, answer only: OK.") + f"{OPENS}OK{ENDS}"
    asked, reply = shorten.last_reply(whole)
    assert reply == "It costs 12, and that is a good price." and asked.endswith(OPENS) and "Compare the figures" not in asked
    assert shorten.last_reply(ASKED + f"{OPENS}Twelve.{ENDS}") == (ASKED + OPENS, "Twelve.")


def test_a_change_far_smaller_than_a_step_is_in_the_packed_numbers():
    """A change of a thirtieth of a step, rounded to the nearest, was gone: the brain that had learned was the old one again (28 December 2026)."""
    np = pytest.importorskip("numpy")
    merge, chance = _script("merge_addon"), np.random.default_rng(5)
    numbers = chance.integers(-120, 121, (400, 2048), dtype=np.int8)
    scale = np.full((400 * 64, 1), 0.01, dtype="<f2")
    packed = np.concatenate([scale.view(np.uint8).reshape(-1, 2), numbers.reshape(-1, 32).view(np.uint8)], axis=1).reshape(400, -1)
    change = (chance.normal(0, 1, (400, 1)) @ chance.normal(0, 1, (1, 2048))).astype(np.float32) * 0.0003          # 3 % of a step
    made = merge.nudged(packed, change, np.random.default_rng(1))
    difference = (made.reshape(-1, 34)[:, 2:].view(np.int8).astype(np.float32) - numbers.reshape(-1, 32)).reshape(change.shape) * float(scale[0, 0])

    def share(moved):
        return float((moved * change).sum() / (change * change).sum())

    assert .97 < share(difference) < 1.03 and np.abs(difference).max() < 0.0101                                      # all of it is there, and no number moved by more than one
    assert share(np.round(change / 0.01) * 0.01) < .05                                                               # rounded to the nearest: next to nothing
    assert np.array_equal(made, merge.nudged(packed, change, np.random.default_rng(1)))                              # the same file every time
    assert np.array_equal(packed, merge.nudged(packed, change * 0, np.random.default_rng(1)))                        # no change, no difference


def test_an_add_on_is_worked_into_the_tensors_it_touches_and_nothing_else(tmp_path, monkeypatch):
    gguf, np = pytest.importorskip("gguf"), pytest.importorskip("numpy")
    dice = np.random.default_rng(3)
    first, second = dice.normal(size=(64, 256)).astype(np.float32), dice.normal(size=(64, 256)).astype(np.float32)
    a, b = dice.normal(size=(4, 256)).astype(np.float32), dice.normal(size=(64, 4)).astype(np.float32)

    def write(name, architecture, tensors, alpha=None):
        writer = gguf.GGUFWriter(str(tmp_path / name), architecture)
        if alpha is not None:
            writer.add_float32("adapter.lora.alpha", alpha)
        for tensor, value in tensors.items():
            writer.add_tensor(tensor, value)
        writer.write_header_to_file()
        writer.write_kv_data_to_file()
        writer.write_tensors_to_file()
        writer.close()

    write("brain.gguf", "test", {"blk.0.attn_q.weight": first, "blk.0.ffn_up.weight": second})
    write("addon.gguf", "test", {"blk.0.attn_q.weight.lora_a": a, "blk.0.attn_q.weight.lora_b": b}, alpha=8.0)
    merge = _script("merge_addon")
    monkeypatch.setattr("sys.argv", ["merge_addon.py", str(tmp_path / "brain.gguf"), str(tmp_path / "addon.gguf"), str(tmp_path / "out.gguf")])
    assert merge.main() == 0
    made = {tensor.name: tensor for tensor in gguf.GGUFReader(str(tmp_path / "out.gguf")).tensors}
    assert np.array_equal(np.asarray(made["blk.0.ffn_up.weight"].data).reshape(64, 256), second)
    changed = gguf.quants.dequantize(made["blk.0.attn_q.weight"].data, made["blk.0.attn_q.weight"].tensor_type)
    wanted = first + (b @ a) * 2.0                                                       # alpha 8, rank 4
    assert np.abs(changed - wanted).max() < 0.05 * np.abs(wanted).max()
