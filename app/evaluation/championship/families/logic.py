"""Logic, consistency, graphs and planning: every answer found by a solver, every puzzle checked to have one answer."""
from __future__ import annotations

import heapq
import itertools
import math
from collections import deque

from app.evaluation.championship.core import family
from app.evaluation.championship.families.names import PEOPLE, TOWNS

# ------------------------------------------------------------------------------------------------ houses (zebra)

ATTRIBUTES = {
    "color": ("red", "green", "blue", "yellow", "white", "purple"),
    "pet": ("cat", "dog", "parrot", "rabbit", "turtle", "ferret"),
    "drink": ("tea", "coffee", "milk", "juice", "water", "cocoa"),
    "job": ("baker", "pilot", "nurse", "painter", "chemist", "tailor"),
    "instrument": ("violin", "drums", "flute", "harp", "cello", "oboe"),
}


def _describe(attr: str, value: str) -> str:
    return {"name": value, "color": f"the person in the {value} house", "pet": f"the {value} owner",
            "drink": f"the {value} drinker", "job": f"the {value}", "instrument": f"the {value} player"}[attr]


def _question(attr: str, subject: str) -> str:
    return {"name": f"Who is {subject}? Give the name.", "color": f"What color is the house of {subject}?",
            "pet": f"Which pet does {subject} own?", "drink": f"What does {subject} drink?",
            "job": f"What is the job of {subject}?", "instrument": f"Which instrument does {subject} play?"}[attr]


def _holds(clue: tuple, pos: dict) -> bool:
    kind = clue[0]
    if kind in ("same", "not_same", "left", "before", "next"):
        _, a1, v1, a2, v2 = clue
        p, q = pos[a1][v1], pos[a2][v2]
        return {"same": p == q, "not_same": p != q, "left": p + 1 == q, "before": p < q,
                "next": abs(p - q) == 1}[kind]
    _, a1, v1, k = clue
    p = pos[a1][v1]
    return {"at": p == k, "not_at": p != k, "end": p in (0, k)}[kind]


def _clue_attrs(clue: tuple) -> set:
    return {clue[1], clue[3]} if clue[0] in ("same", "not_same", "left", "before", "next") else {clue[1]}


def _count_solutions(n: int, values: dict, clues: list, limit: int = 2) -> int:
    attrs = sorted(values, key=lambda a: -sum(1 for c in clues if a in _clue_attrs(c)))
    perms = list(itertools.permutations(range(n)))
    order_checks = []
    for i, attr in enumerate(attrs):
        assigned = set(attrs[: i + 1])
        order_checks.append([c for c in clues if attr in _clue_attrs(c) and _clue_attrs(c) <= assigned])
    count = 0
    pos: dict = {}

    def walk(i: int) -> bool:
        nonlocal count
        if i == len(attrs):
            count += 1
            return count >= limit
        attr = attrs[i]
        for perm in perms:
            pos[attr] = dict(zip(values[attr], perm))
            if all(_holds(c, pos) for c in order_checks[i]) and walk(i + 1):
                return True
        del pos[attr]
        return False

    walk(0)
    return count


def _render_clue(clue: tuple, n: int) -> str:
    kind = clue[0]
    if kind in ("same", "not_same", "left", "before", "next"):
        _, a1, v1, a2, v2 = clue
        d1, d2 = _describe(a1, v1), _describe(a2, v2)
        text = {"same": f"{d1} is {d2}.", "not_same": f"{d1} is not {d2}.",
                "left": f"{d1} lives directly to the left of {d2}.",
                "before": f"{d1} lives somewhere to the left of {d2}.",
                "next": f"{d1} lives next door to {d2}."}[kind]
    else:
        _, a1, v1, k = clue
        d1 = _describe(a1, v1)
        text = {"at": f"{d1} lives in house {k + 1}.", "not_at": f"{d1} does not live in house {k + 1}.",
                "end": f"{d1} lives in one of the two end houses."}[kind]
    return text[0].upper() + text[1:]


