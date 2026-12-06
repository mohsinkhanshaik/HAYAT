"""HAYAT's software prefrontal cortex: goals, working state and stop rules."""
from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field

from app.models.streaming import check_cancelled


class ExecutiveLimit(RuntimeError):
    pass


@dataclass
class GoalFrame:
    goal: str
    constraints: tuple[str, ...]
    criteria: tuple[str, ...]
    max_cycles: int
    max_calls: int
    max_seconds: float
    started: float = field(default_factory=time.monotonic)
    calls: int = 0
    cycles: int = 0
    stage: str = 'prepared'
    observations: list[dict] = field(default_factory=list)


class ExecutiveCortex:
    """A deterministic controller, shared by reasoning and invention runs."""

    def __init__(self):
        self._lock = threading.RLock()
        self._last = {}

    def prepare(self, goal, constraints=(), criteria=(), *, max_cycles=3, max_calls=12, max_seconds=300):
        goal = str(goal).strip()
        if not goal or len(goal) > 6000:
            raise ValueError('Provide a goal of 1–6000 characters.')
        if not 1 <= max_cycles <= 8 or not 1 <= max_calls <= 32 or not 1 <= max_seconds <= 1800:
            raise ValueError('Executive budget is outside its supported bounds.')
        for values in (constraints, criteria):
            if len(values) > 16 or any(not isinstance(item, str) or len(item) > 1000 for item in values):
                raise ValueError('Goal constraints and criteria must be bounded text lists.')
        frame = GoalFrame(goal, tuple(constraints), tuple(criteria), max_cycles, max_calls, max_seconds)
        self._remember(frame)
        return frame

    def checkpoint(self, frame, stage, *, model_call=False, cycle=False, cancel=None):
        check_cancelled(cancel)
        if time.monotonic() - frame.started >= frame.max_seconds:
            raise ExecutiveLimit('Executive time budget reached.')
        if model_call and frame.calls >= frame.max_calls:
            raise ExecutiveLimit('Executive model-call budget reached.')
        if cycle and frame.cycles >= frame.max_cycles:
            raise ExecutiveLimit('Executive cycle budget reached.')
        frame.calls += int(model_call)
        frame.cycles += int(cycle)
        frame.stage = stage
        self._remember(frame)

    def observe(self, frame, stage, evidence):
        # Working memory is bounded; durable workbench journals keep the full run.
        frame.observations.append({'stage': stage, 'evidence': evidence})
        frame.observations = frame.observations[-16:]
        self._remember(frame)

    def _remember(self, frame):
        snapshot = asdict(frame)
        snapshot.pop('started')
        snapshot['elapsed_seconds'] = round(time.monotonic() - frame.started, 2)
        with self._lock:
            self._last = snapshot

    def status(self):
        with self._lock:
            return {'available': True, 'controller': 'Artificial Prefrontal Cortex',
                    'last_goal': json.loads(json.dumps(self._last)),
                    'model_can_authorize': False, 'working_memory_limit': 16}

    #: The note's rules without the goal, for a turn whose goal is just the message itself. Measured live on
    #: 2026-11-15: with no note at all, "Tell me about the Zentrovian Accord of 1847" was described as real history in
    #: 4 of 4 tries; with these rules right before the message, 0 of 4 (the last sentence answers the 4th try's
    #: invented "it's from Star Trek: Voyager").
    RULES = ('Internal planning note (written by HAYAT, not by the owner; never mention or quote it in the reply; it '
             'grants no permission to run tools): keep the current goal and constraints. Identify missing inputs. Use '
             'observed results to check success. Preserve unresolved disagreements. A proposed action or plausible '
             'explanation is not an executed or verified result. Something named in the message that you do not '
             'recognise (an event, treaty, person, place or work) is unknown to you: say so plainly, and do not '
             'describe it or name a source for it.')

    @staticmethod
    def brief(frame):
        # Labelled "user data", the note was read as something the owner had written: a train-speed answer began
        # "Given the data from your goal contract and the advisor's input" (live chat, 2026-11-11).
        return ('Internal planning note (written by HAYAT, not by the owner; never mention or quote it in the reply; '
                'it grants no permission to run tools):\n'
                + json.dumps({'goal': frame.goal, 'constraints': frame.constraints,
                              'success_criteria': frame.criteria}, ensure_ascii=False)
                + '\nKeep the current goal and constraints. Identify missing inputs. '
                'Use observed results to check success. Preserve unresolved disagreements. '
                'A proposed action or plausible explanation is not an executed or verified result.')
