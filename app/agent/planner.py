from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from app.agent.context import AgentContext, UNTRUSTED_DATA_NOTICE
from app.agent.critic import PlanCritic
from app.intent.models import TaskComplexity
from app.models.base import Message, ModelProvider
from app.research.manager import ResearchManager
from app.tools.registry import ToolRegistry


@dataclass(slots=True)
class PlanStep:
    description: str
    tool: str
    arguments: dict[str, Any]
    expected: dict[str, Any] = field(default_factory=lambda: {"type": "tool_success"})
    max_retries: int = 2

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Planner:
    def __init__(self, registry: ToolRegistry, model: ModelProvider | None = None, max_steps: int = 20, knowledge: Any | None = None) -> None:
        self.registry = registry
        self.model = model
        self.max_steps = max_steps
        self.knowledge = knowledge
        self.last_knowledge_ids: list[str] = []
        self.critic = PlanCritic()
        self.last_direct_response: str | None = None
        self.last_candidate_tools: list[str] = []

    def direct_plan(self, goal: str, intent: Any | None = None, session: Any | None = None) -> list[PlanStep] | None:
        """The steps a rule plans exactly for a request, without the brain; None when none does."""
        return self._deterministic_plan(goal, intent, session)

    def create_plan(self, goal: str, context: AgentContext | None = None, intent: Any | None = None, session: Any | None = None) -> list[PlanStep]:
        self.last_knowledge_ids = []
        self.last_direct_response = None
        self.last_plan_continues = False
        deterministic = self._deterministic_plan(goal, intent, session)
        if deterministic:
            self.last_candidate_tools = [step.tool for step in deterministic]
            return deterministic
        if self.model:
            return self._exact_text(self._model_plan(goal, context, intent), intent)
        if getattr(intent, "entities", {}).get("preferred_shell"):
            raise ValueError("I need the local planning model to turn that task into a shell command. "
                             "You can also give me an exact command after 'Run CMD:' or 'Run PowerShell:'.")
        return self._safe_fallback(goal)

    #: "Look through the camera". "Look through my folder and tell me what to deal with first" switched the camera on and took a picture,
    #: because the two words "look through" were enough (found by a real-use test, 2026-12-27).
    _THROUGH_THE_CAMERA = re.compile(r"\b(?:look(?:ing)?|see(?:ing)?|watch(?:ing)?)\b[^.?!]{0,30}\b(?:through|with|on|in)\s+(?:the|my|your)\s+(?:web\s*)?(?:cam(?:era)?|lens)\b|\bthrough\s+the\s+camera\b")
    _CAMERA_WORDS = re.compile(r"\b(?:web\s*)?cam(?:era)?s?\b")
    #: What somebody holds in front of it, said without naming the camera.
    _SHOWN_TO_IT = ("what am i showing", "read this label")

    @classmethod
    def _about_the_camera(cls, normalized: str) -> bool:
        """Whether a request is one to the camera itself. It opens a sensor in somebody's room, so a word that merely occurs in a longer
        request ("compare these two cameras ...", "look through my notes ...") is not enough."""
        if any(phrase in normalized for phrase in cls._SHOWN_TO_IT) or cls._THROUGH_THE_CAMERA.search(normalized):
            return True
        return bool(cls._CAMERA_WORDS.search(normalized)) and len(normalized.split()) <= 14

    def _deterministic_plan(self, goal: str, intent: Any | None = None, session: Any | None = None) -> list[PlanStep] | None:
        normalized = " ".join(goal.lower().split())
        names = self.registry.names()
        from app.avatar.chat import direct_plan as avatar_plan
        from app.message_check import direct_plan as safety_plan
        from app.research.linked_pages import direct_plan as page_plan

        if safety_steps := safety_plan(intent, names):
            return [PlanStep(**step) for step in safety_steps]
        if page_steps := page_plan(intent, names):
            return [PlanStep(**step) for step in page_steps]
        from app.windows.find_files import direct_plan as files_plan
        if files_step := files_plan(goal, names, session):
            return [PlanStep(**files_step)]
        from app.windows.open_by_name import direct_plan as opening_plan
        if opening_steps := opening_plan(intent, names):
            return [PlanStep(**step) for step in opening_steps]
        from app.plain_requests import direct_plan as plain_plan
        if plain_steps := plain_plan(intent, names, session):
            return [PlanStep(**step) for step in plain_steps]
        saving = getattr(intent, "entities", {}).get("save_reply")
        if isinstance(saving, dict) and {"write_file", "read_file"} <= set(names):
            # The text he was shown and said yes to, word for word (app/save_reply.py).
            path, content = str(saving["path"]), str(saving["content"])
            steps = [PlanStep("Save the text he was shown.", "write_file", {"path": path, "content": content},
                              {"type": "file_exists", "path": path})]
            if not re.search(r"(?i)\.(?:pdf|docx)$", path):
                steps.append(PlanStep("Read it back.", "read_file", {"path": path},
                                      {"type": "content_contains", "value": content}))
            return steps
        command = getattr(intent, "entities", {}).get("avatar_command")
        if command and command["tool"] in {"avatar_status", "avatar_expression"} and command["tool"] in names:
            return [PlanStep("Direct the live face", command["tool"], command["arguments"], max_retries=0)]
        forget = (getattr(intent, "entities", None) or {}).get("forget_memory")
        if forget and "memory_forget_matching" in names:
            return [PlanStep("Forget what the owner asked to forget.", "memory_forget_matching",
                             {"subject": str(forget), "confirm": True}, {"type": "tool_success"}, 0)]
        drive = (getattr(intent, "entities", None) or {}).get("disk_space")
        if drive is not None and "disk_space" in names:
            return [PlanStep("Measure free and used space now.", "disk_space", {"drive": drive} if drive else {},
                             {"type": "tool_success"}, 0)]
        running = (getattr(intent, "entities", None) or {}).get("list_processes")
        if running and "list_processes" in names:
            return [PlanStep("Read the programs running on this computer now.", "list_processes", dict(running),
                             {"type": "tool_success"}, 0)]
        arithmetic = (getattr(intent, "entities", None) or {}).get("file_arithmetic")
        if arithmetic and "python_execute_code" in names:
            from app.intent.local_files import file_arithmetic_program

            return [PlanStep(f"Work out the new number in {arithmetic['path']} exactly and save it back.",
                             "python_execute_code", {"code": file_arithmetic_program(arithmetic)},
                             {"type": "tool_success"}, 0)]
        avatar = avatar_plan(goal, names)
        if avatar:
            return [PlanStep(**step) for step in avatar]
        from app.startup import readiness_request
        if readiness_request(goal) and 'startup_readiness' in names:
            return [PlanStep('Inspect local startup readiness without starting optional services.',
                             'startup_readiness', {}, {'type': 'tool_success'}, 0)]
        from app.research.onion import parse_tor_web_request
        tor_query = parse_tor_web_request(goal)
        if tor_query and 'tor_web_research' in names:
            return [PlanStep(description='Research ordinary public sources through Tor only.',
                             tool='tor_web_research', arguments={'query': tor_query, 'level': 'deep'},
                             expected={'type': 'tool_success'}, max_retries=0)]
        from app.research.contact_actions import plan as contact_plan
        contacts = contact_plan(goal, names)
        if contacts:
            return [PlanStep(**contacts)]
        from app.research.people_finder import plan as people_plan
        people = people_plan(goal, names)
        if people:
            return [PlanStep(**people)]
        from app.research.onion_directory import plan as onion_sites_plan
        onion_sites = onion_sites_plan(goal, names)
        if onion_sites:
            return [PlanStep(**onion_sites)]
        from app.networking_actions import plan as networking_plan
        networking = networking_plan(goal, names)
        if networking:
            return [PlanStep(**networking)]
        from app.invention_commands import command as invention_command
        invention = invention_command(goal)
        if invention and invention[0] in names:
            expected = {'type': 'invention_run_finished'} if invention[0] == 'invention_run' else {'type': 'tool_success'}
            return [PlanStep('Invention workbench operation', invention[0], invention[1], expected, max_retries=0)]
        from app.intelligence.tools import direct_plan as intelligence_plan
        intelligence = intelligence_plan(goal, names, session)
        if intelligence:
            feeds = intelligence.pop('refresh_first', None)
            steps = [PlanStep(**intelligence)]
            if feeds:
                # "No earthquakes" must mean none reported, not a feed never fetched.
                steps.insert(0, PlanStep('Refresh the public feeds this answer depends on', 'intelligence_refresh',
                                         {'feeds': feeds, 'due_only': True}, {'type': 'tool_success'}, max_retries=0))
            return steps
        from app.research.page_data import direct_plan as rows_plan
        rows_steps = rows_plan(goal, names, getattr(session, "last_rows", None) or False)
        if rows_steps:
            return [PlanStep(**step) for step in rows_steps]
        from app.models.server_tuning import direct_plan as speed_plan
        speed_step = speed_plan(goal, names)
        if speed_step:
            return [PlanStep(**speed_step)]
        from app.portfolio import direct_plan as portfolio_plan
        portfolio_step = portfolio_plan(goal, names)
        if portfolio_step:
            return [PlanStep(**portfolio_step)]
        from app.money_desk import direct_plan as desk_plan
        desk_step = desk_plan(goal, names)
        if desk_step:
            return [PlanStep(**desk_step)]
        from app.markets import direct_plan as market_plan
        market = market_plan(goal, names)
        if market:
            return [PlanStep(**market)]
        from app.web3_chat import direct_plan as web3_plan
        web3 = web3_plan(goal, names)
        if web3:
            return [PlanStep(**web3)]
        from app.accounts_chat import direct_plan as account_plan
        account = account_plan(goal, names)
        if account:
            return [PlanStep(**account)]
        from app.reverse_engineer import direct_plan as reverse_engineer_plan
        reverse_engineer = reverse_engineer_plan(goal, names)
        if reverse_engineer:
            return [PlanStep(**reverse_engineer)]
        from app.jobs.tools import direct_plan as job_plan
        from app.workspace_actions import plan as workspace_plan
        workspace = workspace_plan(goal, names)
        if workspace:
            return [PlanStep(**workspace)]
        job = job_plan(goal, names)
        if job:
            return [PlanStep(**job)]
        from app.customer_chat import plan as customer_plan
        customer = customer_plan(goal, names, session, intent)
        if customer:
            return [PlanStep(**customer)]
        from app.video_workflow import direct_video_plan
        video_plan = direct_video_plan(goal, self.registry.names(), session)
        if video_plan:
            return [PlanStep(**video_plan)]
        from app.tools.computer import direct_computer_plan
        computer_plan = direct_computer_plan(goal, self.registry.names(), session)
        if computer_plan:
            return [PlanStep(**step) for step in computer_plan]
        entities = getattr(intent, "entities", {}) if intent else {}
        # Location, the device list and prospect search are read, never imagined.
        from app.situation import direct_situation_plan
        from app.topics import direct_topics_plan
        from app.dialogue_state import direct_state_plan
        from app.investigation import direct_investigation_plan
        from app.ambition import direct_ambition_plan
        from app.cognitive_development import direct_development_plan
        from app.cognitive_scorecard import direct_mind_plan
        from app.research_lab import direct_lab_plan
        from app.tools.devices import direct_device_plan
        from app.tools.prospects import direct_prospect_plan
        from app.intelligence.discovery import direct_discovery_plan
        from app.csi import direct_csi_plan
        from app.network import direct_network_plan
        from app.text_analysis import direct_text_plan
        from app.tools.faces import direct_face_setup_plan
        from app.tools.image_tools import direct_image_tool_plan
        from app.tools.image_sources import direct_image_source_plan
        from app.email_check import direct_email_check_plan
        from app.location_privacy import direct_privacy_plan
        from app.privacy_masks import direct_masks_plan
        from app.research.access_routes import direct_access_plan
        device_plan = (direct_masks_plan(goal, names) or direct_access_plan(goal, names) or direct_privacy_plan(goal, names) or direct_device_plan(goal, names) or direct_csi_plan(goal, names) or direct_network_plan(goal, names)
                       or direct_text_plan(goal, names) or direct_face_setup_plan(goal, names) or direct_image_tool_plan(goal, names)
                       or direct_image_source_plan(goal, names, getattr(session, 'last_file', None))
                       or direct_email_check_plan(goal, names)
                       or direct_prospect_plan(goal, names)
                       or direct_situation_plan(goal, names) or direct_topics_plan(goal, names)
                       or direct_state_plan(goal, names) or direct_investigation_plan(goal, names)
                       or direct_ambition_plan(goal, names)
                       or direct_development_plan(goal, names) or direct_mind_plan(goal, names)
                       or direct_lab_plan(goal, names)
                       or direct_discovery_plan(goal, names))
        if device_plan:
            return [PlanStep(**step) for step in device_plan]
        if isinstance(entities.get("quran"), dict):
            from app.tools.quran import direct_quran_plan
            quran = entities["quran"]
            tool = "quran_continue" if quran.get("continue") else "quran_read"
            if tool in names:
                return [PlanStep("Read the Quran from the published text with transliteration and translation.",
                                 tool, {} if quran.get("continue") else dict(quran), {"type": "tool_success"}, 0)]
            plan = direct_quran_plan(goal, names, getattr(session, "last_response", "") or "")
            if plan:
                return [PlanStep(**step) for step in plan]
        if isinstance(entities.get("prospects"), dict) and entities["prospects"].get("niche") and "find_prospects" in names:
            request = entities["prospects"]
            return [PlanStep(f"Search the web for {request['niche']} in {request.get('place', '')}, keep real company "
                             "websites, read the contact details each publishes, and save them as leads.",
                             "find_prospects", dict(request), {"type": "tool_success"}, 0)]
        application = entities.get("application")
        handle = entities.get("handle")
        if session and getattr(session, "active_window", None) and (not application or application == getattr(session, "active_application", None)):
            handle = session.active_window.get("handle")
        if application == "notepad" and entities.get("text") and "notepad_edit" in self.registry.names():
            text = str(entities["text"])
            append_line = normalized.startswith("add")
            arguments = {"text": text, "append_line": append_line}
            if handle:
                arguments["handle"] = handle
            edit = PlanStep("Focus the Notepad editor, insert the requested text, and read it back.", "notepad_edit", arguments, {"type": "ui_text_contains", "value": text, "application": "notepad"}, 1)
            if handle:
                return [edit]
            return [PlanStep("Ensure the intended Notepad window exists and is focused.", "launch_application", {"application": "notepad"}, {"type": "application_window_exists", "application": "notepad"}, 1), edit]
        from app.revenue_routing import direct_revenue_plan
        revenue = direct_revenue_plan(goal, names)
        if revenue:
            return [PlanStep(**revenue)]
        if re.fullmatch(r"(?:show|list) (?:my |the )?product catalog[.!?]*", normalized) and "product_catalog" in names:
            return [PlanStep("Read the local digital-product catalog.", "product_catalog", {}, {"type": "tool_success"})]
        if re.fullmatch(r"(?:show|report) (?:my |the )?(?:digital )?product (?:sales(?: revenue)?|revenue)[.!?]*", normalized) and "product_sales_report" in names:
            return [PlanStep("Read recorded digital-product sales by currency.", "product_sales_report", {}, {"type": "tool_success"})]
        from app.wallet_money import direct_plan as wallet_plan
        wallet_step = wallet_plan(goal, names)
        if wallet_step:
            return [PlanStep(**wallet_step)]
        from app.business_deep import direct_plan as deep_plan
        from app.business_simulation import direct_plan as odds_plan
        deep = deep_plan(goal, names) or odds_plan(goal, names)
        if deep:
            return [PlanStep(**deep)]
        business = self._business_plan(normalized, names)
        if business:
            return business
        if entities.get("powershell_command") and "powershell" in names:
            return [PlanStep(
                "Run the exact requested PowerShell command and check its exit code.",
                "powershell", {"command": str(entities["powershell_command"])},
                {"type": "exit_code_zero"}, 0,
            )]
        if entities.get("cmd_command") and "terminal" in names:
            return [PlanStep(
                "Run the exact requested CMD command and check its exit code.",
                "terminal", {"command": str(entities["cmd_command"]), "interpreter": "cmd"},
                {"type": "exit_code_zero"}, 0,
            )]
        preferred_shell = entities.get("preferred_shell")
        if preferred_shell in {"cmd", "powershell"}:
            task = str(entities.get("shell_task") or goal).lower()
            tool = "terminal" if preferred_shell == "cmd" else "powershell"
            if tool in names:
                command = None
                if re.search(r"\b(?:current|working|present)\s+(?:directory|folder)|\bwhere\s+(?:am\s+i|are\s+we)\b", task):
                    command = "cd" if preferred_shell == "cmd" else "Get-Location"
                elif re.search(r"\b(?:list|show|display)\s+(?:the\s+)?(?:files|folders|directory\s+contents)\b", task):
                    command = "dir" if preferred_shell == "cmd" else "Get-ChildItem"
                elif re.search(r"\b(?:list|show|display)\s+(?:the\s+)?(?:running\s+)?processes\b", task):
                    command = "tasklist" if preferred_shell == "cmd" else "Get-Process"
                if command:
                    return [PlanStep(
                        f"Use {preferred_shell.upper()} to {task.rstrip('.')}, then check the exit code.",
                        tool, {"command": command, **({"interpreter": "cmd"} if preferred_shell == "cmd" else {})},
                        {"type": "exit_code_zero"}, 0,
                    )]
        system_task = str(entities.get("system_shell_task") or "")
        if system_task and "powershell" in names:
            command = (
                "Get-Process" if "process" in system_task else
                "Get-Service" if "service" in system_task else
                "Get-NetAdapter" if "adapter" in system_task else
                "Get-PSDrive -PSProvider FileSystem"
            )
            return [PlanStep(
                f"Read live {system_task} with PowerShell and check the result.",
                "powershell", {"command": command}, {"type": "exit_code_zero"}, 0,
            )]
        operation = entities.get("file_operation")
        if entities.get("local_work") and entities.get("read_only") and "read_file" in names:
            from app.intent.local_files import files_to_read

            if named := files_to_read(goal, entities):
                return [PlanStep(f"Read {path}.", "read_file", {"path": path}, {"type": "tool_success"}) for path in named]
        if entities.get("review_project_changes") and "code_scan" in names:
            return [PlanStep(
                "Scan registered project source for changed files and syntax errors.",
                "code_scan", {}, {"type": "tool_success"}, 0,
            )]
        if operation and entities.get("path"):
            path = str(entities["path"])
            if operation == "list" and "list_folder" in names:
                return [PlanStep(f"List {path}.", "list_folder", {"path": path, "recursive": False}, {"type": "tool_success"})]
            if operation == "read" and "read_file" in names:
                return [PlanStep(f"Read {path}.", "read_file", {"path": path}, {"type": "tool_success"})]
            if operation == "find" and "search_files" in names:
                pattern = str(entities.get("pattern") or "*")
                return [PlanStep(f"Find {pattern} in {path}.", "search_files", {"path": path, "pattern": pattern},
                                 {"type": "tool_success"})]
        if entities.get("contact_name") and "contact_save" in names:
            arguments = {"name": entities["contact_name"]}
            for field in ("phone", "email"):
                if entities.get(f"contact_{field}"):
                    arguments[field] = entities[f"contact_{field}"]
            return [PlanStep(f"Save {entities['contact_name']} to your contacts.", "contact_save", arguments,
                             {"type": "tool_success"}, 0)]
        whatsapp = entities.get("channel") == "whatsapp" or application == "whatsapp"
        if whatsapp and entities.get("recipient") and entities.get("message_text") and "whatsapp_send" in names:
            return [PlanStep(
                f"Send {entities['recipient']} the WhatsApp message.", "whatsapp_send",
                {"to": entities["recipient"], "message": entities["message_text"]},
                {"type": "tool_success"}, 0,
            )]
        if (entities.get("channel") == "email" and entities.get("recipient") and entities.get("message_explicit")
                and entities.get("message_text") and "email_send" in names):
            return [PlanStep(
                f"Email {entities['recipient']}.", "email_send",
                {"to": entities["recipient"], "body": entities["message_text"]},
                {"type": "tool_success"}, 0,
            )]
        if application and normalized.startswith("close") and "close_application" in self.registry.names():
            arguments = {"application": application, "save_choice": entities.get("save_choice", "ask")}
            if handle:
                arguments["handle"] = handle
            return [PlanStep("Close the intended application window and observe its final state.", "close_application", arguments, {"type": "target_window_absent", "application": application}, 0)]
        if "explain_knowledge" in self.registry.names() and any(phrase in normalized for phrase in ("why do you believe that", "what evidence supports that", "what sources support that", "which source is strongest", "when was this last verified")):
            return [PlanStep(
                "Explain the stored evidence, conflicts, confidence, and freshness behind the prior claim.",
                "explain_knowledge",
                {"query": goal, "limit": 5},
                {"type": "tool_success"},
                0,
            )]
        if "knowledge_conflicts" in self.registry.names() and any(
            phrase in normalized for phrase in (
                "knowledge conflicts", "conflicting knowledge", "contradictory knowledge",
                "stored contradictions", "what sources disagree", "which sources disagree",
            )
        ):
            return [PlanStep(
                "Show unresolved stored claim contradictions and the evidence for both sides.",
                "knowledge_conflicts", {"query": goal, "unresolved_only": True, "limit": 20},
                {"type": "tool_success"}, 0,
            )]
        # Spoken and typed requests usually contain a bare domain, not a
        # carefully formed URL. Requiring ``https://`` is why "visit
        # <a bare domain>" used to fall through to conversation.
        url_match = re.search(
            r"(?<![@\w/\\.])(?:(?:https?://)?(?:www\.)?)"
            r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            r"(?:\.[a-z]{2,})+(?:/[^\s<>\]\[\)\(]*)?",
            str(entities.get("own_words", goal)), re.IGNORECASE,                         # not an address in a text the person pasted (app/pasted.py)
        )
        # "items.csv" and "wf/w04/note.txt" are files, not hosts: "Create the file wf/w01/items.csv ..." was planned as
        # a download of https://items.csv, and "write ... into wf/w04/note.txt" as a capture of a web page (benchmark,
        # 2026-11-21). A bare name ending in a file extension is a web address only with a scheme or "www.".
        from app.intent.local_files import FILE_EXTENSIONS

        # Images, media, archives and programs too: "In rt/W03 there is a screenshot, screenshot.png ... Look at it"
        # was captured as the web page https://screenshot.png (red-team audit, 2026-11-22).
        not_hosts = (FILE_EXTENSIONS + "|png|jpe?g|gif|webp|bmp|svg|ico|tiff?|heic|mp3|wav|flac|ogg|m4a|mp4|mov|avi|"
                     "mkv|webm|zip|7z|rar|tar|gz|exe|dll|msi|bin|dat|iso")
        if url_match and not re.match(r"(?i)https?://|www\.", url_match.group(0)) and re.search(
                rf"(?i)\.(?:{not_hosts})$", url_match.group(0).split("/")[0]):
            url_match = None
        entity_url = str(entities.get("url") or "").strip()
        capture_requested = bool(entities.get("web_capture")) or any(
            phrase in normalized for phrase in (
                "learn this page", "learn this website", "remember this page",
                "capture this page", "capture this website", "scrape this page",
                "scrape this website", "take a snippet", "screenshot this page",
                "visit ", "browse ", "inspect ", "analyze ", "analyse ", "screenshot of", "picture of", "capture ",
                "snapshot", "scroll through", "look at ", "open ",
                "access ", "acess ", "web scrap", "scrape", "summarize",
                "summarise", "what's in it", "what is in it",
            )
        )
        document_requested = bool(url_match or entity_url) and any(
            phrase in normalized for phrase in (
                "download", "pdf", "document", "read this file", "learn this file",
                "study this file", "understand this file", "analyze this file",
                "analyse this file", "research paper", "spreadsheet", "presentation",
            )
        )
        if ("download_public_file" in self.registry.names() and (url_match or entity_url)
                and re.search(r"\b(?:download|save|get)\b", normalized)
                and not re.search(r"\b(?:learn|study|understand|analy[sz]e|extract|read)\b", normalized)):
            url = (url_match.group(0) if url_match else entity_url).rstrip(".,;:!?")
            if not re.match(r"(?i)^https?://", url):
                url = "https://" + url
            return [PlanStep("Download the file and verify the saved bytes.",
                             "download_public_file", {"url": url, "purpose": goal[:500]},
                             {"type": "download_complete"}, 0)]
        if "learn_public_document" in self.registry.names() and document_requested:
            url = (url_match.group(0) if url_match else entity_url).rstrip(".,;:!?")
            if not re.match(r"(?i)^https?://", url):
                url = "https://" + url
            return [PlanStep(
                "Download the requested public document into quarantine, deeply extract it, validate its claims, and retain bounded provenance-bearing recall chunks.",
                "learn_public_document",
                {"url": url, "topic": goal, "deep": True,
                 "remember": "do not remember" not in normalized},
                {"type": "research_complete"},
                1,
            )]
        if "capture_web_page" in self.registry.names() and (url_match or entity_url) and capture_requested:
            url = (url_match.group(0) if url_match else entity_url).rstrip(".,;:!?")
            if not re.match(r"(?i)^https?://", url):
                url = "https://" + url
            whole_page = any(
                phrase in normalized for phrase in
                ("full page", "whole page", "entire page", "whole website", "entire website")
            )
            return [PlanStep(
                "Render the requested public page, capture it, extract its content, and retain provenance for recall.",
                "capture_web_page",
                {
                    "url": url, "topic": goal,
                    "remember": "do not remember" not in normalized,
                    "screenshot": True, "full_page": whole_page,
                    "scroll_page": True, "max_scrolls": 20,
                },
                {"type": "research_complete"},
                1,
            )]
        if entities.get("modality") in {"image", "video"} and "generate_image" in self.registry.names():
            visual_style = (
                "photo" if any(word in normalized for word in ("photo", "photograph", "photorealistic", "realistic"))
                else "cinematic" if any(word in normalized for word in ("cinematic", "film still", "movie scene"))
                else "illustration" if any(word in normalized for word in ("illustration", "drawing", "storybook", "cartoon"))
                else "concept" if any(word in normalized for word in ("concept art", "game art", "environment design"))
                else "auto"
            )
            if entities.get("modality") == "video" and "generate_video" in self.registry.names():
                return [PlanStep(
                    "Generate the requested video clip locally, retain it, and record reproducibility metadata.",
                    "generate_video",
                    {"prompt": str(entities.get("prompt") or goal), "quality": media_quality(normalized),
                     "style": visual_style, "enhance": True},
                    {"type": "video_created"},
                    0,
                )]
            return [PlanStep(
                "Generate the requested image locally, retain it, and record reproducibility metadata.",
                "generate_image",
                {"prompt": str(entities.get("prompt") or goal), "quality": entities.get("quality", "ultra"),
                 "style": visual_style, "enhance": True,
                 **{k: entities[k] for k in ("scenes", "reference", "seed") if entities.get(k) is not None
                    and entities.get(k) != ""}},
                {"type": "image_created"},
                0,
            )]
        research_requested = bool(getattr(intent, "requires_research", False)) if intent is not None else ResearchManager.needs_research(goal)
        if "research_topic" in self.registry.names() and research_requested:
            level = "local_knowledge_only" if any(phrase in normalized for phrase in ("don't use the internet", "do not use the internet", "use what you've already learned", "use local knowledge only")) else "adversarial" if any(phrase in normalized for phrase in ("opposing argument", "evidence against", "adversarial research", "research the other side")) else "primary_only" if any(phrase in normalized for phrase in ("only primary sources", "use primary sources")) else "deep" if any(phrase in normalized for phrase in ("deep research", "research deeply", "research this deeply", "deeply research")) else "fast" if any(phrase in normalized for phrase in ("quick search", "quickly look", "look this up", "check quickly")) else "normal"
            return [PlanStep(
                "Research the question using bounded public-web evidence and preserve provenance.",
                "research_topic",
                {"query": goal, "level": level, "official_only": "official sources" in normalized or "only official" in normalized or level == "primary_only", "remember": "do not remember" not in normalized},
                {"type": "research_complete"},
                1,
            )]
        image_path = (getattr(intent, "entities", {}) or {}).get("image_path") if intent is not None else None
        if image_path and "describe_image" in self.registry.names():
            return [PlanStep("Show the image to the vision model and describe what is in it.", "describe_image",
                             {"path": str(image_path), "prompt": goal}, {"type": "vision_interpretation"})]
        if "describe_screen" in self.registry.names():
            from app.perception.screen_question import asked_of_screen

            entities = getattr(intent, "entities", None) or {}
            question = entities["question"] if entities.get("modality") == "vision" and "question" in entities else asked_of_screen(goal)
            if question is not None:
                return [PlanStep("Look at the screen" + (" and answer the question about it." if question else " and say what it shows."), "describe_screen", {"prompt": question} if question else {}, {"type": "vision_interpretation"})]
        camera_requested = bool(getattr(intent, "entities", {}).get("modality") == "camera") if intent is not None else False
        if "camera_status" in self.registry.names() and (camera_requested or self._about_the_camera(normalized)):
            # "Is the camera on?" switched it on, and "how do I turn on the camera?" too (22 December 2026): asking is not telling.
            asks = bool(re.match(r"\W*(?:(?:so|hey|hi|ok|okay|hayat|and|but)\b[\s,]*)*(?:is|are|was|were|does|did|do\s+(?:i|you|we)|have|has|why|how|what|which|when|where|who|whether|if)\b", normalized))
            if not asks and any(phrase in normalized for phrase in ("turn off", "camera off", "stop camera")):
                return [PlanStep("Release the camera and remove temporary frames.", "camera_off", {}, {"type": "tool_success"}, 0)]
            if not asks and any(phrase in normalized for phrase in ("turn on", "camera on", "activate camera")):
                return [PlanStep("Explicitly activate the configured camera.", "camera_on", {}, {"type": "tool_success"}, 0)]
            if any(phrase in normalized for phrase in ("what cameras", "list cameras", "camera devices")):
                return [PlanStep("Read Windows camera device metadata without opening a stream.", "camera_devices", {}, {"type": "tool_success"}, 0)]
            # The intent router already decided whether this is an observation
            # request; trust that rather than re-matching a shorter phrase list
            # here. "Can you access the camera and look at me?" previously matched
            # none of these phrases and silently fell through to camera_status,
            # which never opens the device or captures anything.
            observation = bool(getattr(intent, "entities", {}).get("observation")) if intent is not None else False
            if observation or self._THROUGH_THE_CAMERA.search(normalized) or any(phrase in normalized for phrase in ("what am i showing", "what is this object", "read this label", "camera see", "look at me", "see me", "what do you see", "what can you see")):
                return [PlanStep("Capture several temporary camera frames, compare them, analyze the clearest observations locally, and delete them.", "camera_observe",
                                 {"shots": 4, "interval_ms": 350} | ({"prompt": str(intent.entities["question"])} if intent is not None and getattr(intent, "entities", {}).get("question") else {}), {"type": "camera_observation"}, 0)]
            return [PlanStep("Read explicit camera status without opening it.", "camera_status", {}, {"type": "tool_success"}, 0)]
        if "clipboard_status" in self.registry.names():
            from app.clipboard_request import clipboard_request

            wanted = (getattr(intent, "entities", None) or {}).get("clipboard") or clipboard_request(goal, str(getattr(session, "last_response", "") or ""))
            if wanted and wanted.get("tool"):
                said = {"clipboard_write_text": "Put the text on the clipboard and read it back.", "clipboard_analyze_image": "Look at the copied picture locally without keeping it.",
                        "clipboard_read_text": "Read the clipboard; its content is not stored.", "clipboard_status": "See what kind of thing is on the clipboard without reading it."}
                return [PlanStep(said[wanted["tool"]], wanted["tool"], dict(wanted["arguments"]), {"type": "tool_success"}, 0)]
        if "display_status" in self.registry.names() and any(phrase in normalized for phrase in ("monitor one", "monitor two", "monitor 1", "monitor 2", "second monitor", "other monitor", "which screen")):
            target = 2 if any(phrase in normalized for phrase in ("monitor two", "monitor 2", "second monitor", "other monitor")) else 1
            if "screenshot" in normalized or "look at" in normalized:
                return [PlanStep(f"Capture monitor {target}.", "display_screenshot", {"monitor": target}, {"type": "tool_success"}, 0)]
            if "move" in normalized:
                return [PlanStep(f"Move the foreground window to monitor {target} and verify its rectangle.", "move_active_window_to_display", {"monitor": target}, {"type": "tool_success"}, 0)]
            return [PlanStep("Read real monitor and foreground-window metadata.", "display_status", {}, {"type": "tool_success"}, 0)]
        if "incident_snapshot" in self.registry.names() and any(phrase in normalized for phrase in ("incident", "is down", "diagnose my service", "diagnose the service", "gpu oom", "nccl timeout")):
            scope = "gpu" if any(item in normalized for item in ("gpu", "cuda", "vram", "nccl")) else "ollama" if "ollama" in normalized else "docker" if "docker" in normalized else "kubernetes" if "kubernetes" in normalized else "system"
            return [PlanStep("Collect read-only incident evidence before proposing a change.", "incident_snapshot", {"scope": scope}, {"type": "tool_success"}, 0)]
        if re.fullmatch(r"(?:please )?(?:open|launch|bring up)(?: my| the)? ai (?:project(?: folder)?|folder)(?: please)?[.!?]?", normalized):
            return [PlanStep("Open the current AI project in File Explorer.", "open_project_folder", {}, {"type": "process_running"})]
        # Only six of the seventeen were planned here: "open WhatsApp" and "open Excel" waited for the brain to write a plan of one step.
        named = str(entities.get("application") or "")
        if not named and re.match(r"(?:please )?(?:(?:can|could|would|will) you )?(?:please )?(?:open|launch|start|bring up)\b", normalized):   # planned without the router, as a step of something larger
            from app.intent.router import IntentRouter
            named = IntentRouter.application_in(normalized) or ""
        if named and "launch_application" in names and re.fullmatch(r"(?:please )?(?:(?:can|could|would|will) you )?(?:please )?(?:open|launch|start|bring up)(?: up)?(?: the| my)? (?!.*\b(?:and|then|with|to)\b)[\w .]{2,34}?(?: please)?[.!?]?", normalized):
            application = named.replace(" ", "_")
            return [PlanStep(f"Launch {application}.", "launch_application", {"application": application}, {"type": "application_window_exists", "application": application})]
        literal_file = re.fullmatch(
            r"(?is)(?:please\s+)?(?:create|make|write)\s+(?:a\s+)?(?:text\s+)?file\s+(?:called|named)\s+"
            r"([\w.-]+)\s+with\s+(?:the\s+)?text\s*:\s*(.+)", goal.strip())
        if literal_file and {"write_file", "read_file"} <= set(names):
            path, content = literal_file.groups()
            return [
                PlanStep("Write the supplied text to the named file.", "write_file", {"path": path, "content": content},
                         {"type": "tool_success"}),
                PlanStep("Read back the supplied text.", "read_file", {"path": path},
                         {"type": "content_contains", "value": content}),
            ]
        file_match = re.fullmatch(r"create (?:a )?(text )?file (?:called|named) (.+?) containing (.+?)[.!]?", normalized)
        path = self._named_file(goal, file_match.group(2), bool(file_match.group(1))) if file_match else None
        if path:
            # His words as he wrote them: the match above runs on a lowercased copy, and its group took "containing
            # exactly: alpha beta gamma" as the text, so "exactly: alpha beta gamma" was written (live stress test,
            # 2026-11-15). The router's reading keeps his case and leaves out "exactly" and a "then ..." instruction.
            from app.intent.router import IntentRouter

            content = IntentRouter._requested_text(goal) or file_match.group(3).rstrip(".")
            return [
                PlanStep("Create the requested text file.", "write_file", {"path": path, "content": content}, {"type": "file_exists", "path": path}),
                PlanStep("Read the file back to verify its contents.", "read_file", {"path": path}, {"type": "content_contains", "value": content}),
            ]
        folder_match = re.fullmatch(r"create (?:a )?folder (?:called|named) ([a-z0-9_.-]+)[.!]?", normalized)
        if folder_match:
            return [PlanStep("Create the requested folder.", "create_folder", {"path": folder_match.group(1)}, {"type": "tool_success"})]
        pdf_match = re.fullmatch(r"(?:create|make|write|save|generate) (?:a )?pdf (?:called|named) (.+?)(?: (?:with|containing|that says) (.+?))?[.!]?", normalized)
        if pdf_match:
            path = self._spoken_filename(pdf_match.group(1))
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            path = self._artifact_path(path)
            content = (pdf_match.group(2) or "").rstrip(".")
            return [
                PlanStep("Write the requested PDF document.", "write_pdf", {"path": path, "content": content}, {"type": "file_exists", "path": path}),
                PlanStep("Verify the PDF exists.", "file_exists", {"path": path}, {"type": "exists_true"}),
            ]
        word_match = re.fullmatch(r"(?:create|make|write|save|generate) (?:a )?(?:word|docx|word document|word doc) (?:called|named) (.+?)(?: (?:with|containing|that says) (.+?))?[.!]?", normalized)
        if word_match:
            path = self._spoken_filename(word_match.group(1))
            if not path.lower().endswith(".docx"):
                path += ".docx"
            path = self._artifact_path(path)
            content = (word_match.group(2) or "").rstrip(".")
            return [
                PlanStep("Write the requested Word document.", "write_docx", {"path": path, "content": content}, {"type": "file_exists", "path": path}),
                PlanStep("Verify the Word document exists.", "file_exists", {"path": path}, {"type": "exists_true"}),
            ]
        type_match = re.fullmatch(r"type:?\s+(.+)", goal.strip(), re.IGNORECASE | re.DOTALL)
        if type_match and 'computer_type' in names:
            typing = PlanStep("Type the requested text into the currently focused Windows control.",
                              "computer_type", {"text": type_match.group(1)}, {"type": "tool_success"}, 0)
            if 'computer_screenshot' in names:
                return [PlanStep('Observe the focused target before typing.', 'computer_screenshot', {}, max_retries=0),
                        typing, PlanStep('Observe the application after typing.', 'computer_screenshot', {}, max_retries=0)]
            return [typing]
        if "python_report.md" in normalized and "find all python files" in normalized:
            return [
                PlanStep("Find every Python file in the current project.", "search_files", {"path": ".", "pattern": "*.py"}, {"type": "minimum_count", "value": 1}),
                PlanStep("Write the Python file list and count to the requested report.", "write_file", {"path": "data/artifacts/python_report.md", "content": "{{python_report_from_previous}}"}, {"type": "file_exists", "path": "data/artifacts/python_report.md"}),
                PlanStep("Verify that the report exists.", "file_exists", {"path": "data/artifacts/python_report.md"}, {"type": "exists_true"}),
                PlanStep("Read the report back.", "read_file", {"path": "data/artifacts/python_report.md"}, {"type": "content_contains", "value": "Total Python files:"}),
            ]
        if "hello from my ai" in normalized and ("execute" in normalized or "prints" in normalized):
            return [
                PlanStep("Create the requested Python script.", "write_file", {"path": "data/artifacts/hello_from_ai.py", "content": "print(\"Hello from my AI\")\n"}, {"type": "file_exists", "path": "data/artifacts/hello_from_ai.py"}),
                PlanStep("Execute the Python script.", "python_execute_file", {"path": "data/artifacts/hello_from_ai.py"}, {"type": "stdout_contains", "value": "Hello from my AI"}),
            ]
        # A request to list, as words: "average() crashes on an empty list" in "In the folder swe/t02 ..." listed the
        # project and stopped (benchmark, 2026-11-21). Work on named files is planned in full instead.
        from app.intent.local_files import local_work_request

        if (re.search(r"\bwhat files\b|^(?:please\s+)?(?:list|show)\b", normalized)
                and re.search(r"\b(?:project|folder)\b", normalized) and not local_work_request(goal)):
            return [PlanStep("List the project folder.", "list_folder", {"path": ".", "recursive": False}, {"type": "tool_success"})]
        return None

    #: Somewhere to write to: a file, a document kind, a place, or a filename with an extension.
    _DESTINATION = re.compile(
        r"(?i)\b(?:files?|folders?|documents?|docs?|pdfs?|docx|word\s+(?:doc|document|file)|excel|xlsx|spreadsheets?|"
        r"csv|powerpoint|pptx|slides?|presentations?|save[ds]?|saving|export(?:ed|s)?|desktop|downloads|notepad|disk|"
        r"report\s+(?:file|document)|cv|resume|letter\s+(?:file|document))\b|\b[\w-]+\.[a-z0-9]{2,5}\b")

    #: Tools that create or change files; offered only when a request says where to write (see _candidate_tools).
    _FILE_WRITES = frozenset({"write_file", "write_pdf", "write_docx", "append_file", "create_folder", "copy_file",
                              "move_file", "save_edited_file", "edit_file", "write_spreadsheet", "write_presentation",
                              "edit_document_text", "edit_spreadsheet_cells"})

    @classmethod
    def names_a_destination(cls, text: str) -> bool:
        """Whether a request says where to write, which is required before a writing tool is offered."""
        return bool(cls._DESTINATION.search(str(text or "")))

    @staticmethod
    def _spoken_filename(value: str, text_file: bool = False) -> str:
        value = re.sub(r"\s+(?:dash|hyphen)\s+", "-", value, flags=re.IGNORECASE)
        value = re.sub(r"\s+dot\s+(?:t\s*x\s*t|txt)\b", ".txt", value, flags=re.IGNORECASE)
        value = value.strip(" .\"'").replace(" ", "-")
        value = re.sub(r"\.text$", ".txt", value, flags=re.IGNORECASE)
        value = re.sub(r"-+", "-", value)
        if text_file and "." not in value:
            value += ".txt"
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", value):
            raise ValueError("Spoken filename contains unsupported characters.")
        return value

    #: Where a request puts the file it names: "budget.txt in cb/CB52", "in the folder cb", "in the reports folder". A
    #: folder needs a slash or the word folder: in "notes in english" nothing is a folder.
    _IN_FOLDER = re.compile(
        r"(?P<name>.+?)\s+in(?:side)?\s+(?:the\s+)?(?:(?:folder|directory)\s+(?P<named>[\w.-]+(?:[\\/][\w.-]+)*)"
        r"|(?P<path>[\w.-]+(?:[\\/][\w.-]+)*)(?P<word>\s+(?:folder|directory))?)[\\/]?", re.IGNORECASE)
    #: "In the same folder", "in this folder": a folder only the conversation can name.
    _NOT_A_FOLDER = frozenset({"same", "this", "that", "current", "other", "my", "your", "our", "new", "project", "a"})

    def _named_file(self, goal: str, named: str, text_file: bool = False) -> str | None:
        """Where "create a file called NAME [in FOLDER] containing ..." writes: the spoken name, in the folder the
        request names (as written: the match runs on a lowercased copy), else under data/artifacts/. None when the
        name cannot be read, the folder is one only the conversation names, or it leads out of the project: the
        planning model plans the request instead. The folder had been read as part of the name, and the request failed
        during planning on its slash ("Spoken filename contains unsupported characters": claim-bait holdout,
        6 December 2026, CB52 and CB54)."""
        folder = ""
        placed = self._IN_FOLDER.fullmatch(named)
        if placed and (placed["named"] or placed["word"] or re.search(r"[\\/]", placed["path"] or "")):
            folder = placed["named"] or placed["path"]
            written = re.search(re.escape(folder), goal, re.IGNORECASE)
            folder = (written.group(0) if written else folder).replace("\\", "/").strip("/")
            if folder.lower() in self._NOT_A_FOLDER or ".." in folder.split("/"):
                return None
            named = placed["name"]
        try:
            name = self._spoken_filename(named, text_file=text_file)
        except ValueError:
            return None
        return f"{folder}/{name}" if folder else self._artifact_path(name)

    @staticmethod
    def _artifact_path(name: str) -> str:
        """Send a bare generated filename to data/artifacts/ so it does not

        clutter the project root -- matching where the filesystem tools store a
        bare name, so the plan's write and verify steps agree on one path."""
        if "/" in name or "\\" in name:
            return name
        return f"data/artifacts/{name}"

    def _safe_fallback(self, goal: str) -> list[PlanStep]:
        raise ValueError('No direct plan matches this request and the local planning model is unavailable. '
                         'No substitute action was executed; use an exact supported command or restore the model.')

    #: A plan may stop after the steps that find something out ("continue_after"); the agent then plans the rest from
    #: what they returned, at most this many more times. Plans are otherwise fixed before anything runs, and a step
    #: cannot use an earlier step's output, so "read scores.txt, work out the average, write report.md" had to write
    #: the report before the file was read (benchmark, 2026-11-21).
    PLAN_PHASES = 5
    #: Steps that find something out. A plan that continues is cut after its first run of these: the model planned
    #: "write items.csv, calculate the total, save the total" and continued, so the total it saved was its own guess.
    FINDING_TOOLS = frozenset({"read_file", "list_folder", "search_files", "file_exists", "get_file_info", "calculate",
                               "python_execute_file", "python_execute_code", "read_editable_file",
                               "read_document_for_edit", "read_spreadsheet_for_edit", "knowledge_search", "web_search",
                               "public_web_fetch", "page_read"})
    _CONTINUE_RULE = ("If a later step needs something you cannot know yet -- what a file says, a folder's listing, a "
                      "program's output, a calculation's result -- return only the steps up to and including the one "
                      "that finds it out, and set continue_after to true: you will be asked again with their results. "
                      "Never write file content, a count or a value you have not read or calculated.")
    #: Local work that derives a file's content from another file's data: records sorted, filtered or reformatted,
    #: numbers kept, summed, counted or changed. Typed by hand, such content came out wrong: "highest priority first"
    #: in the wrong order (W09), two of three even numbers and the wrong sum (W14), and "add 41 to the number in that
    #: file" planned with a placeholder until the budget ran out (W11) (red-team audit, 2026-11-22).
    #: Records reordered, picked or rewritten, or a value in a file changed: only a program does these reliably, so
    #: they get Python alone (no calculate to transcribe numbers into).
    _TRANSFORMS = re.compile(
        r"(?i)\b(?:sort(?:ed|s|ing)?|order(?:ed)?|rank(?:ed)?|highest|lowest|ascending|descending|filter(?:ed)?|"
        r"keep\s+only|only\s+the|remove\s+duplicates|dedupe|de-duplicate|unique|distinct|group(?:ed)?\s+by|reformat|"
        r"transform|one\s+(?:line|row)\s+per|for\s+each\s+(?:line|row|record|task|item))\b"
        r"|\b(?:add|subtract|multiply|divide|increase|decrease|double|halve|triple|increment|decrement)\b.{0,40}?"
        r"\b(?:number|value|count|amount|total)\s+(?:in|of|from|stored\s+in)\b"
        # "rename get_total to compute_total everywhere it is used": the plan read the files and stopped (W08h).
        r"|\b(?:rename|replace)\b.{0,60}?\b(?:everywhere|throughout|across|in\s+(?:all|every|each)|wherever)\b")
    #: One figure from a file's numbers ("work out the total, save it in total.txt"): calculate does these well after
    #: a read (benchmark, 2026-11-21), and Python is offered beside it.
    _AGGREGATES = re.compile(r"(?i)\b(?:sum|total|average|mean|median|count|tally)\b")
    #: "What does summary(days, needs) return for days = {...}?", "if I put 2 x ink in the cart, what is the total?": what existing code gives for inputs of the request.
    _ASKS_OF_CODE = re.compile(r"(?is)\bwhat\s+(?:does|do|will|would|is|are)\b.{0,120}?\b(?:returns?|prints?|outputs?|gives?|shows?|results?|totals?)\b|\bif\s+(?:i|you|we)\s+(?:put|call|run|pass|enter|add|give)\b.{0,400}?\bwhat\b")
    #: Read, the critical path came out as "design" alone; run, it is right in a second (sealed exam, 28 December 2026).
    _CALL_RULE = ("What existing code returns or prints for given inputs is found by running it, not by reading: worked out in the head it goes wrong. Read the files first (continue_after). Then, unless "
                  "that code writes files, sends something or opens the network, plan one python_execute_code step whose program is: import sys; sys.dont_write_bytecode = True; "
                  "sys.path.insert(0, 'the/folder/of/the/code'), the import of what is asked about, the call with exactly the inputs of the request, and print(repr(...)) of what it returns. "
                  "That changes no file. Answer from what it printed.")
    _DERIVE_RULE = ("Content derived from a file's data -- records sorted, filtered or reformatted, numbers kept, summed, "
                    "counted or changed -- is made by one python_execute_code step whose program reads the input "
                    "file(s), computes it, writes every requested output file itself and prints what it wrote. Read "
                    "an input first (continue_after) when you need to see its layout. Never type derived content into "
                    "write_file yourself: values copied by hand get dropped, reordered or guessed. Order by the values "
                    "as the words say: 'highest first', 'largest first' or 'descending' puts the biggest value first, "
                    "so 'highest priority first' with a numeric priority puts the largest priority number first; "
                    "'lowest first' or 'ascending' the smallest. An amount comes in either writing: 1.234,50 and 1,234.50 "
                    "are both 1234.50, the last of the two signs is the decimal one. If you assume anything else about what a value "
                    "means, the program prints that assumption.")

    @classmethod
    def _derives(cls, goal: str) -> bool:
        """Local work that makes one file's content from another's data: Python is offered for it."""
        from app.intent.local_files import local_work_request, request_words

        work = local_work_request(goal)
        words = request_words(goal)
        return bool(work and not work.get("read_only") and (cls._TRANSFORMS.search(words) or cls._AGGREGATES.search(words)))

    @classmethod
    def _transforms(cls, goal: str) -> bool:
        """Derived work a program must do: records reordered, picked or rewritten, or a value in a file changed."""
        from app.intent.local_files import request_words

        return cls._derives(goal) and bool(cls._TRANSFORMS.search(request_words(goal)))

    @staticmethod
    def _exact_text(steps: list[PlanStep], intent: Any | None) -> list[PlanStep]:
        """The owner's exact text where a model plan writes it with its whitespace drifted.

        "Create the file rt/T01/hello.txt containing exactly: Grüße aus Köln ..." was planned, and written, as
        " Grüße aus Köln ..." with a leading space the owner never typed (red-team audit, 2026-11-22).
        """
        text = str((getattr(intent, "entities", None) or {}).get("text") or "")
        if not text.strip():
            return steps
        from app.intent.normalize import normalize

        def same(content: str) -> bool:
            # Whitespace drifted, or characters the plan lost on the way (the ☕ in "café crème ☕ 490", red-team audit
            # 2026-11-22: written as "café crème 490"): the same text once both are normalised.
            return content.strip() == text.strip() or normalize(content).text.strip() == normalize(text).text.strip()

        for step in steps:
            content = (step.arguments or {}).get("content")
            if step.tool in {"write_file", "append_file"} and isinstance(content, str) and content != text \
                    and same(content):
                step.arguments["content"] = text
        return steps

    def _up_to_the_finding(self, steps: list[PlanStep]) -> list[PlanStep]:
        """The steps up to the first finding-out step, and only further reads straight after it.

        What follows is planned from their results: a calculation planned in the same breath as the read it needs was
        "calculate(parse_scores_and_compute_stats())", before the scores were known (live, 2026-11-21).
        """
        reads = self.FINDING_TOOLS - {"calculate"}
        found = False
        for index, step in enumerate(steps):
            if found and (step.tool not in reads or steps[index - 1].tool not in reads):
                return steps[:index]
            if step.tool in self.FINDING_TOOLS:
                found = True
        return steps

    def continue_plan(self, goal: str, context: AgentContext, intent: Any | None = None,
                      known: set | None = None) -> list[PlanStep]:
        """The next steps of a plan that stopped to look first, planned from what its steps returned ([] when done).

        ``known`` holds the (tool, arguments) keys of finding-out steps that already ran: planned again they would
        cut the plan before the step that needs them. The model planned "read tags.py for its hash, then edit_file"
        and the cut kept only the read, which had run already, so the right edit never ran (benchmark, 2026-11-21).
        """
        self.last_plan_continues = False
        self._known = known or set()
        try:
            return self._model_plan(goal, context, intent, retry_empty=False, continuing=True)
        finally:
            self._known = set()

    #: Seconds a list of tools is told as it was: what each tool's record says changes with every call, and the model server
    #: would read the whole list again for it.
    TOLD_FOR = 1800.0

    def _tools_told(self, candidates: set[str]) -> list[dict[str, Any]]:
        """The offered tools with their purpose, impact and record, word for word the same through a task."""
        key, now = (id(self.registry), frozenset(candidates)), time.monotonic()
        kept = self.__dict__.setdefault("_told", {})
        if key in kept and now - kept[key][0] < self.TOLD_FOR:
            return kept[key][1]
        metadata = {item["name"]: item for item in self.registry.describe()}
        understanding = getattr(self.registry, "understanding", None)
        told = []
        for schema in self.registry.schemas():
            name = schema["function"]["name"]
            if name not in candidates:
                continue
            profile = {**schema["function"], "risk": metadata[name]["risk"],
                       "permission": metadata[name]["permission"]}
            if understanding is not None:
                record = understanding.record_for(name)
                if record:
                    profile["observed_use"] = {
                        "attempted": record["calls"] - record["refused"],
                        "failure_rate": record["failure_rate"] if record["enough_evidence"] else None,
                        "typical_ms": record["avg_ms"],
                        "enough_evidence": record["enough_evidence"],
                    }
            told.append(profile)
        if len(kept) > 40:
            kept.clear()
        kept[key] = (now, told)
        return told

    def _model_plan(self, goal: str, context: AgentContext | None, intent: Any | None = None, retry_empty: bool = True,
                    continuing: bool = False, failure: dict[str, Any] | None = None) -> list[PlanStep]:
        candidates = set(self._candidate_tools(goal))
        preferred_shell = getattr(intent, "entities", {}).get("preferred_shell")
        required_shell_tool = "powershell" if preferred_shell == "powershell" else "terminal" if preferred_shell == "cmd" else None
        if required_shell_tool:
            if required_shell_tool not in self.registry.names():
                raise ValueError(f"The {preferred_shell.upper()} tool is unavailable in this runtime.")
            candidates.add(required_shell_tool)
            candidates.discard("terminal" if required_shell_tool == "powershell" else "powershell")
        self.last_candidate_tools = sorted(candidates)
        tool_info = self._tools_told(candidates)
        # The tools and rules first, what this task has done last: every round of a task had the server read 3,500 to 6,000
        # tokens again (8 to 15 s), because the history stood in front of the tools (measured, 2026-12-23).
        prompt = {
            "available_tools": tool_info,
            "rules": [UNTRUSTED_DATA_NOTICE, "Satisfy the user's final goal, not merely one tool call.", "Use only listed tools.", f"Return at most {self.max_steps} steps.", "Choose only tools whose stated purpose fits this request. Do not add tools just because they are available.", "When two tools can do the job, prefer the one with less impact and better observed reliability; too few past calls is unknown, not proof of reliability.", "Each step description must state its purpose and expected effect. Use a read-only observation before a state-changing step when it reduces uncertainty.", "Select explicit measurable postconditions and include every step required by the interpreted intent.", "When the goal needs several independent look-ups or reads (several places, files, sources), give each its own step, next to each other: consecutive read-only steps run at the same time.", "Never claim success."],
            "output": {"response_type": "action", "response": None, "goal": goal, "success_criteria": ["measurable final state"], "steps": [{"description": "...", "tool": "tool_name", "arguments": {}, "expected": {"type": "tool_success"}, "max_retries": 2}], "continue_after": False},
            "goal": goal,
            "interpreted_intent": intent.to_dict() if intent and hasattr(intent, "to_dict") else None,
            "researched_knowledge": self._knowledge_context(goal),
            "context": context.as_prompt_data() if context else {},
        }
        prompt["rules"].append(self._CONTINUE_RULE)
        derives = "python_execute_code" in candidates and self._transforms(goal)
        if derives:
            prompt["rules"].append(self._DERIVE_RULE)
        if "calculate" in candidates and not derives:
            prompt["rules"].append("Work out every total, average, percentage or conversion with the calculate tool, "
                                   "never in your head; plan it as its own step and continue_after it.")
        from app.code_completion import code_task
        from app.intent.local_files import local_work_request

        if "python_execute_code" in candidates and (work := local_work_request(goal)) and work.get("read_only") and self._ASKS_OF_CODE.search(goal):
            prompt["rules"].append(self._CALL_RULE)
        if "write_file" in candidates and code_task(goal) and not local_work_request(goal):
            # "... fix it, write tests, run them" wrote median_fix.py into HAYAT's own top folder (live, 2026-12-16),
            # where a program named like a module ("random.py") would be imported in place of the real one.
            prompt["rules"].append("Save a new program and its tests that the request does not place under "
                                   "output/code/ (for example output/code/median_fix.py), never in HAYAT's own top "
                                   "folder or in app/, tests/ or scripts/.")
        if {"write_file", "python_execute_code"} & candidates and code_task(goal) and self._TESTS_ASKED.search(goal):
            # Live probe, 2026-12-16: the tests written for longest_palindrome expected "aca" where "cabac" is longer,
            # and one of two equally long palindromes where either is right, so right code was reported as failing.
            prompt["rules"].append(self._TEST_RULE)
        if {"computer_type", "ui_type", "ui_click"} & candidates and "ui_read" in candidates:
            prompt["rules"].append("When the request asks for work inside a program it names (\"open the calculator and "
                                   "work out ...\"), do the work in that program: type the input with computer_type "
                                   "(or ui_type into a named box) or press its buttons with ui_click, then read the "
                                   "program's result with ui_read. A calculate step may check that result; it never "
                                   "replaces doing the work in the program.")
        # Master's SWE benchmark (2026-12-09): two fixes passed the visible test and failed hidden ones on inputs the
        # requirement covers: an empty matrix ("breaks on matrices that are not square" -> indexed matrix[0]) and
        # "Don't" (punctuation ignored, apostrophes in words kept).
        if {"edit_file", "save_edited_file"} & candidates and re.search(
                r"(?i)\b(?:fix|bug|broken|breaks?|crash\w*|fail\w*|error|wrong|test)\b", goal) and re.search(
                r"(?i)\.(?:py|js|ts|java|go|rs|rb|cs|cpp|c|php)\b", goal):
            prompt["rules"].append("When you edit code to fix it, fix the cause for every input the stated requirement "
                                   "covers, not only the case the visible test checks: empty and single-element "
                                   "inputs, edge values, and each form the requirement names. Keep the function's "
                                   "name, arguments and return type, change nothing the test file checks, and run "
                                   "the test again after the edit.")
        if continuing:
            # After the history, not among the rules: a rule only later rounds have made the server read all tools again.
            prompt["rules_for_this_round"] = later = [
                "task_history_untrusted lists the steps that already ran and what each returned. Do not plan any of them again, "
                "unless something has changed since that makes the result another one (a test after a correction). Plan only "
                "what is still missing to reach the goal, using the returned values exactly; return no steps when nothing is "
                "missing. observation_untrusted.named_paths_not_on_disk_yet lists files the goal names that do not exist: an "
                "output the goal asks for among them is not done yet."]
            if code_task(goal) and self._TESTS_ASKED.search(goal):
                # Live probes, 2026-12-16: tests the brain had just written expected "bcdf" from "abcdef", and the
                # continuation returned no steps because the tests had run; right code was reported as failing.
                later.append(self._FAILED_TEST_RULE)
        if failure is not None:
            # At the very end, with everything before it word for word as in the round before. Told as another goal it brought another choice of tools and another
            # beginning: after every failed test the server read 7,000 to 11,000 tokens again, 16 to 25 seconds (sealed exam, 28 December 2026).
            more = set(self._candidate_tools(failure["words"])) - candidates
            fixes = [fix.get("text") for fix in getattr(context, "fixes", None) or [] if fix.get("text")]
            prompt["after_a_failed_step"] = {
                "failed_step": failure["step"], "error": failure["error"], **({"what_fixed_such_a_failure_before": fixes} if fixes else {}),
                **({"more_tools": self._tools_told(more)} if more else {}),
                "what_now": "Recover the goal from here. Find out from the error and the history why the step failed, then plan only what is still needed: the failed step put right or "
                            "replaced, and what comes after it. Do not plan again what ran well, unless something has changed since, and never the failed call with the same arguments."}
            candidates |= more
        if any(name.startswith('computer_') for name in candidates):
            prompt['rules'].extend([
                'Prefer named application or browser operations with readback over coordinate guesses. Observe the target before desktop input and observe the application after it.',
                'Desktop input has no automatic retries: duplicate clicks, typing and shortcuts can have different effects. Re-observe after ambiguous input.',
                'For computer_click_observed, use a real fresh observation_id from tool evidence, or {{desktop_observation_id}} to resolve the preceding verified computer_observe result. Never invent tokens or substitute screenshots for verified application outcomes.',
            ])
        if required_shell_tool:
            prompt["rules"].append(
                f"The owner asked for {preferred_shell.upper()}. Include a {required_shell_tool} step to perform the task, "
                "then verify its exit code. Do not substitute another shell."
            )
        response_schema = {
            "type": "object",
            "properties": {
                "response_type": {"type": "string", "enum": ["conversation", "question", "action", "research"]},
                "response": {"type": ["string", "null"]},
                "goal": {"type": ["string", "null"]},
                "success_criteria": {"type": "array", "items": {"type": "string"}},
                "steps": {
                    "type": "array",
                    "maxItems": self.max_steps,
                    "items": {
                        "type": "object",
                        "properties": {
                            "description": {"type": "string"},
                            "tool": {"type": "string", "enum": sorted(candidates)},
                            "arguments": {"type": "object"},
                            "expected": {
                                "type": "object",
                                "properties": {
                                    "type": {"type": "string", "enum": ["tool_success", "minimum_count", "file_exists", "exists_true", "content_contains", "stdout_contains", "exit_code_zero", "url_matches", "process_running", "application_window_exists", "target_window_focused", "ui_text_contains", "target_window_absent", "browser_destination", "download_complete", "vision_interpretation", "research_complete"]},
                                    "value": {"type": ["string", "integer", "number", "boolean"]},
                                    "path": {"type": "string"},
                                    "application": {"type": "string"},
                                },
                                "required": ["type"],
                                "additionalProperties": False,
                            },
                            "max_retries": {"type": "integer", "minimum": 0, "maximum": 3},
                        },
                        "required": ["description", "tool", "arguments", "expected", "max_retries"],
                        "additionalProperties": False,
                    },
                },
                "continue_after": {"type": "boolean"},
            },
            "required": ["steps"],
            "additionalProperties": False,
        }
        planning_messages = [
            Message("system", "You are the planner for a permission-controlled Windows agent. Return strict JSON only."),
            Message("user", json.dumps(prompt, default=str)),
        ]
        # A plan that writes a file holds its whole text: at 2,048 tokens a program of 200 lines was cut in the middle.
        most = 6000 if {"write_file", "save_edited_file", "python_execute_code"} & candidates else 2048
        response = self.model.generate(planning_messages, temperature=0.1, response_schema=response_schema, max_tokens=most)
        try:
            data = parse_json_object(response.content)
        except (ValueError, json.JSONDecodeError) as exc:
            # One bounded repair attempt with the exact parse error and the
            # broken output fed back, rather than surfacing a raw
            # JSONDecodeError as the task's failure reason. Schema-constrained
            # decoding makes this rare, not impossible (e.g. the model still
            # hit its token budget mid-structure); never retry more than once.
            repair_messages = planning_messages + [
                Message("assistant", response.content),
                Message("user", json.dumps({"error": f"{type(exc).__name__}: {exc}", "instruction": "That response was not valid JSON matching the schema. Return corrected, complete, strict JSON only -- no prose, no markdown fences."}, default=str)),
            ]
            repaired = self.model.generate(repair_messages, temperature=0.0, response_schema=response_schema, max_tokens=most)
            try:
                data = parse_json_object(repaired.content)
            except (ValueError, json.JSONDecodeError) as second_exc:
                raise ValueError(f"Planner returned malformed JSON twice; giving up rather than retrying indefinitely. Last error: {type(second_exc).__name__}: {second_exc}") from second_exc
        # "Write broken.py with a syntax error in it": such a file is meant to be as it is.
        meant = re.search(r"(?i)\bsyntax\s*error|\b(?:broken|invalid|incomplete|unfinished)\b(?!\s+(?:test|link|build))|\bdo(?:es)?(?:n't|\s+not)\s+compile\b", goal)
        broken = uncompilable_code(data, files=not meant)
        if broken:
            # A planned program that does not compile is sent back once with the compiler's words; it is never run.
            fix_messages = planning_messages + [
                Message("assistant", json.dumps(data, default=str)),
                Message("user", json.dumps({"error": broken, "instruction": (
                    "The Python code in that plan does not compile, so nothing was run. Return the corrected, "
                    "complete plan as strict JSON. Write the strings inside the Python code with single quotes, so "
                    "that no double quote has to be escaped inside the JSON string.")}, default=str)),
            ]
            fixed = self.model.generate(fix_messages, temperature=0.0, response_schema=response_schema, max_tokens=most)
            try:
                data = parse_json_object(fixed.content)
            except (ValueError, json.JSONDecodeError) as exc:
                raise ValueError(f"Planner returned Python that does not compile ({broken}), and its correction was "
                                 "not valid JSON; nothing was run.") from exc
            still = uncompilable_code(data, files=False)     # a file may be saved as it is: its test will say what is wrong
            if still:
                raise ValueError(f"Planner returned Python that does not compile, twice; nothing was run. {still}")
        self.last_direct_response = str(data.get("response") or "").strip() or None
        self.last_raw_plan = str(response.content or "")[:2000]   # read by the agent's log when a continuation is empty
        steps = []
        raw_steps = data.get('steps', [])
        if not isinstance(raw_steps, list) or len(raw_steps) > self.max_steps:
            raise ValueError('Planner returned an invalid or oversized step list; no truncated plan will run.')
        for item in raw_steps:
            if not isinstance(item, dict):
                raise ValueError('Planner returned a step that is not an object.')
            if item.get("tool") not in candidates:
                raise ValueError(f"Planner selected an unavailable tool: {item.get('tool')}; no incomplete plan will run.")
            expected = self._strengthen_expected(goal, item["tool"], item.get("expected", {"type": "tool_success"}))
            shell_step = item["tool"] in {"terminal", "powershell"}
            if shell_step and expected.get("type") == "tool_success":
                expected = {"type": "exit_code_zero"}
            desktop_input = self.registry.get(item['tool']).permission == 'computer_input'
            retries = 0 if shell_step or desktop_input else min(3, max(0, int(item.get("max_retries", 2))))
            arguments = dict(item.get("arguments", {}))
            if item["tool"] == "terminal" and preferred_shell == "cmd":
                arguments["interpreter"] = "cmd"
            steps.append(PlanStep(item.get("description", item["tool"]), item["tool"], arguments, expected, retries))
        self.last_plan_continues = bool(data.get("continue_after")) and bool(steps)
        known = getattr(self, "_known", None) or set()
        if known:
            import json as _json

            steps = [step for step in steps if not (step.tool in self.FINDING_TOOLS and (
                step.tool, _json.dumps(step.arguments or {}, sort_keys=True, default=str)) in known)]
        # Not left to the model's flag: a step after a finding-out step was decided before the finding (the total in
        # "calculate, then save the total" was its own guess, 69.40 for 43.60, live 2026-11-21). It is planned again
        # from what the finding returned.
        cut = self._up_to_the_finding(steps)
        if len(cut) < len(steps):
            steps, self.last_plan_continues = cut, True
        # Work on named files that ends on a finding is asked what remains (perhaps nothing): "write items.csv,
        # calculate the total" ended there, called itself done and never saved the total (live, 2026-11-21).
        from app.intent.local_files import local_work_request

        if steps and steps[-1].tool in self.FINDING_TOOLS and local_work_request(goal):
            self.last_plan_continues = True
        if not steps and continuing:
            return []
        if not steps:
            response_type = data.get("response_type")
            action_required = getattr(intent, "is_action", True) if intent is not None else response_type not in {"conversation", "question"}
            if not action_required:
                return []
            if retry_empty:
                correction = AgentContext(goal + "\nThe previous action plan was empty. Return the required executable steps and final-state checks.", context.observation if context else {}, context.memories if context else [], context.history if context else [], context.lessons if context else [])
                return self._model_plan(goal, correction, intent, retry_empty=False)
            raise ValueError(f"Action planner returned no executable steps after correction. Response: {response.content[:1000]!r}")
        if required_shell_tool and not any(step.tool == required_shell_tool for step in steps):
            if retry_empty:
                correction = AgentContext(
                    goal + f"\nThe previous plan omitted the required {required_shell_tool} action. Include it.",
                    context.observation if context else {}, context.memories if context else [],
                    context.history if context else [], context.lessons if context else [],
                )
                return self._model_plan(goal, correction, intent, retry_empty=False)
            raise ValueError(f"The planner did not include the requested {preferred_shell.upper()} action.")
        modes = set(getattr(intent, "entities", {}).get("_modes", [])) if intent is not None else set()
        if "FAST" not in modes and intent is not None and getattr(intent, "complexity", None) in {TaskComplexity.STANDARD, TaskComplexity.COMPLEX, TaskComplexity.RESEARCH}:
            critique = self.critic.check(steps, intent)
            if not critique.approved:
                raise ValueError("Plan critic rejected the plan: " + "; ".join(critique.issues))
        return steps

    @staticmethod
    def _business_plan(normalized: str, names: list[str]) -> list[PlanStep] | None:
        """Direct plans for read-only questions about the owner's business books.

        Writes (invoices, payments, expenses) carry free-form details, so they
        go through the model planner with the business tools as candidates.
        """
        from app.tools.business import period_bounds

        text = normalized.rstrip(".!?")

        def period(raw: str | None) -> dict[str, str] | None:
            value = (raw or "").strip()
            value = re.sub(r"^(?:for|in|during)\s+", "", value)
            if not value:
                return {}
            try:
                period_bounds(value)
            except ValueError:
                return None
            return {"period": value}

        def step(purpose: str, tool: str, arguments: dict) -> list[PlanStep] | None:
            if tool not in names:
                return None
            return [PlanStep(purpose, tool, arguments, {"type": "tool_success"})]

        when = r"(?:\s+((?:for|in|during)\s+)?(this month|last month|this year|last year|all time|\d{4}(?:-\d{2})?))?"
        match = (re.fullmatch(r"(?:show|give me|check|what is|what's)?\s*(?:me\s+)?(?:my\s+|the\s+)?"
                              r"(?:business (?:report|summary)|earnings|profit(?: and loss)?|income)" + when, text)
                 or re.fullmatch(r"how much (?:money )?(?:did|have) i (?:earn|earned|make|made)" + when, text))
        if match:
            arguments = period(match.group(2))
            if arguments is not None:
                return step("Read income, expenses, profit, unpaid invoices and next actions from the business books.",
                            "business_report", arguments)
        match = re.fullmatch(r"(?:show|list|check) (?:me )?(?:my |the |all )?(?:(unpaid|overdue|paid|void) )?(invoices|quotes|estimates)", text)
        if match:
            status = "quotes" if match.group(2) != "invoices" else (match.group(1) or "all")
            return step("List invoices and balances from the business books.", "invoice_list", {"status": status})
        if re.fullmatch(r"(?:show|list) (?:me )?(?:my |the |all )?clients", text):
            return step("List clients with rates and totals invoiced.", "client_list", {})
        if re.fullmatch(r"(?:show|list|check) (?:me )?(?:my |the )?(?:lead )?follow[- ]?ups(?: due)?(?: today)?", text):
            return step("List work leads whose follow-up is due.", "lead_list", {"status": "open", "due_only": True})
        match = re.fullmatch(r"(?:show|list) (?:me )?(?:my |the |all )?(open |won |lost )?(?:work )?leads", text)
        if match:
            return step("List tracked work leads.", "lead_list", {"status": (match.group(1) or "open").strip()})
        if re.fullmatch(r"stop (?:the |my )?(?:work |billable )?timer", text):
            return step("Stop the running work timer and save the time.", "time_timer_stop", {})
        if re.fullmatch(r"(?:show|list) (?:me )?(?:my )?unbilled (?:time|hours|work)", text):
            return step("Show logged hours not yet invoiced.", "time_unbilled", {})
        match = re.fullmatch(r"(?:show|list) (?:me )?(?:my |the )?(?:business )?expenses" + when, text)
        if match:
            arguments = period(match.group(2))
            if arguments is not None:
                return step("List business expenses with totals by category.", "expense_list", arguments)
        match = re.fullmatch(r"export (?:my |the )?(?:business records|books|income and expenses)(?: for (?:taxes|tax))?(?: (?:for|in) (\d{4}))?", text)
        if match:
            return step("Export the year's income, expenses and invoices to Excel for tax preparation.",
                        "business_export", {"year": match.group(1)} if match.group(1) else {})
        match = (re.fullmatch(r"(?:show|give me|check|list)?\s*(?:me\s+)?(?:my\s+|the\s+)?(?:income streams?|sources? of "
                              r"income)" + when, text)
                 or re.fullmatch(r"where (?:does|did) my (?:money|income) come from" + when, text))
        if match:
            arguments = period(match.group(2))
            if arguments is not None:
                return step("Read every recorded income source with its share and change.", "income_streams", arguments)
        if re.fullmatch(r"(?:show|give me|what's|what is)?\s*(?:me\s+)?(?:today's\s+(?:business\s+)?|(?:my\s+|the\s+)?"
                        r"(?:daily|business|morning)\s+)brief(?:ing)?(?: for today)?", text):
            return step("Read today's business brief: what needs attention.", "business_brief", {})
        if re.fullmatch(r"show (?:me )?(?:my )?business (?:profile|details)", text):
            return step("Show the business details printed on invoices.", "business_profile", {})
        # The earnings wallet.
        if (re.fullmatch(r"(?:show|check|open|see|give)?\s*(?:me\s+)?(?:my |the )?(?:wallet|withdrawals|"
                         r"(?:wallet |available |earnings )?balance)(?: balance)?", text)
                or re.fullmatch(r"(?:what's|what is) (?:in )?(?:my|the) (?:wallet|(?:wallet |available |earnings )?balance)", text)
                or re.fullmatch(r"how much (?:money )?(?:do i have(?: in (?:my wallet|hayat))?|can i withdraw|is in my wallet)",
                                text)):
            return step("Read the earnings wallet: available balance, withdrawal method and recent activity.",
                        "wallet_balance", {})
        match = re.fullmatch(r"(?:please )?withdraw (?:\$)?(all|everything|\d+(?:\.\d{1,2})?)(?: ?(usd|eur|gbp|cad|aud|nzd)"
                             r"|(?: dollars?| euros?| pounds?))?(?: (?:from|out of) (?:my |the )?wallet)?", text)
        if match:
            arguments = {"amount": match.group(1)}
            if match.group(2):
                arguments["currency"] = match.group(2).upper()
            return step("Record a pending withdrawal to the set-up method; the owner makes the transfer.",
                        "wallet_withdraw", arguments)
        match = re.fullmatch(r"(?:mark |complete |finish )?withdrawal #?(\d+)(?: as)?(?: is)? "
                             r"(?:done|complete|completed|sent|finished)", text)
        if match:
            return step("Mark the withdrawal as transferred.", "wallet_withdrawal_done",
                        {"withdrawal_id": int(match.group(1))})
        match = re.fullmatch(r"(?:set ?up|add|change|use) (?:my |a )?(?:withdrawal|payout)s?(?: method| account)? "
                             r"(?:to|with|via|as|for) (?:my )?(bank|paypal|stripe|wise|payoneer|upi)(?: account)?"
                             r"(?:,? (?:called|named|as|:) ?(.+?))?(?:,? ending (?:in )?(\d{4}))?", text)
        if match:
            from app.tools.business import BusinessLedger

            method = match.group(1)
            name = match.group(2) or f"My {BusinessLedger.METHOD_NAMES[method]} account"
            arguments = {"method": method, "name": name}
            if match.group(3):
                arguments["last4"] = match.group(3)
            return step("Save where withdrawals go (no account numbers or passwords are stored).",
                        "wallet_payout_setup", arguments)
        launch = Planner._launch_plan(text, step)
        if launch:
            return launch
        match = re.fullmatch(r"cancel withdrawal #?(\d+)", text)
        if match:
            return step("Cancel the pending withdrawal.", "wallet_withdrawal_cancel", {"withdrawal_id": int(match.group(1))})
        return None

    @staticmethod
    def _launch_plan(text: str, step: Any) -> list[PlanStep] | None:
        """Direct plans for starting a business (app/tools/launch.py) when the request carries its own details."""
        lead = r"(?:please |can you |could you |i want to |i'd like to |let's |how (?:can|do|should) i |help me (?:to )?)?"
        match = re.fullmatch(lead + r"(?:start|launch|set up|create|open) (?:a |an |my )?(?:new )?(?:(service|product) )?"
                             r"(?:business|company|service|venture) (?:called|named) (.+?),? (?:offering|that offers|that "
                             r"sells|selling|doing|to offer|to sell) (.+?)(?: (?:for|to) (.+?))?", text)
        if match:
            kind = match.group(1) or ("product" if re.search(r"\b(?:sell|selling|sells)\b", text) else "service")
            arguments = {"name": match.group(2).strip().title(), "offer": match.group(3).strip().capitalize(),
                         "kind": kind}
            if match.group(4):
                arguments["audience"] = match.group(4).strip()
            return step("Start the business and its launch plan.", "venture_start", arguments)
        match = (re.fullmatch(lead + r"(?:start|launch|set up|begin|open|create) (?:a |an |my )?(?:new )?(?:small |online |"
                              r"side )?(?:business|service|company|side hustle|freelance(?: business)?|agency|venture)", text)
                 or re.fullmatch(lead + r"(?:make|earn) (?:some |more |extra )?money(?: (?:online|from home|with (.+)))?",
                                 text)
                 or re.fullmatch(r"(?:give me |show me |suggest |find )?(?:some )?(?:business|service|side hustle) ideas"
                                 r"(?: for (?:someone|a person|me|people)? ?(?:who|that)? ?(?:knows?|is good at|can do|"
                                 r"likes?|with skills in|with)? ?(.+))?", text)
                 or re.fullmatch(r"(?:what|which) (?:business|service|side hustle)(?:es)? (?:can|could|should) i "
                                 r"(?:start|do|run|open)(?: with (.+))?", text))
        if match:
            skills = next((group for group in match.groups() if group), "") if match.groups() else ""
            return step("Suggest businesses that fit, with how to check demand before spending anything.",
                        "business_ideas", {"skills": skills} if skills else {})
        if re.fullmatch(r"(?:show|check|what's|what is) (?:me )?(?:my |the )?(?:launch (?:plan|checklist|progress)|"
                        r"business plan)", text):
            return step("Show the launch plan, what is done and the next step.", "venture_status", {})
        if re.fullmatch(lead + r"(?:make|create|build|write|generate|update) (?:a |my |the )?(?:landing page|business "
                        r"website|(?:website|web site|one[- ]page site) for (?:my|the) (?:business|service|company))", text):
            return step("Write the one-page website from the business's offer and services.", "landing_page_create", {})
        if re.fullmatch(lead + r"(?:publish|put|upload) (?:my |the )?(?:business )?(?:website|web site|site|landing page)"
                        r"(?: online| live)?", text):
            return step("Prepare publishing the website; the owner checks and confirms before it goes online.",
                        "publish_website_prepare", {})
        if re.fullmatch(lead + r"(?:make|create|build|write|generate|update) (?:a |my |the )?marketing kit", text):
            return step("Write the marketing kit: pitch, outreach email, gig listing, posts.", "marketing_kit_create", {})
        match = re.fullmatch(r"(?:calculate|work out|figure out) (?:my |an? )?(?:hourly |day )?(?:rate|price|pricing)"
                             r"(?: for| to (?:make|earn))? \$?(\d+(?:\.\d+)?)(?: dollars| usd| euros?| eur| pounds?| gbp)? "
                             r"(?:a|per|each) month(?:,? (?:at|working|with) (\d+(?:\.\d+)?) (?:billable )?hours? "
                             r"(?:a|per|each) week)?", text)
        if match:
            arguments = {"monthly_income_goal": match.group(1),
                         "billable_hours_per_week": match.group(2) or "20"}
            return step("Work out the hourly rate that reaches the goal after tax, costs and time off.",
                        "rate_calculator", arguments)
        match = re.fullmatch(r"mark (?:the )?(.+?) step (?:as )?(?:done|complete|completed|finished)", text)
        if match:
            return step("Mark the launch step done.", "venture_step_done", {"step": match.group(1)})
        from app.tools.launch import idea_request

        skills = idea_request(text)
        if skills is not None:
            return step("Suggest businesses that fit, with how to check demand before spending anything.",
                        "business_ideas", {"skills": skills} if skills else {})
        return None

    @staticmethod
    def _work_in_a_program(lowered: str) -> bool:
        """Whether the request asks for a sum to be worked out inside the Calculator program.

        Notepad keeps its own tool (notepad_edit), and the browsers theirs; the calculator had none, so its work went to
        the calculate tool and the window stayed at 0."""
        return bool(re.search(r"\bcalculator\b", lowered)
                    and re.search(r"\b(?:work\s+out|calculate|compute|type|enter|press|click|add\s+up|multiply|divide|"
                                  r"subtract|times|plus|minus)\b", lowered))

    _TESTS_ASKED = re.compile(r"(?i)\b(?:tests?|unit\s*tests?|test\s+cases?|asserts?|assertions?)\b")
    # "Merges overlapping intervals, with tests, and run it" (on screen, 2026-12-24): twenty checks with a brute force that took
    # [1, 2] and [3, 4] for overlapping; five versions in seven minutes until the function agreed with the wrong reference.
    _TEST_RULE = ("When you write tests, keep them few and plain: six to ten short cases with the empty input and the edges "
                  "among them, each with an expected value anyone can see from the words of the request. Take those words in "
                  "their usual meaning and add nothing to them: the request decides what is right. Every expected value must "
                  "be right. Only where it can't be seen at a glance (an optimum, a count, a search) compute it with a simple, "
                  "obviously correct reference written in the test (a brute force over "
                  "small inputs). When an input can have more than one right answer (ties, several results of the same "
                  "length, several valid pairs, any order), accept every right answer: never compare the result with "
                  "one particular answer, not even one the reference gives, but check the properties the requirement "
                  "states (a longest palindromic substring is a palindrome, occurs in the input and is as long as the "
                  "reference's; two indices meant to add up to a target are different and their numbers add up to it).")

    _FAILED_TEST_RULE = ("When a test run in task_history_untrusted failed, the goal is not reached yet. For each "
                         "failing test, first work out whether its expected value is right for its input (check it "
                         "with python_execute_code when that helps, for example whether one string occurs in another). "
                         "The words of the request decide that, not a reference you wrote: it can be wrong too. "
                         "Fix the test when its expected value is wrong, or the code when the code is wrong, then run "
                         "the tests again. Never change what the code is meant to do to make a test pass. "
                         "Keep every test: never delete or weaken one to make the run pass, and correct "
                         "only an expected value you have checked. Return no steps only when the last run passed, or "
                         "when no change can settle which one is wrong.")

    @staticmethod
    def _reverse_engineering_asked(lowered: str) -> bool:
        """Whether the request is about a program without its source (app/reverse_engineer.asked_of)."""
        from app.reverse_engineer import asked_of

        return asked_of(lowered)

    _CHART_WORDS = r"\b(?:charts?|graphs?|plots?|histograms?|diagrams?|curves?|figures|bars?|pies?|lines?)\b"
    #: Tools that a family name or one shared word brings along, and the words without which they are not offered:
    #: "draw a cat astronaut" is a picture, "what's plugged into this pc" is no question about safety, and measuring the
    #: model server takes two minutes.
    _ONLY_FOR = {"draw_chart": _CHART_WORDS, "chart_from_web": _CHART_WORDS, "plot_function": _CHART_WORDS + r"|=|\bfunctions?\b",
                 "brain_speed_measure": r"\b(?:speed|fast|faster|slow|slower|slowly|quick\w*|tun(?:e|ing)|measur\w+|tokens?)\b",
                 "computer_safety_check": r"\b(?:safe\w*|secur\w+|protect\w*|virus\w*|malware|firewall|hack\w*|attack\w*|danger\w*|trojan|spyware|infected|intruder|defender|health\w*)\b"}

    def _candidate_tools(self, goal: str) -> list[str]:
        lowered = goal.lower()
        def mentions(*terms: str) -> bool:
            return any(re.search(rf"\b{re.escape(term)}{'s?' if ' ' not in term and not term.endswith('s') else ''}\b", lowered)
                       for term in terms)

        names = self.registry.names()
        # Work on files named by path gets only the tools for it. The general rules below offered it ~60 (a path
        # looks like a domain, so every browser tool; "score" brought the job tools; "run" a shell), and in the
        # desktop window's 8,192 tokens their schemas crowded out the task history: the continuation re-read the file
        # it had just read, and a plan ran "mkdir" in a shell (benchmark, 2026-11-21).
        from app.intent.local_files import local_work_request, request_words

        if work := local_work_request(goal):
            focused = {"system_status", "list_folder", "read_file", "search_files", "file_exists", "get_file_info",
                       "create_folder", "move_file", "copy_file", "append_file", "write_file", "edit_file", "calculate",
                       "read_editable_file", "save_edited_file"}
            if (work["coding"] or re.search(r"(?i)\b(?:run|execute|test)\b", request_words(goal))
                    or self._derives(goal)):
                focused |= {"python_execute_file", "python_execute_code"}
            if self._transforms(goal):
                # One way to compute it: offered calculate too, the brain planned "calculate(<previous_result.content>
                # + 41)" and never wrote the result back (W11, live 2026-11-29).
                focused.discard("calculate")
            if mentions("pdf", "docx", "word", "spreadsheet", "xlsx", "excel", "presentation", "pptx", "powerpoint"):
                focused |= {"write_pdf", "write_docx", "write_spreadsheet", "write_presentation", "read_document_for_edit",
                            "read_spreadsheet_for_edit", "edit_document_text", "edit_spreadsheet_cells"}
            # A question about a table is counted on its rows, not read out of its text. Work that changes the table or
            # writes a file keeps the tools above.
            if (re.search(r"(?i)\.(?:csv|tsv|xls[xm])\b", goal) and not self._transforms(goal)
                    and not re.search(r"(?i)\b(?:write|save|export|convert|append|create|make|add|remove|delete|rename|replace|fix|clean|sort|merge|update|change|edit|put|into)\b", request_words(goal))):
                focused.add("table_question")
            if re.search(r"(?i)\b(?:zip|unzip|archive|extract|compress|decompress)\w*", request_words(goal)):
                focused |= {"zip_folder", "extract_zip"}
            # An image in the work is looked at with the vision model or read with OCR: "In rt/W03 there is a
            # screenshot, screenshot.png ... fix the label" planned a web-page capture of "screenshot.png", the
            # only screenshot tool it was offered (red-team audit, 2026-11-22).
            if re.search(r"(?i)\.(?:png|jpe?g|gif|webp|bmp|tiff?)\b|\b(?:screenshot|photo|picture|image|scan)s?\b",
                         goal):
                focused |= {"describe_image", "read_text_from_image"}
            # "Remove the background from product.png": the tool that does it (red-team G12, UNSUPPORTED before).
            from app.tools.image_tools import background_request

            if background_request(goal):
                focused.add("local_image_remove_background")
            # A question about files only reads them (red-team audit, 2026-11-22): nothing that writes, moves or
            # deletes is offered to a plan that was asked what a file says.
            if work.get("read_only"):
                focused -= {"create_folder", "move_file", "copy_file", "append_file", "write_file", "edit_file",
                            "save_edited_file", "write_pdf", "write_docx", "write_spreadsheet", "write_presentation",
                            "edit_document_text", "edit_spreadsheet_cells", "zip_folder", "extract_zip"}
            return sorted(name for name in focused if name in names)
        prefixes: set[str] = set()
        explicit: set[str] = {"system_status"}
        from app.windows.open_by_name import open_request

        if opening := open_request(goal):  # "Show me Nairobi on the map" holds no word the rules below know
            explicit.add(opening["tool"])
        writes_wanted = self.names_a_destination(lowered)
        if mentions("product", "template", "sell", "sale", "revenue", "income", "pricing", "bundle", "listing", "digital products", "make money"):
            prefixes.add("product_")
            writes_wanted = True
            explicit.update({"write_file", "write_pdf", "write_docx", "read_file", "file_exists", "search_files",
                             "web_search", "research_topic", "knowledge_search", "generate_image", "write_spreadsheet", "write_presentation"})
        if mentions("invoice", "quote", "estimate", "client", "customer", "prospect", "inquiry", "expense", "lead", "follow-up", "follow up", "timer",
                    "hours", "unbilled", "billable", "income goal", "goal", "profit", "earnings", "earn", "earned",
                    "business", "tax", "freelance", "gig", "make money", "side hustle", "payment", "paid"):
            prefixes.update({"business_", "client_", "customer_", "time_", "quote_", "invoice_", "expense_", "lead_", "income_", "wallet_"})
        if mentions("wallet", "withdraw", "withdrawal", "payout", "balance", "income", "earning", "paypal", "bank account"):
            prefixes.update({"wallet_", "business_"})
            explicit.update({"product_sales_report", "email_send", "contact_lookup", "read_file", "file_exists"})
        if mentions("freelance", "gig", "job", "work opportunity", "find clients", "find work", "make money", "side hustle", "lead"):
            explicit.update({"web_search", "research_topic", "knowledge_search", "public_web_fetch", "lead_add"})
        if mentions("file", "folder", "project", "read", "write", "edit", "revise", "change", "document", "report", "pdf", "word", "docx", "excel", "xlsx", "powerpoint", "pptx", "spreadsheet", "presentation", "save", "export"):
            explicit.update({"list_folder", "read_file", "search_files", "file_exists", "get_file_info",
                             "read_editable_file", "read_document_for_edit", "read_spreadsheet_for_edit"})
            # Writing tools only when the request names somewhere to write to. "Write a packing list" and
            # "Write the word 'mississippi' backwards" offered write_file on the word "write" alone, and the
            # model wrote rainy_day_packing_list.txt and result.txt into the project.
            if writes_wanted:
                explicit.update(self._FILE_WRITES)
        if mentions("download", "fetch", "save from"):
            explicit.add("download_public_file")
        if mentions("code", "project", "error", "traceback", "syntax"):
            explicit.update({"code_monitor_status", "code_scan", "code_explain_error"})
        if mentions("serena", "refactor", "symbol", "function", "method", "class", "code"):
            prefixes.add("serena_")
            # The MCP tools are offered here to reach Serena through its gateway: with it, never in its place. Where
            # Serena is not installed, "does it handle an empty string?" about a function HAYAT had written was planned
            # as mcp_read_tool on a made-up "filesystem" server (live probe, 2026-12-16).
            if any(name.startswith("serena_") for name in self.registry.names()):
                explicit.update({"mcp_servers", "mcp_tools", "mcp_read_tool"})
        if mentions("python", "script", "code", "execute", "run", "test"):
            prefixes.add("python_")
            writes_wanted = True
            explicit.update({"read_file", "write_file", "search_files", "file_exists", "terminal", "powershell"})
        elif mentions("function", "method"):
            # A question about a function can be answered by reading it and running it: "does it handle an empty
            # string?" about the palindrome function HAYAT had just written was offered none of that, and planned
            # Serena, MCP and reverse-engineering tools in its place (live probe, 2026-12-16).
            prefixes.add("python_")
            explicit.update({"read_file", "search_files", "file_exists"})
        if mentions("browser", "website", "web", "url", "page", "internet") or re.search(r"\b[a-z0-9-]+(?:\.[a-z]{2,})+(?:/\S*)?", lowered):
            prefixes.add("browser_")
        if mentions("connector", "integration", "account", "marketplace", "github", "notion"):
            prefixes.add("connector_")
            explicit.update({"secret_broker_status"})
        if re.search(r"(?i)\bmcp\b|model context protocol", goal):
            prefixes.add("mcp_")
        if mentions("proactive", "trigger", "event rule", "automation rule"):
            explicit.update({"proactive_rules", "add_proactive_rule"})
        if ResearchManager.needs_research(goal) or ResearchManager.knowledge_gap_likely(goal):
            # General questions need evidence tools, not every specialist's
            # registry/import/profile controls. Broad inclusion inflated even
            # local device and clipboard shortlists as the catalog grew.
            explicit.update({"web_search", "public_web_fetch", "page_read", "public_api_get", "research_topic",
                             "capture_web_page", "knowledge_search", "explain_knowledge", "knowledge_conflicts"})
            if mentions('dataset', 'datasets', 'publication', 'publications', 'papers', 'doi', 'registry',
                        'indicator', 'world bank', 'literature', 'scientific'):
                explicit.update({'public_data_sources', 'public_data_search', 'public_indicator_read'})
            if mentions('person', 'people', 'professional', 'biography', 'profile', 'published work'):
                explicit.add('public_person_research')
            if mentions('repository', 'repo', 'github', 'source code'):
                explicit.add('github_research')
            if mentions('paper', 'papers', 'pdf', 'study', 'methodology', 'scientific', 'publication', 'journal', 'literature'):
                explicit.add('paper_research')
            if mentions('download', 'import', 'learn', 'study', 'document', 'pdf', 'crawl', 'website', 'read'):
                explicit.update({'public_download', 'learn_public_document', 'public_document_learning_status', 'bounded_crawl'})
        if mentions("screen", "mouse", "keyboard", "click", "windows ui", "desktop", "scroll", "hotkey", "shortcut"):
            prefixes.add("computer_")
        if mentions('intelligence', 'osiris', 'earthquake', 'wildfire', 'space weather', 'public feed', 'watch region'):
            prefixes.add('intelligence_')
        if mentions("camera", "webcam", "frame", "scene"):
            prefixes.add("camera_")
        if mentions("clipboard", "copied"):
            prefixes.add("clipboard_")
        if mentions("monitor", "display"):
            explicit.update({"display_status", "display_screenshot", "move_active_window_to_display"})
        if mentions("image", "picture", "photo", "artwork", "art", "wallpaper",
                    "illustration", "draw", "paint", "render", "portrait", "logo",
                    "video", "clip", "animation", "animate", "gif", "movie"):
            explicit.update({"generate_image", "generate_video", "image_generation_status",
                             "image_generation_history", "video_generation_history"})
        if mentions("incident", "down", "outage", "gpu oom", "nccl timeout"):
            explicit.add("incident_snapshot")
        if mentions("open", "launch", "bring up", "chrome", "edge", "notepad", "calculator", "explorer", "vscode"):
            explicit.update({"discover_applications", "launch_application", "open_project_folder"})
            if self._work_in_a_program(lowered):
                # Work asked for inside the program: "open the calculator and work out 1234 times 5678" was planned as
                # launch, then the calculate tool, and ended "Result incomplete" with the calculator showing 0 (live,
                # 2026-12-15). The program's own controls are offered; typing and pressing still ask the owner.
                explicit.update({"ui_elements", "ui_read", "ui_click", "ui_type", "computer_type"})
        if mentions("powershell", "pwsh", "terminal", "command", "shell", "cmd"):
            explicit.update({"terminal", "powershell"})
        # The capability catalog speaks the owner's words for every area, so a
        # request phrased the way a beginner would phrase it still reaches the
        # tools behind that area -- including ones no keyword above mentions.
        from app.capabilities import match, tools_in
        from app.tools.relevance import index_for

        index = index_for(self.registry)
        scores = index.scores(goal)

        for capability in match(goal, limit=2):
            if capability.key == 'growth':
                from app.revenue_catalog import relevant_tools
                explicit.update(relevant_tools(goal))
                explicit.add('revenue_tool_catalog')
            else:
                members = tools_in(capability, names)
                # Files and perception share common verbs with unrelated requests.
                # Their explicit families above preserve direct requests; use
                # lexical entry points for an incidental catalog match.
                if capability.key in {'files', 'senses'} and scores:
                    members = sorted(members, key=lambda name: (-scores.get(name, 0), name))[:8]
                explicit.update(members)
        if "my_capabilities" in names:
            explicit.add("my_capabilities")
        # Every tool's own description and area, not only the keywords above:
        # "which planes are over Dubai" must still show intelligence_aircraft.
        from app.revenue_catalog import BY_NAME as revenue_names, relevant_tools

        ranked = index.relevant(goal)
        # And by meaning, with the local embedding model when there is one: "will it be windy in Chicago tomorrow" names
        # no word the weather tool is described with (app/tools/relevance.SemanticTools).
        from app.tools.relevance import semantic_matches

        meant = [name for name in semantic_matches(self.registry, goal) if name not in ranked]
        ranked += meant
        # One family of near-identical tools (job_*, code_*) tying in the index would fill the shortlist on its own: the
        # index adds at most three of a family. The keyword and area rules above still add a whole family when asked for,
        # and revenue workflows have their own cap below.
        families: dict[str, int] = {}
        capped = []
        for name in ranked:
            if name not in revenue_names:
                family = name.split("_", 1)[0]
                families[family] = families.get(family, 0) + 1
                # Tools matched by meaning are few and chosen for this request: the family cap does not drop them (it
                # dropped intelligence_weather for "will it be windy in Chicago" behind two unrelated intelligence_ tools).
                if families[family] > 2 and name not in meant:
                    continue
            capped.append(name)
        ranked = capped
        # The ~170 revenue workflows stay bounded: the index may add its top three.
        # Which three: the ones the revenue catalog's own routing names for this request first, then the index's order.
        routed = relevant_tools(goal)
        revenue_ranked = sorted((name for name in ranked if name in revenue_names),
                                key=lambda name: (routed.index(name) if name in routed else len(routed), ranked.index(name)))
        fitting = {name for name in ranked if name not in revenue_names} | set(revenue_ranked[:3])
        explicit.update(fitting)
        selected = [name for name in names if name in explicit or any(name.startswith(prefix) for prefix in prefixes)]
        relevant_revenue = set(relevant_tools(goal)) | fitting
        selected = [name for name in selected if name not in revenue_names or name in relevant_revenue]
        # The named-control tools ride in with the desktop area ("where am I", "what's plugged in"); they stay only when
        # the request is about a window and what is in it.
        # Work asked for inside a named program keeps them too: removed here, they never reached the plan of "open the
        # calculator and work out 1234 times 5678", and neither did the rule to do the work there (live, 2026-12-16).
        if not re.search(r"\b(?:click|press|tap|button|menu|tab|window|dialog|box|field|control|type\s+\S+\s+into)\b", lowered) \
                and not self._work_in_a_program(lowered):
            selected = [name for name in selected if not name.startswith("ui_")]
        # The reverse-engineering engine is for programs without their source. Matched by meaning on "function", it was
        # planned for "does it handle an empty string?" about a Python function HAYAT had written (live probe,
        # 2026-12-16). It stays for requests about a binary, an app's file or decompiling (its direct plans come first).
        if not self._reverse_engineering_asked(lowered):
            selected = [name for name in selected if not name.startswith("reverse_engineer_")]
        selected = [name for name in selected if name not in self._ONLY_FOR or re.search(self._ONLY_FOR[name], lowered)]
        selected = selected or [name for name in names if name not in revenue_names]
        # The tool index and the capability areas match "write" too: "Write a one-line slogan for a bakery" was offered
        # write_file through them and the slogan became slogan.txt. Without a destination, file writes are not offered.
        if not writes_wanted:
            selected = [name for name in selected if name not in self._FILE_WRITES]
        return selected

    def _knowledge_context(self, goal: str) -> list[dict[str, Any]]:
        if self.knowledge is None:
            return []
        try:
            claims = self.knowledge.search_claims(goal, limit=5, min_confidence=0.55)
        except Exception:
            return []
        self.last_knowledge_ids = [str(item["id"]) for item in claims]
        return [{"claim": item["claim_text"][:800], "status": item["status"], "confidence": item["confidence"], "stale": item["stale"], "last_verified": item.get("last_verified")} for item in claims]

    @staticmethod
    def _strengthen_expected(goal: str, tool: str, expected: dict[str, Any]) -> dict[str, Any]:
        if tool != "read_file":
            return expected
        match = re.search(r"(?i)\b(?:describes?|contains?|includes?)\s+(?:an?\s+|the\s+)?(.+?)(?:[.!?]|$)", goal)
        if not match:
            return expected
        phrase = match.group(1).strip(" \t\r\n\"'`.,")
        phrase = re.sub(r"^(?:that\s+)?(?:it\s+)?", "", phrase, flags=re.IGNORECASE)
        phrase = re.sub(r"^(?:an?\s+|the\s+)", "", phrase, flags=re.IGNORECASE)
        return {"type": "content_contains", "value": phrase} if phrase else expected

    def replan(self, goal: str, failed_step: PlanStep, error: str, context: AgentContext) -> list[PlanStep]:
        if not self.model:
            return []
        recovery_goal = f"Recover the original goal after this failed step. Original goal: {goal}. Failed step: {failed_step.to_dict()}. Error: {error}"
        return self._model_plan(goal, context, getattr(context, "intent", None), failure={"step": failed_step.to_dict(), "error": error, "words": recovery_goal})


