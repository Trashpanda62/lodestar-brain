# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Tests for L9 outcome attribution + self-tuning (snapshot-based)."""
from __future__ import annotations

from pathlib import Path

from lodestar_brain import outcome, self_tune
from lodestar_brain.corpus import Corpus, Note
from lodestar_brain.graph import build_graph
from lodestar_brain.roadmap import apply_weight_overrides, domain_metrics, PARAMS


# --------------------------------------------------------------------------- #
# snapshot + attribute
# --------------------------------------------------------------------------- #

class _G:
    """Minimal graph stub for build_snapshot."""
    def __init__(self, by_path, degree, dom_edges, edge_count):
        self.by_path, self.degree, self.dom_edges, self.edge_count = by_path, degree, dom_edges, edge_count


def _snapshot(goals, domains, dom_edges, ts="2026-06-01"):
    return {"ts": ts, "goals": goals, "domains": domains, "dom_edges": dom_edges,
            "totals": {"notes": sum(d["notes"] for d in domains.values()), "edges": 0, "orphans": 0}}


def test_attribute_grow_goal_acted_on():
    prev = _snapshot(
        goals=[{"id": "sparse:ml", "type": "sparse_domain", "domain": "ml", "targets": ["ml"]}],
        domains={"ml": {"notes": 4, "orphans": 0, "near_orphans": 0}},
        dom_edges={})
    metrics = {"ml": {"notes": 7, "orphans": 0, "near_orphans": 0}}    # grew by 3
    per_goal, by_type = outcome.attribute(prev, metrics, {})
    assert per_goal[0]["acted"] is True
    assert per_goal[0]["realized"] == 3
    assert by_type["sparse_domain"] == {"proposed": 1, "acted": 1, "realized": 3}


def test_attribute_grow_goal_ignored():
    prev = _snapshot(
        goals=[{"id": "sparse:ml", "type": "sparse_domain", "domain": "ml", "targets": ["ml"]}],
        domains={"ml": {"notes": 4, "orphans": 0, "near_orphans": 0}}, dom_edges={})
    metrics = {"ml": {"notes": 4, "orphans": 0, "near_orphans": 0}}    # unchanged
    per_goal, _ = outcome.attribute(prev, metrics, {})
    assert per_goal[0]["acted"] is False


def test_attribute_bridge_built():
    prev = _snapshot(
        goals=[{"id": "bridge:a|b", "type": "bridge", "targets": ["a", "b"]}],
        domains={}, dom_edges={"a|b": 0})
    per_goal, _ = outcome.attribute(prev, {}, {("a", "b"): 2})       # 0 -> 2 links
    assert per_goal[0]["acted"] is True and per_goal[0]["realized"] == 2


def test_attribute_near_orphan_integrated():
    prev = _snapshot(
        goals=[{"id": "nearorphan:y", "type": "near_orphan", "domain": "y", "targets": ["y"]}],
        domains={"y": {"notes": 6, "orphans": 3, "near_orphans": 1}}, dom_edges={})
    metrics = {"y": {"notes": 6, "orphans": 0, "near_orphans": 1}}    # 4 loose -> 1
    per_goal, _ = outcome.attribute(prev, metrics, {})
    assert per_goal[0]["acted"] is True and per_goal[0]["realized"] == 3


def test_attribute_removed_domain_not_acted():
    # H1: a deleted/renamed domain must NOT score its goals as acted-on
    prev = _snapshot(
        goals=[{"id": "nearorphan:y", "type": "near_orphan", "domain": "y", "targets": ["y"]},
               {"id": "sparse:ml", "type": "sparse_domain", "domain": "ml", "targets": ["ml"]}],
        domains={"y": {"notes": 6, "orphans": 3, "near_orphans": 1},
                 "ml": {"notes": 4, "orphans": 0, "near_orphans": 0}}, dom_edges={})
    per_goal, by_type = outcome.attribute(prev, {}, {})   # both domains gone from current
    assert all(r["acted"] is False for r in per_goal)
    assert all(r["detail"] == "domain absent" for r in per_goal)
    assert by_type["near_orphan"]["acted"] == 0


def test_history_roundtrip(tmp_path):
    snap = _snapshot(goals=[], domains={"ml": {"notes": 3, "orphans": 0, "near_orphans": 0}}, dom_edges={})
    outcome.append_snapshot(tmp_path, snap)
    outcome.append_snapshot(tmp_path, {**snap, "ts": "2026-06-02"})
    hist = outcome.load_history(tmp_path)
    assert len(hist) == 2
    assert outcome.last_snapshot(tmp_path)["ts"] == "2026-06-02"


# --------------------------------------------------------------------------- #
# roadmap weight overrides
# --------------------------------------------------------------------------- #

def test_apply_weight_overrides_bounds():
    p = apply_weight_overrides(PARAMS, {"bridge": 0.3, "sparse_domain": 99, "nonexistent": 1})
    assert p["category_weights"]["bridge"] == 0.3            # accepted
    assert p["category_weights"]["sparse_domain"] == 1.0     # 99 out of bounds -> unchanged
    assert "nonexistent" not in p["category_weights"]
    assert PARAMS["category_weights"]["bridge"] == 0.6       # original not mutated


# --------------------------------------------------------------------------- #
# self-tune (revealed preference)
# --------------------------------------------------------------------------- #

def _hist_pair(prev_domains, prev_goals, next_domains, next_edges=None, prev_edges=None):
    prev = _snapshot(prev_goals, prev_domains, prev_edges or {}, ts="2026-06-01")
    nxt = _snapshot([], next_domains, next_edges or {}, ts="2026-06-02")
    return [prev, nxt]


