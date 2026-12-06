"""Faults the 2026-12-05 intelligence championship exposed in HAYAT's own pipeline, pinned."""
from __future__ import annotations

from app.intent.models import IntentKind
from app.intent.router import IntentRouter


def test_a_pasted_module_with_method_calls_is_not_a_website():
    request = ("A test fails in this module, `inventory.py`:\n\n```python\ndef add_item(stock, name, qty):\n"
               "    new = dict(stock)\n    new[name] = new.get(name, 0) + qty\n    return new\n```\n\n"
               "Find the bug and return the complete corrected `inventory.py`.")
    routed = IntentRouter(None).route(request)
    assert routed.intent is not IntentKind.BROWSER
    assert "url" not in (routed.entities or {})


def test_a_method_call_in_a_question_is_not_a_domain():
    assert IntentRouter.PUBLIC_DOMAIN.search("what is in new.get(x)?") is None
    assert IntentRouter.PUBLIC_DOMAIN.search("call stock.items() first") is None


def test_reasoning_levels_reach_ollama_only_when_named():
    from app.models.local import think_value

    assert think_value(False) is False and think_value(True) is True and think_value(None) is False
    assert think_value("high") == "high" and think_value(" XHigh ") == "xhigh" and think_value("low") == "low"
    assert think_value("true") is True and think_value("off") is False and think_value("banana") is False


def test_the_ollama_payload_carries_the_configured_level(monkeypatch):
    import httpx

    from app.models.local import OllamaProvider

    sent = {}

    class Reply:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"message": {"content": "ok"}, "model": "m", "done_reason": "stop"}

    def fake_post(url, json=None, timeout=None, **kwargs):
        sent.update(json)
        return Reply()

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = OllamaProvider("http://127.0.0.1:11435", "m")
    provider.generate([{"role": "user", "content": "hi"}])
    assert sent["think"] is False
    provider.think = "high"
    provider.generate([{"role": "user", "content": "hi"}])
    assert sent["think"] == "high"


def test_short_counting_and_probability_questions_get_the_deep_path():
    from app.reply_speed import DEEP, computational, pace

    router = IntentRouter(None)
    for question in ("How many arrangements of the letters of BANANAS have no two vowels next to each other?",
                     "What is the probability of rolling a total of 9 with two dice?",
                     "What is the smallest number of steps to measure 4 litres with a 3 and a 5 litre jug?",
                     "How many integers from 1 to 1000 are divisible by 3 or 5 but not 7?",
                     "What is the remainder when 7^100 is divided by 13?",
                     "how many ways can 6 people sit around a round table?"):
        assert computational(question), question
        assert pace(question, router.route(question)) == DEEP, question


def test_ordinary_questions_keep_their_pace():
    from app.reply_speed import REFLEX, computational, pace

    router = IntentRouter(None)
    for question in ("whats the probability of rain tomorrow?", "what is the capital of france?",
                     "how are you doing today?", "haha what do you think?"):
        assert not computational(question), question
        assert pace(question, router.route(question)) == REFLEX, question


def test_code_asked_for_in_the_reply_is_answered_not_saved():
    router = IntentRouter(None)
    request = ("Write `transform(s: str) -> str`. For the word at position i, if i is divisible by 3, reverse the word; "
               "otherwise rotate it left by its length modulo 3. Join the words with '-'. Two examples: "
               "transform('ab cd') == 'ba-cd'.\n\nReply with the complete Python code in one ```python block, then end "
               "with the line: CONFIDENCE: <0-100>")
    routed = router.route(request)
    assert routed.intent is IntentKind.QUESTION
    assert router.route("Write a function to reverse a string and give me the complete code").intent is IntentKind.QUESTION


def test_code_work_on_this_computer_stays_an_action():
    router = IntentRouter(None)
    assert router.route("write a python script that renames my photos and run it").intent is IntentKind.CODING
    assert router.route("fix the bug in app/main.py in my project").intent is IntentKind.CODING
    assert router.route("create a file notes.txt with hello").intent is IntentKind.ACTION