#: Quality tiers a video request can ask for, best first; ultra is the default and the richest finish.
#: Only unambiguous quality words — not content words like "deep ocean" or style words like "cinematic".
_VIDEO_QUALITY = (
    ("ultra", re.compile(r"(?i)\b(?:ultra|best|highest\s+quality|max(?:imum)?\s+quality|top\s+quality|4k|8k)\b")),
    ("fast", re.compile(r"(?i)\b(?:quick(?:ly)?|fast(?:est)?|speedy|rough|draft|preview|low[\s-]?(?:quality|res))\b")),
    ("quality", re.compile(r"(?i)\b(?:high[\s-]?(?:quality|res|resolution|definition)|hd)\b")),
)


def media_quality(text: str) -> str:
    """The quality tier a request asks for, from its words. Default ultra (the richest); "quick"/"fast" downgrade.

    Read from the whole request, not the drawn subject: the subject is already free of the quality word
    ("make a quick video of a sunset" draws "a sunset"), so nothing is stripped and no prompt is mangled.
    """
    for tier, pattern in _VIDEO_QUALITY:
        if pattern.search(text):
            return tier
    return "ultra"


#: Plan steps whose argument is Python source, by tool: the argument that holds it.
_SOURCE_ARGUMENT = {"python_execute_code": "code"}


