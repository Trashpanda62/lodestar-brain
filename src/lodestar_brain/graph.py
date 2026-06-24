# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""L4 — the knowledge graph (the "brain map").

Builds the wikilink graph over a :class:`~lodestar_brain.corpus.Corpus` and computes
its architecture:

  - **hubs**       — PageRank + degree centrality (the load-bearing notes)
  - **clusters**   — link-derived communities (label propagation)
  - **brokers**    — notes that reach the most *other* domains
  - **bridge gaps**— sizable domain pairs with ≤1 connecting link (structural holes)
  - **orphans**    — zero-degree (and near-orphan) notes
  - **dead links** — wikilinks that resolve to nothing

Pure-Python + deterministic. ``data_domains`` (from config) are split out of the
maintenance backlog: their orphans/dead-links are expected (records, not knowledge).
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .corpus import Corpus, parse_wikilinks

# --- link hygiene ----------------------------------------------------------- #

_FENCE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`]*`")
# illustrative literals (pages documenting the [[link]] syntax) + template tokens
_ILLUS = {
    "wikilink", "wikilinks", "link", "links", "page", "note", "target",
    "example", "...", "title", "filename", "tag", "page title", "note title",
}
_TEMPLATE = re.compile(r"YYYY|MM-DD|MM/DD|DD-MM|<[A-Za-z]")
# a link that ends in a non-markdown file extension is an attachment/embed, not a dead note
_ATTACHMENT = re.compile(
    r"\.(png|jpe?g|gif|svg|webp|bmp|pdf|canvas|excalidraw|mp4|mov|webm|mp3|wav|"
    r"xlsx?|docx?|pptx?|csv|zip|gz)$",
    re.IGNORECASE,
)


def strip_code(text: str) -> str:
    """Remove fenced + inline code so example ``[[links]]`` inside them aren't graph edges."""
    return _INLINE_CODE.sub(" ", _FENCE.sub(" ", text))


def _is_noise(target: str) -> bool:
    return target.strip().lower() in _ILLUS or bool(_TEMPLATE.search(target))


# --- graph structure -------------------------------------------------------- #

@dataclass
class Graph:
    """The computed link graph + centrality/community structures (keyed on note path)."""

    notes: list
    by_path: dict
    out_adj: dict                 # path -> set[path]   (directed)
    undirected: dict              # path -> set[path]
    dead_links: list              # (src_path, raw_target)
    pagerank: dict                # path -> float
    degree: dict                  # path -> int
    communities: list             # list[list[path]]
    broker: dict                  # path -> count of distinct other domains touched
    dom_nodes: dict               # domain -> list[path]
    dom_edges: dict               # (domain_a, domain_b) -> connecting note-pairs
    edge_count: int = 0


def _pagerank(paths, out_adj, d=0.85, iters=100, eps=1e-9):
    n = len(paths)
    if n == 0:
        return {}
    pr = {p: 1.0 / n for p in paths}
    for _ in range(iters):
        new = {p: (1.0 - d) / n for p in paths}
        dangling = 0.0
        for p in paths:
            outs = out_adj.get(p)
            if outs:
                share = d * pr[p] / len(outs)
                for t in outs:
                    new[t] += share
            else:
                dangling += d * pr[p] / n
        if dangling:
            for p in paths:
                new[p] += dangling
        total = sum(new.values()) or 1.0
        new = {p: v / total for p, v in new.items()}
        delta = max((abs(new[p] - pr[p]) for p in paths), default=0.0)
        pr = new
        if delta < eps:
            break
    return pr


def _label_prop(paths, undirected, iters=30):
    labels = {p: p for p in paths}
    ordered = sorted(paths)                     # deterministic
    for _ in range(iters):
        changed = 0
        for p in ordered:
            nbrs = undirected.get(p)
            if not nbrs:
                continue
            counts = Counter(labels[m] for m in nbrs)
            top = max(counts.values())
            best = sorted(lbl for lbl, c in counts.items() if c == top)[0]
            if labels[p] != best:
                labels[p] = best
                changed += 1
        if not changed:
            break
    comms = defaultdict(list)
    for p, lbl in labels.items():
        comms[lbl].append(p)
    return list(comms.values())


