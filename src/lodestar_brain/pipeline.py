# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""The end-to-end pipeline: corpus → graph (L4) → insights (L6) → roadmap (L8).

Runs the whole chain in-process, passing objects between stages (no JSON round-trip).
:func:`analyze_vault` is the one-call facade; the CLI's ``run`` command wraps it and
writes the report files.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from .corpus import load_corpus
from .graph import analyze, build_graph, render_report
from .insight import compute_insights, render_insights
from .roadmap import derive, render_agenda


@dataclass
class VaultAnalysis:
    """Everything the brain computed about a vault, in one object."""

    corpus: object
    graph: object
    report: dict
    insights: dict
    goals: list
    curiosity_mode: bool


def analyze_vault(config, *, today: date | None = None, weight_overrides=None) -> VaultAnalysis:
    """Run corpus → graph → insights → roadmap and return the results (no files written).

    ``weight_overrides`` (from L9 self-tuning) adjust the roadmap's category weights."""
    today = today or date.today()
    corpus = load_corpus(config)
    graph = build_graph(corpus, data_domains=config.data_domains)
    report = analyze(graph, data_domains=config.data_domains)
    insights = compute_insights(report, corpus, today=today, data_domains=config.data_domains)
    goals = derive(graph,
                   data_domains=config.data_domains,
                   machinery_domains=config.machinery_domains,
                   priority_topics=config.priority_topics,
                   weight_overrides=weight_overrides)
    return VaultAnalysis(corpus=corpus, graph=graph, report=report, insights=insights,
                         goals=goals, curiosity_mode=not config.priority_topics)


def write_outputs(config, analysis: VaultAnalysis, *, top=None) -> dict:
    """Write every report to the configured state dir. Returns {name: path}."""
    state = config.state_dir
    state.mkdir(parents=True, exist_ok=True)
    paths = {
        "graph.json": json.dumps(analysis.report, indent=2, ensure_ascii=False),
        "brain-map.md": render_report(analysis.report),
        "insights.json": json.dumps(analysis.insights, indent=2, ensure_ascii=False),
        "insights.md": render_insights(analysis.insights),
        "roadmap.json": json.dumps({"goals": analysis.goals}, indent=2, ensure_ascii=False),
        "AGENDA.md": render_agenda(analysis.goals, analysis.insights, top=top,
                                   curiosity_mode=analysis.curiosity_mode),
    }
    written = {}
    for name, content in paths.items():
        p = state / name
        p.write_text(content, encoding="utf-8")
        written[name] = p
    return written