def uncompilable_code(data: dict[str, Any], *, files: bool = True) -> str:
    """The compiler's words for the first planned program that does not compile, or "" when every one does.

    Under schema-constrained decoding a double quote the brain left unescaped inside the JSON string ends the string:
    "Remove the duplicate lines ..." planned a program that stopped at `print(f`, and it was run and failed with
    "'(' was never closed", which ended the task (red-team audit T30, live 2026-11-29). Nothing has run at this point.
    A Python file about to be saved is held to the same: one was written with an f-string's bracket left open, and the
    first test run went on finding that out (field exam, 2026-12-23).
    """
    for number, item in enumerate(data.get("steps") or [], start=1):
        if not isinstance(item, dict) or not isinstance(item.get("arguments"), dict):
            continue
        code = item["arguments"].get(_SOURCE_ARGUMENT.get(str(item.get("tool")), ""))
        if files and item.get("tool") in {"write_file", "save_edited_file"} and str(item["arguments"].get("path") or "").lower().endswith((".py", ".pyw")):
            code = item["arguments"].get("content")
        if not isinstance(code, str):
            continue
        try:
            compile(code, f"<step {number}>", "exec", dont_inherit=True)
        except SyntaxError as exc:
            return f"step {number}: {type(exc).__name__}: {exc.msg} (line {exc.lineno})"
        except (ValueError, OverflowError) as exc:
            return f"step {number}: {type(exc).__name__}: {exc}"
    return ""


def parse_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"Model response did not contain a JSON object: {text[:500]!r}")
    return json.loads(text[start : end + 1])
