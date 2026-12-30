"""What a reply concludes from a changed time is held against the two times (app/changed_times.py)."""
from __future__ import annotations

import pytest

from app.changed_times import change_in, without_wrong_conclusion
from tests.test_code_examples import _chat

TICKET = "oh wait, I misread the ticket, it's 2:50 pm, not 3:55 pm."


@pytest.mark.parametrize("text, moved", [
    ("They moved my dentist appointment from 9 to 11:30.", 150), (TICKET, -65), ("turns out the shop closes at 5, not 6", -60), ("no wait, 14:25. 11:55 was the old booking.", 150),
    ("Bruno's recital is now at 4 instead of 5.", -60), ("the meeting moved from 11 to 1", 120), ("They changed it to 3 pm from 1 pm", 120), ("11:55 was the old booking. It's 14:25", 150),
    ("the talk is not at 10:00 but at 9:30", -30), ("no wait, 20 people, not 12", None), ("from 9 to 12 euros", None), ("I work from 9 am to 5 pm at the shop", None), ("the price went from 5 to 6", None),
    ("the flight is at 6:15 am on Tuesday", None), ("It's 3:55, not 2:50, and the other is at 6, not 7.", None), ("the score was 3-2, not 4-2", None)])
def test_a_changed_time_is_read(text, moved):
    found = change_in(text)
    assert (found[0] if found else None) == moved


@pytest.mark.parametrize("text, reply, left", [
    (TICKET, "Got it — Sunday at 2:50 pm then. That gives you an extra hour to get ready before heading out.", "Got it — Sunday at 2:50 pm then."),
    (TICKET, "Even later then. That gives you more breathing room before you leave.", "Got it: 2:50 pm."),
    ("turns out the shop closes at 5, not 6", "Good catch. 5 PM gives you an extra hour before closing.", "Good catch."),
    ("They moved my dentist appointment from 9 to 11:30.", "An hour and a half later than planned? Did they give you a reason?", "Did they give you a reason?")])
def test_what_turns_it_round_is_left_out(text, reply, left):
    assert without_wrong_conclusion(reply, text) == left


@pytest.mark.parametrize("text, reply", [
    (TICKET, "Right, 2:50 pm, an hour earlier than you said. That gives you less buffer at the airport."), ("The shop opens at 8 instead of 9.", "Nice, that gives you an extra hour."),
    ("They moved it from 9 to 11:30.", "Two and a half hours later, so you can sleep in."), ("no wait, 14:25. 11:55 was the old booking.", "Got it, 14:25. That's more breathing room.\n\nWhere to?"),
    (TICKET, "Got it, 2:50 pm. I can remind you later if you like."), ("I leave at 5.", "That gives you an extra hour."), (TICKET, "")])
def test_what_is_right_stays(text, reply):
    assert without_wrong_conclusion(reply, text) == reply


def test_it_is_looked_at_before_anybody_reads_it(tmp_path):
    chat, _, _ = _chat(tmp_path, "Got it, 2:50 pm on Sunday. That gives you an extra hour to get ready.")
    assert chat.reply(TICKET) == "Got it, 2:50 pm on Sunday."
