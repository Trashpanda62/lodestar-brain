# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""L8 — the self-directing brain: derive the brain's OWN agenda of what to grow next.

L4 maps the graph; L6 notices defects; **L8 sets direction.** It forms knowledge GOALS
from the shape of the graph and ranks them into an agenda:

  * **sparse_domain** — a high-value (central/load-bearing) but THIN domain → grow it.
  * **bridge**        — two sizable high-value domains with ≤1 connecting link → connect.
  * **near_orphan**   — a domain carrying a cluster of barely-linked notes → integrate.
  * **alignment**     — a domain you flagged a priority (``priority_topics``) that is thin
                        → grow it to support what matters (lifted by a base-value floor).

Scoring (all in [0,1]): ``score = value × gap × category_weight × 100``.
  value = 0.5·centrality + 0.3·inbound-dependence + 0.2·reach, normalized across knowledge
          domains (intensive — a small load-bearing domain scores high; size alone doesn't).
  gap   = the deficiency magnitude (sparsity / structural-hole / fragmentation).

Final ``priority = score × alignment-multiplier`` (a priority-backed growth goal is boosted).
With no ``priority_topics`` the brain runs in pure **curiosity mode** (graph shape only).

The agenda is the OUTPUT — there is no executor, no approval gate, no state machine.
A human (or your own agent) acts on it. ``suggested_steps`` offers a by-hand checklist.
"""
from __future__ import annotations

from collections import defaultdict

PARAMS = {
    "target_notes": 15,          # a "healthy" knowledge-domain size
    "min_notes": 2,              # a 1-note domain is a stray, not a growth goal
    "target_density": 1.5,       # healthy internal links-per-note
    "min_gap": 0.2,              # don't flag a near-healthy domain
    "value_floor": 0.12,         # min normalized value to count as "high-value"
    "min_bridge_domain": 8,      # "sizable" domain for a structural hole
    "min_near_orphans": 3,       # a cluster of barely-linked notes, not one
    "max_bridge_goals": 6,
    "max_near_orphan_goals": 8,
    "bridge_min_shared": 2,      # require ≥N shared real knowledge neighbors to bridge
    "superhub_degree": 12,       # a domain wired to >N others is a connector, not a topical endpoint
    "venture_target_notes": 10,  # a priority-topic domain should hold ~this many notes
    "project_base_value": 0.4,   # value floor for a priority domain (real focus the graph misses)
    "max_alignment_goals": 8,
    "align_backed_boost": 0.2,   # a priority-backed growth goal: +20% priority (×weight)
    "align_boost_cap": 0.4,      # cap the alignment boost at +40%
    "value_weights": {"pr": 0.5, "dep": 0.3, "reach": 0.2},
    "category_weights": {"sparse_domain": 1.0, "alignment": 1.0, "bridge": 0.6, "near_orphan": 0.5},
}


# --- helpers ---------------------------------------------------------------- #

def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def _normalize(d):
    mx = max(d.values(), default=0.0)
    if mx <= 0:
        return {k: 0.0 for k in d}
    return {k: v / mx for k, v in d.items()}


def is_knowledge_domain(dom, exclude=frozenset()):
    """A growable subject domain: not a root .md pseudo-domain, not data/machinery."""
    return not dom.endswith(".md") and dom not in exclude


def _norm(s):
    return " ".join(str(s).strip().lower().split())


# --- per-domain metrics + value -------------------------------------------- #

def domain_metrics(graph):
    """Reduce the graph to per-domain stats the goal scorers use."""
    by_path, pr, deg = graph.by_path, graph.pagerank, graph.degree
    internal, ext_in, reach = defaultdict(int), defaultdict(int), defaultdict(set)
    for src, tgts in graph.out_adj.items():
        ds = by_path[src].domain
        for tgt in tgts:
            dt = by_path[tgt].domain
            if ds == dt:
                internal[ds] += 1
            else:
                ext_in[dt] += 1
                reach[ds].add(dt)
                reach[dt].add(ds)
    metrics = {}
    for dom, members in graph.dom_nodes.items():
        n = len(members)
        anchor = max(members, key=lambda m: (pr[m], m))
        metrics[dom] = {
            "domain": dom, "notes": n, "internal_edges": internal[dom],
            "external_in": ext_in[dom], "reach": len(reach[dom]),
            "max_pr": pr[anchor], "anchor_path": anchor, "anchor_title": by_path[anchor].title,
            "orphans": sum(1 for m in members if deg[m] == 0),
            "near_orphans": sum(1 for m in members if deg[m] == 1),
            "density": (internal[dom] / n) if n else 0.0,
        }
    return metrics


def domain_values(metrics, exclude=frozenset(), params=PARAMS):
    """Intensive importance per knowledge domain in [0,1] (centrality/inbound/reach)."""
    know = {d: m for d, m in metrics.items()
            if is_knowledge_domain(d, exclude) and m["notes"] >= params["min_notes"]}
    nz_pr = _normalize({d: m["max_pr"] for d, m in know.items()})
    nz_dep = _normalize({d: (m["external_in"] / m["notes"] if m["notes"] else 0.0)
                         for d, m in know.items()})
    nz_reach = _normalize({d: m["reach"] for d, m in know.items()})
    w = params["value_weights"]
    return {d: round(w["pr"] * nz_pr[d] + w["dep"] * nz_dep[d] + w["reach"] * nz_reach[d], 4)
            for d in know}


# --- goal scorers ----------------------------------------------------------- #

def sparse_domain_goals(metrics, values, params=PARAMS):
    tn, td = params["target_notes"], params["target_density"]
    cw = params["category_weights"]["sparse_domain"]
    out = []
    for d, val in values.items():
        m = metrics[d]
        n = m["notes"]
        if n < params["min_notes"] or n >= tn or val < params["value_floor"]:
            continue
        sparsity = clamp((tn - n) / tn)
        density_gap = clamp((td - m["density"]) / td)
        gap = round(0.7 * sparsity + 0.3 * density_gap, 4)
        if gap < params["min_gap"]:
            continue
        out.append({
            "id": "sparse:" + d, "type": "sparse_domain", "title": f"Grow the {d} domain",
            "domain": d, "targets": [d], "value": val, "gap": gap,
            "score": round(100 * val * gap * cw, 1),
            "metrics": {"notes": n, "want": tn - n, "anchor": m["anchor_title"],
                        "density": round(m["density"], 2)},
            "rationale": (f"{d} ranks high on centrality/inbound among knowledge domains "
                          f"(anchor [[{m['anchor_title']}]]) yet holds only {n} note(s) — "
                          f"load-bearing but thin. Grow toward ~{tn}."),
        })
    return sorted(out, key=lambda x: (-x["score"], x["id"]))


def _domain_neighbors(dom_edges):
    nb = defaultdict(set)
    for (a, b) in dom_edges:
        nb[a].add(b)
        nb[b].add(a)
    return nb


def _is_superhub(dom, neighbors, params=PARAMS):
    return len(neighbors.get(dom, ())) > params["superhub_degree"]


def _bridge_related(a, b, neighbors, exclude, params=PARAMS):
    shared = neighbors.get(a, set()) & neighbors.get(b, set())
    witnesses = sum(1 for s in shared
                    if is_knowledge_domain(s, exclude) and not _is_superhub(s, neighbors, params))
    return witnesses >= params["bridge_min_shared"]


def bridge_goals(graph, metrics, values, exclude=frozenset(), params=PARAMS):
    minb, floor = params["min_bridge_domain"], params["value_floor"]
    cw = params["category_weights"]["bridge"]
    neighbors = _domain_neighbors(graph.dom_edges)
    endpoints = sorted([d for d, m in metrics.items()
                        if is_knowledge_domain(d, exclude) and m["notes"] >= minb
                        and values.get(d, 0.0) >= floor
                        and not _is_superhub(d, neighbors, params)],
                       key=lambda d: -metrics[d]["notes"])
    out = []
    for i in range(len(endpoints)):
        for j in range(i + 1, len(endpoints)):
            a, b = endpoints[i], endpoints[j]
            if not _bridge_related(a, b, neighbors, exclude, params):
                continue
            e = graph.dom_edges.get(tuple(sorted((a, b))), 0)
            if e > 1:
                continue
            value = round((values[a] + values[b]) / 2, 4)
            gap = round((2 - e) / 2, 4)
            out.append({
                "id": "bridge:" + "|".join(sorted([a, b])), "type": "bridge",
                "title": f"Bridge {a} ↔ {b}", "targets": [a, b],
                "value": value, "gap": gap, "score": round(100 * value * gap * cw, 1),
                "metrics": {"a": a, "sa": metrics[a]["notes"], "b": b, "sb": metrics[b]["notes"],
                            "edges": e, "anchor_a": metrics[a]["anchor_title"],
                            "anchor_b": metrics[b]["anchor_title"]},
                "rationale": (f"{a} ({metrics[a]['notes']} notes) and {b} ({metrics[b]['notes']} notes) "
                              f"are both load-bearing knowledge domains with only {e} connecting "
                              f"link(s) — a structural hole."),
            })
    out.sort(key=lambda x: (-x["score"], x["id"]))
    return out[:params["max_bridge_goals"]]


def near_orphan_goals(metrics, values, params=PARAMS):
    mn = params["min_near_orphans"]
    cw = params["category_weights"]["near_orphan"]
    out = []
    for d, val in values.items():
        m = metrics[d]
        frag = m["orphans"] + m["near_orphans"]
        if frag < mn or val < params["value_floor"]:
            continue
        gap = round(clamp(frag / m["notes"]), 4) if m["notes"] else 0.0
        if gap <= 0:
            continue
        out.append({
            "id": "nearorphan:" + d, "type": "near_orphan",
            "title": f"Integrate the {d} near-orphan cluster", "domain": d, "targets": [d],
            "value": val, "gap": gap, "score": round(100 * val * gap * cw, 1),
            "metrics": {"notes": m["notes"], "orphans": m["orphans"],
                        "near_orphans": m["near_orphans"], "fragmented": frag,
                        "anchor": m["anchor_title"]},
            "rationale": (f"{d} has {frag} barely-linked note(s) ({m['orphans']} orphan + "
                          f"{m['near_orphans']} degree-1) of {m['notes']} — a fragmented cluster."),
        })
    out.sort(key=lambda x: (-x["score"], x["id"]))
    return out[:params["max_near_orphan_goals"]]


# --- alignment (flat priority_topics) --------------------------------------- #

def alignment_index(priority_topics, metrics, exclude=frozenset()):
    """Map priority-topic domain slugs → matching knowledge domains.
    Returns {vault_domain: {topics:[names], weight: float}}."""
    by_name = {_norm(d): d for d in metrics if is_knowledge_domain(d, exclude)}
    index = {}
    for topic in priority_topics:
        for slug in topic.domains:
            d = by_name.get(_norm(slug))
            if not d:
                continue
            e = index.setdefault(d, {"topics": [], "weight": 0.0})
            if topic.name not in e["topics"]:
                e["topics"].append(topic.name)
            e["weight"] = max(e["weight"], float(topic.weight))
    for e in index.values():
        e["topics"].sort()
    return index


def alignment_goals(metrics, values, align_idx, exclude=frozenset(), params=PARAMS,
                    skip_domains=frozenset()):
    vt, base = params["venture_target_notes"], params["project_base_value"]
    cw = params["category_weights"]["alignment"]
    out = []
    for d, e in align_idx.items():
        if d in skip_domains:
            continue
        n = metrics[d]["notes"]
        if n < params["min_notes"] or n >= vt:
            continue
        value = round(min(1.0, max(values.get(d, 0.0), base)), 4)
        gap = round(clamp((vt - n) / vt), 4)
        out.append({
            "id": "align:" + d, "type": "alignment",
            "title": f"Grow the {d} domain (priority)", "domain": d, "targets": [d],
            "value": value, "gap": gap, "score": round(100 * value * gap * cw, 1),
            "alignment": {"backed_by": e["topics"], "weight": e["weight"]},
            "metrics": {"notes": n, "want": vt - n, "anchor": metrics[d]["anchor_title"]},
            "rationale": (f"{d} backs your priority topic(s) {', '.join(e['topics'])} but holds only "
                          f"{n} note(s) (anchor [[{metrics[d]['anchor_title']}]]). Grow toward ~{vt}."),
        })
    out.sort(key=lambda x: (-x["score"], x["id"]))
    return out[:params["max_alignment_goals"]]


def attach_alignment(goals, align_idx):
    for g in goals:
        if g.get("alignment"):
            continue
        backing = [align_idx[d] for d in g.get("targets", []) if d in align_idx]
        if backing:
            topics = sorted({t for e in backing for t in e["topics"]})
            g["alignment"] = {"backed_by": topics, "weight": max(e["weight"] for e in backing)}
    return goals


def _priority_multiplier(g, params=PARAMS):
    if g.get("type") not in ("sparse_domain", "near_orphan") or not g.get("alignment"):
        return 1.0
    weight = g["alignment"].get("weight", 1.0)
    boost = min(params["align_boost_cap"], params["align_backed_boost"] * weight)
    return round(1.0 + boost, 4)


def prioritize(goals, params=PARAMS):
    for g in goals:
        g["priority"] = round(g["score"] * _priority_multiplier(g, params), 1)
    goals.sort(key=lambda x: (-x["priority"], -x["score"], x["id"]))
    return goals


MIN_WEIGHT, MAX_WEIGHT = 0.1, 2.0


def apply_weight_overrides(params, overrides):
    """Return params with category_weights overridden (bounds-checked). For L9 self-tuning."""
    if not overrides:
        return params
    out = dict(params)
    cw = dict(params["category_weights"])
    for key, val in overrides.items():
        if key in cw and isinstance(val, (int, float)) and MIN_WEIGHT <= val <= MAX_WEIGHT:
            cw[key] = round(float(val), 4)
    out["category_weights"] = cw
    return out


def derive(graph, *, data_domains=frozenset(), machinery_domains=frozenset(),
           priority_topics=(), weight_overrides=None, params=PARAMS):
    """Derive + rank the brain's knowledge agenda from the graph (+ optional priority topics).

    ``weight_overrides`` (from L9 self-tuning) adjust the per-type category weights."""
    params = apply_weight_overrides(params, weight_overrides)
    exclude = set(data_domains) | set(machinery_domains)
    metrics = domain_metrics(graph)
    values = domain_values(metrics, exclude, params)
    curiosity = (sparse_domain_goals(metrics, values, params)
                 + bridge_goals(graph, metrics, values, exclude, params)
                 + near_orphan_goals(metrics, values, params))
    align_idx = alignment_index(priority_topics, metrics, exclude)
    covered = {g["domain"] for g in curiosity if g.get("domain")}
    align = alignment_goals(metrics, values, align_idx, exclude, params, skip_domains=covered)
    goals = curiosity + align
    attach_alignment(goals, align_idx)
    return prioritize(goals, params)


# --- L7-style step checklist (static; no executor, no state) ---------------- #

def suggested_steps(goal):
    """A generic by-hand checklist for a goal. Static text; you (or your agent) execute it."""
    t = goal["type"]
    if t in ("sparse_domain", "alignment"):
        dom = goal.get("domain", "this")
        return [
            f"Check whether this knowledge already lives under another domain (consolidate) "
            f"or is genuinely missing (create) for **{dom}**.",
            f"List 5–10 specific page topics the **{dom}** domain still lacks.",
            f"Write each page linked to the domain's hub + ≥2 existing pages (no orphans).",
            f"Re-run `lodestar graph` to confirm **{dom}** grew with no new orphans/dead links.",
        ]
    if t == "bridge":
        a, b = (goal.get("targets") or ["this", "the other"])[:2]
        return [
            f"Determine the real conceptual link between **{a}** and **{b}** (or that none is warranted).",
            f"Write a bridge note linking both domains' hubs — or record a one-line no-bridge rationale.",
            f"Re-run `lodestar graph` to confirm the {a}↔{b} connecting-link count rose.",
        ]
    if t == "near_orphan":
        dom = goal.get("domain", "this")
        return [
            f"Wire each barely-linked note in **{dom}** into its hub/cluster (≥2 real links each).",
            f"Re-run `lodestar graph` to confirm **{dom}**'s near-orphan count dropped.",
        ]
    return ["Act on this goal, then re-run `lodestar graph` to confirm the gap closed."]


# --- the unified agenda (roadmap + insights) -------------------------------- #

def render_agenda(goals, insights=None, *, top=None, curiosity_mode=False) -> str:
    """Render the ranked agenda (+ optional L6 insights) as the unified AGENDA.md."""
    shown = goals[:top] if top else goals
    L = ["# Agenda", ""]
    L.append("What to grow, connect, and fix next — the brain's own ranked agenda over your notes. "
             "Machine-generated by `lodestar roadmap`; act on it however you like.")
    if curiosity_mode:
        L.append("")
        L.append("_Curiosity mode: no `priority_topics` declared — ranking by graph shape alone._")
    L.append("")
    L.append(f"## Priorities ({len(goals)} goal{'s' if len(goals) != 1 else ''})")
    if not shown:
        L.append("- none — every sizable knowledge domain is healthy and connected.")
    for i, g in enumerate(shown, 1):
        backed = ""
        if g.get("alignment", {}).get("backed_by"):
            backed = f"  _(priority: {', '.join(g['alignment']['backed_by'])})_"
        L.append("")
        L.append(f"### {i}. {g['title']} · priority {g['priority']}{backed}")
        L.append(f"{g['rationale']}")
        L.append("")
        for step in suggested_steps(g):
            L.append(f"- [ ] {step}")
    L.append("")
    if insights:
        L.append("## Observations (L6 insights)")
        sc = insights.get("synthesis_candidates") or []
        if sc:
            L.append("**Possible bridge notes:**")
            for s in sc[:8]:
                L.append(f"- {s['a']} ⟂ {s['b']} ({s['edges']} links)")
        ag = insights.get("aging_authority") or []
        if ag:
            L.append("")
            L.append("**Load-bearing but stale:**")
            for a in ag[:8]:
                L.append(f"- [[{a['title']}]] · {a['age_days']} days since update")
        st = insights.get("stalled_inquiry") or []
        if st:
            L.append("")
            L.append("**Stalled open questions:**")
            for h in st[:8]:
                L.append(f"- [[{h['title']}]] · {h['status']} · {h['age_days']} days")
        if not (sc or ag or st):
            L.append("- none surfaced.")
        L.append("")
    return "\n".join(L)
