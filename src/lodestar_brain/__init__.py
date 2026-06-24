# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""lodestar-brain — a self-directing second brain over your markdown notes.

Reads any folder of Markdown, builds a knowledge graph, and derives a ranked
agenda of what to grow, bridge, and fix next. Execution is bring-your-own: the
output is the agenda, which you (or your own LLM) act on.

Public surface (grows slice by slice):
    LodestarConfig, load_config   — configuration
    Corpus, Note, load_corpus     — the markdown corpus
"""
from __future__ import annotations

__version__ = "0.2.0"

from .config import (
    ConfigError,
    LodestarConfig,
    PriorityTopic,
    RetrievalConfig,
    find_config,
    from_dict,
    load_config,
)
from .corpus import Corpus, Note, load_corpus, parse_frontmatter, parse_wikilinks
from .graph import Graph, analyze, build_graph, render_report
from .insight import compute_insights, render_insights
from .outcome import attribute, build_snapshot, summarize
from .retrieval import BM25Retriever, Result, Retriever, tokenize
from .roadmap import apply_weight_overrides, derive, prioritize, render_agenda, suggested_steps
from .self_tune import compute_proposals

__all__ = [
    "__version__",
    # config
    "LodestarConfig",
    "PriorityTopic",
    "RetrievalConfig",
    "ConfigError",
    "load_config",
    "find_config",
    "from_dict",
    # corpus
    "Corpus",
    "Note",
    "load_corpus",
    "parse_frontmatter",
    "parse_wikilinks",
    # retrieval
    "Retriever",
    "Result",
    "BM25Retriever",
    "tokenize",
    # graph (L4)
    "Graph",
    "build_graph",
    "analyze",
    "render_report",
    # insight (L6) + renderer (L7)
    "compute_insights",
    "render_insights",
    # roadmap (L8)
    "derive",
    "prioritize",
    "suggested_steps",
    "render_agenda",
    "apply_weight_overrides",
    # outcome + self-tune (L9)
    "build_snapshot",
    "attribute",
    "summarize",
    "compute_proposals",
]
