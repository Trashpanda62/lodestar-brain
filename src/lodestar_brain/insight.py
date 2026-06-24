# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""L6 — the generative brain: surface observations nobody asked for, then (L7) render
them into an actionable digest.

L1–L5 answer questions you *ask*; L6 *raises* them. It reads the L4 graph report +
note frontmatter and emits emergent findings:

  * **synthesis candidates** — sizable knowledge-domain pairs with ≤1 connecting link
    (structural holes worth a bridge note). Pure graph; works on any vault. *Headline.*
  * **aging authority**     — high-centrality notes with the oldest ``updated:`` date
    (load-bearing but stale). *Opt-in:* fires only for notes that carry ``updated:``.
  * **stalled inquiry**     — notes whose ``status:`` is open/hypothesis/etc. and that
    haven't been touched in a while. *Opt-in:* fires only when notes carry ``status:``.

Contradiction + supersession detection need the typed-relationship (``relations:``)
layer, which v0.1 does not ship — they're deferred, not headlined.

L7 (:func:`render_insights`) turns the findings into a plain-Markdown digest. There is
deliberately no task queue / owner-file machinery — execution is bring-your-own.
"""
from __future__ import annotations

from datetime import date, datetime

# defaults (tunable via compute_insights kwargs)
AGING_MIN_DAYS = 30
STALLED_MIN_DAYS = 45
STALLED_STATUSES = frozenset({"hypothesis", "investigating", "question", "open", "draft"})
TOP = 8


def _age_days(updated, today: date):
    """Days since ``updated`` (a date, datetime, or ISO-ish string). None if unparseable/absent."""
    if updated is None:
        return None
    if isinstance(updated, datetime):
        updated = updated.date()
    if isinstance(updated, date):
        return (today - updated).days
    s = str(updated).strip().strip('"')
    if not s:
        return None
    try:
        return (today - date.fromisoformat(s[:10])).days
    except ValueError:
        return None


def synthesis_candidates(report: dict, *, data_domains=frozenset(), top: int = TOP) -> list:
    """Structural holes worth a bridge note (from the L4 bridge gaps; data domains excluded)."""
    out = []
    for g in report.get("domain_bridge_gaps", []):
        if g["a"] in data_domains or g["b"] in data_domains:
            continue
        out.append({"a": g["a"], "sa": g["sa"], "b": g["b"], "sb": g["sb"], "edges": g["edges"]})
    return sorted(out, key=lambda x: -(x["sa"] + x["sb"]))[:top]


def aging_authority(report: dict, by_path: dict, today: date, *, data_domains=frozenset(),
                    min_age: int = AGING_MIN_DAYS, top: int = TOP) -> list:
    """High-PageRank knowledge notes with the oldest ``updated:`` (central + stale)."""
    out = []
    for hub in report.get("top_hubs_pagerank", []):
        if hub["domain"] in data_domains:
            continue
        note = by_path.get(hub["path"])
        if note is None:
            continue
        age = _age_days(note.frontmatter.get("updated"), today)
        if age is None or age < min_age:
            continue
        out.append({"title": hub["title"], "domain": hub["domain"],
                    "pagerank": hub["pagerank"], "age_days": age})
    return sorted(out, key=lambda x: -(x["pagerank"] * x["age_days"]))[:top]


def stalled_inquiry(corpus, today: date, *, statuses=STALLED_STATUSES,
                    min_age: int = STALLED_MIN_DAYS) -> list:
    """Notes flagged open/hypothesis/etc. that have gone stale — evidence or retire."""
    out = []
    for note in corpus:
        status = str(note.frontmatter.get("status") or "").strip().lower()
        if status not in statuses:
            continue
        age = _age_days(note.frontmatter.get("updated"), today)
        if age is not None and age > min_age:
            out.append({"title": note.title, "status": status, "age_days": age})
    return sorted(out, key=lambda x: -x["age_days"])


def compute_insights(report: dict, corpus, *, today: date, data_domains=frozenset(),
                     stalled_statuses=STALLED_STATUSES, top: int = TOP) -> dict:
    """Run the L6 categories over the L4 ``report`` + ``corpus``. Returns a digest dict."""
    by_path = {n.path: n for n in corpus}
    insights = {
        "for_date": today.isoformat(),
        "synthesis_candidates": synthesis_candidates(report, data_domains=data_domains, top=top),
        "aging_authority": aging_authority(report, by_path, today, data_domains=data_domains, top=top),
        "stalled_inquiry": stalled_inquiry(corpus, today, statuses=stalled_statuses),
    }
    insights["totals"] = {k: len(v) for k, v in insights.items() if isinstance(v, list)}
    return insights


# --------------------------------------------------------------------------- #
# L7 — render the findings into an actionable digest (no task queue; BYO execution)
# --------------------------------------------------------------------------- #

def render_insights(insights: dict) -> str:
    """Render the L6 digest as plain Markdown (written to the state dir, not the corpus)."""
    t = insights.get("totals", {})
    L: list = []
    L.append("# Insights")
    L.append("")
    L.append("What the brain noticed about your notes — observations you didn't ask for. "
             "Machine-generated by `lodestar insights`; act on them however you like.")
    L.append("")
    L.append(f"synthesis-candidates {t.get('synthesis_candidates', 0)} · "
             f"aging-authority {t.get('aging_authority', 0)} · "
             f"stalled-inquiry {t.get('stalled_inquiry', 0)}")
    L.append("")

    L.append("## Synthesis candidates (unwritten bridge notes)")
    if insights["synthesis_candidates"]:
        for s in insights["synthesis_candidates"]:
            L.append(f"- **{s['a']}** ({s['sa']} notes) ⟂ **{s['b']}** ({s['sb']} notes): "
                     f"{s['edges']} links — a bridge note could connect them.")
    else:
        L.append("- none — sizable knowledge domains are already connected.")
    L.append("")

    L.append("## Aging authority (load-bearing but stale)")
    if insights["aging_authority"]:
        for a in insights["aging_authority"]:
            L.append(f"- [[{a['title']}]] · {a['domain']} · pr={a['pagerank']:.4f} · "
                     f"{a['age_days']} days since update — high-centrality, review for staleness.")
    else:
        L.append("- none — top hubs are fresh (or notes carry no `updated:` date).")
    L.append("")

    L.append("## Stalled inquiry (open questions gone quiet)")
    if insights["stalled_inquiry"]:
        for h in insights["stalled_inquiry"][:15]:
            L.append(f"- [[{h['title']}]] · {h['status']} · {h['age_days']} days — resolve or retire.")
    else:
        L.append("- none — no stale open/hypothesis notes (or notes carry no `status:`).")
    L.append("")
    return "\n".join(L)