def test_text_to_write_exactly_keeps_its_emoji():
    from app.intent.normalize import normalized_text

    request = "Create the file rt/T01/hello.txt containing exactly: Grüße aus Köln – café crème ☕ 490"
    assert normalized_text(request).endswith("café crème ☕ 490")
    assert normalized_text("type 👍 hello") == "type 👍 hello"
    # Emoji that carry an instruction are still read as words, and decorative ones still dropped.
    assert normalized_text("📷 what is this") == "look through the camera what is this"
    assert normalized_text("great work 🎉") == "great work"


def test_real_web_requests_still_go_to_the_browser():
    router = IntentRouter(None)
    for text, url in (("open example.com and summarize it", "https://example.com"),
                      ("read https://news.ycombinator.com", "https://news.ycombinator.com"),
                      ("summarize `site.com` please", "https://site.com")):
        routed = router.route(text)
        assert routed.intent is IntentKind.BROWSER, text
        assert routed.entities["url"] == url


def test_priming_pads_by_the_brains_batch_so_its_checkpoint_lands_at_the_shared_start(monkeypatch):
    """Measured 2026-12-05 on Ollama 0.40.21: the server saves a checkpoint exactly one batch (-ub) before a prompt's
    end. With the new brain read 1,024 tokens at a time, the old 480-word filler left the checkpoint ~530 tokens inside
    the shared start, so every turn read those again."""
    from types import SimpleNamespace

    from app.models.prompt_cache import PADDING_WORDS, PromptPrimer, padding_words

    monkeypatch.setenv("HAYAT_PROMPT_PRIMING", "1")
    assert PADDING_WORDS == padding_words(512) == 480     # Ollama's default batch: unchanged
    assert padding_words(1024) == 992
    start = [{"role": "system", "content": "You are HAYAT."},
             {"role": "system", "content": "How to answer every message: be exact."}]
    for batch, words in ((1024, 992), (None, 480)):
        sent, asked = [], []
        primer = PromptPrimer(poster=lambda url, body: sent.append(body) or SimpleNamespace(status_code=200),
                              batch_reader=lambda url, model, b=batch: asked.append(model) or b)
        assert primer.prime_start("http://local", "hayat:latest", start, num_ctx=16384) is True
        assert sent[-1]["messages"][-1]["content"].split() == ["ok"] * words
        assert sent[-1]["options"] == {"num_ctx": 16384, "num_predict": 1, "temperature": 0}  # no reload option
        primer.batch("http://local", "hayat:latest")
        assert asked == ["hayat:latest"]                  # asked once per server and model


def test_an_unreadable_batch_size_keeps_the_default_padding(monkeypatch):
    from types import SimpleNamespace

    from app.models.prompt_cache import PromptPrimer

    monkeypatch.setenv("HAYAT_PROMPT_PRIMING", "1")
    def broken(url, model):
        raise OSError("server not reachable")

    sent = []
    primer = PromptPrimer(poster=lambda url, body: sent.append(body) or SimpleNamespace(status_code=200),
                          batch_reader=broken)
    start = [{"role": "system", "content": "You are HAYAT."},
             {"role": "system", "content": "How to answer every message: be exact."}]
    assert primer.prime_start("http://local", "hayat:latest", start) is True
    assert len(sent[-1]["messages"][-1]["content"].split()) == 480


def test_the_brain_drafts_one_token_and_reads_in_batches_of_1024():
    """The settings live in the Qwen4 foundation package (HAYAT's own Modelfile inherits them), so a public install
    that builds HAYAT on the published Qwen3.6 package, which has no multi-token head, never receives them."""
    import re

    from app.config import PROJECT_ROOT

    foundation = (PROJECT_ROOT / "models/foundations/qwen4-35b-a3b-abliterated.Modelfile").read_text(encoding="utf-8")
    hayat = (PROJECT_ROOT / "models/hayat/Modelfile").read_text(encoding="utf-8")
    assert re.search(r"(?m)^PARAMETER draft_num_predict 1$", foundation)
    assert re.search(r"(?m)^PARAMETER num_batch 1024$", foundation)
    assert re.search(r"(?m)^PARAMETER use_mmap true$", foundation)
    assert "draft_num_predict" not in hayat and "num_batch" not in hayat
