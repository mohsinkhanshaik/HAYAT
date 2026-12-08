"""Every thread, pool and timer in app/ says which execution context it runs in, and gets exactly that.

See app/concurrency.py: CALLER work runs in a copy of its caller's context (identity, the explicit request, Stop,
budgets and deadlines, the turn's record of what ran); FRESH services start empty, so a turn's identity or approval
can never outlive the turn in them."""
from __future__ import annotations

import ast
import contextvars
import threading
import time
from pathlib import Path

import pytest

from app import concurrency
from app.concurrency import CALLER, FRESH, Pool, bind, start_thread, thread, timer
from app.execution import current_context, execution_scope
from app.execution_truth import LEDGER, Execution
from app.models.streaming import GenerationCancelled, answer_stream, cancel_events, cancel_scope, check_cancelled
from app.research import request_budget

APP = Path(__file__).resolve().parents[1] / "app"

# ----------------------------------------------------------------------------- what a worker sees


def seen_here() -> dict:
    """What the current context carries, as plain values."""
    context = current_context()
    return {"principal": context.principal, "turn": context.turn_id, "task": context.task_id,
            "explicit": context.explicitly_requested, "stops": cancel_events(), "budget": request_budget.active.get(),
            "record": LEDGER.current()}


@pytest.fixture
def owner_turn():
    """An owner's turn in flight: identity, an explicit request, Stop, a research budget and the turn's record."""
    stop = threading.Event()
    budget = request_budget.RequestBudget(60, 50, lambda: True)
    with execution_scope(principal="LOCAL_OWNER", turn_id="turn-1", task_id="task-1", explicitly_requested=True), \
            cancel_scope(stop), LEDGER.turn() as record:
        token = request_budget.active.set(budget)
        try:
            yield {"stop": stop, "budget": budget, "record": record}
        finally:
            request_budget.active.reset(token)


def run_in_thread(context: str) -> dict:
    box: dict = {}
    worker = start_thread(lambda: box.update(seen_here()), context=context, name="probe")
    worker.join(5)
    return box


def test_a_caller_thread_carries_identity_stop_budget_and_the_turns_record(owner_turn):
    seen = run_in_thread(CALLER)
    assert (seen["principal"], seen["turn"], seen["task"], seen["explicit"]) == ("LOCAL_OWNER", "turn-1", "task-1", True)
    assert owner_turn["stop"] in seen["stops"]
    assert seen["budget"] is owner_turn["budget"], "the worker's requests count against the caller's limits"
    assert seen["record"] is owner_turn["record"], "tool calls in the worker are part of the turn's record"


def test_a_fresh_thread_carries_nothing_even_when_started_inside_an_owners_turn(owner_turn):
    """No stale authorization: a service started during a turn never acts later as that turn's owner."""
    seen = run_in_thread(FRESH)
    assert (seen["principal"], seen["turn"], seen["task"], seen["explicit"]) == (None, None, None, False)
    assert seen["stops"] == () and seen["budget"] is None and seen["record"] is None


def test_stop_reaches_every_worker_of_a_fan_out_and_nested_fan_outs(owner_turn):
    started = threading.Barrier(5)
    outcomes: list[str] = []

    def wait_for_stop() -> None:
        started.wait(5)
        for _ in range(200):
            try:
                check_cancelled()
            except GenerationCancelled:
                outcomes.append("stopped")
                return
            time.sleep(0.01)
        outcomes.append("ran on")

    def fan_out_again() -> None:
        with Pool(2, context=CALLER) as inner:
            futures = [inner.submit(wait_for_stop) for _ in range(2)]
            for future in futures:
                future.result(10)

    with Pool(3, context=CALLER) as pool:
        futures = [pool.submit(wait_for_stop) for _ in range(2)] + [pool.submit(fan_out_again)]
        started.wait(5)
        owner_turn["stop"].set()
        for future in futures:
            future.result(10)
    assert outcomes == ["stopped"] * 4


def test_pool_jobs_take_their_submitters_context_never_the_pool_creators():
    """One shared pool, eight requests at once: every job sees its own request and no other."""
    pool = Pool(4, context=CALLER)
    results: dict[str, list] = {}

    def request(number: int) -> None:
        with execution_scope(principal="LOCAL_OWNER", turn_id=f"turn-{number}"):
            futures = [pool.submit(lambda: current_context().turn_id) for _ in range(10)]
            results[f"turn-{number}"] = [future.result(10) for future in futures]

    with execution_scope(turn_id="the-creator"):
        workers = [threading.Thread(target=request, args=(number,)) for number in range(8)]  # the requests, not app
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(20)
    pool.shutdown()
    assert results == {f"turn-{number}": [f"turn-{number}"] * 10 for number in range(8)}


def test_map_gives_every_mapped_call_the_callers_context(owner_turn):
    with Pool(3, context=CALLER) as pool:
        assert list(pool.map(lambda _: current_context().turn_id, range(6))) == ["turn-1"] * 6


@pytest.mark.parametrize("choice", [CALLER, FRESH])
def test_a_job_never_sees_what_an_earlier_job_on_the_same_worker_set(choice):
    marker: contextvars.ContextVar[str] = contextvars.ContextVar("marker", default="unset")
    with Pool(1, context=choice) as pool:
        pool.submit(marker.set, "left behind").result(5)
        assert pool.submit(marker.get).result(5) == "unset"


def test_what_a_worker_sets_stays_in_its_copy(owner_turn):
    def change() -> None:
        with execution_scope(turn_id="changed"):
            pass
        request_budget.active.set(None)
        execution_scope(principal="SOMEONE").__enter__()  # never exited: still confined to the worker's copy

    start_thread(change, context=CALLER).join(5)
    assert current_context().turn_id == "turn-1" and current_context().principal == "LOCAL_OWNER"
    assert request_budget.active.get() is owner_turn["budget"]