@family("houses", "deduction under many constraints")
def houses(rng, language="en"):
    while True:
        n, extra = rng.choice([(4, 3), (5, 2), (5, 3)])
        attrs = rng.sample(sorted(ATTRIBUTES), extra)
        values = {"name": tuple(rng.sample(PEOPLE, n))}
        for attr in attrs:
            values[attr] = tuple(rng.sample(ATTRIBUTES[attr], n))
        solution = {attr: dict(zip(vals, rng.sample(range(n), n))) for attr, vals in values.items()}
        every = list(values)

        def true_clue():
            kind = rng.choices(["same", "not_same", "left", "before", "next", "at", "not_at", "end"],
                               weights=[4, 2, 3, 2, 3, 2, 2, 1])[0]
            a1 = rng.choice(every)
            v1 = rng.choice(values[a1])
            p = solution[a1][v1]
            if kind in ("at", "not_at", "end"):
                if kind == "at":
                    return ("at", a1, v1, p)
                if kind == "end":
                    return ("end", a1, v1, n - 1) if p in (0, n - 1) else None
                return ("not_at", a1, v1, rng.choice([k for k in range(n) if k != p]))
            a2 = rng.choice([a for a in every if a != a1])
            by_pos = {q: v for v, q in solution[a2].items()}
            if kind == "same":
                return ("same", a1, v1, a2, by_pos[p])
            if kind == "not_same":
                return ("not_same", a1, v1, a2, rng.choice([v for v in values[a2] if solution[a2][v] != p]))
            if kind == "left":
                return ("left", a1, v1, a2, by_pos[p + 1]) if p + 1 < n else None
            if kind == "before":
                later = [v for v in values[a2] if solution[a2][v] > p]
                return ("before", a1, v1, a2, rng.choice(later)) if later and p + 1 < n else None
            near = [v for v in values[a2] if abs(solution[a2][v] - p) == 1]
            return ("next", a1, v1, a2, rng.choice(near))

        clues: list = []
        tries = 0
        while _count_solutions(n, values, clues) > 1 and tries < 200:
            tries += 1
            clue = true_clue()
            if clue and clue not in clues:
                clues.append(clue)
        if tries >= 200:
            continue
        rng.shuffle(clues)
        for clue in list(clues):               # drop what is not needed: harder, still unique
            trial = [c for c in clues if c != clue]
            if _count_solutions(n, values, trial) == 1:
                clues = trial
        ask_from, ask_to = rng.sample(every, 2)
        given = rng.choice(values[ask_from])
        answer = {q: v for v, q in solution[ask_to].items()}[solution[ask_from][given]]
        if ("same", ask_from, given, ask_to, answer) in clues or ("same", ask_to, answer, ask_from, given) in clues:
            continue
        if len(clues) < n + 1:
            continue
        listing = "; ".join(f"{attr}s: {', '.join(vals)}" if attr != "name" else f"names: {', '.join(vals)}"
                            for attr, vals in values.items())
        lines = "\n".join(f"{i}. {_render_clue(c, n)}" for i, c in enumerate(clues, 1))
        prompt = (f"{n} houses stand in a row, numbered 1 to {n} from left to right. Each house has one resident, and no "
                  f"two residents share any of these: {listing}.\n\nClues:\n{lines}\n\n"
                  f"{_question(ask_to, _describe(ask_from, given))}")
        accept = (f"{answer} house",) if ask_to == "color" else ()
        return {"prompt": prompt, "kind": "text", "answer": answer, "accept": accept,
                "meta": {"clues": len(clues), "size": n}}


# ------------------------------------------------------------------------------------------------ consistency

RELATIONS = (("taller", "shorter"), ("older", "younger"), ("heavier", "lighter"), ("faster", "slower"))


