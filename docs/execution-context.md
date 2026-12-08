# Execution context in every thread

HAYAT keeps the facts about a piece of work in Python context variables: who asked, for which turn and task, whether
the owner asked for it explicitly (which carries their robots.txt choice), the events that stop it (**Stop**, a
replaced request, a cancelled task), the research and tool-call budgets with their deadlines, the turn's record of what
ran (which [execution truth](execution-truth.md) checks claims against) and the set of tools the work may call.

Python gives a new thread an empty context, and a thread pool runs each job in its worker thread's context, not in
the context of whoever submitted it. So work started on another thread lost all of those facts, without an error. This
was found three times, each time by a symptom: parts of a look around a place ignored Stop and the owner's robots.txt
choice; people research read Wikidata, OpenAlex and GitHub outside the research time limit. Each was fixed at its own
site, by remembering to copy the context. This page describes the mechanism that replaced remembering.

## The contract

Every thread, timer and thread pool in `app/` starts through [app/concurrency.py](../app/concurrency.py), and every
start names one of two contexts. There is no default.

| | `CALLER` | `FRESH` |
| --- | --- | --- |
| For | work done for the caller: a fan-out inside a request, or work the owner asked for that goes on after the reply | a service that serves many requests over time: a watcher, a server, a loop, a warm-up, an evaluation harness |
| Runs in | a copy of the caller's context, taken when the work is submitted (a pool's job takes its submitter's, never the pool creator's) | an empty context, as a raw Python thread does |
| Carries | identity, the explicit request, Stop, budgets and deadlines (the same lock-protected objects, so the worker's calls count against the caller's limits), the turn's record of what ran, the tool scope | nothing: a turn's identity or approval can never outlive the turn in a service |

Two rules apply to `CALLER` work:

- Values a worker sets stay in its copy. They never reach the caller, and a job never sees what an earlier job on the
  same worker thread set (raw pools leaked such values from one job to the next).
- A worker never writes into the caller's visible answer. Two workers streaming at once would interleave their text.
  A worker keeps the answer's cancel event, so Stop still ends its model calls.

A `FRESH` service that does work for someone binds that identity itself (`app.execution.execution_scope`), as the
research jobs and worker teams do with the identity captured when they were asked.

## The audit (7 December 2026)

Every place in `app/` that started concurrent work was listed by reading the source: 232 places in 130 modules (166
threads, 24 thread pools with their submissions, 4 timers, 5 asyncio tasks, which copy the context by themselves). 111
of them are in the desktop window's modules. Ten (twelve calls) copied the context by hand. Each of the others was classified as
work for a caller or a service:

**Work for a caller that ran without the caller's context** (now `CALLER`):

| Where | What was lost |
| --- | --- |
| People research (`research/people_finder.py`: the source reads and the contact pages of the deep search) | the research time and request limits, Stop, the owner's robots.txt choice |
| Prospect homepage checks (`tools/prospects.py`) | Stop, the owner's robots.txt choice, the research limits |
| Account checks (`accounts.py`) | the caller's identity and Stop |
| E-mail DNS lookups (`email_check.py`) | Stop |
| Goal research (`dialogue_turn.py`) | the owner's identity: the searches it started recorded no one as asking |
| A sensing check with the camera (`sensing.py`) | the camera call ran with no identity and outside the turn's record |
| Proof steps of the invention theory (`invention_theory.py`) | Stop and the turn's record |

The ten hand-made copies (plan steps run together, research page reads and search indexes, a look around a place,
the deep look, the quick camera check, camera services, feed downloads, two desktop panels) are now `CALLER` pools and
threads. A side effect of the change: the answer-stream rule above now applies to them too.

**Services** (`FRESH`, exactly as before): the voice loop and its watchers, speech workers, the event bus, servers
(web, map, sign-in, video results), the learner, scheduler-driven monitors, model warm-ups and pulls, camera and screen
watchers, the background test of every camera, subprocess output readers, progress watchers, the certification's and
championship's own workers (their calls are checks that must run as unattended work), and the desktop window's
workers, which start fresh as they always have.

## What checks it

`tests/test_execution_context_contract.py`:

- reads every module in `app/` and fails on a thread, timer, thread pool, `run_in_executor` or `Thread` subclass that
  does not start through `app.concurrency`, and on any start there that does not name `CALLER` or `FRESH`;
- a `CALLER` thread sees the caller's identity, explicit request, Stop, research budget and turn record; a `FRESH`
  thread started inside an owner's turn sees none of them;
- Stop reaches every worker of a fan-out and of a fan-out inside it;
- eight requests sharing one pool each see only their own context, in every job;
- a job never sees a value an earlier job on the same worker set, in both kinds of pool;
- what a worker sets stays in its copy; tool calls made in a `CALLER` worker are recorded for the turn and those in a
  `FRESH` one are not;
- a worker keeps Stop but writes nothing into the visible answer;
- timers and bound callbacks capture their context when they are made, and a bound callback may run several times at
  once;
- an unnamed or unknown context is refused.

## Not covered yet

- Processes do not share context variables. A subprocess's deadline and cancellation are handled where it is started.
- Background work that goes on after a turn (research jobs, worker teams) carries the identity it captured, by its own
  code; Stop for the turn does not stop it, by design ("cancel the search" does).
- The tool-call budget outside a task's own budget is one object for the whole runtime; two top-level tasks running at
  once share it.
