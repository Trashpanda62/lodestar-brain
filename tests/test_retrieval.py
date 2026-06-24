# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Tests for the pure-Python BM25 retriever + the Retriever protocol."""
from __future__ import annotations

from pathlib import Path

from lodestar_brain.corpus import Corpus, Note, load_corpus
from lodestar_brain.retrieval import BM25Retriever, Result, Retriever, tokenize


def _note(path, title, body):
    return Note(path=path, abs_path=Path(path), domain="d", title=title, stem=title.lower(), body=body)


def _corpus(*notes):
    return Corpus(list(notes), root=Path("."))


# --------------------------------------------------------------------------- #
# tokenize
# --------------------------------------------------------------------------- #

def test_tokenize_lowercases_and_splits():
    assert tokenize("Hello, World! foo_bar") == ["hello", "world", "foo_bar"]


def test_tokenize_unicode():
    assert tokenize("café Über") == ["café", "über"]


def test_tokenize_empty():
    assert tokenize("   !!! ") == []


# --------------------------------------------------------------------------- #
# BM25 ranking
# --------------------------------------------------------------------------- #

def test_search_ranks_relevant_first():
    c = _corpus(
        _note("a.md", "Neural Networks", "deep learning with backpropagation and gradients"),
        _note("b.md", "Cooking", "how to bake sourdough bread at home"),
        _note("c.md", "Backprop", "backpropagation is the core training algorithm"),
    )
    r = BM25Retriever().index(c)
    hits = r.search("backpropagation training")
    assert hits[0].path == "c.md"          # most on-topic
    assert {h.path for h in hits} == {"a.md", "c.md"}   # cooking note excluded (no term match)


def test_title_contributes_to_score():
    c = _corpus(
        _note("t.md", "Kubernetes", "container orchestration platform"),
        _note("o.md", "Other", "a note that merely mentions kubernetes once in passing"),
    )
    hits = BM25Retriever().index(c).search("kubernetes")
    # the note with the term in the (short) title scores higher than a long body mention
    assert hits[0].path == "t.md"


def test_k_limits_results():
    c = _corpus(*[_note(f"{i}.md", f"Doc {i}", "alpha beta gamma") for i in range(10)])
    assert len(BM25Retriever().index(c).search("alpha", k=3)) == 3


def test_result_fields_and_rank():
    c = _corpus(_note("a.md", "Alpha", "alpha content here"))
    hits = BM25Retriever().index(c).search("alpha")
    h = hits[0]
    assert isinstance(h, Result)
    assert h.rank == 1
    assert h.score > 0
    assert h.path == "a.md" and h.title == "Alpha" and h.domain == "d"


def test_snippet_centers_on_match():
    body = "lorem ipsum " * 20 + "the SPECIALTERM appears here " + "dolor sit " * 20
    c = _corpus(_note("a.md", "Doc", body))
    h = BM25Retriever().index(c).search("specialterm")[0]
    assert "specialterm" in h.snippet.lower()


def test_no_match_returns_empty():
    c = _corpus(_note("a.md", "Alpha", "alpha beta"))
    assert BM25Retriever().index(c).search("nonexistentterm") == []


def test_empty_query_or_corpus():
    assert BM25Retriever().index(_corpus()).search("anything") == []
    c = _corpus(_note("a.md", "Alpha", "content"))
    assert BM25Retriever().index(c).search("") == []


def test_deterministic_tie_break_by_path():
    # identical content -> identical score -> stable order by path
    c = _corpus(
        _note("z.md", "Same", "identical body text"),
        _note("a.md", "Same", "identical body text"),
    )
    hits = BM25Retriever().index(c).search("identical")
    assert [h.path for h in hits] == ["a.md", "z.md"]


def test_idf_rewards_rare_terms():
    # 'rare' appears in 1 doc, 'common' in all 3 -> a 'rare' match should outrank a 'common' match
    c = _corpus(
        _note("rare.md", "R", "rare common"),
        _note("c1.md", "C1", "common common"),
        _note("c2.md", "C2", "common"),
    )
    hits = BM25Retriever().index(c).search("rare common")
    assert hits[0].path == "rare.md"


# --------------------------------------------------------------------------- #
# protocol conformance + integration
# --------------------------------------------------------------------------- #

def test_bm25_satisfies_retriever_protocol():
    assert isinstance(BM25Retriever(), Retriever)


def test_index_returns_self_for_chaining():
    r = BM25Retriever()
    assert r.index(_corpus(_note("a.md", "A", "x"))) is r


def test_integration_over_loaded_corpus(tmp_path):
    root = tmp_path / "notes"
    (root / "ml").mkdir(parents=True)
    (root / "ml" / "transformers.md").write_text(
        "---\ntitle: Transformers\n---\nattention is all you need", encoding="utf-8")
    (root / "ml" / "rnn.md").write_text("recurrent networks process sequences", encoding="utf-8")
    corpus = load_corpus(corpus_dir=root)
    hits = BM25Retriever().index(corpus).search("attention")
    assert hits and hits[0].title == "Transformers"