def build_graph(corpus: Corpus, *, data_domains=frozenset()) -> Graph:
    """Resolve every note's wikilinks into a directed + undirected graph and compute
    centrality, communities, broker scores, and domain adjacency. ``data_domains`` is
    accepted for symmetry but only affects the maintenance split in :func:`analyze`."""
    notes = list(corpus)
    by_path = {n.path: n for n in notes}
    out_adj: dict = defaultdict(set)
    undirected: dict = defaultdict(set)
    dead: list = []

    for note in notes:
        for raw in parse_wikilinks(strip_code(note.body)):
            if _is_noise(raw):
                continue
            target = corpus.resolve(raw)
            if target is None:
                if not _ATTACHMENT.search(raw.strip()):
                    dead.append((note.path, raw))
                continue
            if target.path == note.path:
                continue
            out_adj[note.path].add(target.path)
            undirected[note.path].add(target.path)
            undirected[target.path].add(note.path)

    paths = [n.path for n in notes]
    edge_count = sum(len(v) for v in out_adj.values())
    pr = _pagerank(paths, out_adj)
    deg = {p: len(undirected.get(p, ())) for p in paths}
    comms = _label_prop(paths, undirected)

    broker = {}
    for note in notes:
        doms = {by_path[m].domain for m in undirected.get(note.path, ())}
        doms.discard(note.domain)
        broker[note.path] = len(doms)

    dom_nodes: dict = defaultdict(list)
    for note in notes:
        dom_nodes[note.domain].append(note.path)

    # Count UNDIRECTED connecting note-pairs per domain pair (a reciprocal A<->B link
    # is one connection, not two) so thinly-linked pairs aren't read as well-connected.
    pairs: dict = defaultdict(set)
    for src in out_adj:
        ds = by_path[src].domain
        for tgt in out_adj[src]:
            dt = by_path[tgt].domain
            if ds != dt:
                pairs[tuple(sorted((ds, dt)))].add(frozenset((src, tgt)))
    dom_edges = {k: len(v) for k, v in pairs.items()}

    return Graph(
        notes=notes, by_path=by_path,
        out_adj=dict(out_adj), undirected=dict(undirected), dead_links=dead,
        pagerank=pr, degree=deg, communities=comms, broker=broker,
        dom_nodes=dict(dom_nodes), dom_edges=dom_edges, edge_count=edge_count,
    )


def analyze(graph: Graph, *, top: int = 25, min_domain_size: int = 8,
            data_domains=frozenset()) -> dict:
    """Reduce a :class:`Graph` to the report dict: hubs, brokers, clusters, bridge gaps,
    and the maintenance backlog (knowledge debt split from expected data-domain leaves)."""
    nodes = graph.by_path
    pr, deg = graph.pagerank, graph.degree
    orphans = sorted(p for p in nodes if deg[p] == 0)
    near = sorted(p for p in nodes if deg[p] == 1)

    def is_data(p):
        return nodes[p].domain in data_domains

    k_orph = [p for p in orphans if not is_data(p)]
    d_orph = [p for p in orphans if is_data(p)]
    k_dead = [(s, t) for s, t in graph.dead_links if nodes[s].domain not in data_domains]
    d_dead = [(s, t) for s, t in graph.dead_links if nodes[s].domain in data_domains]

    def topk(scores, k):
        return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:k]

    hubs_pr = [{"title": nodes[p].title, "domain": nodes[p].domain, "path": p,
                "pagerank": round(s, 5)} for p, s in topk(pr, top)]
    hubs_deg = [{"title": nodes[p].title, "domain": nodes[p].domain, "path": p,
                 "degree": deg[p]} for p, _ in topk(deg, top)]
    brokers = [{"title": nodes[p].title, "domain": nodes[p].domain,
                "touches": graph.broker[p], "degree": deg[p]}
               for p, _ in topk(graph.broker, top) if graph.broker[p] > 0]

    comm = []
    for c in sorted(graph.communities, key=len, reverse=True)[:20]:
        dc = Counter(nodes[p].domain for p in c)
        anchor = max(c, key=lambda p: pr[p])
        comm.append({"size": len(c), "top_domains": dc.most_common(3),
                     "anchor": nodes[anchor].title})

    sizable = sorted([d for d in graph.dom_nodes if len(graph.dom_nodes[d]) >= min_domain_size],
                     key=lambda d: -len(graph.dom_nodes[d]))
    gaps = []
    for i in range(len(sizable)):
        for j in range(i + 1, len(sizable)):
            a, b = sizable[i], sizable[j]
            e = graph.dom_edges.get(tuple(sorted((a, b))), 0)
            if e <= 1:
                gaps.append({"a": a, "sa": len(graph.dom_nodes[a]),
                             "b": b, "sb": len(graph.dom_nodes[b]), "edges": e})
    gaps.sort(key=lambda g: -(g["sa"] + g["sb"]))

    return {
        "totals": {
            "notes": len(nodes), "edges": graph.edge_count, "dead_links": len(graph.dead_links),
            "orphans": len(orphans), "near_orphans": len(near),
            "communities": len(graph.communities), "domains": len(graph.dom_nodes),
        },
        "top_hubs_pagerank": hubs_pr,
        "top_hubs_degree": hubs_deg,
        "top_brokers": brokers,
        "communities": comm,
        "domain_bridge_gaps": gaps[:30],
        "maintenance": {
            "knowledge_orphans": len(k_orph), "data_orphans": len(d_orph),
            "knowledge_dead_links": len(k_dead), "data_dead_links": len(d_dead),
            "knowledge_orphans_sample": [nodes[p].title for p in k_orph[:50]],
            "knowledge_dead_sample": [{"in": nodes[s].title, "link": t} for s, t in k_dead[:50]],
        },
        "orphans_sample": [nodes[p].title for p in orphans[:60]],
    }


