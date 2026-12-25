"""Closing HAYAT while a speech helper is still loading: no error may end up in the log of a clean exit."""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from app.voice.isolated import SpeechWorker


class Helper:
    """Stands in for the child process and writes down what was asked of it."""

    def __init__(self):
        self.asked = []
        self.alive = True

    def is_alive(self):
        return self.alive

    def terminate(self):
        self.asked.append("terminate")
        self.alive = False

    def join(self, timeout=None):
        self.asked.append("join")

    def kill(self):
        self.asked.append("kill")

    def close(self):
        self.asked.append("close")


def worker_with(helper):
    worker = SpeechWorker({})
    connection = SimpleNamespace(closed=False)
    connection.close = lambda: setattr(connection, "closed", True)
    worker._process, worker._connection = helper, connection
    return worker, connection


@pytest.mark.parametrize("program_is_ending, expected", [
    (False, ["terminate", "join", "close"]),
    (True, ["terminate", "join"]),
])
def test_the_handle_is_left_to_windows_once_the_program_is_ending(monkeypatch, program_is_ending, expected):
    # While Python ends, its exit handler waits for the same process: a handle closed under it is an error in the log.
    monkeypatch.setattr(threading, "main_thread", lambda: SimpleNamespace(is_alive=lambda: not program_is_ending))
    helper = Helper()
    worker, connection = worker_with(helper)
    worker.close()
    assert helper.asked == expected
    assert connection.closed
    assert worker._process is None and worker._connection is None


def test_a_helper_that_ignores_the_request_to_end_is_stopped_for_good(monkeypatch):
    monkeypatch.setattr(threading, "main_thread", lambda: SimpleNamespace(is_alive=lambda: True))
    helper = Helper()
    helper.terminate = lambda: helper.asked.append("terminate")
    worker, _ = worker_with(helper)
    worker.close()
    assert helper.asked == ["terminate", "join", "kill", "join", "close"]
