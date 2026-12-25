from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from app.config import PROJECT_ROOT
from app.output import get_output
from app.voice.devices import DeviceManager
from app.voice.interruption import AnyEvent, CancellationController, WindowsHotkey
from app.voice.microphone import MicrophoneRecorder
from app.voice.models import Transcription, VoiceResponse, VoiceState
from app.voice.session import ApprovalPhraseParser, VoiceSession
from app.voice.stt import SpeechToTextProvider, create_stt_provider
from app.voice.tts import TextToSpeechProvider, WindowsSapiTTS, create_tts_provider
from app.voice.vad import EnergyVoiceActivityDetector
from app.voice.wakeword import WakeWordDetector
from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from app.runtime import Runtime


class VoiceApprovalController:
    def __init__(self, tts: TextToSpeechProvider, timeout_seconds: float, state_callback: Callable[[VoiceState], None]) -> None:
        self.tts = tts
        self.timeout_seconds = timeout_seconds
        self.state_callback = state_callback
        self.pending: dict | None = None
        self._decision: bool | None = None
        self._event = threading.Event()
        self._lock = threading.Lock()

    def request(self, tool_name: str, reason: str, arguments: dict) -> bool:
        with self._lock:
            self.pending = {"tool": tool_name, "reason": reason, "arguments": arguments}
            self._decision = None
            self._event.clear()
        self.state_callback(VoiceState.APPROVAL)
        self.tts.speak(f"Approval required for {tool_name}. Say approve or yes continue to proceed, or say deny.")
        decided = self._event.wait(self.timeout_seconds)
        with self._lock:
            decision = bool(self._decision) if decided else False
            self.pending = None
            self._decision = None
        return decision

    def answer(self, text: str) -> bool | None:
        parsed = ApprovalPhraseParser.parse(text)
        if parsed is None:
            return None
        with self._lock:
            if self.pending is None:
                return None
            self._decision = parsed
            self._event.set()
        return parsed

    def cancel(self) -> None:
        with self._lock:
            if self.pending is not None:
                self._decision = False
                self._event.set()


def _held_speech(spoken: str, request: str, asked_at: float) -> str:
    """Words written for speech after the reply was held to the execution record are held to it too: the formatter
    says "Done. The file was created successfully." from the request's words (app/execution_truth.py)."""
    try:
        from app.execution_truth import LEDGER, enforce

        recent = LEDGER.recent()
        held, _ = enforce(spoken, request=request, turn=[item for item in recent if item.at >= asked_at],
                          history=recent)
        return held or spoken
    except Exception:
        log_swallowed(_log, "holding spoken words to the execution record")
        return spoken


class SpokenResponseFormatter:
    @staticmethod
    def compact_text(text: str, limit: int = 280) -> str:
        text = re.sub(r"https?://\S+", "the link shown on screen", text)
        text = re.sub(r"(?:[A-Za-z]:\\|/)[^\s]+", "the path shown on screen", text)
        text = re.sub(r"[`#*_]+", "", text)
        text = " ".join(text.split())
        if len(text) > limit:
            text = text[:limit].rsplit(" ", 1)[0] + "."
        return text

    @staticmethod
    def format(outcome, original_request: str) -> VoiceResponse:
        if not outcome.complete:
            if getattr(outcome, "needs_user_input", False):
                spoken = "You have unsaved changes. Should I save them, discard them, or cancel?"
            elif "cancel" in outcome.summary.lower():
                spoken = "Cancelled."
            else:
                spoken = "I couldn't complete that task. The details are on screen."
            return VoiceResponse(outcome.summary, spoken, outcome.task_id or None, False)

        lowered = original_request.lower()
        if any(item.get("tool") == "notepad_edit" for item in outcome.history):
            spoken = "Done. I verified the text in Notepad."
        elif any(item.get("tool") == "close_application" for item in outcome.history):
            spoken = "Done. The intended window is closed."
        elif "screen" in lowered and outcome.history:
            output = outcome.history[-1].get("result", {}).get("output", {})
            interpretation = str(output.get("interpretation", "")) if isinstance(output, dict) else ""
            spoken = SpokenResponseFormatter.compact_text(interpretation) if interpretation else "I captured the screen, but couldn't interpret it."
        elif ("create" in lowered or "write" in lowered) and "file" in lowered:
            spoken = "Done. The file was created successfully."
        elif re.search(r"\b(?:run|execute|start)\b.*\btests?\b", lowered):
            combined = " ".join(str(item.get("result", {}).get("output", {})) for item in outcome.history)
            match = re.search(r"(\d+)\s+passed", combined, re.IGNORECASE)
            spoken = f"Done. All {match.group(1)} tests passed." if match else "Done. The tests completed successfully."
        elif any(word in lowered for word in ("open ", "launch ", "bring up")):
            spoken = "Done. It's open."
        elif any(item.get("tool") == "camera_observe" for item in outcome.history):
            step = next((item for item in reversed(outcome.history) if item.get("tool") == "camera_observe"), None)
            data = step.get("result", {}).get("output", {}) if step else {}
            vision = data.get("vision") if isinstance(data, dict) and isinstance(data.get("vision"), dict) else {}
            interpretation = str(vision.get("interpretation") or "").strip()
            view = data.get("visibility") if isinstance(data, dict) and isinstance(data.get("visibility"), dict) else {}
            if view.get("message"):
                # Too dark, covered or washed out: say so, briefly.
                spoken = SpokenResponseFormatter.compact_text(view["message"])
            else:
                spoken = SpokenResponseFormatter.compact_text(interpretation) if interpretation else "I captured a frame, but couldn't interpret it."
        elif any(item.get("tool") in {"research_topic", "capture_web_page"} for item in outcome.history):
            # Matching on the tool actually used (like notepad_edit/
            # close_application above) rather than keywords in the request
            # text: the previous keyword list ("research", "look up", "check
            # whether", "learn ") didn't include "search", so "Search the
            # internet for X" fell through to the generic "Done. The task
            # completed successfully." with the real answer sitting unread
            # in the tool output.
            step = next((item for item in outcome.history if item.get("tool") in {"research_topic", "capture_web_page"}), None)
            data = step.get("result", {}).get("output", {}) if step else {}
            sources = len(data.get("sources", [])) if isinstance(data, dict) else 0
            confidence = data.get("confidence") if isinstance(data, dict) else None
            answer = str(data.get("answer") or "").strip() if isinstance(data, dict) else ""
            snippet = SpokenResponseFormatter.compact_text(answer, 200) if answer else ""
            if snippet:
                spoken = f"{snippet} Full sources are on screen."
            else:
                spoken = f"I checked {sources} source{'s' if sources != 1 else ''}. The validated result is on screen."
            if isinstance(confidence, (int, float)) and confidence < 0.55:
                spoken = f"{snippet} The evidence is uncertain though -- details are on screen." if snippet else f"I checked {sources} sources, but the evidence is uncertain. The details are on screen."
        elif any(item.get("tool") == "generate_image" for item in outcome.history):
            spoken = "Done. I created the image, verified it, and saved it in the local image library."
        elif any(str(item.get("tool") or "").startswith(("connector_", "mcp_")) for item in outcome.history):
            spoken = "Done. The connected service responded, and I verified the result."
        else:
            # Last resort. Name the verified work rather than asserting a
            # generic success the listener cannot check -- spoken output is
            # especially bad for this, since there is no screen to fall back on.
            verified = [
                str(item.get("tool")).replace("_", " ")
                for item in outcome.history
                if item.get("tool") and item.get("verification", {}).get("passed")
            ]
            unique = list(dict.fromkeys(verified))
            if not unique:
                spoken = "That finished, but nothing reported a verified result."
            elif len(unique) == 1:
                spoken = f"Done. {unique[0].capitalize()} completed and verified."
            else:
                spoken = f"Done. {len(verified)} steps completed and verified."
        written_paths = []
        for item in outcome.history:
            if item.get("tool") not in {"write_file", "append_file"}:
                continue
            output = item.get("result", {}).get("output", {})
            if isinstance(output, dict) and output.get("path"):
                written_paths.append(str(output["path"]))
        return VoiceResponse(
            outcome.summary, spoken, outcome.task_id or None, True,
            {"action_tools": [item.get("tool") for item in outcome.history], "written_paths": written_paths},
        )


