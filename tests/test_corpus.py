# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Tests for the tolerant markdown corpus reader."""
from __future__ import annotations

from pathlib import Path

import pytest

from lodestar_brain.corpus import (
    Corpus,
    Note,
    load_corpus,
    parse_frontmatter,
    parse_wikilinks,
)


# --------------------------------------------------------------------------- #
# frontmatter
# --------------------------------------------------------------------------- #

def test_frontmatter_basic():
    fm, body = parse_frontmatter("---\ntitle: Hello\ndomain: x\n---\nbody here")
    assert fm == {"title": "Hello", "domain": "x"}
    assert body == "body here"


def test_frontmatter_absent():
    fm, body = parse_frontmatter("# just a heading\ntext")
    assert fm == {}
    assert body == "# just a heading\ntext"


def test_frontmatter_malformed_yaml_degrades():
    # invalid YAML inside the fence -> empty dict, body preserved, no raise
    fm, body = parse_frontmatter("---\ntitle: : broken: :\n---\nbody")
    assert fm == {}
    assert body == "body"


def test_frontmatter_unclosed_fence_is_body():
    text = "---\ntitle: Hello\nno closing fence"
    fm, body = parse_frontmatter(text)
    assert fm == {}
    assert body == text


def test_frontmatter_non_mapping_degrades():
    fm, body = parse_frontmatter("---\n- just\n- a\n- list\n---\nbody")
    assert fm == {}
    assert body == "body"


def test_frontmatter_utf8_bom_stripped():
    # leading BOM must not hide the frontmatter fence (recurring real-world failure)
    fm, body = parse_frontmatter("﻿---\ntitle: X\n---\nbody")
    assert fm == {"title": "X"}
    assert body == "body"


def test_corpus_reads_bom_file(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    (root / "bom.md").write_bytes(
        "﻿---\ntitle: With BOM\n---\nbody".encode("utf-8")
    )
    corpus = load_corpus(corpus_dir=root)
    note = next(iter(corpus))
    assert note.title == "With BOM"        # frontmatter parsed despite BOM
    assert note.body == "body"             # fence did not leak into body


# --------------------------------------------------------------------------- #
# wikilinks
# --------------------------------------------------------------------------- #

def test_wikilinks_variants():
    body = "see [[Alpha]] and [[Beta|the second]] and [[Gamma#section]] and ![[Delta]]"
    assert parse_wikilinks(body) == ["Alpha", "Beta", "Gamma", "Delta"]


def test_wikilinks_dedup_preserves_order():
    assert parse_wikilinks("[[A]] [[B]] [[A]]") == ["A", "B"]


def test_wikilinks_none():
    assert parse_wikilinks("no links here") == []


def test_wikilinks_in_code_are_counted_documented_policy():
    # Pinned policy: S1 counts links inside code regions; the graph layer (S3)
    # strips code before edge-building. This test documents the contract.
    assert parse_wikilinks("`[[InCode]]` and [[Real]]") == ["InCode", "Real"]


# --------------------------------------------------------------------------- #
# corpus loading + domain/title fallbacks
# --------------------------------------------------------------------------- #

def _vault(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    (root / "ml").mkdir(parents=True)
    (root / "ml" / "neural-nets.md").write_text(
        "---\ntitle: Neural Networks\naliases: [NNs, nets]\n---\nlink to [[Backprop]]",
        encoding="utf-8",
    )
    (root / "ml" / "backprop.md").write_text("# Backprop\nno frontmatter", encoding="utf-8")
    (root / "index.md").write_text("top level note", encoding="utf-8")
    return root


def test_load_corpus_counts(tmp_path):
    corpus = load_corpus(corpus_dir=_vault(tmp_path))
    assert len(corpus) == 3
    assert isinstance(corpus, Corpus)


def test_domain_from_folder_and_root(tmp_path):
    corpus = load_corpus(corpus_dir=_vault(tmp_path))
    by_path = {n.path: n for n in corpus}
    assert by_path["ml/neural-nets.md"].domain == "ml"
    assert by_path["index.md"].domain == "root"   # top-level -> "root"


def test_title_and_alias_fallbacks(tmp_path):
    corpus = load_corpus(corpus_dir=_vault(tmp_path))
    by_path = {n.path: n for n in corpus}
    assert by_path["ml/neural-nets.md"].title == "Neural Networks"
    assert by_path["ml/backprop.md"].title == "backprop"   # falls back to stem
    assert by_path["ml/neural-nets.md"].aliases == ["NNs", "nets"]


def test_resolver(tmp_path):
    corpus = load_corpus(corpus_dir=_vault(tmp_path))
    assert corpus.resolve("Neural Networks").path == "ml/neural-nets.md"   # by title
    assert corpus.resolve("backprop").path == "ml/backprop.md"             # by stem
    assert corpus.resolve("nets").path == "ml/neural-nets.md"              # by alias
    assert corpus.resolve("ml/backprop").path == "ml/backprop.md"          # by path
    assert corpus.resolve("ml/backprop.md").path == "ml/backprop.md"       # by path+ext
    assert corpus.resolve("Nonexistent") is None                          # dead link


def test_resolver_qualified_unresolved_is_dead_not_guessed():
    # a qualified link that doesn't path-resolve must NOT fall back to a
    # same-named note in another folder (that would manufacture a wrong edge)
    notes = [
        Note(path="alpha/note.md", abs_path=Path("alpha/note.md"), domain="alpha",
             title="Note", stem="note"),
        Note(path="beta/note.md", abs_path=Path("beta/note.md"), domain="beta",
             title="Note", stem="note"),
    ]
    corpus = Corpus(notes, root=Path("."))
    assert corpus.resolve("gamma/note") is None        # qualified + unresolved -> dead
    assert corpus.resolve("note").path == "alpha/note.md"  # unqualified -> first-writer (OK)


def test_note_is_hashable():
    n1 = Note(path="a.md", abs_path=Path("a.md"), domain="root", title="A", stem="a")
    n2 = Note(path="a.md", abs_path=Path("a.md"), domain="root", title="A", stem="a")
    s = {n1, n2}
    assert len(s) == 2          # identity equality: distinct objects, both hashable
    assert {n1: 1}[n1] == 1     # usable as dict key (graph layer needs this)


def test_links_resolved_through_corpus(tmp_path):
    corpus = load_corpus(corpus_dir=_vault(tmp_path))
    nn = next(n for n in corpus if n.path == "ml/neural-nets.md")
    assert nn.links == ["Backprop"]
    assert corpus.resolve(nn.links[0]).path == "ml/backprop.md"


def test_load_corpus_skips_state_dir(tmp_path):
    root = _vault(tmp_path)
    state = root / ".lodestar"
    state.mkdir()
    (state / "report.md").write_text("generated output, must be ignored", encoding="utf-8")
    corpus = load_corpus(corpus_dir=root, state_dir=state)
    assert "report.md" not in {Path(n.path).name for n in corpus}
    assert len(corpus) == 3


def test_load_corpus_skips_hidden(tmp_path):
    root = _vault(tmp_path)
    hidden = root / ".obsidian"
    hidden.mkdir()
    (hidden / "workspace.md").write_text("editor state", encoding="utf-8")
    corpus = load_corpus(corpus_dir=root)
    assert len(corpus) == 3


def test_missing_corpus_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_corpus(corpus_dir=tmp_path / "does-not-exist")
