# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Retrieval over a :class:`~lodestar_brain.corpus.Corpus`.

Retrieval is **bring-your-own**: implement the :class:`Retriever` protocol to plug
in any backend (embeddings, a vector DB, a hosted reranker). The built-in
:class:`BM25Retriever` needs zero extra dependencies and is the default — it is
also all the standalone agenda (graph/insight/roadmap) ever needs.

    from lodestar_brain import load_config, load_corpus
    from lodestar_brain.retrieval import BM25Retriever

    corpus = load_corpus(load_config())
    hits = BM25Retriever().index(corpus).search("contextual retrieval", k=5)
    for h in hits:
        print(h.rank, h.score, h.title)
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .corpus import Corpus, Note

# Unicode word tokenizer (letters/digits/underscore runs), lowercased.
_TOKEN = re.compile(r"\w+", re.UNICODE)

# Okapi BM25 parameters (the widely-used defaults).
BM25_K1 = 1.5
BM25_B = 0.75


def tokenize(text: str) -> list[str]:
    """Lowercase Unicode word tokenization — the shared tokenizer for indexing + queries."""
    return _TOKEN.findall(text.lower())


@dataclass
class Result:
    """One retrieval hit: the matched note, its score, rank, and a context snippet."""

    note: Note
    score: float
    rank: int = 0
    snippet: str = ""

    # convenience passthroughs so callers don't reach through .note for the basics
    @property
    def path(self) -> str:
        return self.note.path

    @property
    def title(self) -> str:
        return self.note.title

    @property
    def domain(self) -> str:
        return self.note.domain


@runtime_checkable
class Retriever(Protocol):
    """The bring-your-own retrieval contract.

    Implement these two methods over a Corpus to plug in your own backend. The
    agenda layers depend only on this protocol, never on a concrete backend."""

    def index(self, corpus: Corpus) -> "Retriever":
        """Build (or rebuild) the index over a corpus. Returns self for chaining."""
        ...

    def search(self, query: str, k: int = 5) -> list[Result]:
        """Return the top-``k`` results for ``query``, best first."""
        ...


class BM25Retriever:
    """Pure-Python Okapi BM25. Deterministic, zero extra dependencies.

    Indexes ``title + body`` per note; scores queries with the standard BM25
    formula. Ties break by note path for stable, reproducible ordering."""

    def __init__(self, k1: float = BM25_K1, b: float = BM25_B):
        self.k1 = k1
        self.b = b
        self._notes: list[Note] = []
        self._tf: list[dict] = []          # per-doc term frequencies
        self._len: list[int] = []          # per-doc token counts
        self._idf: dict = {}               # term -> inverse document frequency
        self._avgdl: float = 0.0

    @staticmethod
    def _doc_text(note: Note) -> str:
        # Title carries strong signal; include it alongside the body.
        return f"{note.title}\n{note.body}"

    def index(self, corpus: Corpus) -> "BM25Retriever":
        self._notes = list(corpus)
        self._tf = []
        self._len = []
        df: dict = {}
        for note in self._notes:
            counts: dict = {}
            for tok in tokenize(self._doc_text(note)):
                counts[tok] = counts.get(tok, 0) + 1
            self._tf.append(counts)
            self._len.append(sum(counts.values()))
            for term in counts:
                df[term] = df.get(term, 0) + 1
        n = len(self._notes)
        self._avgdl = (sum(self._len) / n) if n else 0.0
        # BM25 idf with the +1 inside the log so it is never negative.
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        return self

    def search(self, query: str, k: int = 5) -> list[Result]:
        terms = tokenize(query)
        if not self._notes or not terms or self._avgdl == 0.0:
            return []
        scored: list[tuple] = []
        for i, note in enumerate(self._notes):
            tf = self._tf[i]
            dl = self._len[i]
            score = 0.0
            for term in terms:
                f = tf.get(term, 0)
                if not f:
                    continue
                idf = self._idf.get(term, 0.0)
                denom = f + self.k1 * (1 - self.b + self.b * dl / self._avgdl)
                score += idf * (f * (self.k1 + 1)) / denom
            if score > 0:
                scored.append((score, note))
        # best score first; stable tie-break on path
        scored.sort(key=lambda x: (-x[0], x[1].path))
        return [
            Result(note=note, score=round(score, 4), rank=rank,
                   snippet=self._snippet(note, terms))
            for rank, (score, note) in enumerate(scored[:k], start=1)
        ]

    @staticmethod
    def _snippet(note: Note, terms: list[str], width: int = 160) -> str:
        body = note.body
        if not body:
            return ""
        low = body.lower()
        pos = -1
        for term in terms:
            p = low.find(term)
            if p != -1 and (pos == -1 or p < pos):
                pos = p
        if pos == -1:
            text = body[:width]
            return " ".join(text.split())
        start = max(0, pos - 40)
        end = start + width
        text = " ".join(body[start:end].split())
        return ("…" if start > 0 else "") + text + ("…" if end < len(body) else "")
