# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""L9 — the self-improving rung: did the agenda pay off?

The vault's Lodestar measured "did a *campaign* reduce retrieval miss-rate?" — that
needs a query log and an executor. A standalone tool has neither, so this measures
something better-suited and honest: **did you act on the agenda, and did the graph
improve?** Each run snapshots the goals it proposed plus the metrics needed to judge
them; the next run compares the new graph to that snapshot and attributes an outcome
to every prior goal:

  * grow X      → did domain X gain notes?
  * bridge A↔B  → did A and B gain a connecting link?
  * integrate Y → did Y's orphan/near-orphan count drop?

The result is a revealed-preference signal — which goal *types* you actually act on —
that L9's self-tuner (``self_tune``) uses to nudge the roadmap's category weights.
Needs ≥2 runs with real edits between them; the first run just saves a baseline.

History lives at ``<state_dir>/history.jsonl`` (one compact record per run).
"""
from __future__ import annotations

import json
from pathlib import Path

HISTORY_FILE = "history.jsonl"
MAX_HISTORY = 200  # keep the tail; this is a rolling log, not an archive


def _edge_key(a: str, b: str) -> str:
    return "|".join(sorted([a, b]))


def build_snapshot(goals, metrics, graph, ts: str) -> dict:
    """A compact, comparable record of one run: the goals proposed + the metrics
    needed to later detect whether each was acted on."""
    orphans = sum(1 for p in graph.by_path if graph.degree[p] == 0)
    return {
        "ts": ts,
        "goals": [{"id": g["id"], "type": g["type"], "domain": g.get("domain"),
                   "targets": g.get("targets", []), "score": g.get("score"),
                   "priority": g.get("priority")} for g in goals],
        "domains": {d: {"notes": m["notes"], "orphans": m["orphans"],
                        "near_orphans": m["near_orphans"]} for d, m in metrics.items()},
        "dom_edges": {_edge_key(a, b): c for (a, b), c in graph.dom_edges.items()},
        "totals": {"notes": len(graph.by_path), "edges": graph.edge_count, "orphans": orphans},
    }


def history_path(state_dir) -> Path:
    return Path(state_dir) / HISTORY_FILE


def load_history(state_dir) -> list:
    p = history_path(state_dir)
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def last_snapshot(state_dir):
    hist = load_history(state_dir)
    return hist[-1] if hist else None


def append_snapshot(state_dir, snap: dict) -> None:
    """Append a snapshot, trimming the rolling log to the last MAX_HISTORY records."""
    state = Path(state_dir)
    state.mkdir(parents=True, exist_ok=True)
    hist = load_history(state)
    hist.append(snap)
    hist = hist[-MAX_HISTORY:]
    history_path(state).write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in hist) + "\n", encoding="utf-8")


def attribute(prev_snapshot: dict, metrics: dict, dom_edges: dict):
    """Compare the prior run's proposed goals against the current graph.

    Returns ``(per_goal, by_type)``:
      per_goal — [{id, type, acted (bool), realized (signed magnitude), detail}]
      by_type  — {type: {proposed, acted, realized}}  (the self-tune signal)
    """
    cur_edges = {_edge_key(a, b): c for (a, b), c in dom_edges.items()}
    prev_domains = prev_snapshot.get("domains", {})
    prev_edges = prev_snapshot.get("dom_edges", {})
    per_goal = []
    for g in prev_snapshot.get("goals", []):
        t = g["type"]
        acted, realized, detail = False, 0, "unchanged"
        if t in ("sparse_domain", "alignment"):
            dom = g.get("domain") or ""
            pd, cm = prev_domains.get(dom), metrics.get(dom)
            if pd is None or cm is None:          # domain gone/renamed — not attributable
                detail = "domain absent"
            else:
                realized = cm.get("notes", 0) - pd.get("notes", 0)
                acted = realized > 0
                detail = f"+{realized} notes" if acted else "not grown"
        elif t == "near_orphan":
            dom = g.get("domain") or ""
            pd, cm = prev_domains.get(dom), metrics.get(dom)
            if pd is None or cm is None:          # a vanished domain is NOT a successful integration
                detail = "domain absent"
            else:
                before = pd.get("orphans", 0) + pd.get("near_orphans", 0)
                after = cm.get("orphans", 0) + cm.get("near_orphans", 0)
                realized = before - after         # reduction is the win
                acted = realized > 0
                detail = f"-{realized} loose notes" if acted else "not integrated"
        elif t == "bridge":
            targets = (g.get("targets") or []) + ["", ""]
            key = _edge_key(targets[0], targets[1])
            before = prev_edges.get(key, 0)
            after = cur_edges.get(key, 0)
            realized = after - before
            acted = realized > 0
            detail = f"+{realized} links" if acted else "still unbridged"
        per_goal.append({"id": g["id"], "type": t, "acted": acted,
                         "realized": realized, "detail": detail})
    by_type = {}
    for r in per_goal:
        bt = by_type.setdefault(r["type"], {"proposed": 0, "acted": 0, "realized": 0})
        bt["proposed"] += 1
        bt["acted"] += int(r["acted"])
        bt["realized"] += r["realized"]
    return per_goal, by_type


def summarize(prev_snapshot, per_goal, by_type, totals) -> dict:
    """A human-facing 'since last run' digest."""
    acted = [r for r in per_goal if r["acted"]]
    ignored = [r for r in per_goal if not r["acted"]]
    prev_tot = prev_snapshot.get("totals", {})
    return {
        "since": prev_snapshot.get("ts"),
        "acted_on": acted,
        "ignored": ignored,
        "action_rate": round(len(acted) / len(per_goal), 3) if per_goal else None,
        "by_type": by_type,
        "graph_delta": {
            "notes": totals.get("notes", 0) - prev_tot.get("notes", 0),
            "edges": totals.get("edges", 0) - prev_tot.get("edges", 0),
            "orphans": totals.get("orphans", 0) - prev_tot.get("orphans", 0),
        },
    }
