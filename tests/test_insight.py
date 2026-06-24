# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Tests for the L6 insight engine + L7 renderer."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from lodestar_brain.corpus import Corpus, Note
from lodestar_brain.insight import (
    _age_days,
    compute_insights,
    render_insights,
    stalled_inquiry,
    synthesis_candidates,
)

TODAY = date(2026, 6, 24)


def _note(path, title, domain="root", updated=None, status=None):
    fm = {}
    if updated is not None:
        fm["updated"] = updated
    if status is not None:
        fm["status"] = status
    return Note(path=path, abs_path=Path(path), domain=domain, title=title,
                stem=Path(path).stem, frontmatter=fm)


# --------------------------------------------------------------------------- #
# age parsing
# --------------------------------------------------------------------------- #

def test_age_days_from_string_and_date():
    assert _age_days("2026-06-14", TODAY) == 10
    assert _age_days(date(2026, 6, 14), TODAY) == 10


def test_age_days_none_and_garbage():
    assert _age_days(None, TODAY) is None
    assert _age_days("", TODAY) is None
    assert _age_days("not-a-date", TODAY) is None


# --------------------------------------------------------------------------- #
# synthesis candidates (graph-only headline)
# --------------------------------------------------------------------------- #

def test_synthesis_excludes_data_domains_and_sorts():
    report = {"domain_bridge_gaps": [
        {"a": "ml", "sa": 10, "b": "stats", "sb": 12, "edges": 0},       # biggest, keep
        {"a": "cooking", "sa": 5, "b": "ml", "sb": 10, "edges": 1},      # smaller
        {"a": "genealogy", "sa": 50, "b": "ml", "sb": 10, "edges": 0},   # data domain -> drop
    ]}
    out = synthesis_candidates(report, data_domains=frozenset({"genealogy"}))
    assert [(c["a"], c["b"]) for c in out] == [("ml", "stats"), ("cooking", "ml")]
    assert all("genealogy" not in (c["a"], c["b"]) for c in out)


# --------------------------------------------------------------------------- #
# aging authority (opt-in: requires updated:)
# --------------------------------------------------------------------------- #

def _report_with_hubs(*hubs):
    return {"domain_bridge_gaps": [], "top_hubs_pagerank": list(hubs)}


def test_aging_fires_for_stale_central_note():
    report = _report_with_hubs(
        {"title": "Old Hub", "domain": "ml", "path": "old.md", "pagerank": 0.5},
    )
    corpus = Corpus([_note("old.md", "Old Hub", domain="ml", updated="2026-01-01")], Path("."))
    ins = compute_insights(report, corpus, today=TODAY)
    assert ins["aging_authority"] and ins["aging_authority"][0]["title"] == "Old Hub"


def test_aging_skips_fresh_and_missing_updated():
    report = _report_with_hubs(
        {"title": "Fresh", "domain": "ml", "path": "f.md", "pagerank": 0.5},
        {"title": "NoDate", "domain": "ml", "path": "n.md", "pagerank": 0.5},
    )
    corpus = Corpus([
        _note("f.md", "Fresh", domain="ml", updated="2026-06-20"),   # 4 days -> fresh
        _note("n.md", "NoDate", domain="ml"),                        # no updated: -> skip
    ], Path("."))
    assert compute_insights(report, corpus, today=TODAY)["aging_authority"] == []


def test_aging_skips_data_domains():
    report = _report_with_hubs(
        {"title": "Ancestor", "domain": "genealogy", "path": "a.md", "pagerank": 0.9},
    )
    corpus = Corpus([_note("a.md", "Ancestor", domain="genealogy", updated="2020-01-01")], Path("."))
    ins = compute_insights(report, corpus, today=TODAY, data_domains=frozenset({"genealogy"}))
    assert ins["aging_authority"] == []


# --------------------------------------------------------------------------- #
# stalled inquiry (opt-in: requires status:)
# --------------------------------------------------------------------------- #

def test_stalled_fires_on_old_open_status():
    corpus = Corpus([
        _note("q.md", "Open Question", status="hypothesis", updated="2026-01-01"),
        _note("fresh.md", "Recent Q", status="open", updated="2026-06-20"),   # too fresh
        _note("done.md", "Done", status="evergreen", updated="2020-01-01"),   # not a stalled status
        _note("plain.md", "Plain", updated="2020-01-01"),                     # no status
    ], Path("."))
    out = stalled_inquiry(corpus, TODAY)
    assert [h["title"] for h in out] == ["Open Question"]


# --------------------------------------------------------------------------- #
# integration + render
# --------------------------------------------------------------------------- #

def test_compute_totals_and_render():
    report = {
        "domain_bridge_gaps": [{"a": "ml", "sa": 10, "b": "stats", "sb": 8, "edges": 0}],
        "top_hubs_pagerank": [{"title": "Hub", "domain": "ml", "path": "h.md", "pagerank": 0.5}],
    }
    corpus = Corpus([_note("h.md", "Hub", domain="ml", updated="2026-01-01")], Path("."))
    ins = compute_insights(report, corpus, today=TODAY)
    assert ins["totals"]["synthesis_candidates"] == 1
    assert ins["totals"]["aging_authority"] == 1
    md = render_insights(ins)
    assert md.startswith("# Insights")
    assert "---\ntype:" not in md                     # plain markdown, no frontmatter
    assert "Synthesis candidates" in md
    assert "ml" in md and "stats" in md


def test_render_all_empty_is_graceful():
    ins = compute_insights({"domain_bridge_gaps": [], "top_hubs_pagerank": []},
                           Corpus([], Path(".")), today=TODAY)
    md = render_insights(ins)
    assert "none" in md.lower()
