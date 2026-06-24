# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Tests for the L8 roadmap engine (goal derivation, ranking, alignment, agenda)."""
from __future__ import annotations

from pathlib import Path

from lodestar_brain.config import PriorityTopic
from lodestar_brain.corpus import Corpus, Note
from lodestar_brain.graph import build_graph
from lodestar_brain.roadmap import (
    derive,
    domain_metrics,
    domain_values,
    render_agenda,
    sparse_domain_goals,
    suggested_steps,
)


def _note(path, title, body, domain):
    return Note(path=path, abs_path=Path(path), domain=domain, title=title,
                stem=Path(path).stem, body=body)


def _ring(domain, n, *, links_to=None):
    """n notes in `domain` linked in a ring (so the domain is central, not orphaned)."""
    notes = []
    for i in range(n):
        body = f"see [[{domain}-{(i + 1) % n}]]"
        if links_to and i == 0:
            body += f" and [[{links_to}]]"
        notes.append(_note(f"{domain}/{domain}-{i}.md", f"{domain}-{i}", body, domain))
    return notes


# --------------------------------------------------------------------------- #
# metrics + value
# --------------------------------------------------------------------------- #

def test_domain_metrics_counts():
    c = Corpus(_ring("ml", 4), Path("."))
    m = domain_metrics(build_graph(c))
    assert m["ml"]["notes"] == 4
    assert m["ml"]["internal_edges"] == 4          # ring of 4
    assert m["ml"]["orphans"] == 0


def test_domain_values_in_range():
    notes = _ring("ml", 5) + _ring("stats", 5)
    vals = domain_values(domain_metrics(build_graph(Corpus(notes, Path(".")))))
    assert all(0.0 <= v <= 1.0 for v in vals.values())


# --------------------------------------------------------------------------- #
# sparse domain goals
# --------------------------------------------------------------------------- #

def test_sparse_goal_for_thin_central_domain():
    # ml is small (3 notes) but linked-to from a big domain -> central + thin
    notes = _ring("ml", 3)
    notes += _ring("big", 12, links_to="ml-0")    # big domain points into ml -> ml gains inbound value
    g = build_graph(Corpus(notes, Path(".")))
    metrics = domain_metrics(g)
    values = domain_values(metrics)
    goals = sparse_domain_goals(metrics, values)
    ids = {gg["id"] for gg in goals}
    assert "sparse:ml" in ids
    goal = next(gg for gg in goals if gg["id"] == "sparse:ml")
    assert goal["type"] == "sparse_domain"
    assert goal["score"] > 0


def test_healthy_domain_yields_no_sparse_goal():
    # a 20-note dense domain is healthy -> no growth goal
    notes = _ring("ml", 20)
    g = build_graph(Corpus(notes, Path(".")))
    goals = sparse_domain_goals(domain_metrics(g), domain_values(domain_metrics(g)))
    assert "sparse:ml" not in {gg["id"] for gg in goals}


# --------------------------------------------------------------------------- #
# alignment + curiosity mode
# --------------------------------------------------------------------------- #

def _two_domain_corpus():
    notes = _ring("ml", 3) + _ring("big", 12, links_to="ml-0")
    return Corpus(notes, Path("."))


def test_curiosity_mode_identical_without_priority_topics():
    # the audit invariant: no priority_topics -> derive() must be byte-identical to
    # passing an empty tuple, and produce NO alignment goals
    g = build_graph(_two_domain_corpus())
    a = derive(g)
    b = derive(g, priority_topics=())
    assert a == b
    assert all(gg["type"] != "alignment" for gg in a)


def test_priority_topic_boosts_backed_growth_goal():
    g = build_graph(_two_domain_corpus())
    base = derive(g)
    boosted = derive(g, priority_topics=(PriorityTopic(name="Focus", domains=("ml",), weight=1.0),))
    ml_base = next(x for x in base if x.get("domain") == "ml" and x["type"] == "sparse_domain")
    ml_boost = next(x for x in boosted if x.get("domain") == "ml" and x["type"] == "sparse_domain")
    # same score, but priority lifted by the alignment multiplier, and annotated
    assert ml_boost["priority"] > ml_base["priority"]
    assert ml_boost["alignment"]["backed_by"] == ["Focus"]


def test_priority_topic_with_no_matching_domain_is_noop():
    g = build_graph(_two_domain_corpus())
    out = derive(g, priority_topics=(PriorityTopic(name="Nope", domains=("nonexistent",)),))
    assert all(gg["type"] != "alignment" for gg in out)


def test_data_and_machinery_domains_excluded():
    notes = _ring("ml", 3) + _ring("big", 12, links_to="ml-0") + _ring("genealogy", 4)
    g = build_graph(Corpus(notes, Path(".")))
    goals = derive(g, data_domains=frozenset({"genealogy"}))
    assert all("genealogy" not in (gg.get("domain") or "") for gg in goals)


# --------------------------------------------------------------------------- #
# ranking + steps + agenda
# --------------------------------------------------------------------------- #

def test_goals_sorted_by_priority_desc():
    g = build_graph(_two_domain_corpus())
    goals = derive(g)
    pri = [gg["priority"] for gg in goals]
    assert pri == sorted(pri, reverse=True)


def test_suggested_steps_per_type():
    assert len(suggested_steps({"type": "sparse_domain", "domain": "ml"})) == 4
    assert len(suggested_steps({"type": "bridge", "targets": ["a", "b"]})) == 3
    assert len(suggested_steps({"type": "near_orphan", "domain": "ml"})) == 2


def test_render_agenda_plain_markdown_with_steps():
    g = build_graph(_two_domain_corpus())
    goals = derive(g)
    md = render_agenda(goals, curiosity_mode=True)
    assert md.startswith("# Agenda")
    assert "---\ntype:" not in md
    assert "Curiosity mode" in md
    assert "- [ ]" in md                       # suggested-step checklist present


def test_render_agenda_includes_insights():
    g = build_graph(_two_domain_corpus())
    goals = derive(g)
    insights = {"synthesis_candidates": [{"a": "ml", "b": "stats", "edges": 0, "sa": 3, "sb": 5}],
                "aging_authority": [], "stalled_inquiry": []}
    md = render_agenda(goals, insights)
    assert "Observations (L6 insights)" in md
    assert "ml ⟂ stats" in md
