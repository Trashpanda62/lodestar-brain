# Changelog

All notable changes to lodestar-brain are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/); this project
uses [Semantic Versioning](https://semver.org/).

## [0.2.0] — 2026-06-24

### Added
- **L9 — self-improving.** Each `lodestar run` snapshots the agenda it proposed
  (`<state_dir>/history.jsonl`); the next run compares the new graph to that
  snapshot and attributes an outcome to every prior goal — did the domain grow,
  did the bridge get built, did the orphans get wired in. `lodestar run` now prints
  a "since last run" digest of what you acted on.
- **`lodestar tune`** — reads the revealed preference (which goal *types* you act
  on) and proposes bounded, gated adjustments to the roadmap's category weights.
  ±0.1/weight/apply, clamped [0.1, 2.0], guarded against thin data; nothing changes
  until `--apply`; `--reset` clears overrides. Needs ≥2 runs with edits between them.

### Changed
- The deferred-features list drops "outcome-calibrated self-tuning" (now shipped as
  the snapshot-based L9 above). A typed-relationship layer remains deferred.

## [0.1.0] — 2026-06-24

First public release: the self-thinking core (L4 → L6 → L8) over any folder of
Markdown notes. On PyPI: `pip install lodestar-brain`.

### Added
- **Config** (`lodestar.yaml`): corpus/state dirs, retrieval backend, flat
  `priority_topics`, `data_domains` / `machinery_domains` (default empty).
- **Corpus** reader: tolerant Markdown + YAML-frontmatter parsing, one wikilink
  parser, one resolver (title → filename → alias → path). BOM-safe.
- **Retrieval**: a `Retriever` protocol (bring-your-own) + a zero-dependency
  pure-Python `BM25Retriever` default. `lodestar search`.
- **L4 graph**: PageRank + degree hubs, label-propagation communities, broker
  scoring, structural-hole bridge gaps, orphan/dead-link detection. Strips code
  regions before edge-building. `lodestar graph`.
- **L6 insights**: graph-derived synthesis candidates (headline); aging-authority
  and stalled-inquiry (opt-in, from `updated:` / `status:`). `lodestar insights`.
- **L8 roadmap**: a self-directed, ranked agenda (sparse-domain, bridge,
  near-orphan, alignment goals), value × gap × weight scoring, optional
  `priority_topics` alignment, per-goal suggested-step checklists. Writes a
  unified `AGENDA.md`. `lodestar roadmap`.
- **`lodestar run`** (whole chain) and **`lodestar demo`** (bundled sample vault,
  zero setup).

### Notes
- Retrieval and execution are **bring-your-own**: the deliverable is the agenda;
  a human or your own agent acts on it. There is no executor, approval gate, or
  campaign state machine.
- Deferred to a later release: a typed-relationship layer (contradiction /
  supersession insights), semantic/reranker retrieval adapters, and an
  outcome-calibrated self-tuning rung (needs sustained usage data).
