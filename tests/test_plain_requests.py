"""Short requests that need one tool and no thinking (app/plain_requests.py), and what is installed here (app/windows/programs.py)."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.plain_requests import PLAIN, asked, direct_plan, not_done, told
from app.session import SessionState
from app.windows.programs import installed_programs, matches


@pytest.mark.parametrize(("text", "name", "steps"), [
    ("How connected is your memory network?", "memory_network", [("memory_network", {})]),
    ("How reliable are your answers, by my verdicts?", "self_review_report", [("self_review_report", {})]),
    ("Import my ChatGPT history from D:/Downloads/chatgpt-export", "import_chat_history", [("import_chat_history", {"path": "D:/Downloads/chatgpt-export"})]),
    ('import my Claude chats from "D:/a b/claude export"', "import_chat_history", [("import_chat_history", {"path": "D:/a b/claude export"})]),
    ("Is Windows Hello set up on this machine?", "hello_status", [("owner_verification_status", {})]),
    ("Prove it's me before a sensitive step", "hello", [("verify_owner_present", {"reason": "Confirm it's you before a sensitive step"})]),
    ("Who is enrolled for face recognition?", "enrolled", [("face_list_enrolled", {})]), ("Forget the enrolled person Sam", "forget_face", [("face_forget", {"name": "Sam"})]),
    ("forget Sam's face", "forget_face", [("face_forget", {"name": "Sam"})]),
    ("enroll Sam from D:/photos/sam.jpg, they agree", "enroll_face", [("face_enroll", {"name": "Sam", "path": "D:/photos/sam.jpg", "consent": True})]),
    ("which of my enrolled people is in D:/a/party.jpg?", "recognise", [("face_recognize", {"path": "D:/a/party.jpg"})]),
    ("describe what happens in D:/videos/holiday.mp4", "this_video", [("video_analyze", {"path": "D:/videos/holiday.mp4", "prompt": "Describe what happens in this video, in order.", "samples": 8})]),
    ("read the text in D:/a/receipt.png", "picture_text", [("read_text_from_image", {"path": "D:/a/receipt.png"})]),
    ("Is numpy installed?", "installed", [("package_status", {"name": "numpy"})]), ("do I have Zoom installed?", "installed", [("package_status", {"name": "Zoom"})]), ("which version of numpy do you have?", "installed", [("package_status", {"name": "numpy"})]),
    ("What connectors are available?", "connectors", [("connector_marketplace_search", {"query": ""}), ("connector_list", {})]), ("List my MCP servers", "mcp_servers", [("mcp_servers", {})]),
    ("Are any secrets stored for my connectors?", "secrets", [("secret_broker_status", {})]), ("Show my automation rules", "rules", [("proactive_rules", {})]),
    ("Back up your database", "backup", [("create_database_backup", {"label": "asked-in-chat"})]), ("What are your parts doing right now?", "parts", [("body_status", {})]), ("Show your learning plan", "learning_list", [("adaptive_learning_curriculum", {"limit": 8})]),
    ("Has anyone patented a solar water purifier made from clay?", "prior_art", [("invention_prior_art", {"idea": "a solar water purifier made from clay"})]),
])
def test_a_plain_request_names_its_tool(text, name, steps):
    assert asked(text, SessionState()) == {"name": name, "steps": steps}
    intent = IntentRouter(None).route(text, SessionState())
    assert intent.intent == IntentKind.ACTION and [(step["tool"], step["arguments"]) for step in direct_plan(intent, {tool for tool, _arguments in steps})] == steps
    assert direct_plan(intent, set()) is None                                              # the tool isn't there: the brain plans


@pytest.mark.parametrize(("text", "part"), [
    ("Import my ChatGPT history", "Where is your export?"), ("Enroll Sam's face for recognition", "For that I need a photo of just Sam and Sam's consent"), ("Which of my enrolled people is in this picture?", "Which picture?"),
    ("Describe what happens in this video", "Which video?"), ("Trim the second clip from 5 to 20 seconds", "There are no clips in this conversation yet."), ("Read the text in this screenshot", "I see no picture here yet."),
    ("What official sources confirm this attack?", "Which event do you mean?"), ("Which languages can you speak?", "I have voices for"), ("enroll my face", "Which name shall I use for you?"),
])
def test_what_is_missing_is_said_at_once(text, part):
    intent = IntentRouter(None).route(text, SessionState())
    assert intent.intent == IntentKind.CONVERSATION and not intent.requires_tools and part in intent.response


@pytest.mark.parametrize("text", [
    "is it installed?", "is the heating installed in the house?", "enroll me in a course", "enroll in Python for beginners", "forget my face", "back up my files", "has anyone patented it?", "how accurate are you?", "what are the parts of a car doing?",
    "what languages are spoken in Spain?", "who is in the picture?", "how connected are cities by train?", "list the servers of the restaurant", "show me the rules of chess", "read the text again", "what is a connector?", "describe this picture",
    "how do I back up my phone?", "is there a secret to good bread?", "what did I learn today?", "install numpy", "uninstall Zoom",
])
def test_neighbouring_sentences_are_left_alone(text):
    assert asked(text, SessionState()) is None


@pytest.mark.parametrize("words", ["Describe the image {}", "what is in {}?", "what do you see in the picture {}?", "how many people are in {}?", "is there a dog in {}?", "look at {}"])
def test_a_picture_file_that_is_not_there_is_said_to_be_missing(tmp_path, words):
    """ "Describe the image D:/photos/receipt.png" went to the brain, which had nothing to look at (2026-12-22)."""
    picture = tmp_path / "my receipt.png"
    intent = IntentRouter(None).route(words.format(picture), SessionState())
    assert intent.intent == IntentKind.CONVERSATION and intent.response.startswith(f"I can't find {picture}.")
    picture.write_bytes(b"x")
    assert IntentRouter(None).route(words.format(picture), SessionState()).entities["image_path"] == str(picture)


def test_an_attached_picture_and_an_opened_video_are_meant_by_this():
    session = SessionState(last_video={"path": "D:/v/a.mp4", "clips": ["D:/v/a1.mp4"]})
    assert asked("describe this video", session)["steps"][0][1]["path"] == "D:/v/a.mp4" and asked("trim the first clip to 5 seconds", session) is None
    session = SessionState()
    session.select_images(["D:/p/scan.png"])
    assert asked("read the text in this picture", session)["steps"] == [("read_text_from_image", {"path": "D:/p/scan.png"})]
    assert "Sam's consent" in asked("enroll Sam from this photo", session)["say"] and "a photo of just Sam" not in asked("enroll Sam from this photo", session)["say"]
    about = SessionState(last_user_input="what happened in Kharkiv?", last_response="An attack was reported.")
    assert asked("what official sources confirm this attack?", about) is None                     # what was talked about is meant


def _event(tool: str, output=None, error: str = "", **arguments) -> dict:
    return {"tool": tool, "arguments": arguments, "result": {"success": not error, "output": output, "error": error}, "verification": {"passed": not error}}


@pytest.mark.parametrize(("event", "start"), [
    (_event("package_status", {"asked": "numpy", "package": {"name": "numpy", "version": "2.1.0"}, "programs": []}), "Yes. The Python package **numpy** 2.1.0 is installed in my own environment."),
    (_event("package_status", {"asked": "vlc", "package": None, "programs": [{"name": "VLC media player", "version": "3.0.21"}]}), "Yes. **VLC media player** 3.0.21 is installed on this computer."),
    (_event("package_status", {"asked": "frob", "package": None, "programs": []}), "No: I find neither a program nor a Python package of mine called “frob” on this computer."),
    (_event("mcp_servers", []), "No MCP server is registered."), (_event("mcp_servers", [{"name": "notes", "enabled": True, "read_only_tools": ["a", "b"]}]), "1 MCP server is registered:\n\n- **notes**: on, 2 tools I may use without asking"),
    (_event("secret_broker_status", {"secrets": [{"name": "browser-extension-bridge"}]}), "No, no secret is stored for a connector. The only one kept is HAYAT's own"),
    (_event("secret_broker_status", {"secrets": [{"name": "github", "scopes": ["repo"]}]}), "Yes, 1 secret is stored:\n\n- **github** for repo"),
    (_event("proactive_rules", []), "You have no automation rules yet."), (_event("proactive_rules", [{"enabled": True, "event_type": "TASK_FAILED", "action": "suggest", "goal": "try again", "run_count": 2}]), "You have 1 automation rule:\n\n- On: when task failed, suggest “try again” (ran 2 times)"),
    (_event("create_database_backup", {"files": 9, "bytes": 3_500_000, "path": "D:/b/x"}), "I backed up 9 databases (3.3 MB) to D:/b/x."),
    (_event("face_list_enrolled", {"enrolled": []}), "Nobody is enrolled"), (_event("face_list_enrolled", {"enrolled": [{"name": "Sam", "signatures": 2}]}), "1 person is enrolled: Sam (2 photos)."),
    (_event("face_forget", {"forgotten": False}, name="Sam"), "Nobody called Sam is enrolled"), (_event("verify_owner_present", {"verified": False, "reason": "You cancelled it."}), "Windows Hello didn't confirm it: You cancelled it."),
    (_event("adaptive_learning_curriculum", []), "My learning list is empty"), (_event("import_chat_history", {"conversations_read": 12, "imported": 10, "already_imported": 2}), "I read 12 conversations and remembered 10 new ones; 2 were already there."),
    (_event("memory_network", {"memories": 1200, "links": 3400, "average_links_per_memory": 2.8, "connected_memories": 1100, "unconnected_memories": 100, "links_by_kind": {"related": 3000, "co_recalled": 400}}), "I hold 1,200 memories with 3,400 links between them, 2.8 per memory."),
    (_event("memory_network", {"memories": 0}), "My memory is empty so far"),
    (_event("read_text_from_image", {"available": True, "text": "Total 12.50", "path": "D:/a/receipt.png"}), "This is the text in receipt.png:\n\nTotal 12.50"),
    (_event("read_text_from_image", {"available": True, "text": "", "path": "D:/a/sky.png"}), "I find no text in sky.png."),
    (_event("read_text_from_image", {"available": False, "text": "", "reason": ".txt is not an image. Supported: .png.", "path": "D:/a/x.txt"}), "I can't read x.txt: .txt is not an image."),
])
def test_results_are_read_out_in_sentences(event, start):
    assert told([event]).startswith(start)


def test_connectors_are_listed_with_their_state():
    text = told([_event("connector_marketplace_search", [{"id": "a", "name": "GitHub", "description": "Repositories"}, {"id": "b", "name": "Notion", "description": "Pages"}]), _event("connector_list", [{"connector_id": "a", "name": "GitHub", "enabled": True}])])
    assert text.startswith("You can choose from 2 connectors; 1 is installed so far.\n\n- **GitHub** (installed and on): Repositories\n- **Notion**: Pages") and "“install the Notion connector”" in text


def test_a_missing_file_is_named(tmp_path):
    missing = str(tmp_path / "receipt.png")
    assert not_done([_event("read_text_from_image", error="FileNotFoundError: x", path=missing)]).startswith(f"I can't find {missing}. Is the name right?")
    assert not_done([_event("read_text_from_image", {"text": "x"}, path=missing)]) == "" and not_done([]) == "" and told([]) == ""


def test_every_entry_has_a_sentence_of_the_catalog_or_a_test():
    """No entry without a use: each name is asked for above or stands in the catalog of what HAYAT can do."""
    from app.capabilities import CATALOG

    named = {found["name"] for area in CATALOG for example in area.examples if (found := asked(example, SessionState()))}
    assert {entry.name for entry in PLAIN} - named <= {"missing_picture", "no_clip", "which_attack", "forget_face", "recognise", "enroll_face", "hello", "this_video", "picture_text", "backup", "parts", "learning_list", "home", "bank"}


def test_what_windows_lists_as_installed():
    listed = lambda: [{"name": "VLC media player", "version": "3.0.21", "publisher": "VideoLAN"}, {"name": "Microsoft Visual C++ 2022 X64 Minimum Runtime", "version": "14.4", "publisher": ""}, {"name": "Zoom Workplace (64-bit)", "version": "6.2", "publisher": ""}]
    menu = lambda: [{"name": "VLC media player", "version": "", "publisher": ""}, {"name": "Photos", "version": "", "publisher": ""}, {"name": "Uninstall VLC", "version": "", "publisher": ""}]
    assert installed_programs("vlc", sources=(listed, menu)) == [{"name": "VLC media player", "version": "3.0.21", "publisher": "VideoLAN"}]
    assert [row["name"] for row in installed_programs("zoom", sources=(listed, menu))] == ["Zoom Workplace (64-bit)"] and [row["name"] for row in installed_programs("photos", sources=(listed, menu))] == ["Photos"]
    assert installed_programs("visual c++ 2022", sources=(listed, menu)) == [] and installed_programs("", sources=(listed, menu)) == []

    def broken():
        raise OSError("the list can't be read")

    assert [row["name"] for row in installed_programs("photos", sources=(broken, menu))] == ["Photos"]        # one list is enough
    assert matches("Visual Studio Code", "visual code") and not matches("OpenCV", "cv")


def test_in_the_chat_the_answer_comes_from_the_tool(monkeypatch):
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        monkeypatch.setattr("app.windows.programs.installed_programs", lambda name: [{"name": "VLC media player", "version": "3.0.21"}] if name.lower() == "vlc" else [])

        def say(text: str) -> str:
            return runtime.assistant.handle(text).response.display_text

        assert say("Is VLC installed?") == "Yes. **VLC media player** 3.0.21 is installed on this computer."
        assert say("Is pytest installed?").startswith("Yes. The Python package **pytest**") and say("is frobnicator installed?").startswith("No: I find neither a program")
        assert say("List my MCP servers").startswith("1 MCP server is registered:\n\n- **HAYAT Zero-Cost Web Research**") and say("show my automation rules").startswith("You have no automation rules yet.")
        assert "GitHub" in say("What connectors are available?") and say("Which languages can you speak?").startswith("I read and write every language my brain knows")
        assert say("Who is enrolled for face recognition?").startswith("Nobody is enrolled")
        assert say("read the text in D:/no/such/receipt.png").startswith("I can't find D:\\no\\such\\receipt.png. Is the name right?")
    finally:
        runtime.close()


def test_a_step_without_success_is_no_answer():
    assert told([_event("mcp_servers", error="RuntimeError: x")]) == ""
    assert direct_plan(SimpleNamespace(entities={"modality": "other"}), {"mcp_servers"}) is None


@pytest.mark.parametrize("text", [
    "Turn off the lights in the living room", "turn on the kitchen light", "set the heating to 21 degrees", "lock the front door", "start the robot vacuum", "switch off the TV", "dim the lights", "open the garage door", "open the garage",
    "turn the AC on", "can you turn off all the lights please?", "turn off my bedroom lamp at 10 pm", "close the curtains", "hey hayat, turn on the coffee machine", "preheat the oven to 180 degrees",
    "turn up the heating a bit", "turn off the lights when I leave", "set the thermostat to 19"])
def test_a_request_to_a_home_gets_a_plain_no_and_a_reminder_that_works(text):
    """"Turn off the lights in the living room": 29 seconds, then "nothing that could do this ran" (live, 2026-12-24)."""
    found = asked(text)
    assert found and found["name"] == "home" and found["say"].startswith("I can't do that: nothing in your home is connected to me")
    offered = re.search("“(remind me [^”]+)”", found["say"])[1]
    assert IntentRouter(None).route(offered).entities["reminder"]["action"] == "reminder", offered


@pytest.mark.parametrize("text", [
    "turn off the light theme", "turn off the microphone", "switch on the flashlight", "turn off the camera", "turn off wifi", "turn off the alarm", "remind me to turn off the lights", "set the lights in the picture to blue",
    "turn on light mode", "close the window", "turn off the screen", "is the oven off?", "set a timer for the oven", "lock my screen", "turn the picture into a light bulb", "how do I lock a door in Minecraft?"])
def test_what_only_sounds_like_a_home_is_left_alone(text):
    assert (asked(text) or {}).get("name") != "home"


@pytest.mark.parametrize("text", [
    "How much money is in my savings account right now?", "what's my bank balance?", "Did my salary arrive yet?", "has my wage come in?", "Has my rent gone out?", "can you connect my bank account?", "link my bank to HAYAT",
    "show me my bank statement", "how much do I have on my credit card?", "what is in my current account?", "check my PayPal balance", "has my pension been paid yet?", "Has my phone bill been taken yet?"])
def test_a_bank_is_never_promised(text):
    found = asked(text)
    assert found and found["name"] == "bank" and "no bank is connected to me, and Accounts & sign-in has no connection for one" in found["say"]


def test_what_the_answer_about_the_bank_offers_works():
    offered = re.findall("“([^”]+)”", asked("what's my bank balance?")["say"])
    routed = [IntentRouter(None).route(sentence) for sentence in offered]
    assert len(offered) == 4 and [bool(item.requires_tools or item.entities) for item in routed] == [True] * 4, [(sentence, item.intent, item.entities) for sentence, item in zip(offered, routed)]


@pytest.mark.parametrize("text", [
    "how much money did I make this month?", "is my rent paid?", "how much do banks charge for a loan?", "what is a savings account?", "how much is in the petty cash?", "what's the balance of trade of Germany?", "how much should I have in my savings account?",
    "did my parcel arrive yet?", "connect my Google account", "what is the best bank account?", "add my bank holiday to the calendar", "show me my invoices", "has Acme paid?", "what's my balance?"])
def test_what_only_sounds_like_a_bank_is_left_alone(text):
    assert (asked(text) or {}).get("name") != "bank"


def test_a_connected_home_or_bank_service_gets_the_request_instead():
    from app.integrations.mcp_gateway import service_connected

    class Registry:
        def __init__(self, servers, connectors=()): self.rows = {"mcp_servers": list(servers), "connector_list": list(connectors)}
        def get(self, name): return type("Tool", (), {"handler": lambda _self: self.rows[name]})()

    own = {"server_id": "hayat-web-research", "name": "HAYAT Zero-Cost Web Research", "command": "python", "enabled": True}
    home = {"server_id": "house", "name": "Home Assistant", "command": "uvx", "enabled": True}
    assert not service_connected(Registry([own]), "home") and not service_connected(Registry([own, {**home, "enabled": False}]), "home") and service_connected(Registry([own, home]), "home")
    assert not service_connected(Registry([own, home]), "bank") and service_connected(Registry([own], [{"connector_id": "plaid", "name": "Plaid", "enabled": True}]), "bank") and not service_connected(Registry([home]), "x")
    router = IntentRouter(None)
    assert "nothing in your home" in router.route("turn off the lights").response
    router.is_connected = lambda kind: kind == "home"
    assert "nothing in your home" not in str(router.route("turn off the lights").response) and "no bank is connected" in router.route("what's my bank balance?").response
