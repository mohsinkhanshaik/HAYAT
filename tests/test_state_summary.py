"""An ordinary reply reads only the runtime-state summary; it must say exactly what the full snapshot would."""


def test_the_quick_summary_says_what_the_full_snapshot_would(monkeypatch):
    from app.agent.conversation import _state_summary
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        reading = {"available": True, "checked_live": True, "latency_ms": 41}
        monkeypatch.setattr(runtime.state, "_internet", lambda live=False: dict(reading))
        expensive = []
        for name in ("camera", "clipboard", "self_change", "observability"):
            part = getattr(runtime.state, name, None)
            if part is None:
                continue
            for method in ("status", "system"):
                if hasattr(type(part), method):
                    original = getattr(type(part), method)
                    monkeypatch.setattr(type(part), method, lambda self, *a, _o=original, _n=f"{name}.{method}", **k:
                                        expensive.append(_n) or _o(self, *a, **k))
        conversation = runtime.conversation
        quick = _state_summary(conversation.state_summary_supplier())
        assert expensive == []                     # no camera scan, clipboard read, git status or hardware sampling
        full = _state_summary(conversation.state_supplier())
        assert expensive                           # the full snapshot does read them
        assert quick == full
        assert set(quick) == {"provider", "model", "mode", "activity", "active_project", "active_task", "browser",
                              "research", "internet", "tool_count", "helper_roles", "avatar"}
    finally:
        runtime.close()
