# lodestar-brain

**A self-directing second brain for your markdown notes.**

Point it at any folder of Markdown (an Obsidian vault, a Zettelkasten, a docs
tree) and lodestar-brain builds a knowledge graph and hands you a **ranked
agenda of what to grow, bridge, and fix next** — the sparse-but-important
topics, the structural holes between clusters, the near-orphan notes. You (or
your own LLM) act on the agenda; lodestar tells you *where to point your
attention*.

> Status: **early / v0.1 in progress.** This is the standalone, generalized
> extraction of the "Lodestar" engine. The scaffold + corpus reader are in place;
> the graph, insight, and roadmap layers land slice by slice.

## What it is (and isn't)

- **It is** a *self-directing* brain: it derives its own knowledge agenda from the
  shape of your notes (graph centrality, cross-domain gaps, orphans) plus
  optional priority topics you declare.
- **It is not** an autonomous executor. lodestar **proposes** an agenda; it never
  edits your notes, runs tasks, or "maintains your vault" on its own. Execution
  is bring-your-own — a human, or an agent you wire up.
- **Retrieval is bring-your-own too:** a pure-Python BM25 backend ships by
  default (zero extra dependencies); a local-embeddings/reranker adapter is
  optional.

## The ladder

lodestar-brain ships the **self-thinking** layers of a knowledge graph:

| Rung | Does | Status |
|------|------|--------|
| L4 — relate | builds the link graph: hubs, clusters, orphans, cross-domain bridge gaps | planned |
| L6 — notice | surfaces emergent observations (synthesis candidates, structural holes) | planned |
| L8 — direct | derives + ranks its own agenda of what to grow next | planned |

*(The retrieval substrate L1–L3 is bring-your-own; the outcome-calibrated
self-tuning rung L9 is experimental and deferred to a later release — it needs
weeks of real usage data before it does anything.)*

## Install

```bash
pip install lodestar-brain          # core (BM25, zero extra deps)
pip install "lodestar-brain[ollama]" # + local embeddings / reranker adapter
```

## Quickstart

```bash
# 1. describe your notes
cp lodestar.example.yaml lodestar.yaml   # edit corpus_dir to point at your notes

# 2. sanity-check what lodestar sees
lodestar info
```

```yaml
# lodestar.yaml
corpus_dir: ./notes
priority_topics:
  - name: "My current focus"
    domains: [machine-learning]
```

## Configuration

See [`lodestar.example.yaml`](lodestar.example.yaml) for the full annotated
config. Notes need **no special frontmatter** — titles fall back to filenames,
domains to the top folder. If you do use YAML frontmatter (`title`, `domain`,
`aliases`), lodestar reads it.

## License

[Apache-2.0](LICENSE). See [NOTICE](NOTICE).