@family("consistency", "contradiction detection and transitive inference")
def consistency(rng, language="en"):
    while True:
        k = rng.randint(7, 10)
        people = rng.sample(PEOPLE, k)          # index 0 is the most, k-1 the least
        more, less = rng.choice(RELATIONS)
        edges = {(i, i + 1) for i in range(k - 1) if rng.random() < 0.75}
        while len(edges) < k + 1:
            i, j = sorted(rng.sample(range(k), 2))
            edges.add((i, j))
        reach = {i: {i} for i in range(k)}
        changed = True
        while changed:
            changed = False
            for i, j in edges:
                if not reach[j] <= reach[i]:
                    reach[i] |= reach[j]
                    changed = True
        far = [(i, j) for i in range(k) for j in reach[i] if j != i and (i, j) not in edges and j - i >= 2]
        if not far:
            continue
        a, b = rng.choice(far)
        inconsistent = rng.random() < 0.5
        statements = [(i, j) for i, j in edges]
        if inconsistent:
            loops = [(i, j) for i in range(k) for j in reach[i] if j - i >= 2 and (i, j) != (a, b)]
            if not loops:
                continue
            i, j = rng.choice(loops)
            statements.append((j, i))          # j is said to be more than i: closes a loop
        rng.shuffle(statements)
        lines = []
        for i, j in statements:
            if rng.random() < 0.5:
                lines.append(f"{people[i]} is {more} than {people[j]}.")
            else:
                lines.append(f"{people[j]} is {less} than {people[i]}.")
        first, second = (people[a], people[b]) if rng.random() < 0.5 else (people[b], people[a])
        prompt = ("Read these statements:\n" + "\n".join(f"- {line}" for line in lines) +
                  f"\n\nIf all of the statements can be true at the same time, who is {more}: {first} or {second}? "
                  "If they cannot all be true at once, answer INCONSISTENT instead.")
        return {"prompt": prompt, "kind": "special", "special": "INCONSISTENT",
                "answer": "INCONSISTENT" if inconsistent else people[a],
                "meta": {"real_kind": "text", "people": k, "statements": len(statements)}}


# ------------------------------------------------------------------------------------------------ routes

