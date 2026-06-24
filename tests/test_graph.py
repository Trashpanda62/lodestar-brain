# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Tests for the L4 knowledge-graph engine."""
from __future__ import annotations

from pathlib import Path

from lodestar_brain.corpus import Corpus, Note
from lodestar_brain.graph import analyze, build_graph, render_report, strip_code


def _note(path, title, body, domain="root"):
    return Note(path=path, abs_path=Path(path), domain=domain, title=title,
                stem=Path(path).stem, body=body)


def _corpus(*notes):
    return Corpus(list(notes), root=Path("."))


# --------------------------------------------------------------------------- #
# edges + resolution
# --------------------------------------------------------------------------- #

def test_edges_built_from_resolved_links():
    c = _corpus(
        _note("a.md", "Alpha", "links to [[Beta]]"),
        _note("b.md", "Beta", "links back to [[Alpha]]"),
    )
    g = build_graph(c)
    assert g.out_adj["a.md"] == {"b.md"}
    assert g.out_adj["b.md"] == {"a.md"}
    assert g.degree["a.md"] == 1 and g.degree["b.md"] == 1
    assert g.edge_count == 2


def test_dead_link_detected():
    c = _corpus(_note("a.md", "Alpha", "points at [[Ghost]]"))
    g = build_graph(c)
    assert g.dead_links == [("a.md", "Ghost")]


def test_self_link_ignored():
    c = _corpus(_note("a.md", "Alpha", "I link to [[Alpha]] myself"))
    g = build_graph(c)
    assert g.degree["a.md"] == 0
    assert not g.dead_links


def test_links_inside_code_are_not_edges():
    c = _corpus(
        _note("a.md", "Alpha", "real [[Beta]] but `[[Fake]]` and\n```\n[[AlsoFake]]\n```"),
        _note("b.md", "Beta", "x"),
    )
    g = build_graph(c)
    assert g.out_adj["a.md"] == {"b.md"}
    assert g.dead_links == []          # Fake/AlsoFake stripped, not counted dead


def test_noise_links_skipped():
    c = _corpus(_note("a.md", "Syntax Doc", "use [[wikilink]] like [[Page Title]]"))
    g = build_graph(c)
    assert g.dead_links == []          # illustrative literals, not dead links


def test_attachment_links_not_dead():
    c = _corpus(_note("a.md", "Doc", "see [[diagram.png]] and [[report.pdf]]"))
    g = build_graph(c)
    assert g.dead_links == []          # attachments, not dead note links


def test_strip_code_removes_fences_and_inline():
    assert "[[X]]" not in strip_code("`[[X]]`")
    assert "[[Y]]" not in strip_code("```\n[[Y]]\n```")
    assert "[[Z]]" in strip_code("plain [[Z]] link")


# --------------------------------------------------------------------------- #
# centrality + structure
# --------------------------------------------------------------------------- #

def test_pagerank_ranks_hub_highest():
    # star graph: everyone links to Hub
    notes = [_note("hub.md", "Hub", "central")]
    for i in range(5):
        notes.append(_note(f"s{i}.md", f"S{i}", "see [[Hub]]"))
    g = build_graph(_corpus(*notes))
    top = max(g.pagerank, key=g.pagerank.get)
    assert top == "hub.md"
    assert g.degree["hub.md"] == 5


def test_orphan_detection():
    c = _corpus(
        _note("a.md", "Alpha", "[[Beta]]"),
        _note("b.md", "Beta", "back to [[Alpha]]"),
        _note("lonely.md", "Lonely", "no links and nobody links here"),
    )
    rep = analyze(build_graph(c))
    assert rep["totals"]["orphans"] == 1
    assert "Lonely" in rep["orphans_sample"]


def test_communities_separate_disconnected_clusters():
    c = _corpus(
        _note("a.md", "A", "[[B]]"), _note("b.md", "B", "[[A]]"),
        _note("x.md", "X", "[[Y]]"), _note("y.md", "Y", "[[X]]"),
    )
    g = build_graph(c)
    # two disjoint pairs -> at least two communities
    assert len([cm for cm in g.communities if len(cm) > 1]) >= 2


def test_broker_counts_cross_domain_reach():
    c = _corpus(
        _note("bridge.md", "Bridge", "[[Ml]] and [[Cook]]", domain="meta"),
        _note("ml.md", "Ml", "x", domain="ml"),
        _note("cook.md", "Cook", "x", domain="cooking"),
    )
    g = build_graph(c)
    assert g.broker["bridge.md"] == 2          # touches ml + cooking


def test_bridge_gaps_finds_unconnected_sizable_domains():
    # two domains of 8 notes each with zero links between them
    notes = []
    for i in range(8):
        notes.append(_note(f"a{i}.md", f"A{i}", f"[[A{(i+1)%8}]]", domain="alpha"))
    for i in range(8):
        notes.append(_note(f"b{i}.md", f"B{i}", f"[[B{(i+1)%8}]]", domain="beta"))
    rep = analyze(build_graph(_corpus(*notes)), min_domain_size=8)
    pairs = {(g["a"], g["b"]) for g in rep["domain_bridge_gaps"]}
    assert ("alpha", "beta") in pairs


# --------------------------------------------------------------------------- #
# data-domain maintenance split
# --------------------------------------------------------------------------- #

def test_data_domain_orphans_split_from_knowledge_debt():
    c = _corpus(
        _note("k.md", "KnowledgeOrphan", "no links", domain="ml"),
        _note("d.md", "DataOrphan", "no links", domain="people"),
    )
    rep = analyze(build_graph(c), data_domains=frozenset({"people"}))
    m = rep["maintenance"]
    assert m["knowledge_orphans"] == 1 and m["data_orphans"] == 1
    assert "KnowledgeOrphan" in m["knowledge_orphans_sample"]
    assert "DataOrphan" not in m["knowledge_orphans_sample"]


# --------------------------------------------------------------------------- #
# report rendering
# --------------------------------------------------------------------------- #

def test_render_report_is_plain_markdown_no_frontmatter():
    c = _corpus(_note("a.md", "Alpha", "[[Beta]]"), _note("b.md", "Beta", "[[Alpha]]"))
    md = render_report(analyze(build_graph(c)))
    assert md.startswith("# Brain map")
    assert "---\ntype:" not in md          # no dense/YAML frontmatter
    assert "address:" not in md
    assert "## Top hubs (PageRank centrality)" in md
