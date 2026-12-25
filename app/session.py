from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SessionState:
    """Shared text/voice reference and task state for one assistant session."""

    session_id: str = field(default_factory=lambda: f"session-{uuid.uuid4().hex[:12]}")
    active_application: str | None = None
    active_window: dict[str, Any] | None = None
    last_opened_application: str | None = None
    last_file: str | None = None
    image_paths: list[str] = field(default_factory=list)
    #: When those pictures were given: "is this a scam?" soon after means the one just attached (app/message_check.py).
    images_at: float = 0.0
    active_customer: str | None = None
    last_video: dict[str, Any] = field(default_factory=dict)
    last_browser_tab: dict[str, Any] | None = None
    last_target: str | None = None
    last_selected_object: str | None = None
    last_task: Any | None = None
    last_intent: Any | None = None
    last_user_input: str = ""
    #: Substantive subject survives acknowledgements and correction-only turns.
    conversation_topic: str = ""
    research_audit: dict[str, Any] = field(default_factory=dict)
    #: When a failure was last shown to the owner (app/dialogue_turn.py): "fix it" soon after means that failure.
    failure_reported_at: Any = None
    #: "For the next two answers, reply with one word": {"rule": ..., "remaining": 2 or None}.
    standing_instruction: dict[str, Any] = field(default_factory=dict)
    #: Which path answered the last turn: "exact", "brain", or the router's classification source.
    last_answer_source: str = ""
    #: What the last reply sent out of this computer (app/outbound.summary), for the details panel.
    last_outbound: dict = field(default_factory=dict)
    #: The page whose rows were read last (app/research/page_data.py), while nothing else was done since: "save that as Excel".
    last_rows: dict = field(default_factory=dict)
    #: The web page the last question was answered from (app/research/linked_pages.py): {"url", "title", "at"}, for "who wrote the article?".
    last_page: dict = field(default_factory=dict)
    #: Several buttons fitted what was to be pressed (app/tools/ui_automation.py): {"arguments", "count", "at"}, for "the second one".
    pending_choice: dict = field(default_factory=dict)
    #: "Open …" that waits for one word (app/windows/open_by_name.py): {"choices", "at"} for "the second one", {"url", "at"} for "open it anyway".
    pending_open: dict = field(default_factory=dict)
    #: The owner's files that were found or opened last (app/windows/find_files.py), in the order shown, for "open the second one".
    last_files: list = field(default_factory=list)
    #: What the last chart was drawn from (app/charts.py), while nothing else was done since: "make it a pie chart".
    last_chart: dict = field(default_factory=dict)
    #: The country figures shown last (app/country_figures.py): "and China?", "and in 1990?", "chart that".
    last_figures: dict = field(default_factory=dict)
    #: The last exchange rate, raw material or index (app/money_rates.py), for "and in rupees?" in the very next message.
    last_rate: dict = field(default_factory=dict)
    #: The world statistic shown last (app/world_data.py): "and in India?", "since 1950?", "as a chart".
    last_world: dict = field(default_factory=dict)
    #: The table asked about or attached last (app/table_questions.py): {"path", "question", "sql", "rows", "words", "asked"}, for "and by month?" and "show the calculation".
    last_table: dict = field(default_factory=dict)
    #: What the talk about the owner's books has come to (app/own_books.py): {"client", "open", "asked"}, for "they paid 200 pounds" and for expenses told but not noted yet.
    books_talk: dict = field(default_factory=dict)
    #: The last sum of rate, hours and money (app/rate_sums.py), for "and at 50 an hour?" in the very next message.
    last_rate_sum: dict = field(default_factory=dict)
    #: The business plan that was played through or saved last (app/plan_in_words.py): {"assumptions", "asked", "at"}, for "what if I charge 500?" and "save it".
    last_plan: dict = field(default_factory=dict)
    #: The entry just noted in the owner's books (app/own_books.py), for "undo that" and "it was 48.50" in the very next message.
    last_entry: dict = field(default_factory=dict)
    #: Follow-ups about the calendar and the whole question each stood for (app/calendar_facts.py): {"and in 2028?": "when is easter
    #: in 2028"}, so that "and Diwali?" can follow one.
    last_calendar: dict = field(default_factory=dict)
    #: The link that was checked last (app/link_check.py): {"link", "at"}, for "look at the page".
    last_link: dict = field(default_factory=dict)
    #: When HAYAT asked for the message to check ("is this a scam?" with nothing pasted): what comes next is that message.
    message_wanted_at: float = 0.0
    #: The words the last request had misspelt and how they were read (app/intent/spelling.py).
    last_spelling: list = field(default_factory=list)
    #: A message that stopped halfway ("find me the"), waiting for the rest of the sentence (app/unfinished.py).
    pending_fragment: dict[str, Any] | None = None
    #: "Remind me to call Ana" without a time: its words, until "in 20 minutes" says when (app/reminders.py).
    pending_reminder: dict[str, Any] | None = None
    #: The ones that were just set, for "make it 10" and "cancel that" in the next message, and the ones to choose from after "Which one should I cancel?"
    #: (app/reminder_changes.py): {"rows", "asked": the message they answered}, and {"action", "said"}.
    last_reminder: dict[str, Any] = field(default_factory=dict)
    which_reminder: dict[str, Any] = field(default_factory=dict)
    last_response: str = ""
    last_correction: str = ""
    #: The self-review of the last reply (app/self_review.py): trigger, assumptions, influences, reliability, revision.
    last_self_review: dict = field(default_factory=dict)
    pending_action: dict[str, Any] | None = None
    pending_learning: dict[str, Any] | None = None
    #: The language replies are written and spoken in: "en" unless Mohsin asks for "ar".
    reply_language: str = "en"
    #: Whether he chose that language himself ("English please", the Languages window). Until he does, a message he
    #: writes in another language is answered in it (app/assistant.py, _talk_language).
    reply_language_chosen: bool = False
    #: The language the conversation is in because he writes in it; "" while it is the reply language.
    talk_language: str = ""
    #: A software or language install HAYAT explained and is waiting for Mohsin's yes on.
    pending_install: dict[str, Any] | None = None
    #: Repeated yes after a model pull reports its status instead of asking again.
    model_pull_followup: bool = False
    #: Languages HAYAT has already offered to learn in this session.
    offered_languages: set[str] = field(default_factory=set)
    #: HAYAT offered to do something ("want me to search for it?"); "yes" accepts.
    pending_offer: dict[str, Any] | None = None
    last_camera_observation: dict[str, Any] | None = None
    #: The last verified public camera list, so "play the second one" names a real camera.
    last_cameras: list[dict[str, Any]] = field(default_factory=list)
    #: The public camera playing in desktop chat, so "pause" or "next" can control it.
    active_camera: str | None = None
    #: Which happened last, "list" or "play": decides whether a bare "play" picks or resumes.
    camera_context: str = ""
    camera_context_at: float = 0.0
    active_turn_id: str | None = None
    response_mode: str = "NORMAL"
    effective_modes: list[str] = field(default_factory=lambda: ["BALANCED"])
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "session_id": self.session_id,
                "active_application": self.active_application,
                "active_window": self.active_window,
                "last_opened_application": self.last_opened_application,
                "last_file": self.last_file,
                "image_paths": list(self.image_paths),
                "active_customer": self.active_customer,
                "last_video": dict(self.last_video),
                "last_browser_tab": self.last_browser_tab,
                "last_target": self.last_target,
                "last_selected_object": self.last_selected_object,
                "last_task_goal": getattr(self.last_task, "goal", None),
                "last_task_complete": getattr(self.last_task, "complete", None),
                "last_user_input": self.last_user_input,
                "conversation_topic": self.conversation_topic,
                "research_audit": dict(self.research_audit),
                "standing_instruction": dict(self.standing_instruction),
                "last_response": self.last_response,
                "last_correction": self.last_correction,
                "pending_action": self.pending_action,
                "pending_learning": self.pending_learning,
                "reply_language": self.reply_language,
                "pending_install": self.pending_install,
                "last_camera_observation": self.last_camera_observation,
                "last_cameras": list(self.last_cameras),
                "active_camera": self.active_camera,
                "response_mode": self.response_mode,
                "effective_modes": list(self.effective_modes),
            }

    def update_from_outcome(self, outcome: Any) -> None:
        with self._lock:
            self.last_task = outcome
            self.pending_choice, self.pending_open, self.last_chart, self.last_figures, self.last_world = {}, {}, {}, {}, {}
            entry_before, self.last_entry = self.last_entry, {}
            if entry_before and not any(event.get("tool") in {"books_undo", "invoice_void"} for event in getattr(outcome, "history", [])):
                self.last_entry = entry_before                          # "undo that" a question later, while the talk is about the books (app/own_books.py)
            from app.tools.reminders import rows_set
            if just_set := rows_set(getattr(outcome, "history", [])):
                self.last_reminder = {"rows": just_set[:6], "asked": " ".join(str(self.last_user_input or "").split())}
            for event in getattr(outcome, "history", []):
                if event.get("tool") in {"open_by_name", "open_website"}:
                    from app.windows.open_by_name import offered as still_open
                    self.pending_open = still_open(event)
                if event.get("tool") == "ui_click":
                    from app.tools.ui_automation import offered
                    self.pending_choice = offered(event)
                self._remember_files(event)
                if event.get('result', {}).get('success') is not True:
                    continue
                if 'verification' in event and event['verification'].get('passed') is not True:
                    continue
                output = event.get("result", {}).get("output", {})
                if not isinstance(output, dict):
                    self.last_rows = {}
                    continue
                if output.get("assumptions") and (output.get("business_simulation") or output.get("scenarios")):
                    from app.plan_in_words import parts_after
                    self.last_plan = {"assumptions": dict(output["assumptions"]), "asked": " ".join(str(self.last_user_input or "").split()), "at": time.time(), "parts": parts_after(self.last_plan, str(self.last_user_input or ""))}
                from app.own_books import entry_of
                if noted := entry_of(event):
                    earlier = [*(self.last_entry.get("earlier") or []), {key: self.last_entry[key] for key in ("entry", "entry_id")}] if self.last_entry and self.last_entry is not entry_before else []       # noted in the same turn: "undo both"
                    self.last_entry = {**noted, "asked": " ".join(str(self.last_user_input or "").split()), **({"earlier": earlier} if earlier else {})}
                if not output.get("kept"):
                    self.last_rows = {"url": output["url"], "name": output["name"]} if output.get("page_data") and output.get("row_count") else {}
                if output.get("drawn_chart") and not output.get("lines"):
                    self.last_chart = {"kind": output["kind"], "title": output["title"], "labels": [row["label"] for row in output["rows"]], "values": [row["value"] for row in output["rows"]], "unit": output.get("unit") or "",
                                       "source": output.get("cited") or (f"[{output.get('page') or output.get('site') or output.get('title')}]({output['address']})" if output.get("address") else str(output.get("source") or "")) or ""}
                if output.get("money_rates") and event.get("tool") in {"currency_convert", "commodity_price", "stock_index"}:
                    self.last_rate = {"tool": event["tool"], "arguments": dict(event.get("arguments") or {}), "asked": " ".join(str(self.last_user_input or "").split())}
                if output.get("world_data"):
                    self.last_world = dict(output.get("asked") or {})
                if output.get("table_answer"):
                    self.last_table = {**{key: output.get(key) for key in ("path", "question", "sql", "rows", "words")}, "asked": " ".join(str(self.last_user_input or "").split())}
                if output.get("country_figures"):
                    self.last_figures = {**{key: value for key, value in (event.get("arguments") or {}).items() if key in ("among", "order", "count", "since", "until", "year", "asked", "town")}, "figure": output["figure"],
                                         "countries": [row["place"] for row in output.get("countries") or []], **({"chart": "map", "among": output["among"]} if output.get("map") else {})}
                if output.get("link_check") and output.get("link"):
                    self.last_link = {"link": output["link"], "at": time.time()}
                if output.get("linked_page"):
                    self.last_page = {"url": output["url"], "asked": output.get("asked") or "", "title": output.get("title") or "", "at": time.time()}
                self.remember_camera_result(event.get('tool', ''), output)
                if event.get('tool', '').startswith('customer_') and output.get('customer_reference'):
                    self.active_customer = str(output['customer_reference'])
                if event.get('result', {}).get('success'):
                    self.remember_video_result(event.get('tool', ''), output)
                application = output.get("application") or output.get("target_application")
                if application:
                    self.active_application = str(application)
                    self.last_opened_application = str(application)
                    self.last_target = str(application)
                if output.get("window"):
                    window = output["window"]
                    self.active_window = dict(window) if isinstance(window, dict) else {"title": str(window)}
                if output.get("closed") is True and application == self.active_application:
                    self.active_application = None
                    self.active_window = None
                if output.get("observed_at") and isinstance(output.get("vision"), dict):
                    vision = output["vision"]
                    frame = output.get("frame") if isinstance(output.get("frame"), dict) else {}
                    interpretation = str(vision.get("interpretation") or "").strip()
                    if interpretation:
                        self.last_camera_observation = {
                            "observed_at": output["observed_at"],
                            "interpretation": interpretation,
                            "width": frame.get("width"),
                            "height": frame.get("height"),
                            "device_index": output.get("device_index"),
                            "model": vision.get("model"),
                            "provider": vision.get("provider"),
                            "raw_frame_retained": bool(output.get("raw_frame_retained")),
                            "network_used": False,
                        }
                if output.get("path"):
                    self.last_file = str(output["path"])
                    if event.get("tool") == "generate_image" and output.get("ok") is True:
                        images = output.get("outputs") or [output]
                        self.select_images([str(row["path"]) for row in images if row.get("path")])
                if output.get("url"):
                    self.last_browser_tab = {"url": output.get("url"), "title": output.get("title")}

    def _remember_files(self, event: dict[str, Any]) -> None:
        """The files just found, or offered because several had that name; another tool's list takes their place."""
        tool, output = str(event.get("tool") or ""), (event.get("result") or {}).get("output")
        if tool == "find_my_files" and isinstance(output, dict):
            self.last_files = [str(entry["path"]) for entry in (output.get("files") or [])[:10]]
        elif tool == "open_my_file":
            from app.windows.find_files import choice_offered
            opened = [str(output["path"])] if isinstance(output, dict) and output.get("path") else []
            self.last_files = choice_offered(event) or self.last_files or opened
        elif not re.search(r"read|file|image|document|text", tool):
            self.last_files = []

    def select_images(self, paths: list[str]) -> None:
        with self._lock:
            self.image_paths = list(paths)
            self.images_at = time.time() if paths else 0.0

    def image_reference(self, index: int = -1) -> str:
        with self._lock:
            try:
                return self.image_paths[index]
            except IndexError:
                return ""

    def referenced_application(self) -> str | None:
        return self.active_application or self.last_opened_application

    def remember_camera_result(self, tool: str, output: dict[str, Any]) -> None:
        """Verified public camera lists and playback become the target of follow-ups."""
        import time
        from app.intelligence.camera_chat import remember_cameras
        with self._lock:
            if tool == 'intelligence_cameras' and output.get('cameras'):
                self.last_cameras = remember_cameras(output['cameras'])
                self.camera_context, self.camera_context_at = 'list', time.monotonic()
            elif tool == 'intelligence_camera_play' and output.get('event_id'):
                self.active_camera = str(output['event_id'])
                self.camera_context, self.camera_context_at = 'play', time.monotonic()
            elif tool == 'intelligence_camera_control' and output.get('camera_control'):
                self.camera_context_at = time.monotonic()
                if output['camera_control'] == 'stop':
                    self.active_camera = None
                elif output.get('event_id'):
                    self.active_camera = str(output['event_id'])

    def remember_video_result(self, tool: str, output: dict[str, Any]) -> None:
        """Only verified video tool results establish a media reference."""
        if tool not in {'search_play_video', 'inspect_video_link', 'download_video', 'video_preview', 'analyze_video_clips',
                        'create_video_clip', 'make_video_clips', 'play_video', 'assess_video', 'edit_video_clip'}:
            return
        with self._lock:
            # A newer video makes "play it" and "pause" mean that video, not a camera.
            self.last_cameras, self.active_camera, self.camera_context = [], None, ''
            current = dict(self.last_video)
            path = output.get('source_path') or output.get('path')
            if path and tool != 'video_preview':
                if current.get('path') != path:
                    current = {}
                current['path'] = str(path)
            download = output.get('download') or {}
            url = output.get('url') or download.get('url')
            if url:
                current['url'] = str(url)
            if tool in {'inspect_video_link', 'search_play_video'} and not path:
                # A newly inspected link must not inherit an unrelated file.
                current = {'url': str(url)} if url else {}
            if output.get('clips'):
                current['clips'] = [{'path': str(clip['path']), 'title': str(clip.get('title', ''))}
                                    for clip in output['clips'][:10] if clip.get('path')]
                if current['clips']:
                    current['selected_path'] = current['clips'][0]['path']
            analysis = output.get('analysis') or output
            if analysis.get('report_path'):
                current['analysis_path'] = str(analysis['report_path'])
            if tool in {'video_preview', 'create_video_clip', 'play_video', 'edit_video_clip'} and output.get('path'):
                current['selected_path'] = str(output['path'])
                current.setdefault('path', str(output['path']))
            self.last_video = current