class VoiceManager:
    def __init__(
        self,
        runtime: "Runtime",
        config: dict,
        stt: SpeechToTextProvider | None = None,
        tts: TextToSpeechProvider | None = None,
        recorder: MicrophoneRecorder | None = None,
    ) -> None:
        self.runtime = runtime
        self.config = config
        self.devices = DeviceManager()
        vad_config = config.get("vad", {})
        self.vad = EnergyVoiceActivityDetector(float(vad_config.get("energy_threshold", 0.0035)))
        self.recorder = recorder or MicrophoneRecorder(config.get("microphone", {}), self.devices, self.vad)
        self.stt = stt or create_stt_provider(config.get("stt", {}))
        self.tts = tts or create_tts_provider(config.get("tts", {}), self.devices)
        if tts is None:
            # Arabic in a reply is spoken by the Arabic voice, never spelled out by the English one.
            from app.voice.tts import BilingualTTS

            languages = lambda: getattr(self.runtime, "languages", None)
            self.tts = BilingualTTS(
                self.tts, lambda: getattr(self._tutor(), "voice", None),
                voice_for=lambda code: languages().speaker(code) if languages() is not None else None,
                language_supplier=lambda: getattr(getattr(self.runtime, "session", None), "reply_language", "en"),
                talk_supplier=lambda: getattr(getattr(self.runtime, "session", None), "talk_language", ""),
            )
        shared_session = getattr(getattr(runtime, "session", None), "session_id", None)
        self.session = VoiceSession.create(runtime.memory, shared_session)
        self.cancellation = CancellationController.create()
        self.hotkey = WindowsHotkey(str(config.get("push_to_talk_key", "ctrl+space")),
                                    exclusive=bool(config.get("push_to_talk_exclusive", True)))
        wake_config = config.get("wake_word", {})
        # What the owner chose on this computer (wake mode, the names it answers to) outlives a restart.
        from app.voice.preferences import VoicePreferences

        memory_path = getattr(getattr(runtime, "memory", None), "path", None)
        self.preferences = VoicePreferences(Path(memory_path).parent / "voice-preferences.json") if memory_path else None
        remembered = self.preferences.load() if self.preferences is not None else {}
        if remembered.get("voice"):
            try:
                self.speaking_voice().use_voice(remembered["voice"])
            except (ValueError, AttributeError):
                log_swallowed(_log, "using the remembered speaking voice")
        # How replies are said: the speaking style he chose and the words he taught it to say
        # (app/voice/expression.py).
        from app.voice.expression import Acknowledger, Pronunciations

        self.pronunciations = Pronunciations(Path(memory_path).parent / "pronunciations.json" if memory_path else None)
        self.acknowledger = Acknowledger()
        self._apply_expression(remembered.get("style"))
        names = remembered.get("wake_names") or wake_config.get("names")
        self.wakeword = WakeWordDetector(str(wake_config.get("phrase", "hey hayat")), list(wake_config.get("aliases", [])),
                                         names=list(names) if names else None)
        # Who is speaking and to whom (app/voice/speakers.py, app/voice/addressee.py): his voice, someone else's,
        # HAYAT's own through the microphone; what to answer, what is other people's conversation, when to speak up.
        from collections import deque

        from app.voice.addressee import Floor
        from app.voice.speakers import VoicePrints

        self.voiceprints = VoicePrints(Path(memory_path).parent / "voiceprints.json" if memory_path else None)
        self.floor = Floor(wake_names=tuple(getattr(self.wakeword, "names", ()) or ("hayat", "jarvis")))
        self.floor.only_owner = bool(remembered.get("only_owner"))
        self._announcements: deque[str] = deque(maxlen=8)
        self._announcer: threading.Thread | None = None
        self._own_voice_learned_at = 0.0
        # Was it really called? (app/voice/wake_guard.py): a voice must be in the recording, and a doubtful name is
        # listened to again with no name hints. Without it a fan or a cough was heard as "HAYAT Jarvis HAYAT".
        from app.voice.wake_guard import WakeGuard

        self.wake_guard = WakeGuard(config, plain=self._hear_plainly)
        #: After "Hayat?" ... "Yes?": until when the next thing he says is taken as his request.
        self._armed_until = 0.0
        # Opt-in low-power gate: a tiny model scores audio frames and only a
        # detection starts recording and transcription. None means phrase mode.
        self.wake_gate = None
        self._wake_gate_note: str | None = None
        if str(wake_config.get("engine", "phrase")).lower() == "openwakeword":
            from app.voice.wake_engine import OpenWakeWordGate

            self.wake_gate = OpenWakeWordGate(str(wake_config.get("model", "hey_jarvis")),
                                              float(wake_config.get("threshold", 0.5)))
        self.mode = str(remembered.get("mode") or config.get("mode", "push_to_talk"))
        #: Set when the mode changes, so a listener parked in a blocking
        #: wait ends that wait instead of ignoring the change.
        self.mode_changed = threading.Event()
        self._capture_lock = threading.Lock()
        self._enrolling = threading.Event()
        self.muted = not bool(config.get("spoken_responses", {}).get("enabled", True))
        self.state = VoiceState.IDLE
        self._state_callbacks: list[Callable[[VoiceState], None]] = []
        self._runner_thread: threading.Thread | None = None
        self._watchdog_thread: threading.Thread | None = None
        self._task_thread: threading.Thread | None = None
        self._task_lock = threading.Lock()
        self._lifecycle_lock = threading.RLock()
        self._log_lock = threading.Lock()
        self._desired_running = False
        self._started_monotonic: float | None = None
        self._started_at: str | None = None
        self._last_heartbeat_monotonic: float | None = None
        self._last_heartbeat_at: str | None = None
        self._restart_count = 0
        self._recovery_count = 0
        self._consecutive_failures = 0
        self._capture_failure = None
        self._last_error: str | None = None
        self._last_device_probe_monotonic = 0.0
        self._last_device_inventory: dict | None = None
        self._last_notice_text: str | None = None
        self._last_notice_monotonic = 0.0
        self._last_recognition: dict = {}
        self._wake_armed = False
        approval_config = config.get("approvals", {})
        self.approvals = VoiceApprovalController(self.tts, float(approval_config.get("timeout_seconds", 45)), self.set_state)
        self._approvals_enabled = bool(approval_config.get("enabled", True))
        self._previous_approval_callback = self.runtime.registry.approval_callback
        self._active = False
        self._resume_after_privacy = False
        self._last_spoken_text = ""
        self.response_callback: Callable[[VoiceResponse], None] = self._default_response
        self.log_path = PROJECT_ROOT / "data" / "logs" / f"voice-{datetime.now(UTC).date().isoformat()}.jsonl"
        self._default_log_path = self.log_path

    def add_state_callback(self, callback: Callable[[VoiceState], None]) -> None:
        self._state_callbacks.append(callback)

    def use_reference_voice(self, config: dict) -> dict:
        """Select a supplied local reference for this session; preserve the normal voice."""
        from app.voice.cloning import LocalVoiceCloneTTS
        from app.voice.tts import BilingualTTS
        if self._task_lock.locked():
            raise RuntimeError("Finish the current voice turn before switching voices.")
        candidate = LocalVoiceCloneTTS({**self.config.get("tts", {}), **config}, self.devices)
        status = candidate.status()
        if not status["available"]:
            candidate._synth.close()
            raise RuntimeError(" ".join(status["blockers"]))
        with self._lifecycle_lock:
            primary = self.tts.primary if isinstance(self.tts, BilingualTTS) else self.tts
            self.tts.stop()
            if getattr(self, "_normal_tts", None) is None:
                self._normal_tts = primary
            if hasattr(primary, "close"):
                primary.close()
            if isinstance(self.tts, BilingualTTS):
                self.tts.primary = candidate
            else:
                self.tts = candidate
            self.approvals.tts = self.tts
        return status

    def restore_normal_voice(self) -> bool:
        from app.voice.tts import BilingualTTS
        original = getattr(self, "_normal_tts", None)
        if original is None:
            return False
        if self._task_lock.locked():
            raise RuntimeError("Finish the current voice turn before switching voices.")
        with self._lifecycle_lock:
            primary = self.tts.primary if isinstance(self.tts, BilingualTTS) else self.tts
            primary.close()
            if isinstance(self.tts, BilingualTTS):
                self.tts.primary = original
            else:
                self.tts = original
            self.approvals.tts = self.tts
            self._normal_tts = None
        return True

    def set_state(self, state: VoiceState) -> None:
        self.state = state
        for callback in list(self._state_callbacks):
            try:
                callback(state)
            except Exception:
                # A detached GUI panel must not take the microphone process
                # down. The state remains authoritative even if one observer
                # has disappeared.
                log_swallowed(_log, "voice state callback")
                continue
        self._log("state", state=state.value)

    def status(self) -> dict:
        now = time.monotonic()
        reliability = self.config.get("reliability", {})
        return {
            "version": int(self.config.get("version", 2)),
            "enabled": bool(self._runner_thread and self._runner_thread.is_alive()),
            "mode": self.mode,
            "state": self.state.value,
            "muted": self.muted,
            "push_to_talk_key": self.hotkey.combination,
            "stt_provider": self.stt.name,
            "tts_provider": self.tts.name,
            "reference_voice_active": getattr(getattr(self.tts, "primary", self.tts), "name", "") == "xtts",
            "session_id": self.session.session_id,
            "task_running": self.runtime.agent.is_running or bool(self._task_thread and self._task_thread.is_alive()),
            "approval_pending": self.approvals.pending is not None,
            "privacy_blocked": self._privacy_blocked(),
            "supervised": bool(reliability.get("supervised", True)),
            "desired_running": self._desired_running,
            "started_at": self._started_at,
            "uptime_seconds": round(now - self._started_monotonic, 3) if self._started_monotonic is not None else 0.0,
            "last_heartbeat_at": self._last_heartbeat_at,
            "heartbeat_age_seconds": round(now - self._last_heartbeat_monotonic, 3) if self._last_heartbeat_monotonic is not None else None,
            "restart_count": self._restart_count,
            "recovery_count": self._recovery_count,
            "consecutive_failures": self._consecutive_failures,
            "last_error": self._last_error,
            "input_available": (
                None if self._last_device_inventory is None
                else bool(self._last_device_inventory.get("microphones"))
            ),
            "last_capture": dict(getattr(self.recorder, "last_capture", {}) or {}),
            "last_recognition": dict(self._last_recognition),
            "last_heard": "" if self._privacy_blocked() else getattr(self, "_last_heard", ""),
            "last_decision": dict(getattr(self, "_last_decision", {})),
            "paused_for": list(getattr(self, "_paused_for", None) or []),
            "speaker_enrolled": self.voiceprints.enrolled(),
            "only_owner": self.floor.only_owner,
            "enrolling": self._enrolling.is_set(),
            "capabilities": ["barge_in", "echo_rejection", "continuous_conversation",
                             "scoped_voice_approvals", "shared_context", "local_stt", "local_tts",
                             "watchdog_recovery", "device_reprobe", "daily_log_rollover"],
        }

    def levels(self) -> dict[str, float]:
        """Live 0..1 loudness in and out, for display. Cheap enough per frame."""
        meter = getattr(self.recorder, "meter", None)
        envelope = getattr(self.tts, "envelope", None)
        try:
            heard = float(meter.read()) if meter is not None else 0.0
            spoken = float(envelope.read()) if envelope is not None else 0.0
        except Exception:
            heard = spoken = 0.0
        return {"input": heard, "output": spoken}

    def _privacy_blocked(self) -> bool:
        return bool(getattr(getattr(self.runtime, "authority", None), "privacy_mode", False))

    def process_transcript(self, transcript: str) -> VoiceResponse:
        transcript = " ".join(transcript.strip().split())
        if not transcript:
            return VoiceResponse("No speech was recognized.", "I didn't catch that.")
        immediate = self._immediate_command(transcript)
        if immediate:
            return immediate
        return self._execute(transcript)

    def submit_transcript(self, transcript: str) -> VoiceResponse | None:
        transcript = " ".join(transcript.strip().split())
        if not transcript:
            response = VoiceResponse("No speech was recognized.", "I didn't catch that.")
            self._emit(response)
            return response
        get_output().emit(f"You: {transcript}", source="voice_transcript")
        immediate = self._immediate_command(transcript)
        if immediate:
            self._emit(immediate)
            return immediate
        if self._task_thread and self._task_thread.is_alive():
            response = VoiceResponse("A task is already running.", "I'm still working. Say cancel task if you want me to stop.")
            self._emit(response)
            return response

        def worker() -> None:
            with self._task_lock:
                response = self._execute(transcript)
            self._emit(response)

        self._task_thread = concurrency.thread(target=worker, name="ai-voice-task", daemon=True, context=concurrency.FRESH)
        self._task_thread.start()
        return None

    def _immediate_command(self, transcript: str) -> VoiceResponse | None:
        if self.approvals.pending is not None:
            self.session.record("user", transcript, kind="voice_approval")
            decision = self.approvals.answer(transcript)
            if decision is True:
                return VoiceResponse("Voice approval accepted for the pending action.", "Approved. Continuing.")
            if decision is False:
                return VoiceResponse("Voice approval denied for the pending action.", "Denied. The action was cancelled.")
            return VoiceResponse("Approval phrase was not explicit enough.", "Please say approve, yes continue, or deny.")

        normalized = transcript.lower().strip(" .!?")
        remember_match = re.fullmatch(r"remember(?: that)? (.+)", transcript.strip(), re.IGNORECASE)
        if remember_match:
            from app.safety.sensitive import NOT_KEPT, too_secret_to_keep

            fact = remember_match.group(1).strip().rstrip(".")
            if secret := too_secret_to_keep(fact):
                self.session.record("user", "remember …", kind="voice_memory")
                return VoiceResponse(NOT_KEPT.format(what=secret), f"I didn't save that. {secret} doesn't belong in my memory.")
            memory_id = self.runtime.memory.store_memory("semantic", fact, 0.9, "voice_user")
            self.session.record("user", transcript, kind="voice_memory")
            self.session.record("assistant", "Remembered.", memory_id=memory_id)
            return VoiceResponse(f"Remembered as semantic memory {memory_id}: {fact}", "Okay. I'll remember that.")
        if normalized in {"stop", "stop talking", "stop speaking", "be quiet", "pause speaking"}:
            if not self.tts.is_speaking:
                return VoiceResponse("There is no speech playing.", "")
            self.tts.stop()
            return VoiceResponse("Speech is stopping." if self.tts.is_speaking else "Speech stopped.", "")
        if normalized in {"cancel", "cancel task", "cancel current task", "never mind", "nevermind"}:
            self.tts.stop()
            self.approvals.cancel()
            cancelled = self.runtime.agent.cancel_current()
            self._log("cancellation", task_was_running=cancelled)
            return VoiceResponse("Cancellation requested." if cancelled else "No agent task was running.", "Cancelling." if cancelled else "There is no active task.")
        if normalized in {"mute", "mute voice"}:
            self.muted = True
            self.tts.stop()
            return VoiceResponse("Voice output muted.", "")
        if normalized in {"unmute", "unmute voice"}:
            self.muted = False
            return VoiceResponse("Voice output unmuted.", "Voice output is on.")
        if normalized in {"status", "show status", "voice status"}:
            status = self.status()
            return VoiceResponse(json.dumps(status, indent=2), f"Voice is {status['state']}. The assistant is {'working' if status['task_running'] else 'ready'}.")
        if normalized in {"volume up", "speak louder"} and isinstance(self.tts, WindowsSapiTTS):
            self.tts.volume = min(1.0, self.tts.volume + 0.1)
            return VoiceResponse(f"Voice volume is {self.tts.volume:.1f}.", "Volume increased.")
        if normalized in {"volume down", "speak quieter"} and isinstance(self.tts, WindowsSapiTTS):
            self.tts.volume = max(0.0, self.tts.volume - 0.1)
            return VoiceResponse(f"Voice volume is {self.tts.volume:.1f}.", "Volume decreased.")
        return None

    def _execute(self, transcript: str) -> VoiceResponse:
        self.activate()
        self._log_transcription(transcript)
        self.set_state(VoiceState.THINKING)
        self._log("agent_started", transcription_to_agent_ms=0)
        from app.voice.expression import RECENT

        RECENT.note(transcript)  # his mood sets the pace of the spoken answer
        acknowledged = self._acknowledge_later(transcript)
        started = time.perf_counter()
        try:
            return self._run_request(transcript, started)
        finally:
            acknowledged.cancel()
            if getattr(acknowledged, "spoken", False):
                # Let "Let me check." finish rather than cutting it off with the answer.
                deadline = time.monotonic() + 2.5
                while self.tts.is_speaking and time.monotonic() < deadline:
                    time.sleep(0.03)

    def _acknowledge_later(self, transcript: str) -> threading.Timer:
        """A short "Let me check." if the answer is slow; nothing for quick talk or a fast answer.

        Every request used to begin with "Working on it.", even "how's it going", which then waited for an answer
        that took two seconds anyway: the most machine-like line it said.
        """
        delay = float(self.config.get("progress_speech", {}).get("after_seconds", 1.6))
        timer = concurrency.timer(delay, lambda: None, context=concurrency.FRESH)
        enabled = self.config.get("progress_speech", {}).get("enabled", True) and not self.muted
        if enabled:
            from app.reply_speed import REFLEX, pace

            # Quick talk needs no "let me check"; a quick lookup or action still waits on the web or an app.
            if pace(transcript) != REFLEX or self.acknowledger.kind(transcript) != "think":
                line = self.acknowledger.pick(transcript)

                def say() -> None:
                    timer.spoken = True
                    self.tts.speak(line)

                timer = concurrency.timer(delay, say, context=concurrency.FRESH)
        timer.daemon = True
        timer.start()
        return timer

    def _run_request(self, transcript: str, started: float) -> VoiceResponse:
        try:
            assistant = getattr(self.runtime, "assistant", None)
            if assistant is not None:
                self.set_state(VoiceState.ACTING)
                asked_at = time.time()
                reply = assistant.handle(transcript, source="voice")
                self.set_state(VoiceState.VERIFYING if reply.task_id else VoiceState.THINKING)
                metadata = {"intent": reply.intent.intent.value, "agent_duration_ms": int((time.perf_counter() - started) * 1000)}
                spoken = reply.spoken_response
                if reply.outcome is not None:
                    formatted = SpokenResponseFormatter.format(reply.outcome, transcript)
                    spoken = _held_speech(formatted.spoken_response, transcript, asked_at)
                    metadata.update(formatted.metadata)
                response = VoiceResponse(reply.display_response, spoken, reply.task_id, reply.complete, metadata)
                self.set_state(VoiceState.COMPLETED if reply.complete is not False else VoiceState.ERROR)
                self._log("agent_finished", task_id=reply.task_id, complete=reply.complete, duration_ms=response.metadata["agent_duration_ms"])
                return response
            if self._is_conversation(transcript):
                answer = self.runtime.conversation.reply(transcript)
                response = VoiceResponse(answer, SpokenResponseFormatter.compact_text(answer), complete=True)
                self.session.record("assistant", answer, spoken=response.spoken_response, kind="voice_conversation")
                self.set_state(VoiceState.COMPLETED)
                return response
            self.set_state(VoiceState.ACTING)
            goal = self.session.contextual_goal(transcript)
            outcome = self.runtime.manager.route(goal)
            response = SpokenResponseFormatter.format(outcome, transcript)
            response.metadata["agent_duration_ms"] = int((time.perf_counter() - started) * 1000)
            self.session.record("assistant", response.display_response, task_id=response.task_id, spoken=response.spoken_response)
            self.set_state(VoiceState.COMPLETED if outcome.complete else VoiceState.ERROR)
            self._log("agent_finished", task_id=outcome.task_id, complete=outcome.complete, duration_ms=response.metadata["agent_duration_ms"])
            return response
        except Exception as exc:
            self.set_state(VoiceState.ERROR)
            self._log("error", error_type=type(exc).__name__)
            failures = getattr(self.runtime, "failures", None)
            if failures is not None and not getattr(exc, "hayat_failure_id", None):
                failures.from_exception(exc, stage="voice_turn")
            from app.cli import describe_turn_failure

            return VoiceResponse(describe_turn_failure(exc), "The voice request could not complete.", complete=False)

    @staticmethod
    def _is_conversation(transcript: str) -> bool:
        lowered = transcript.lower().strip()
        if any(phrase in lowered for phrase in ("on my screen", "in the browser", "in this project", "the failures", "this error", "believe that", "evidence supports that", "sources support that", "which source", "last verified")):
            return False
        return lowered.startswith(("what were we", "what did we", "do you remember", "who are", "how are", "why do you"))

    def _tutor(self):
        return getattr(getattr(self.runtime, "learning", None), "language", None)

    def _arabic_hearing(self) -> str | None:
        """Whether this utterance needs the Arabic-capable model, and in which mode.

        The default English model (base.en) cannot hear Arabic at all. Arabic
        mode listens with language detection, so "English please" still works;
        a speaking exercise in a lesson listens for Arabic only.
        """
        session = getattr(self.runtime, "session", None)
        pending = getattr(session, "pending_learning", None) or {}
        tutor = self._tutor()
        if pending.get("type") == "language" and tutor is not None:
            exercise = tutor.current(pending.get("course", "arabic")) or {}
            if exercise.get("skill") == "speaking":
                return "ar"
        if getattr(session, "reply_language", "en") != "en":
            return "auto"
        # Hear other languages too: someone speaking Urdu is transcribed in
        # Urdu (and explained in English) instead of turned into English noise.
        if bool(self.config.get("stt", {}).get("detect_other_languages", True)):
            return "auto"
        return None

    def transcribe(self, audio) -> Transcription:
        self.set_state(VoiceState.TRANSCRIBING)
        hearing = self._arabic_hearing()
        listener = getattr(self._tutor(), "listener", None)
        multilingual = hearing and listener is not None and getattr(listener, "ready", lambda: False)()
        result = None
        session = getattr(self.runtime, "session", None)
        if (multilingual and hearing == "auto" and getattr(session, "reply_language", "en") == "en"
                and not (getattr(session, "pending_learning", None) or {}).get("type") == "language"):
            # English first with the fast model (0.34 s a sentence); the multilingual one (1.8 s) only when that
            # model was unsure. Measured 2026-11-12: English speech 0.73-0.93 confidence, Hindi and Hinglish
            # 0.35-0.49 (turned into "Bye Kalka Planka Hey" or the prompt read back), so 0.6 tells them apart.
            english = self.stt.transcribe(audio, self.cancellation.shutdown)
            confidence = self._recognition_confidence(english)
            sure = float(self.config.get("stt", {}).get("english_confidence", 0.6))
            if english.text.strip() and confidence is not None and confidence >= sure:
                multilingual = False
                result = english
        if multilingual:
            stt_config = self.config.get("stt", {})
            result = listener.transcribe(audio, self.cancellation.shutdown, language=None if hearing == "auto" else "ar",
                                         hotwords=str(stt_config.get("hotwords", "")) if hearing == "auto" else "",
                                         prompt=str(stt_config.get("initial_prompt", "")) if hearing == "auto" else "")
        elif result is None:
            result = self.stt.transcribe(audio, self.cancellation.shutdown)
        self._last_recognition = {"duration_ms": result.duration_ms, "language": result.language,
                                  "confidence": self._recognition_confidence(result),
                                  "text_length": len(result.text), "checked_at": datetime.now(UTC).isoformat()}
        self._log("stt", **self._last_recognition)
        # getattr: a manager assembled without __init__ (tests, the tutor's listener) has no failure record yet.
        capture_failure = getattr(self, "_capture_failure", None)
        if capture_failure is not None and len(audio.samples) and result.text.strip():
            failures = getattr(self.runtime, "failures", None)
            if failures is not None:
                failures.record_recovery(capture_failure, verified=True,
                                         evidence="The listener captured audio and returned a transcript.")
            self._capture_failure = None
        return result

    @staticmethod
    def _recognition_confidence(result) -> float | None:
        """Normal STT uses confidence; the optional tutor listener uses probability."""
        value = getattr(result, "confidence", None)
        if value is None:
            value = getattr(result, "probability", None)
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        return number if math.isfinite(number) and 0 <= number <= 1 else 0.0

    def configure_listening(self, *, silence_seconds: float, energy_threshold: float) -> dict:
        """Tune the running detector and next capture without restarting voice."""
        pause, threshold = float(silence_seconds), float(energy_threshold)
        if not math.isfinite(pause) or not 0.3 <= pause <= 2.5:
            raise ValueError("End-of-turn pause must be between 0.3 and 2.5 seconds.")
        if not math.isfinite(threshold) or not 0.001 <= threshold <= 0.05:
            raise ValueError("Speech threshold must be between 0.001 and 0.05.")
        self.config.setdefault("vad", {}).update(silence_seconds=pause, energy_threshold=threshold)
        self.vad.set_threshold(threshold)
        detector = getattr(self.recorder, "vad", None)
        if detector is not None and detector is not self.vad:
            detector.set_threshold(threshold)
        return {"silence_seconds": pause, "energy_threshold": threshold}

    def runtime_has_window(self) -> bool:
        """Whether a desktop window is showing this session's output."""
        return getattr(self.runtime, "gui", None) is not None

    def run_forever(self) -> None:
        with self._lifecycle_lock:
            # Direct CLI use calls run_forever without start_background.
            # A background runner that lost a race with stop(), however, must
            # not clear shutdown and resurrect itself.
            if not self._desired_running:
                if threading.current_thread() is self._runner_thread:
                    return
                self._desired_running = True
            self.cancellation.shutdown.clear()
            if self._started_monotonic is None:
                self._started_monotonic = time.monotonic()
                self._started_at = datetime.now(UTC).isoformat()
        if not self._probe_devices():
            with self._lifecycle_lock:
                self._desired_running = False
                self.cancellation.shutdown.set()
            self.set_state(VoiceState.ERROR)
            self._notify_voice_issue(self._last_error or "Microphone input is unavailable.", force=True)
            return
        self.activate()
        # "Press Ctrl+C to exit" is true of the console and meaningless in the
        # desktop window, which has no Ctrl+C -- and the window shows this
        # line too, because both read the same output coordinator.
        ready = f"Voice ready. Mode: {self.mode}. Push-to-talk: {self.hotkey.combination}."
        if not self.runtime_has_window():
            ready += " Press Ctrl+C to exit."
        get_output().emit(ready, source="voice")
        try:
            while not self.cancellation.shutdown.is_set():
                self._heartbeat()
                if self._enrolling.is_set():
                    self.cancellation.shutdown.wait(0.1)
                    continue
                if self._privacy_blocked():
                    self.set_state(VoiceState.STOPPED)
                    self.cancellation.shutdown.wait(0.2)
                    continue
                # Cleared each time round, so a mode change that arrived
                # during the last cycle ends that cycle and nothing more.
                try:
                    mode = self.mode
                    # Always-on listening steps aside while another app has the microphone (a call, a recording,
                    # game chat) and comes back when it is free (app/voice/mic_sharing.py).
                    if mode != "push_to_talk" and self._yield_microphone():
                        continue
                    with self._capture_lock:
                        if self._enrolling.is_set():
                            continue
                        self.mode_changed.clear()
                        if mode == "wake_word":
                            self._wake_cycle()
                        elif mode == "continuous":
                            self._continuous_cycle()
                        else:
                            self._push_to_talk_cycle()
                    if self._consecutive_failures:
                        self._recovery_count += 1
                        self._log("listener_recovered", failures=self._consecutive_failures)
                    self._consecutive_failures = 0
                    self._last_error = None
                    self._maybe_probe_devices()
                except Exception as exc:
                    if self.cancellation.shutdown.is_set():
                        break
                    self._consecutive_failures += 1
                    failures = getattr(self.runtime, "failures", None)
                    if failures is not None and getattr(self, "_capture_failure", None) is None:
                        self._capture_failure = failures.from_exception(exc, stage="voice_capture", service="microphone")
                    self._last_error = f"{type(exc).__name__}: {exc}"
                    self.set_state(VoiceState.ERROR)
                    self._log("listener_error", error=self._last_error,
                              consecutive_failures=self._consecutive_failures)
                    self._notify_voice_issue(self._last_error)
                    self._probe_devices()
                    reliability = self.config.get("reliability", {})
                    initial = max(0.01, float(reliability.get("initial_backoff_seconds", 0.25)))
                    maximum = max(initial, float(reliability.get("maximum_backoff_seconds", 30.0)))
                    backoff = min(maximum, initial * (2 ** min(self._consecutive_failures - 1, 10)))
                    self.cancellation.shutdown.wait(backoff)
        except KeyboardInterrupt:
            self._desired_running = False
            self.cancellation.shutdown.set()
        finally:
            self.set_state(VoiceState.STOPPED)

    def _heartbeat(self) -> None:
        self._last_heartbeat_monotonic = time.monotonic()
        self._last_heartbeat_at = datetime.now(UTC).isoformat()

    def _maybe_probe_devices(self) -> None:
        interval = max(5.0, float(self.config.get("reliability", {}).get("device_reprobe_seconds", 300.0)))
        if time.monotonic() - self._last_device_probe_monotonic >= interval:
            self._probe_devices()

    def _probe_devices(self) -> bool:
        """Refresh default/selected audio devices without changing policy."""
        try:
            available = self.devices.list_devices()
            self._last_device_inventory = available
            if not available.get("microphones"):
                self._last_error = (
                    "No Windows recording device is available (default input is -1). "
                    "The microphone/audio controller must be enabled or repaired."
                )
                self._last_device_probe_monotonic = time.monotonic()
                self._log("device_probe", microphones=0,
                          speakers=len(available.get("speakers", [])), success=False,
                          error=self._last_error)
                return False
            requested_input = self.config.get("microphone", {}).get("device", "auto")
            self.recorder.device = self.devices.resolve(requested_input, "input")
            if hasattr(self.tts, "output_device"):
                requested_output = self.config.get("tts", {}).get("output_device", "auto")
                self.tts.output_device = self.devices.resolve(requested_output, "output")
            self._last_device_probe_monotonic = time.monotonic()
            self._log("device_probe", microphones=len(available.get("microphones", [])),
                      speakers=len(available.get("speakers", [])), success=True)
            return True
        except Exception as exc:
            self._last_device_inventory = None
            self._last_device_probe_monotonic = time.monotonic()
            self._log("device_probe", success=False, error=f"{type(exc).__name__}: {exc}")
            return False

    def _push_to_talk_cycle(self) -> None:
        self.set_state(VoiceState.READY)
        # While push-to-talk is on, the combination belongs to HAYAT: it must
        # not also open popups in the application that has focus.
        claim = getattr(self.hotkey, "claim_keys", None)
        if claim is not None:
            claim(True)
        # Ends on the hotkey, on shutdown, or on someone switching modes.
        if not self.hotkey.wait_for_press(AnyEvent(self.cancellation.shutdown, self.mode_changed)):
            return
        if self.mode_changed.is_set():
            return  # not a key press; go round and pick up the new mode
        self._log("push_to_talk_pressed", hotkey=self.hotkey.combination)
        self.tts.stop()
        self.set_state(VoiceState.LISTENING)
        cancel = AnyEvent(self.cancellation.shutdown, self.mode_changed)
        audio = self.recorder.record_while(self.hotkey.pressed, cancel)
        self.hotkey.wait_for_release(cancel)
        if cancel.is_set():
            return
        if not len(audio.samples):
            self.set_state(VoiceState.READY)
            self._notify_voice_issue("Push-to-talk was detected, but the microphone returned no audio.", force=True)
            return
        result = self.transcribe(audio)
        if cancel.is_set():
            return
        if result.text:
            self._heard_decision(result.text, "Push-to-talk", "unknown", True)
            self.submit_transcript(result.text)
        else:
            self.set_state(VoiceState.READY)
            self._notify_voice_issue(
                "Audio was captured, but no words were recognized. Hold the hotkey, speak, then release it.",
                force=True,
            )

    #: Things said to stop a conversation rather than to be acted on. Checked
    #: before the transcript reaches the assistant, because "stop" arriving as
    #: a task is how a stop request becomes another thing to interrupt.
    _STOP_PHRASES = frozenset({
        "stop", "stop listening", "stop it", "that's enough", "thats enough",
        "shut up", "be quiet", "quiet", "enough", "cancel", "never mind",
        "nevermind", "hayat stop", "stop hayat", "pause", "sleep",
    })

    def _continuous_cycle(self) -> None:
        """Hands-free back-and-forth: listen, answer, listen again.

        No hotkey and no wake phrase -- Mohsin talks, HAYAT answers, and the
        turn ends when he stops speaking. Voice activity detection decides
        where an utterance ends, which is why silence_seconds matters more
        here than anywhere else: too short and it cuts him off mid-sentence,
        too long and every reply feels late.

        Two things make an always-listening mode safe to offer. It stops on a
        spoken word, so ending it does not require finding the keyboard. And
        HAYAT stops speaking the moment the microphone hears speech again, so
        he can interrupt an answer he has already heard enough of rather than
        waiting politely for it to finish.
        """
        self.set_state(VoiceState.LISTENING)
        vad = self.config.get("vad", {})
        audio = self.recorder.record_until_silence(
            AnyEvent(self.cancellation.shutdown, self.mode_changed),
            float(vad.get("speech_start_timeout", 5)),
            float(vad.get("silence_seconds", 0.8)),
        )
        if self.mode_changed.is_set() or self.cancellation.shutdown.is_set():
            return
        if not len(audio.samples):
            capture = getattr(self.recorder, "last_capture", {}) or {}
            observed_peak = float(capture.get("observed_peak", 0.0) or 0.0)
            if observed_peak >= max(0.001, float(vad.get("energy_threshold", 0.0035)) * 0.5):
                self._notify_voice_issue(
                    "The microphone heard a quiet signal but did not detect speech. Move closer or lower the VAD threshold.",
                )
            return

        # A sound with no voice in it (a cough, a door, key clicks) neither interrupts HAYAT nor becomes a turn.
        if not self._has_voice(audio):
            self._heard_decision("", "A sound with no voice in it was ignored.", "unknown", False)
            self.set_state(VoiceState.SPEAKING if self.tts.is_speaking else VoiceState.READY)
            return

        # Speech while HAYAT is talking is an interruption, not an overlap.
        # Remember that it may also be the speaker feeding back into the mic;
        # the transcript is checked below before it can become a new task.
        was_speaking = self.tts.is_speaking
        if was_speaking:
            self.tts.stop()

        result = self.transcribe(audio)
        if self.mode_changed.is_set() or self.cancellation.shutdown.is_set():
            return
        text = (result.text or "").strip()
        if not text:
            self._notify_voice_issue(
                "Speech audio was captured, but transcription returned no words. Please repeat the sentence.",
            )
            return
        confidence = self._recognition_confidence(result)
        if self._probably_noise(text, confidence):
            # Whisper turns background noise into stock phrases ("Thank you.",
            # "you"). In hands-free mode those used to become turns.
            self._log("noise_rejected", text_length=len(text), confidence=confidence)
            self._heard_decision(text, "Unclear speech or background noise; please repeat or use push-to-talk.", "unknown", False)
            self.set_state(VoiceState.READY)
            return

        if was_speaking and not self._is_stop_phrase(text) and self._looks_like_speaker_echo(text):
            self._log("echo_rejected", text_length=len(text))
            self._heard_decision(text, "HAYAT's own playback was ignored.", "hayat", False)
            self.set_state(VoiceState.READY)
            return

        if self._is_stop_phrase(text):
            self._speak("Stopping.")
            self.set_mode("push")
            get_output().emit(
                "Continuous listening off. Push-to-talk is back on.", source="voice",
            )
            return

        # For HAYAT, or people talking near it? (app/voice/addressee.py)
        who, heard_print = self._who_spoke(audio)
        named = self.wakeword.extract_command(text) is not None
        if named:
            # A name the recogniser may have written itself does not count as being called.
            verdict = self.wake_guard.judge(audio, result, self.wakeword)
            if not verdict.accept:
                numbers = {key: value for key, value in verdict.evidence.items() if key != "plain"}
                self._log("wake_rejected", reason=verdict.reason, **numbers)
                self._heard_decision(text, f"Not taken as a call: {verdict.reason}.", who, False)
                self.set_state(VoiceState.READY)
                return
        decision = self.floor.decide(text, who, named=named, hands_free=True)
        self._heard_decision(text, decision.reason, who, decision.answer)
        if not decision.answer:
            self._log("not_for_me", reason=decision.reason, who=who, words=len(text.split()))
            self.set_state(VoiceState.READY)
            return
        if named and heard_print is not None:
            self.floor.focus = heard_print  # whoever called is the one to follow
        command = self.wakeword.extract_command(text) if named else text
        if named and not command:
            self._speak(self._summon_reply())
        else:
            self.submit_transcript(self._finish_turn(command))

    def _heard_decision(self, text: str, reason: str, who: str, accepted: bool) -> None:
        """A visible explanation for a heard turn, including deliberately ignored speech."""
        self._last_heard = str(text)[:240]
        self._last_decision = {"reason": reason, "speaker": who, "accepted": accepted,
                               "at": datetime.now(UTC).isoformat()}

    def _who_spoke(self, audio) -> tuple[str, Any]:
        """("owner" | "other" | "hayat" | "unknown", this recording's voiceprint)."""
        from app.voice import speakers

        if not bool(self.config.get("speaker_awareness", True)) or not speakers.available():
            return "unknown", None
        try:
            reading, heard = self.voiceprints.read(getattr(audio, "samples", []), int(getattr(audio, "sample_rate",
                                                                                               16000)),
                                                   focus=None if self.floor.only_owner else self.floor.focus)
        except Exception:
            log_swallowed(_log, "reading who is speaking")
            return "unknown", None
        return reading.who, heard

    def _finish_turn(self, text: str) -> str:
        """He trailed off ("so I was thinking about the, um"): listen a little longer for the rest of the thought.

        A pause of silence_seconds ends a recording, and a person thinking mid-sentence pauses that long; the answer
        then came to half a question. At most two more listens, each ending as soon as he stops again.
        """
        from app.voice.expression import join_turn, sounds_unfinished

        vad = self.config.get("vad", {})
        for _ in range(2):
            if self.mode_changed.is_set() or self.cancellation.shutdown.is_set():
                return ""
            if not sounds_unfinished(text):
                break
            self._log("turn_held", words=len(text.split()))
            more = self.recorder.record_until_silence(AnyEvent(self.cancellation.shutdown, self.mode_changed),
                                                      float(vad.get("continue_timeout", 2.5)),
                                                      float(vad.get("silence_seconds", 0.8)))
            if not len(more.samples):
                break
            rest = (self.transcribe(more).text or "").strip()
            if not rest:
                break
            text = join_turn(text, rest)
        return "" if self.mode_changed.is_set() or self.cancellation.shutdown.is_set() else text

    #: What Whisper typically "hears" in a room with no one speaking.
    _NOISE_PHRASES = frozenset({
        "you", "thank you", "thanks for watching", "thank you for watching", "bye", "bye bye",
        "so", "uh", "um", "hmm", "mm", "oh", "the", "i", "a",
        "subtitles by the amara org community", "please subscribe", "music",
    })
    # Not "yes", "yeah" or "okay": those answer approval questions by voice.

    def _probably_noise(self, text: str, confidence: float | None) -> bool:
        """A hands-free transcript that is more likely the room than Mohsin."""
        # Keep letters from every supported language. ASCII-only filtering
        # wrongly classified Hindi, Chinese and Cyrillic speech as empty noise.
        cleaned = "".join(char if char.isalnum() or char.isspace() else " " for char in text.casefold())
        cleaned = " ".join(cleaned.split())
        if not cleaned:
            return True
        floor = float(self.config.get("vad", {}).get("minimum_confidence", 0.3))
        if confidence is not None and (not math.isfinite(confidence) or confidence < floor):
            return True
        return cleaned in self._NOISE_PHRASES and (confidence is None or confidence < 0.75)

    def _is_stop_phrase(self, text: str) -> bool:
        """Whether this was said to end the conversation.

        Normalised first, so "hayat, stop." and "bro stop" are recognised the
        same as "stop" -- the address and punctuation should not be the
        difference between stopping and starting a task called "stop".
        """
        from app.intent.normalize import normalize

        cleaned = normalize(text).text.lower().strip(" .!?,")
        return cleaned in self._STOP_PHRASES or text.lower().strip(" .!?,") in self._STOP_PHRASES

    def _looks_like_speaker_echo(self, transcript: str) -> bool:
        """Reject HAYAT hearing its own most recent spoken answer."""
        if not self._last_spoken_text:
            return False
        words = lambda value: {item for item in re.findall(r"[^\W_]+", value.casefold()) if len(item) > 2}
        heard, spoken = words(transcript), words(self._last_spoken_text)
        if not heard or not spoken:
            return False
        similarity = len(heard & spoken) / max(1, len(heard))
        threshold = float(self.config.get("interruption", {}).get("echo_rejection_similarity", 0.60))
        return similarity >= threshold

    def _wake_cycle(self) -> None:
        self.set_state(VoiceState.LISTENING)
        vad = self.config.get("vad", {})
        if self.wake_gate is not None:
            ready, reason = self.wake_gate.ready()
            if ready:
                self._gated_wake_cycle(vad)
                return
            if self._wake_gate_note != reason:
                # Said once, not every cycle: the phrase mode carries on.
                self._wake_gate_note = reason
                self._log("wake_engine_unavailable", reason=reason)
                get_output().emit(f"Low-power wake word unavailable ({reason}); listening for the wake phrase instead.",
                                  source="voice")
        audio = self.recorder.record_until_silence(AnyEvent(self.cancellation.shutdown, self.mode_changed), float(vad.get("speech_start_timeout", 5)), float(vad.get("silence_seconds", 0.8)))
        if self.mode_changed.is_set() or self.cancellation.shutdown.is_set():
            return
        if self._wake_armed and time.monotonic() > self._armed_until:
            self._wake_armed = False  # he called and then said nothing: back to waiting for the name
        if not len(audio.samples):
            return
        # A fan, a cough, a door or key clicks: no voice, so nothing to transcribe (the recogniser, told HAYAT's
        # names, wrote "HAYAT Jarvis HAYAT" over exactly these and woke itself; owner's log, 2026-11-14).
        if not self._has_voice(audio):
            self._heard_decision("", "A sound with no voice in it was ignored.", "unknown", False)
            return
        result = self.transcribe(audio)
        who, heard_print = self._who_spoke(audio)
        if self.mode_changed.is_set() or self.cancellation.shutdown.is_set():
            return
        text = (result.text or "").strip()
        own_echo = who == "hayat" or (self._spoke_recently() and self._looks_like_speaker_echo(text))
        if self._wake_armed:
            # "Hayat?" ... "Yes?" -- the request is taken from the voice that called. HAYAT's own "Yes?" coming
            # back through the microphone and anyone else in the room are ignored without using the turn up: on
            # 2026-11-14 its own echo was taken as "a different voice", and his real request was then dropped.
            if own_echo or who == "other" or not text or self._probably_noise(text, self._recognition_confidence(result)):
                self.floor.heard("hayat" if own_echo else who)
                self._log("not_for_me", reason="still waiting for his request after the wake call",
                          who="hayat" if own_echo else who)
                self._heard_decision(text, "Still listening for your request." if own_echo or not text else
                                     "Different speaker after the wake call; still listening for you.",
                                     "hayat" if own_echo else who, False)
                return
            self._wake_armed = False
            self.floor.heard(who)
            self._heard_decision(text, "Follow-up after wake call", who, True)
            # "Hayat?" ... "Yes?" ... "Hayat, what's the time?": the name again is not part of the request.
            again = self.wakeword.extract_command(text)
            self.submit_transcript(self._finish_turn(again if again else text))
            return
        command = self.wakeword.extract_command(text)
        if command is None:
            self._heard_decision(text, "Wake name not recognized. Say Hayat or Jarvis, then your request.", who, False)
            if text:
                self.floor.heard(who)  # people talking, not to HAYAT: it knows the room is not quiet
            return
        if own_echo:
            self._log("not_for_me", reason="my own voice", who="hayat")
            self._heard_decision(text, "HAYAT's own playback was ignored.", "hayat", False)
            return
        verdict = self.wake_guard.judge(audio, result, self.wakeword)
        if not verdict.accept:
            numbers = {key: value for key, value in verdict.evidence.items() if key != "plain"}
            self._log("wake_rejected", reason=verdict.reason, **numbers)
            self._heard_decision(text, f"Not taken as a call: {verdict.reason}.", who, False)
            return
        decision = self.floor.decide(text, who, named=True, hands_free=False)
        self._heard_decision(text, decision.reason, who, decision.answer)
        if not decision.answer:
            self._log("not_for_me", reason=decision.reason, who=who)
            return
        if heard_print is not None:
            self.floor.focus = heard_print
        if command:
            self.submit_transcript(self._finish_turn(command))
        else:
            self._answer_the_call()

    #: Seconds after "Yes?" in which the next thing he says is his request.
    ARMED_SECONDS = 12.0

    def _answer_the_call(self) -> None:
        """Called by name only: say "Yes?", and only then listen for the request (never to HAYAT's own "Yes?")."""
        self._say_and_wait(self._summon_reply())
        self._wake_armed = True
        self._armed_until = time.monotonic() + self.ARMED_SECONDS

    def _say_and_wait(self, text: str, limit: float = 8.0) -> None:
        """Say a short line and return when it has finished playing, so the next recording is not HAYAT itself."""
        self._speak(text)
        tts = getattr(self, "tts", None)
        if tts is None:
            return
        deadline = time.monotonic() + limit
        while tts.is_speaking and time.monotonic() < deadline and not self.cancellation.shutdown.is_set():
            time.sleep(0.03)
        time.sleep(0.12)  # the room's echo of the last word

    def _spoke_recently(self, seconds: float = 2.0) -> bool:
        return bool(self.tts.is_speaking) or time.monotonic() - getattr(self, "_spoke_at", 0.0) <= seconds

    def _has_voice(self, audio) -> bool:
        """Whether a recording has a human voice in it at all (Silero VAD); True when that cannot be measured."""
        if not bool(self.config.get("wake_word", {}).get("guard", {}).get("enabled", True)):
            return True
        try:
            from app.voice.wake_guard import speech_seconds

            spoken = speech_seconds(getattr(audio, "samples", []), int(getattr(audio, "sample_rate", 16000) or 16000))
        except Exception:
            log_swallowed(_log, "checking a recording for a voice")
            return True
        if spoken < self.wake_guard.min_speech:
            self._log("no_voice", speech_s=round(spoken, 2))
            return False
        return True

    def _hear_plainly(self, audio):
        """The recording heard again with no name hints, for a doubtful wake call."""
        plain = getattr(self.stt, "transcribe_plain", None)
        if callable(plain):
            return plain(audio, self.cancellation.shutdown)
        return self.stt.transcribe(audio, self.cancellation.shutdown)

    def _yield_microphone(self) -> bool:
        """True while another app is using the microphone: say so once, wait, and say when listening resumes."""
        if not bool(self.config.get("pause_when_mic_in_use", True)):
            return False
        try:
            from app.voice.mic_sharing import others_using_microphone

            others = others_using_microphone()
        except Exception:
            log_swallowed(_log, "checking whether another app is using the microphone")
            others = []
        paused_for = getattr(self, "_paused_for", None)
        if others:
            if paused_for != others:
                self._paused_for = others
                self._log("listening_paused", apps=others)
                get_output().emit(f"Paused listening while {', '.join(others)} uses the microphone. I'll listen again "
                                  "when it's done.", source="voice")
            self.set_state(VoiceState.IDLE)
            self.cancellation.shutdown.wait(2.0)
            return True
        if paused_for:
            self._paused_for = None
            self._log("listening_resumed")
            get_output().emit("Listening again.", source="voice")
        return False

    def _summon_reply(self) -> str:
        """Called by name only: answer like a person ("Yes, Mohsin?"), and say what happened if he was away."""
        try:
            from app import presence
            from app.away import last_seen, note

            reply = presence.summoned()
            session_id = getattr(getattr(self.runtime, "session", None), "session_id", "")
            away = note(self.runtime, last_seen(self.runtime.memory, session_id))
            return f"{reply} {away}" if away else reply
        except Exception:
            log_swallowed(_log, "building the reply to being called by name")
            return "Yes?"

    def _gated_wake_cycle(self, vad: dict) -> None:
        """Wait for the wake model, then record and transcribe one command."""
        cancel = AnyEvent(self.cancellation.shutdown, self.mode_changed)
        heard = self.recorder.listen_for(self.wake_gate.detector(), cancel,
                                         timeout=float(vad.get("wake_listen_seconds", 30.0)))
        if not heard or cancel.is_set():
            return
        self._log("wake_word_detected", engine="openwakeword", model=self.wake_gate.model)
        self._say_and_wait(self._summon_reply())
        audio = self.recorder.record_until_silence(cancel, float(vad.get("speech_start_timeout", 5)),
                                                   float(vad.get("silence_seconds", 0.8)))
        if not len(audio.samples) or cancel.is_set():
            return
        result = self.transcribe(audio)
        if result.text and not cancel.is_set():
            self._heard_decision(result.text, "Wake word detected", "unknown", True)
            self.submit_transcript(result.text)

    def start_background(self) -> bool:
        if self._privacy_blocked():
            self._resume_after_privacy = True
            self._last_error = "Privacy mode is blocking microphone access."
            return False
        if not self._probe_devices():
            with self._lifecycle_lock:
                self._desired_running = False
                self.cancellation.shutdown.set()
            self._notify_voice_issue(self._last_error or "Microphone input is unavailable.", force=True)
            return False
        started_listener = False
        if hasattr(self.stt, "reopen"):
            self.stt.reopen()
        with self._lifecycle_lock:
            self._desired_running = True
            self.cancellation.shutdown.clear()
            if not (self._runner_thread and self._runner_thread.is_alive()):
                self._runner_thread = concurrency.thread(target=self.run_forever, name="ai-voice-listener", daemon=True, context=concurrency.FRESH)
                self._runner_thread.start()
                started_listener = True
            if self.config.get("reliability", {}).get("supervised", True) and not (
                self._watchdog_thread and self._watchdog_thread.is_alive()
            ):
                self._watchdog_thread = concurrency.thread(
                    target=self._watchdog_loop, name="ai-voice-watchdog", daemon=True, context=concurrency.FRESH
                )
                self._watchdog_thread.start()
        if started_listener and self.config.get("warm_stt_on_start", True) and hasattr(self.stt, "warmup"):
            concurrency.thread(target=self._warm_stt, name="ai-stt-warmup", daemon=True, context=concurrency.FRESH).start()
        if started_listener and hasattr(self.speaking_voice(), "warmup"):
            def warm_voice() -> None:
                try:
                    self.speaking_voice().warmup()
                except Exception:
                    log_swallowed(_log, "loading the speaking voice ahead of the first reply")

            concurrency.thread(target=warm_voice, name="ai-tts-warmup", daemon=True, context=concurrency.FRESH).start()
        return bool(self._runner_thread and self._runner_thread.is_alive())

    def _watchdog_loop(self) -> None:
        interval = max(0.05, float(self.config.get("reliability", {}).get("watchdog_seconds", 5.0)))
        while self._desired_running and not self.cancellation.shutdown.wait(interval):
            runner = self._runner_thread
            if runner is not None and runner.is_alive():
                continue
            with self._lifecycle_lock:
                if not self._desired_running or self.cancellation.shutdown.is_set():
                    return
                self._restart_count += 1
                self._log("watchdog_restart", restart_count=self._restart_count)
                self._runner_thread = concurrency.thread(
                    target=self.run_forever, name="ai-voice-listener", daemon=True, context=concurrency.FRESH
                )
                self._runner_thread.start()

    def pause_for_privacy(self) -> None:
        """Stop microphone capture immediately and remember whether to resume."""
        self._resume_after_privacy = bool(self._runner_thread and self._runner_thread.is_alive())
        self.stop()

    def resume_after_privacy(self) -> None:
        resume = self._resume_after_privacy
        self._resume_after_privacy = False
        if resume:
            self.start_background()

    def _warm_stt(self) -> None:
        started = time.perf_counter()
        try:
            self.stt.warmup()
            self._log("stt_warmup", duration_ms=int((time.perf_counter() - started) * 1000))
        except Exception as exc:
            self._log("stt_warmup_error", error=f"{type(exc).__name__}: {exc}")

    def stop(self) -> None:
        with self._lifecycle_lock:
            self._desired_running = False
            self.cancellation.shutdown.set()
        self.approvals.cancel()
        self.runtime.agent.cancel_current()
        getattr(self.hotkey, "release", lambda: None)()   # Ctrl+Space goes back to the other applications
        self.tts.stop()
        if hasattr(self.stt, "close"):
            self.stt.close()
        if hasattr(self.tts, "close"):
            self.tts.close()
        if self._runner_thread and self._runner_thread.is_alive() and self._runner_thread is not threading.current_thread():
            self._runner_thread.join(timeout=1.5)
        if self._watchdog_thread and self._watchdog_thread.is_alive() and self._watchdog_thread is not threading.current_thread():
            self._watchdog_thread.join(timeout=1.5)
        if self._active:
            self.runtime.registry.approval_callback = self._previous_approval_callback
            self._active = False

    def activate(self) -> None:
        if self._approvals_enabled and not self._active:
            self._previous_approval_callback = self.runtime.registry.approval_callback
            self.runtime.registry.approval_callback = self.approvals.request
        self._active = True

    def set_mode(self, mode: str) -> None:
        normalized = {
            "push": "push_to_talk", "push_to_talk": "push_to_talk",
            "wake": "wake_word", "wake_word": "wake_word",
            # Hands-free back-and-forth. Kept switchable at runtime rather than
            # only in config, because the point of an always-listening mode is
            # that Mohsin turns it on for a conversation and off afterwards.
            "continuous": "continuous", "hands_free": "continuous", "talk": "continuous",
        }.get(mode.lower())
        if not normalized:
            raise ValueError("Voice mode must be push, wake, or continuous.")
        # getattr, because set_mode is reachable before __init__ has finished
        # assigning the field -- and a mode setter that raises on a
        # half-built manager is a worse failure than the one it was fixing.
        changed = normalized != getattr(self, "mode", None)
        self.mode = normalized
        if normalized != "push_to_talk" and hasattr(getattr(self, "hotkey", None), "claim_keys"):
            self.hotkey.claim_keys(False)
        if changed and getattr(self, "mode_changed", None) is not None:
            # Wake the listener. Without this the loop stays parked in
            # wait_for_press until the hotkey is pressed, so switching to
            # hands-free from the window or the CLI appeared to do nothing at
            # all -- the mode had changed and nothing was looking at it.
            self.mode_changed.set()
        preferences = getattr(self, "preferences", None)
        if changed and preferences is not None:
            preferences.save(mode=normalized)

    def speaking_voice(self):
        """The English speech engine (inside the bilingual wrapper when there is one)."""
        return getattr(self.tts, "primary", self.tts)

    def set_voice(self, name: str) -> str:
        """Speak with another downloaded voice from now on, remembered on this computer; returns its name."""
        self.speaking_voice().use_voice(name)
        if getattr(self, "preferences", None) is not None:
            self.preferences.save(voice=name)
        return name

    #: Read aloud to learn his voice: short, everyday, with varied sounds.
    ENROLL_PHRASES = ("The weather looks good for a walk this evening.",
                      "Can you remind me to call my family tomorrow morning?",
                      "I'd like a cup of tea and a quiet hour to read.")

    def enroll_voice(self, done: Callable[[str], None] | None = None) -> bool:
        """Learn his voice from three sentences he reads aloud (in the background); False if voice is not running."""
        with self._lifecycle_lock:
            if self._privacy_blocked() or self._enrolling.is_set() or not (self._runner_thread and self._runner_thread.is_alive()):
                return False
            self._enrolling.set()
            self.mode_changed.set()  # release the normal listener before enrollment captures

        def run() -> None:
            from app.voice.speakers import voiceprint

            prints = []
            try:
                with self._capture_lock:
                    self.tts.speak("Okay. I'll show you three short sentences. Read each one out loud after I say it.",
                                   wait=True)
                    for index, phrase in enumerate(self.ENROLL_PHRASES, 1):
                        if self.cancellation.shutdown.is_set() or self._privacy_blocked():
                            raise RuntimeError("Voice learning was stopped.")
                        get_output().emit(f"Voice learning {index}/3 -- please say: \"{phrase}\"", source="voice")
                        self.tts.speak(f"Number {index}. {phrase}", wait=True)
                        if self.cancellation.shutdown.wait(0.3):
                            raise RuntimeError("Voice learning was stopped.")
                        audio = self.recorder.record_until_silence(self.cancellation.shutdown, 8.0, 1.0)
                        if len(audio.samples):
                            prints.append(voiceprint(audio.samples, audio.sample_rate))
                    if self.cancellation.shutdown.is_set() or self._privacy_blocked():
                        raise RuntimeError("Voice learning was stopped.")
                    count = self.voiceprints.learn_owner(prints)
                    self.floor.focus = None
                message = (f"Got it, I know your voice now ({count} recordings). Say \"only listen to me\" if you want "
                           "me to ignore other voices.")
            except Exception as error:
                log_swallowed(_log, "learning the owner's voice")
                message = f"I couldn't learn your voice this time: {error} Try again somewhere quiet."
            try:
                get_output().emit(message, source="voice")
                if not self.cancellation.shutdown.is_set():
                    self._speak(message)
                if done is not None:
                    done(message)
            finally:
                self._enrolling.clear()

        concurrency.thread(target=run, name="ai-voice-enroll", daemon=True, context=concurrency.FRESH).start()
        return True

    def set_only_owner(self, value: bool) -> None:
        self.floor.only_owner = bool(value)
        if getattr(self, "preferences", None) is not None:
            self.preferences.save(only_owner=bool(value))

    def _apply_expression(self, style_key: str | None = None) -> None:
        engine = self.speaking_voice()
        try:
            if style_key is not None:
                engine.style = style_key
            engine.lexicon = self.pronunciations.lexicon()
        except AttributeError:
            log_swallowed(_log, "giving the speech engine its style and pronunciations")

    def set_style(self, key: str) -> str:
        """Warm, calm or energetic: how replies are said aloud (pace, pauses, breaths), remembered on this computer."""
        from app.voice.expression import STYLES

        if key not in STYLES:
            raise ValueError("The speaking styles are warm, calm and energetic.")
        self._apply_expression(key)
        if getattr(self, "preferences", None) is not None:
            self.preferences.save(style=key)
        return STYLES[key].label

    def teach_pronunciation(self, word: str, spoken: str) -> tuple[str, str]:
        taught = self.pronunciations.teach(word, spoken)
        self._apply_expression()
        return taught

    def set_wake_names(self, names: list[str]) -> str:
        """Change the names HAYAT answers to (kept on this computer); returns them in plain words."""
        cleaned = [" ".join(str(name).lower().split()) for name in names if str(name).strip()][:6]
        if not cleaned:
            raise ValueError("Give at least one name to listen for.")
        current = self.wakeword
        self.wakeword = WakeWordDetector(current.phrase, [], names=cleaned)
        if getattr(self, "preferences", None) is not None:
            self.preferences.save(wake_names=cleaned)
        return self.wakeword.describe()

    def set_input_device(self, requested: str | int | None) -> int | None:
        self.recorder.device = self.devices.resolve(requested, "input")
        return self.recorder.device

    def set_output_device(self, requested: str | int | None) -> int | None:
        if not hasattr(self.tts, "output_device"):
            raise RuntimeError("The configured TTS provider does not support output-device selection.")
        self.tts.output_device = self.devices.resolve(requested, "output")
        return self.tts.output_device

    def test_speaker(self, wait: bool = True) -> None:
        self.tts.speak("Voice system is working.", wait=wait)

    def probe_microphone(self, seconds: float = 0.75) -> dict:
        diagnostics = self.devices.diagnose_input()
        if not diagnostics["available"]:
            return diagnostics | {"captured": False}
        return diagnostics | self.recorder.probe(seconds)

    def _notify_voice_issue(self, message: str, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and message == self._last_notice_text and now - self._last_notice_monotonic < 60.0:
            return
        self._last_notice_text = message
        self._last_notice_monotonic = now
        get_output().emit(f"Voice: {message}", source="voice_error")
        self._log("voice_notice", message=message)

    def _emit(self, response: VoiceResponse) -> None:
        self.response_callback(response)
        self._speak(response.spoken_response)

    def _speak(self, text: str) -> None:
        if not self.muted and text:
            self._last_spoken_text = text
            self.set_state(VoiceState.SPEAKING)
            started = time.perf_counter()
            self._spoke_at = time.monotonic()
            self.tts.speak(text)
            floor = getattr(self, "floor", None)
            if floor is not None:
                floor.spoke()
            def monitor() -> None:
                while self.tts.is_speaking and not self.cancellation.shutdown.is_set():
                    time.sleep(0.02)
                self._spoke_at = time.monotonic()  # its echo can reach the microphone for a moment after this
                self._log("tts", duration_ms=int((time.perf_counter() - started) * 1000), stopped=self.cancellation.shutdown.is_set())
                if floor is not None:
                    floor.spoke()  # the reply ended now: a follow-up is timed from here
                self._learn_own_voice()
                if not self.cancellation.shutdown.is_set() and self.state is VoiceState.SPEAKING:
                    self.set_state(VoiceState.READY)
            concurrency.thread(target=monitor, name="ai-tts-timing", daemon=True, context=concurrency.FRESH).start()

    def _learn_own_voice(self) -> None:
        """Learn HAYAT's own voice from what it just played (at most once a minute), to know its echo."""
        played = getattr(self.speaking_voice(), "last_played", None)
        prints = getattr(self, "voiceprints", None)
        if played is None or prints is None or time.monotonic() - getattr(self, "_own_voice_learned_at", 0) < 60:
            return
        from app.voice import speakers

        if speakers.available():
            self._own_voice_learned_at = time.monotonic()
            prints.note_own_voice(*played)

    def announce(self, text: str) -> None:
        """Say news that arrived on its own (a finished search) at a pause, not over anyone.

        A finished research job used to be spoken the moment it finished: over the owner mid-sentence, over another
        reply, or into a conversation between two other people. It now waits until nobody has spoken for a few
        seconds, nothing is being answered and HAYAT is not talking; after 15 minutes it stays on screen only.
        """
        text = " ".join(str(text or "").split())
        if not text or self.muted:
            return
        self._announcements.append(text)
        if self._announcer is None or not self._announcer.is_alive():
            self._announcer = concurrency.thread(target=self._announce_when_quiet, name="ai-voice-announcer", daemon=True, context=concurrency.FRESH)
            self._announcer.start()

    #: Seconds of quiet before news is said, and how long it may wait.
    QUIET_BEFORE_NEWS = 4.0
    NEWS_PATIENCE = 900.0

    def _room_is_quiet(self) -> bool:
        busy_task = self._task_thread is not None and self._task_thread.is_alive()
        busy_voice = self.state in {VoiceState.TRANSCRIBING, VoiceState.THINKING, VoiceState.ACTING,
                                    VoiceState.SPEAKING}
        return (not busy_task and not busy_voice and not self.tts.is_speaking
                and self.floor.quiet_for() >= self.QUIET_BEFORE_NEWS)

    def _announce_when_quiet(self) -> None:
        while self._announcements and not self.cancellation.shutdown.is_set():
            waited = 0.0
            while not self._room_is_quiet():
                if self.cancellation.shutdown.wait(0.5):
                    return
                waited += 0.5
                if waited >= self.NEWS_PATIENCE:
                    self._announcements.clear()  # still on screen; too late to say out loud
                    return
            text = self._announcements.popleft()
            self._speak(text if re.match(r"(?i)(?:by the way|oh|also|quick update)\b", text) else f"By the way, {text}")
            while self.tts.is_speaking and not self.cancellation.shutdown.is_set():
                time.sleep(0.1)

    @staticmethod
    def _default_response(response: VoiceResponse) -> None:
        get_output().emit(f"AI: {response.display_response}", source="assistant")

    def _log_transcription(self, transcript: str) -> None:
        privacy = self.config.get("privacy", {})
        if privacy.get("log_transcriptions", False):
            self._log("transcription", transcription=transcript)
        else:
            digest = hashlib.sha256(transcript.encode("utf-8")).hexdigest()[:12]
            self._log("transcription", text_length=len(transcript), digest=digest, content_logged=False)

    def _log(self, event: str, **fields) -> None:
        try:
            with self._log_lock:
                # A process that stays alive across midnight gets a new daily
                # file. Explicit test/operator log paths remain untouched.
                if self.log_path == self._default_log_path:
                    current = PROJECT_ROOT / "data" / "logs" / f"voice-{datetime.now(UTC).date().isoformat()}.jsonl"
                    self.log_path = current
                    self._default_log_path = current
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                payload = {"timestamp": datetime.now(UTC).isoformat(), "session_id": self.session.session_id, "event": event, **fields}
                with self.log_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(payload, default=str) + "\n")
        except OSError:
            # Telemetry is valuable but must never become a single point of
            # failure for an unattended microphone service.
            return