def render_report(report: dict) -> str:
    """Render the analyze() dict as a plain-Markdown brain map (no frontmatter — written
    to the state dir, never into the user's note corpus)."""
    t = report["totals"]
    L: list = []
    L.append("# Brain map")
    L.append("")
    L.append("Machine-generated by `lodestar graph` — regenerate, do not hand-edit.")
    L.append("")
    L.append("## Totals")
    L.append(f"notes {t['notes']} · links {t['edges']} · dead-links {t['dead_links']} · "
             f"orphans {t['orphans']} · near-orphans {t['near_orphans']} · "
             f"clusters {t['communities']} · domains {t['domains']}")
    L.append("")
    L.append("## Top hubs (PageRank centrality)")
    for i, h in enumerate(report["top_hubs_pagerank"][:20], 1):
        L.append(f"{i}. [[{h['title']}]] · {h['domain']} · pr={h['pagerank']:.4f}")
    L.append("")
    L.append("## Top hubs (raw degree)")
    for i, h in enumerate(report["top_hubs_degree"][:15], 1):
        L.append(f"{i}. [[{h['title']}]] · {h['domain']} · deg={h['degree']}")
    L.append("")
    L.append("## Top brokers (most cross-domain reach)")
    for h in report["top_brokers"][:15]:
        L.append(f"- [[{h['title']}]] · {h['domain']} · touches {h['touches']} other domains "
                 f"(deg {h['degree']})")
    if not report["top_brokers"]:
        L.append("- none")
    L.append("")
    L.append("## Dense clusters (link communities)")
    for c in report["communities"][:12]:
        doms = ", ".join(f"{d}:{n}" for d, n in c["top_domains"])
        L.append(f"- {c['size']} notes · anchor [[{c['anchor']}]] · {doms}")
    L.append("")
    L.append("## Bridge gaps (sizable domain pairs with ≤1 connecting link)")
    if report["domain_bridge_gaps"]:
        for g in report["domain_bridge_gaps"][:20]:
            L.append(f"- **{g['a']}** ({g['sa']}) ↮ **{g['b']}** ({g['sb']}): {g['edges']} links")
    else:
        L.append("- none — every sizable domain pair is connected")
    L.append("")
    m = report["maintenance"]
    L.append("## Maintenance backlog")
    L.append(f"**Knowledge debt (hand-fixable): {m['knowledge_orphans']} orphans · "
             f"{m['knowledge_dead_links']} dead links.**")
    if m["data_orphans"] or m["data_dead_links"]:
        L.append(f"Plus {m['data_orphans']} orphan + {m['data_dead_links']} dead in data domains "
                 f"(expected records, not debt).")
    L.append("")
    if m["knowledge_orphans_sample"]:
        L.append("### Knowledge orphans (connect or retire)")
        for title in m["knowledge_orphans_sample"][:40]:
            L.append(f"- {title}")
        L.append("")
    if m["knowledge_dead_sample"]:
        L.append("### Knowledge dead links (fix or de-link)")
        for d in m["knowledge_dead_sample"][:40]:
            L.append(f"- in [[{d['in']}]] → `{d['link']}`")
        L.append("")
    return "\n".join(L)
