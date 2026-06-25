# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""L9 self-tuner: nudge the roadmap's category weights toward what you actually act on.

Reads the run history (snapshots written by L9 ``outcome``), reconstructs which goal
*types* you acted on across consecutive runs, and proposes bounded adjustments to the
roadmap's per-type ``category_weights`` — revealed preference. If you reliably act on
growth goals but ignore bridges, bridges get down-weighted so the agenda leans toward
what you do.

**Gated + bounded + reversible**, exactly like the vault's discipline:
  - proposals only; nothing changes until ``lodestar tune --apply``
  - at most ±0.1 per weight per apply, clamped to [0.1, 2.0]
  - guarded against thin data: needs ≥2 goal types with ≥2 proposals each (Goodhart)
  - active overrides live in ``<state_dir>/tune-applied.json``; ``--reset`` clears them
"""
from __future__ import annotations

import json
from pathlib import Path

from . import outcome
from .roadmap import PARAMS

BASE_WEIGHTS = PARAMS["category_weights"]
MAX_DELTA = 0.1
MIN_WEIGHT, MAX_WEIGHT = 0.1, 2.0
SIGNIFICANCE = 0.10        # min action-rate gap vs the mean to move a weight
MIN_TYPES = 2              # ≥2 goal types with signal before tuning (Goodhart guard)
MIN_PROPOSED_PER_TYPE = 2  # ≥2 proposals of a type before its rate is trusted
APPLIED_FILE = "tune-applied.json"


def applied_path(state_dir) -> Path:
    return Path(state_dir) / APPLIED_FILE


def load_overrides(state_dir) -> dict:
    p = applied_path(state_dir)
    if not p.is_file():
        return {}
    try:
        return (json.loads(p.read_text(encoding="utf-8")) or {}).get("category_weights", {})
    except (OSError, json.JSONDecodeError):
        return {}


def current_weights(overrides) -> dict:
    w = dict(BASE_WEIGHTS)
    for k, v in (overrides or {}).items():
        if k in w:
            w[k] = v
    return w


def accumulate_outcomes(history) -> dict:
    """Aggregate, across every consecutive snapshot pair, how often each goal type was acted on."""
    by_type: dict = {}
    for prev, nxt in zip(history, history[1:]):
        metrics = nxt.get("domains", {})
        dom_edges = {tuple(k.split("|", 1)): v for k, v in nxt.get("dom_edges", {}).items()
                     if "|" in k}
        _, bt = outcome.attribute(prev, metrics, dom_edges)
        for t, d in bt.items():
            agg = by_type.setdefault(t, {"proposed": 0, "acted": 0})
            agg["proposed"] += d["proposed"]
            agg["acted"] += d["acted"]
    return by_type


def compute_proposals(history, overrides):
    """Propose bounded category-weight changes from revealed preference. Returns (proposals, basis)."""
    by_type = accumulate_outcomes(history)
    signal = {t: d["acted"] / d["proposed"] for t, d in by_type.items()
              if d["proposed"] >= MIN_PROPOSED_PER_TYPE}
    if len(signal) < MIN_TYPES:
        return [], {"status": "skipped_no_signal", "by_type": by_type,
                    "note": "needs ≥2 runs with edits between them, across ≥2 goal types"}
    mean = sum(signal.values()) / len(signal)
    current = current_weights(overrides)
    proposals = []
    for t, rate in sorted(signal.items()):
        if t not in BASE_WEIGHTS:           # never propose a weight the roadmap will ignore
            continue
        gap = rate - mean
        if abs(gap) < SIGNIFICANCE:
            continue
        # Target is one bounded step from the BASE weight (not cumulative from the current
        # override) so re-applying against the same history is idempotent — no ratcheting.
        base = BASE_WEIGHTS[t]
        target = round(min(MAX_WEIGHT, max(MIN_WEIGHT,
                                           base + (MAX_DELTA if gap > 0 else -MAX_DELTA))), 4)
        have = round(current.get(t, base), 4)
        if target == have:                  # already at the target — nothing to propose
            continue
        proposals.append({
            "type": t, "action_rate": round(rate, 3), "from": have, "to": target,
            "reason": f"acted on {rate:.0%} of {t} goals (vs {mean:.0%} avg) — "
                      f"{'raise' if gap > 0 else 'lower'} its weight",
        })
    basis = {"status": "proposed" if proposals else "no_change",
             "mean_action_rate": round(mean, 3), "by_type": by_type}
    return proposals, basis


def apply_proposals(state_dir, proposals, overrides) -> dict:
    """Merge proposals into tune-applied.json. Returns the new override map."""
    new = dict(overrides or {})
    for p in proposals:
        new[p["type"]] = p["to"]
    applied_path(state_dir).parent.mkdir(parents=True, exist_ok=True)
    applied_path(state_dir).write_text(
        json.dumps({"category_weights": new}, indent=2, ensure_ascii=False), encoding="utf-8")
    return new


def reset(state_dir) -> None:
    p = applied_path(state_dir)
    if p.is_file():
        p.unlink()