def test_self_tune_no_signal_with_one_run(tmp_path):
    proposals, basis = self_tune.compute_proposals([{"goals": [], "domains": {}, "dom_edges": {}}], {})
    assert basis["status"] == "skipped_no_signal"
    assert proposals == []


def test_self_tune_down_weights_ignored_type():
    # build history where growth goals are acted on but bridges are ignored, repeatedly
    history = []
    domains0 = {"ml": {"notes": 4, "orphans": 0, "near_orphans": 0}}
    goals = [
        {"id": "sparse:ml", "type": "sparse_domain", "domain": "ml", "targets": ["ml"]},
        {"id": "sparse:ml2", "type": "sparse_domain", "domain": "ml2", "targets": ["ml2"]},
        {"id": "bridge:a|b", "type": "bridge", "targets": ["a", "b"]},
        {"id": "bridge:c|d", "type": "bridge", "targets": ["c", "d"]},
    ]
    # two consecutive comparisons: growth acted on (+notes), bridges never built
    snaps = [
        _snapshot(goals, {"ml": {"notes": 4, "orphans": 0, "near_orphans": 0},
                          "ml2": {"notes": 4, "orphans": 0, "near_orphans": 0}}, {"a|b": 0, "c|d": 0}, "d1"),
        _snapshot(goals, {"ml": {"notes": 7, "orphans": 0, "near_orphans": 0},
                          "ml2": {"notes": 6, "orphans": 0, "near_orphans": 0}}, {"a|b": 0, "c|d": 0}, "d2"),
        _snapshot([], {"ml": {"notes": 10, "orphans": 0, "near_orphans": 0},
                       "ml2": {"notes": 9, "orphans": 0, "near_orphans": 0}}, {"a|b": 0, "c|d": 0}, "d3"),
    ]
    proposals, basis = self_tune.compute_proposals(snaps, {})
    by_type = {p["type"]: p for p in proposals}
    assert basis["status"] == "proposed"
    # bridges (acted 0%) get lowered; sparse (acted 100%) get raised
    assert by_type["bridge"]["to"] < by_type["bridge"]["from"]
    assert by_type["sparse_domain"]["to"] > by_type["sparse_domain"]["from"]


def test_apply_and_load_overrides(tmp_path):
    proposals = [{"type": "bridge", "from": 0.6, "to": 0.5}]
    self_tune.apply_proposals(tmp_path, proposals, {})
    assert self_tune.load_overrides(tmp_path) == {"bridge": 0.5}
    self_tune.reset(tmp_path)
    assert self_tune.load_overrides(tmp_path) == {}


def _ignored_bridge_history():
    goals = [
        {"id": "sparse:ml", "type": "sparse_domain", "domain": "ml", "targets": ["ml"]},
        {"id": "sparse:ml2", "type": "sparse_domain", "domain": "ml2", "targets": ["ml2"]},
        {"id": "bridge:a|b", "type": "bridge", "targets": ["a", "b"]},
        {"id": "bridge:c|d", "type": "bridge", "targets": ["c", "d"]},
    ]
    return [
        _snapshot(goals, {"ml": {"notes": 4, "orphans": 0, "near_orphans": 0},
                          "ml2": {"notes": 4, "orphans": 0, "near_orphans": 0}}, {"a|b": 0, "c|d": 0}, "d1"),
        _snapshot(goals, {"ml": {"notes": 7, "orphans": 0, "near_orphans": 0},
                          "ml2": {"notes": 6, "orphans": 0, "near_orphans": 0}}, {"a|b": 0, "c|d": 0}, "d2"),
        _snapshot([], {"ml": {"notes": 10, "orphans": 0, "near_orphans": 0},
                       "ml2": {"notes": 9, "orphans": 0, "near_orphans": 0}}, {"a|b": 0, "c|d": 0}, "d3"),
    ]


def test_self_tune_apply_is_idempotent(tmp_path):
    # M1: re-applying against the SAME history must not ratchet the weights further
    snaps = _ignored_bridge_history()
    proposals, _ = self_tune.compute_proposals(snaps, {})
    overrides = self_tune.apply_proposals(tmp_path, proposals, {})
    proposals2, _ = self_tune.compute_proposals(snaps, overrides)   # same history, now-applied weights
    assert proposals2 == []                                        # already at target → no further drift


def test_self_tune_skips_unknown_type():
    # M2: a goal type the roadmap doesn't weight is never proposed
    snaps = [
        _snapshot([{"id": "x:1", "type": "mystery", "domain": "m", "targets": ["m"]},
                   {"id": "x:2", "type": "mystery", "domain": "m2", "targets": ["m2"]},
                   {"id": "sparse:ml", "type": "sparse_domain", "domain": "ml", "targets": ["ml"]},
                   {"id": "sparse:ml2", "type": "sparse_domain", "domain": "ml2", "targets": ["ml2"]}],
                  {"m": {"notes": 1, "orphans": 0, "near_orphans": 0},
                   "m2": {"notes": 1, "orphans": 0, "near_orphans": 0},
                   "ml": {"notes": 4, "orphans": 0, "near_orphans": 0},
                   "ml2": {"notes": 4, "orphans": 0, "near_orphans": 0}}, {}, "d1"),
        _snapshot([], {"m": {"notes": 1, "orphans": 0, "near_orphans": 0},
                       "m2": {"notes": 1, "orphans": 0, "near_orphans": 0},
                       "ml": {"notes": 8, "orphans": 0, "near_orphans": 0},
                       "ml2": {"notes": 8, "orphans": 0, "near_orphans": 0}}, {}, "d2"),
    ]
    proposals, _ = self_tune.compute_proposals(snaps, {})
    assert all(p["type"] != "mystery" for p in proposals)
