"""Shared voice controls and readable status for the desktop interface."""

VOICE_MODES = {
    "push_to_talk": "Push-to-talk",
    "continuous": "Hands-free",
    "wake_word": "Wake word",
}


def voice_summary(status: dict) -> str:
    mode = VOICE_MODES.get(status.get("mode"), "Voice")
    if status.get("privacy_blocked"):
        return f"Mic blocked by privacy · {mode}"
    if not status.get("enabled"):
        return f"Mic off · {mode}" + (f" · {status['last_error']}" if status.get("last_error") else "")
    if status.get("enrolling"):
        return "Learning your voice · read each sentence after the prompt"
    if status.get("paused_for"):
        return "Listening paused · microphone used by " + ", ".join(status["paused_for"])
    state = status.get("state", "ready")
    if state == "error":
        return "Voice error · " + str(status.get("last_error") or "Open Voice Studio for diagnostics")
    if state in {"transcribing", "thinking", "acting", "verifying", "speaking", "approval_required"}:
        return f"{mode} · " + {"transcribing": "Recognizing speech", "thinking": "Preparing reply", "acting": "Using tools",
                              "verifying": "Checking result", "speaking": "Speaking", "approval_required": "Waiting for approval"}[state]
    if status.get("task_running"):
        return f"{mode} · Reply in progress; microphone can still hear you"
    if status.get("mode") == "push_to_talk":
        if state == "listening":
            return "Recording · release Ctrl+Space to send"
        return "Push-to-talk · Hold Ctrl+Space"
    decision = status.get("last_decision") or {}
    if decision and not decision.get("accepted"):
        reason = (("Voice did not match the saved speaker. Use Learn my voice in Voice Studio."
                   if status.get("only_owner") else
                   "Voice did not match the saved speaker. Call HAYAT by name or relearn your voice.")
                  if decision.get("speaker") == "other" else decision.get("reason", "Speech not accepted"))
        return f"{mode} · Last turn ignored: {reason}"
    return f"{mode} · {str(state).replace('_', ' ')}"


def change_voice(voice, action: str) -> str:
    """Run on a worker; a mode selection alone never opens the microphone."""
    if voice is None:
        raise RuntimeError("Voice is unavailable in this runtime.")
    if action in VOICE_MODES:
        voice.set_mode(action)
    elif action == "quiet":
        voice.tts.stop()
        return "Speech playback stopped."
    elif action == "toggle" and voice.status().get("enabled"):
        voice.stop()
    elif action in {"toggle", "start", "start_continuous"}:
        if action == "start_continuous":
            voice.set_mode("continuous")
        if not voice.status().get("enabled") and not voice.start_background():
            raise RuntimeError(voice.status().get("last_error") or "Voice could not start. Check the microphone in Voice settings.")
    else:
        raise ValueError(f"Unknown voice action: {action}")
    status = voice.status()
    detail = voice_summary(status)
    if not status.get("enabled") and action in VOICE_MODES:
        detail += ". Press Start voice to use this mode."
    return detail