def _dijkstra(n: int, adj: dict, s: int) -> list:
    dist = [math.inf] * n
    dist[s] = 0
    heap = [(0, s)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        for v, w in adj.get(u, ()):
            if d + w < dist[v]:
                dist[v] = d + w
                heapq.heappush(heap, (dist[v], v))
    return dist


def _count_cheapest(n: int, adj: dict, s: int, t: int, dist: list) -> int:
    ways = [0] * n
    ways[s] = 1
    for u in sorted(range(n), key=lambda x: dist[x]):
        if dist[u] == math.inf:
            continue
        for v, w in adj.get(u, ()):
            if dist[u] + w == dist[v]:
                ways[v] += ways[u]
    return ways[t]


def _hops(n: int, adj: dict, s: int, t: int, dist: list) -> int:
    best = {s: 0}
    for u in sorted(range(n), key=lambda x: dist[x]):
        if u not in best:
            continue
        for v, w in adj.get(u, ()):
            if dist[u] + w == dist[v]:
                best[v] = min(best.get(v, 99), best[u] + 1)
    return best.get(t, 0)


@family("routes", "graph search and counting")
def routes(rng, language="en"):
    while True:
        n = rng.randint(7, 11)
        towns = rng.sample(TOWNS, n)
        ask_count = rng.random() < 0.5
        top = 6 if ask_count else 19
        order = rng.sample(range(n), n)
        edges = {}
        for a, b in zip(order, order[1:]):
            edges[(a, b)] = rng.randint(1, top)
        while len(edges) < 2 * n + rng.randint(0, 4):
            a, b = rng.sample(range(n), 2)
            edges.setdefault((a, b), rng.randint(1, top))
        adj: dict = {}
        for (a, b), w in edges.items():
            adj.setdefault(a, []).append((b, w))
        s, t = order[0], order[-1]
        if rng.random() < 0.5:
            s, t = rng.sample(range(n), 2)
        dist = _dijkstra(n, adj, s)
        if dist[t] == math.inf or _hops(n, adj, s, t, dist) < 3:
            continue
        ways = _count_cheapest(n, adj, s, t, dist)
        if ask_count and not 2 <= ways <= 5:
            continue
        roads = list(edges.items())
        rng.shuffle(roads)
        lines = "\n".join(f"- From {towns[a]} to {towns[b]}: {w} coins" for (a, b), w in roads)
        question = (f"How many different routes from {towns[s]} to {towns[t]} have the lowest possible total cost?"
                    if ask_count else f"What is the lowest total cost of a trip from {towns[s]} to {towns[t]}?")
        prompt = ("These one-way roads connect a set of towns. A road can only be driven in the direction given, and "
                  f"using it costs the amount shown.\n{lines}\n\n{question}")
        return {"prompt": prompt, "kind": "number", "answer": ways if ask_count else int(dist[t]),
                "meta": {"towns": n, "roads": len(edges), "asks": "count" if ask_count else "cost"}}


# ------------------------------------------------------------------------------------------------ planning

def _jug_steps(a: int, b: int, target: int) -> int | None:
    seen = {(0, 0): 0}
    queue = deque([(0, 0)])
    while queue:
        x, y = queue.popleft()
        if x == target or y == target:
            return seen[(x, y)]
        pour_ab = min(x, b - y)
        pour_ba = min(y, a - x)
        for state in ((a, y), (x, b), (0, y), (x, 0), (x - pour_ab, y + pour_ab), (x + pour_ba, y - pour_ba)):
            if state not in seen:
                seen[state] = seen[(x, y)] + 1
                queue.append(state)
    return None


def _knight(start: tuple, goal: tuple, banned: set) -> int | None:
    seen = {start: 0}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        if (x, y) == goal:
            return seen[(x, y)]
        for dx, dy in ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < 8 and 0 <= ny < 8 and (nx, ny) not in banned and (nx, ny) not in seen:
                seen[(nx, ny)] = seen[(x, y)] + 1
                queue.append((nx, ny))
    return None


def _square(cell: tuple) -> str:
    return "abcdefgh"[cell[0]] + str(cell[1] + 1)


@family("planning", "shortest plans in a state space")
def planning(rng, language="en"):
    while True:
        if rng.random() < 0.5:
            a, b = sorted(rng.sample(range(3, 16), 2))
            target = rng.randint(1, b - 1)
            steps = _jug_steps(a, b, target)
            if steps is None or steps < 4 or target in (a, b):
                continue
            prompt = (f"You have two empty jugs that hold exactly {a} and {b} litres, and a tap with unlimited water. "
                      "One step is one of: fill a jug to the top from the tap, empty a jug completely, or pour from one "
                      "jug into the other until the first is empty or the second is full. What is the smallest number "
                      f"of steps after which one of the jugs holds exactly {target} litres?")
            return {"prompt": prompt, "kind": "number", "answer": steps, "meta": {"puzzle": "jugs"}}
        start, goal = (rng.randrange(8), rng.randrange(8)), (rng.randrange(8), rng.randrange(8))
        cells = [(x, y) for x in range(8) for y in range(8) if (x, y) not in (start, goal)]
        banned = set(rng.sample(cells, rng.randint(6, 12)))
        moves = _knight(start, goal, banned)
        plain = _knight(start, goal, set())
        if moves is None or moves < 3 or moves == plain and rng.random() < 0.6:
            continue
        listing = ", ".join(sorted(_square(c) for c in banned))
        prompt = ("A knight moves on a standard 8x8 chessboard (files a-h, ranks 1-8) exactly as in chess, but it may "
                  f"never land on any of these squares: {listing}. What is the smallest number of moves it needs to go "
                  f"from {_square(start)} to {_square(goal)}?")
        return {"prompt": prompt, "kind": "number", "answer": moves,
                "meta": {"puzzle": "knight", "detour": moves - (plain or 0)}}