def test_tool_calls_in_a_caller_worker_are_recorded_for_the_turn(owner_turn):
    def call() -> None:
        LEDGER.record(Execution(tool="read_file", permission="filesystem_read", ok=True, started=True))

    with Pool(2, context=CALLER) as pool:
        pool.submit(call).result(5)
    start_thread(call, context=FRESH).join(5)
    assert [execution.tool for execution in owner_turn["record"]] == ["read_file"]


def test_a_worker_keeps_stop_but_never_writes_into_the_callers_visible_answer():
    shown: list = []
    stop = threading.Event()
    with answer_stream(lambda *part: shown.append(part), stop):
        from app.models import streaming

        def worker_view():
            callback, event = streaming._stream.get()
            callback("delta", "worker text")
            return event

        with Pool(1, context=CALLER) as pool:
            assert pool.submit(worker_view).result(5) is stop
    assert shown == [], "the worker's text went nowhere visible"


def test_timers_and_bound_callbacks_capture_when_they_are_made(owner_turn):
    box: dict = {}
    waiting = timer(0.01, lambda: box.setdefault("timer", current_context().turn_id), context=CALLER)
    callback = bind(lambda: current_context().turn_id, context=CALLER)
    with execution_scope(turn_id="later"):
        waiting.start()
        waiting.join(5)
        assert callback() == "turn-1"
    assert box["timer"] == "turn-1"
    with Pool(4, context=FRESH) as pool:  # a bound callback may run several times at once
        assert list(pool.map(lambda _: callback(), range(8))) == ["turn-1"] * 8


def test_an_unnamed_or_unknown_context_is_refused():
    with pytest.raises(TypeError):
        thread(lambda: None)  # type: ignore[call-arg]
    with pytest.raises(ValueError, match="CALLER or FRESH"):
        start_thread(lambda: None, context="inherit")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="CALLER or FRESH"):
        Pool(2, context="")  # type: ignore[arg-type]


# ----------------------------------------------------------------------------- what the source says


RAW = {"Thread", "Timer", "ThreadPoolExecutor", "ProcessPoolExecutor"}
HELPERS = {"thread", "start_thread", "timer", "Pool", "bind"}


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name(node.value) + "." + node.attr
    return ""


def _concurrency_names(tree: ast.Module) -> tuple[set[str], set[str]]:
    """Names bound to app.concurrency helpers in this module, and names bound to the module itself."""
    helpers, modules = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "app.concurrency":
            helpers |= {alias.asname or alias.name for alias in node.names if alias.name in HELPERS}
        elif isinstance(node, ast.ImportFrom) and node.module == "app":
            modules |= {alias.asname or alias.name for alias in node.names if alias.name == "concurrency"}
        elif isinstance(node, ast.Import):
            modules |= {alias.asname or "app.concurrency" for alias in node.names if alias.name == "app.concurrency"}
    return helpers, modules


def sources():
    for path in sorted(APP.rglob("*.py")):
        if path.name != "concurrency.py" or path.parent != APP:
            yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def test_every_thread_pool_and_timer_in_app_starts_through_app_concurrency():
    raw = []
    for path, tree in sources():
        imported_raw = {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                        and node.module in ("threading", "concurrent.futures") for alias in node.names
                        if alias.name in RAW}
        for node in ast.walk(tree):
            where = f"{path.relative_to(APP.parent).as_posix()}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.Call):
                name = _name(node.func)
                last = name.rsplit(".", 1)[-1]
                if (name in ("threading.Thread", "threading.Timer") or name in imported_raw
                        or last in ("ThreadPoolExecutor", "ProcessPoolExecutor") or last == "run_in_executor"):
                    raw.append(f"{where} {name}")
            elif isinstance(node, ast.ClassDef):
                bases = {_name(base) for base in node.bases}
                if bases & {"threading.Thread", "threading.Timer", *imported_raw}:
                    raw.append(f"{where} class {node.name}({', '.join(sorted(bases))})")
    assert not raw, "start these through app.concurrency with CALLER or FRESH:\n" + "\n".join(raw)


def test_every_start_names_caller_or_fresh():
    unnamed = []
    for path, tree in sources():
        helpers, modules = _concurrency_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _name(node.func)
            module, _, last = name.rpartition(".")
            if not ((not module and name in helpers) or (module in modules and last in HELPERS)):
                continue
            chosen = next((keyword.value for keyword in node.keywords if keyword.arg == "context"), None)
            if chosen is None or _name(chosen).rsplit(".", 1)[-1] not in ("CALLER", "FRESH"):
                unnamed.append(f"{path.relative_to(APP.parent).as_posix()}:{node.lineno} {name}")
    assert not unnamed, "name the context (CALLER or FRESH) at:\n" + "\n".join(unnamed)


def test_the_contract_is_what_the_module_says():
    assert concurrency.CALLER == "caller" and concurrency.FRESH == "fresh"
    assert "stale authorization" in concurrency.__doc__ and "CALLER" in concurrency.__doc__


def test_a_module_that_runs_itself_as_an_isolated_worker_imports_app_only_inside_functions():
    """app/perception/image_tools.py also runs as `python -I image_tools.py --worker`, where the app package cannot
    be imported. A module-level `from app import concurrency` (added when every thread moved to app.concurrency)
    stopped every image worker at start; 20 tests caught it."""
    tree = ast.parse((APP / "perception" / "image_tools.py").read_text(encoding="utf-8"))
    top = [ast.unparse(node) for node in tree.body
           if (isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "app")
           or (isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "app" for alias in node.names))]
    assert not top, top
