# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""The ``lodestar`` command-line entry point.

Commands: ``info`` (summarize the corpus), ``search`` (BM25), ``graph`` (L4),
``insights`` (L6), ``roadmap`` (L8 → AGENDA.md), ``run`` (the whole chain), and
``demo`` (run over the bundled sample vault — zero setup).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from importlib import resources
from pathlib import Path

from . import __version__
from .config import ConfigError, PriorityTopic, from_dict, load_config
from .corpus import load_corpus
from .graph import analyze, build_graph, render_report
from .insight import compute_insights, render_insights
from .pipeline import analyze_vault, write_outputs
from .retrieval import BM25Retriever
from .roadmap import derive, domain_metrics, render_agenda
from . import outcome, self_tune


def _cmd_info(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    corpus = load_corpus(config)
    by_domain = Counter(n.domain for n in corpus)
    print(f"lodestar-brain {__version__}")
    print(f"  config      : {config.source_path}")
    print(f"  corpus_dir  : {config.corpus_dir}")
    print(f"  state_dir   : {config.state_dir}")
    print(f"  retrieval   : {config.retrieval.backend}")
    print(f"  notes       : {len(corpus)}")
    print(f"  domains     : {len(by_domain)}")
    if config.priority_topics:
        names = ", ".join(t.name for t in config.priority_topics)
        print(f"  priorities  : {names}")
    else:
        print("  priorities  : (none — curiosity mode)")
    if by_domain:
        top = ", ".join(f"{d}({c})" for d, c in by_domain.most_common(8))
        print(f"  top domains : {top}")
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    corpus = load_corpus(config)
    results = BM25Retriever().index(corpus).search(args.query, k=args.k)
    if not results:
        print("no matches")
        return 0
    for r in results:
        print(f"{r.rank:2}. [{r.score:7.3f}] {r.title}  ({r.domain})")
        print(f"      {r.path}")
        if r.snippet:
            print(f"      {r.snippet}")
    return 0


def _cmd_graph(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    corpus = load_corpus(config)
    graph = build_graph(corpus, data_domains=config.data_domains)
    report = analyze(graph, top=args.top, data_domains=config.data_domains)
    config.state_dir.mkdir(parents=True, exist_ok=True)
    json_path = config.state_dir / "graph.json"
    md_path = config.state_dir / "brain-map.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_report(report), encoding="utf-8")
    t = report["totals"]
    print(f"notes {t['notes']} · links {t['edges']} · orphans {t['orphans']} · "
          f"dead {t['dead_links']} · clusters {t['communities']} · domains {t['domains']}")
    if report["top_hubs_pagerank"]:
        print(f"top hub:  {report['top_hubs_pagerank'][0]['title']}")
    if report["top_brokers"]:
        print(f"top broker: {report['top_brokers'][0]['title']}")
    if report["domain_bridge_gaps"]:
        g = report["domain_bridge_gaps"][0]
        print(f"biggest gap: {g['a']} ↮ {g['b']} ({g['edges']} links)")
    km = report["maintenance"]
    print(f"knowledge debt: {km['knowledge_orphans']} orphans · {km['knowledge_dead_links']} dead links")
    print(f"wrote {md_path}")
    print(f"wrote {json_path}")
    return 0


def _cmd_insights(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    corpus = load_corpus(config)
    report = analyze(build_graph(corpus, data_domains=config.data_domains),
                     data_domains=config.data_domains)
    insights = compute_insights(report, corpus, today=date.today(),
                                data_domains=config.data_domains)
    config.state_dir.mkdir(parents=True, exist_ok=True)
    json_path = config.state_dir / "insights.json"
    md_path = config.state_dir / "insights.md"
    json_path.write_text(json.dumps(insights, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_insights(insights), encoding="utf-8")
    t = insights["totals"]
    print(f"synthesis-candidates {t['synthesis_candidates']} · "
          f"aging-authority {t['aging_authority']} · stalled-inquiry {t['stalled_inquiry']}")
    for s in insights["synthesis_candidates"][:5]:
        print(f"  bridge: {s['a']} <-> {s['b']} ({s['edges']} links)")
    print(f"wrote {md_path}")
    return 0


def _cmd_roadmap(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    corpus = load_corpus(config)
    graph = build_graph(corpus, data_domains=config.data_domains)
    report = analyze(graph, data_domains=config.data_domains)
    insights = compute_insights(report, corpus, today=date.today(),
                                data_domains=config.data_domains)
    goals = derive(graph, data_domains=config.data_domains,
                   machinery_domains=config.machinery_domains,
                   priority_topics=config.priority_topics)
    curiosity_mode = not config.priority_topics
    config.state_dir.mkdir(parents=True, exist_ok=True)
    json_path = config.state_dir / "roadmap.json"
    agenda_path = config.state_dir / "AGENDA.md"
    json_path.write_text(json.dumps({"goals": goals}, indent=2, ensure_ascii=False), encoding="utf-8")
    agenda_path.write_text(
        render_agenda(goals, insights, top=args.top, curiosity_mode=curiosity_mode),
        encoding="utf-8")
    by_type = Counter(g["type"] for g in goals)
    print(f"{len(goals)} goals — " + " · ".join(f"{t} {c}" for t, c in sorted(by_type.items()))
          + (" · curiosity mode" if curiosity_mode else ""))
    for g in goals[:8]:
        print(f"  [{g['priority']:6.1f}] {g['title']}")
    print(f"wrote {agenda_path}")
    return 0


def _print_agenda_summary(analysis) -> None:
    by_type = Counter(g["type"] for g in analysis.goals)
    print(f"{len(analysis.goals)} goals — "
          + " · ".join(f"{t} {c}" for t, c in sorted(by_type.items()))
          + (" · curiosity mode" if analysis.curiosity_mode else ""))
    for g in analysis.goals[:8]:
        print(f"  [{g['priority']:6.1f}] {g['title']}")
    ti = analysis.insights.get("totals", {})
    print(f"insights: synthesis {ti.get('synthesis_candidates', 0)} · "
          f"aging {ti.get('aging_authority', 0)} · stalled {ti.get('stalled_inquiry', 0)}")


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    overrides = self_tune.load_overrides(config.state_dir)
    analysis = analyze_vault(config, weight_overrides=overrides)
    metrics = domain_metrics(analysis.graph)

    # L9 — attribute the PRIOR run's agenda against the current graph ("did it pay off?")
    prev = outcome.last_snapshot(config.state_dir)
    if prev is not None and prev.get("goals"):
        per_goal, by_type = outcome.attribute(prev, metrics, analysis.graph.dom_edges)
        totals = {"notes": len(analysis.graph.by_path), "edges": analysis.graph.edge_count,
                  "orphans": analysis.report["totals"]["orphans"]}
        summary = outcome.summarize(prev, per_goal, by_type, totals)
        acted, ignored = summary["acted_on"], summary["ignored"]
        print(f"since last run ({summary['since']}): "
              f"acted on {len(acted)}/{len(per_goal)} prior goals"
              + (f" · {summary['action_rate']:.0%} action rate" if summary["action_rate"] is not None else ""))
        for r in acted[:6]:
            print(f"  ✓ {r['id']} — {r['detail']}")
        if ignored:
            print(f"  ({len(ignored)} not acted on: " + ", ".join(r["id"] for r in ignored[:4])
                  + (" …" if len(ignored) > 4 else "") + ")")

    written = write_outputs(config, analysis, top=args.top)
    # snapshot THIS run's agenda for the next run to grade
    snap = outcome.build_snapshot(analysis.goals, metrics, analysis.graph, date.today().isoformat())
    outcome.append_snapshot(config.state_dir, snap)

    t = analysis.report["totals"]
    print(f"notes {t['notes']} · links {t['edges']} · orphans {t['orphans']} · "
          f"clusters {t['communities']} · domains {t['domains']}")
    _print_agenda_summary(analysis)
    if overrides:
        print("self-tune: weight overrides active — " +
              ", ".join(f"{k}={v}" for k, v in sorted(overrides.items())))
    print(f"wrote {written['AGENDA.md']}")
    return 0


def _cmd_tune(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    if args.reset:
        self_tune.reset(config.state_dir)
        print("self-tune: overrides reset to defaults")
        return 0
    overrides = self_tune.load_overrides(config.state_dir)
    history = outcome.load_history(config.state_dir)
    proposals, basis = self_tune.compute_proposals(history, overrides)
    if basis["status"] == "skipped_no_signal":
        print(f"self-tune: no signal yet — {basis.get('note', '')}")
        print(f"  ({len(history)} run(s) recorded; run `lodestar run` across a few sessions as you act on the agenda)")
        return 0
    if not proposals:
        print(f"self-tune: no change — every goal type is acted on near the average "
              f"({basis['mean_action_rate']:.0%})")
        return 0
    print(f"self-tune proposals (mean action rate {basis['mean_action_rate']:.0%}):")
    for p in proposals:
        print(f"  {p['type']}: {p['from']} → {p['to']}  ({p['reason']})")
    if args.apply:
        self_tune.apply_proposals(config.state_dir, proposals, overrides)
        print("applied → weights take effect on the next `lodestar run`")
    else:
        print("re-run with --apply to adopt (gated; nothing changed)")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    """Run the full chain over the bundled sample vault and print the agenda — zero setup."""
    sample = resources.files("lodestar_brain").joinpath("sample", "notes")
    corpus = load_corpus(corpus_dir=Path(str(sample)))
    # the sample declares a 'journal' domain you "care about" so alignment fires
    config = from_dict({"corpus_dir": str(sample), "state_dir": str(sample),
                        "priority_topics": [{"name": "My current focus", "domains": ["journal"]}]},
                       base_dir=Path(str(sample)).parent)
    # build directly so we never write into package data
    from .graph import build_graph as _bg
    graph = _bg(corpus)
    report = analyze(graph)
    insights = compute_insights(report, corpus, today=date.today())
    goals = derive(graph, priority_topics=config.priority_topics)
    print(render_agenda(goals, insights, curiosity_mode=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lodestar",
        description="A self-directing second brain over your markdown notes.",
    )
    parser.add_argument(
        "--version", action="version", version=f"lodestar-brain {__version__}"
    )
    sub = parser.add_subparsers(dest="command")

    info = sub.add_parser("info", help="load the config and summarize the corpus")
    info.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    info.set_defaults(func=_cmd_info)

    search = sub.add_parser("search", help="BM25 search over the corpus")
    search.add_argument("query", help="search query")
    search.add_argument("-k", type=int, default=5, help="number of results (default: 5)")
    search.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    search.set_defaults(func=_cmd_search)

    graph = sub.add_parser("graph", help="compute the knowledge graph (the brain map)")
    graph.add_argument("--top", type=int, default=25, help="hubs/brokers to keep (default: 25)")
    graph.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    graph.set_defaults(func=_cmd_graph)

    insights = sub.add_parser("insights", help="surface emergent observations (L6 digest)")
    insights.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    insights.set_defaults(func=_cmd_insights)

    roadmap = sub.add_parser("roadmap", help="derive the ranked agenda + write AGENDA.md (L8)")
    roadmap.add_argument("--top", type=int, default=None, help="cap goals shown in AGENDA.md")
    roadmap.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    roadmap.set_defaults(func=_cmd_roadmap)

    run = sub.add_parser("run", help="run the whole chain (graph + insights + agenda)")
    run.add_argument("--top", type=int, default=None, help="cap goals shown in AGENDA.md")
    run.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    run.set_defaults(func=_cmd_run)

    demo = sub.add_parser("demo", help="run over the bundled sample vault (zero setup)")
    demo.set_defaults(func=_cmd_demo)

    tune = sub.add_parser("tune", help="L9: self-tune category weights from what you act on")
    tune.add_argument("--apply", action="store_true", help="adopt the proposed weight changes (gated)")
    tune.add_argument("--reset", action="store_true", help="clear all weight overrides")
    tune.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    tune.set_defaults(func=_cmd_tune)
    return parser


def main(argv=None) -> int:
    # Make console output Unicode-safe on legacy code-page terminals (e.g. Windows
    # cp1252) so report glyphs never crash the CLI.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 0
    return func(args)


if __name__ == "__main__":
    raise SystemExit(main())
