"""The brain mesh is one connected network of real contracts (2026-11-21).

Learning, network, perception and observability each had a single contract although the code connects them more
(the learner researches its queue, research queues what it could not settle, tools publish every call and reach the
network, voice hands each transcript to the assistant, tools ask the camera and screen). Those six were added; this
keeps the map whole.
"""
from collections import Counter

from app.brain_mesh import BrainMesh


def test_every_contract_joins_two_known_parts_once_and_says_what_crosses():
    ids = {node.node_id for node in BrainMesh.NODES}
    pairs = [(edge.source, edge.target) for edge in BrainMesh.EDGES]
    assert all(source in ids and target in ids and source != target for source, target in pairs)
    assert len(pairs) == len(set(pairs))
    assert all(len(edge.contract.strip()) >= 10 for edge in BrainMesh.EDGES)


def test_the_mesh_is_one_network_and_every_part_both_receives_and_gives():
    ids = {node.node_id for node in BrainMesh.NODES}
    neighbours = {node: set() for node in ids}
    for edge in BrainMesh.EDGES:
        neighbours[edge.source].add(edge.target)
        neighbours[edge.target].add(edge.source)
    reached, frontier = {"interface"}, ["interface"]
    while frontier:
        for nxt in neighbours[frontier.pop()] - reached:
            reached.add(nxt)
            frontier.append(nxt)
    assert reached == ids
    incoming, outgoing = Counter(edge.target for edge in BrainMesh.EDGES), Counter(edge.source for edge in BrainMesh.EDGES)
    assert not [node for node in ids if not incoming[node] or not outgoing[node]]


def test_the_connections_added_on_2026_11_21_are_present():
    pairs = {(edge.source, edge.target) for edge in BrainMesh.EDGES}
    assert {("learning", "research"), ("research", "learning"), ("tools", "observability"), ("tools", "network"),
            ("perception", "interface"), ("tools", "perception")} <= pairs
