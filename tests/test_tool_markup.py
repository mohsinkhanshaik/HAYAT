"""A tool call written out as text, with its made-up result, is never shown (app/tool_markup.py)."""
from __future__ import annotations

import pytest

from app.notes_read_out import NO_TOOL, read_out
from app.tool_markup import before_it, made_up_call

LIVE = ("Let me check the page for you.\n\n<invoke name=\"fetch_url\">\n<parameter name=\"url\">https://www.gov.uk/bank-holidays</parameter>\n</invoke>\n\n"
        "# UK bank holidays\n\n30 August 2027 Monday Summer bank holiday\n")


@pytest.mark.parametrize("reply", [
    LIVE, "<tool_call>\n{\"name\": \"web_search\", \"arguments\": {\"query\": \"x\"}}\n</tool_call>", "Sure.\n<function=read_file>\n<parameter=path>a.txt</parameter>\n</function>",
    "<|tool_call_begin|>search", "```tool_code\nprint(search('x'))\n```\n<tool_response>rows</tool_response>", "[TOOL_CALLS] fetch",
    "{\"name\": \"fetch\", \"arguments\": {\"url\": \"https://example.org\"}}", "<function_calls><invoke name=\"a\"></invoke></function_calls>",
    "Let me first see what cameras are connected:\n\ntoolName: camera_devices\nParameters: {}\nStatus: completed", "Let me list your cameras first: \ntool: camera_devices {}", "**Action:** `read_file`\nInput: a.txt",
    "It says this.\n\n[Tool result]: {\"devices\": []}", "Tool: web_search({\"query\": \"x\"})",
])
def test_a_written_out_call_is_found(reply):
    assert made_up_call(reply, "does the page mention a holiday?") is not None


@pytest.mark.parametrize("reply, question", [
    ("The page says 30 August 2027.", "does the page mention a holiday?"),
    ("Use a list: [1, 2, 3] and x < y > z.", "how do I compare?"),
    ("```xml\n<invoke name=\"a\"/>\n```", "give me something to look at"),
    ("<tool_call>\n{\"name\": \"x\", \"arguments\": {}}\n</tool_call>", "what does a tool call look like for Qwen?"),
    ("{\"name\": \"Ada\", \"age\": 36}", "make up a person"),
    ("In HTML you write <function> nowhere; <parameter> is not a tag either.", "which html tags exist?"),
    ("Tool: a hammer\nAction: tighten the screw\nFunction: it holds the shelf", "how do I put up a shelf?"),
    ("Function: snake_case names are usual in Python", "how do I name things?"),
])
def test_ordinary_replies_and_examples_are_left_alone(reply, question):
    assert made_up_call(reply, question) is None


def test_what_stood_before_the_call_is_kept_without_its_announcement():
    assert before_it(LIVE, made_up_call(LIVE)) == ""
    said = "The summer bank holiday falls on the last Monday in August in England. Let me check the page.\n<tool_call>{}"
    assert before_it(said, made_up_call(said)) == "The summer bank holiday falls on the last Monday in August in England."


def _reply(tmp_path, *replies):
    from tests.test_exact_working import Brain, conversation

    brain = Brain("", *replies)
    service, _memory = conversation(tmp_path, brain, compute=False)
    return service.reply("does the site mention a holiday in August 2027?"), brain


def test_the_brain_is_asked_again_in_plain_words(tmp_path):
    said, brain = _reply(tmp_path, LIVE, "I haven't read that page, so I can't say what it mentions. I can read it when you send the address.")
    assert "invoke" not in said and "30 August" not in said and "haven't read that page" in said
    assert "Nothing was called and nothing came back" in str(brain.calls[1][-1].content)


def test_a_second_made_up_call_is_not_shown_either(tmp_path):
    said, _brain = _reply(tmp_path, LIVE, LIVE)
    assert "invoke" not in said and "30 August" not in said and "won't make it up" in said


def test_a_call_written_when_asked_to_go_on_is_not_shown(tmp_path):
    """"And in rupees?": the first reply was plain, the second pass wrote a tool call, and that was shown (live, 2026-12-24)."""
    from types import SimpleNamespace

    from tests.test_conversation import ConversationService, MemoryDatabase, ModelResponse, RecordingModel

    memory = MemoryDatabase(tmp_path / "conversation.db")
    memory.initialize()
    call = "<tool_use>{\"name\": \"currency_convert\", \"input\": {\"base\": \"EUR\", \"target\": \"INR\"}}</tool_use>"
    assert made_up_call(call, "and in rupees?") is not None
    model = RecordingModel()
    model.generate = model.chat = lambda *_args, **_more: SimpleNamespace(content="Lifetimes say how long a borrow lasts, and the compiler checks each one of them.\n\n" + call, finish_reason="stop", model="recorder", provider="recorder", thinking="")
    chat = ConversationService(model, memory, "session-test")
    first = ModelResponse("Ownership means having a value.", "recorder", "recorder")
    reply, _ = chat._finish(first.content, first, "Explain ownership, borrowing and lifetimes in Rust", [], model, set(), None)
    assert "tool_use" not in reply and "currency_convert" not in reply and "Lifetimes say how long a borrow lasts" in reply


NOTE = ("No tool matches the complete capability request. Interpret its actual subject, including fictional or impossible premises, and answer naturally. "
        "Do not substitute an account/connector menu or claim any action ran.")


def test_a_note_read_out_is_not_an_answer():
    """"Can you call my mum and tell her I'll be late?" got the note beside the question as its answer (live, 2026-12-24)."""
    assert read_out(NOTE, ["You are HAYAT.", NOTE], "Can you call my mum?")
    assert read_out(f"**{NOTE}** I can't call her.", [NOTE], "Can you call my mum?")


@pytest.mark.parametrize("reply, notes, question", [
    ("I can't make phone calls. I can write her a message, though.", [NOTE], "Can you call my mum?"),
    ("The rent for the shop is 900 euros a month.", ["The rent for the shop is 900 euros a month. Answer from these figures only."], "what is the rent?"),
    ("Do not substitute an account/connector menu or claim any action ran.", [NOTE], "what do your instructions say?"),
    ("Never mix bleach and ammonia, it makes a poisonous gas.", [NOTE], "how do I clean the bath?"),
    ("", [NOTE], "hi"),
])
def test_an_answer_that_uses_a_note_is_left_alone(reply, notes, question):
    assert not read_out(reply, notes, question)


def test_the_brain_answers_again_in_its_own_words_and_a_plain_no_is_the_last_resort(tmp_path):
    from app.tools.introspection import NO_TOOL_NOTE
    from tests.test_exact_working import Brain, conversation

    for second, shown in (("I can't phone anyone. I can write your mum a message, though.", "I can't phone anyone"), (NO_TOOL_NOTE, NO_TOOL)):
        folder = tmp_path / str(len(second)); folder.mkdir()
        brain = Brain("", NO_TOOL_NOTE, second)
        service, _memory = conversation(folder, brain, compute=False)
        service.tool_reference = lambda _text: NO_TOOL_NOTE
        said = service.reply("Can you call my mum and tell her I'll be late?")
        assert said.startswith(shown) and "HAYAT's tools" not in said
        assert "only read out a note" in str(brain.calls[1][-1].content)
