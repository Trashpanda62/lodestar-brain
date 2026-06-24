# Contributing to lodestar-brain

Thanks for your interest! lodestar-brain is small, pure-Python, and dependency-light
on purpose — contributions that keep it that way are the easiest to merge.

## Development setup

```bash
git clone https://github.com/Trashpanda62/lodestar-brain
cd lodestar-brain
python -m pip install -e ".[dev]"
python -m pytest        # all tests should pass
lodestar demo           # the bundled sample agenda
```

## Principles

- **Pure-Python, deterministic, offline.** The core (graph/insight/roadmap +
  BM25) takes no runtime dependency beyond PyYAML and never touches the network.
  New backends (embeddings, rerankers, vector DBs) belong behind the `Retriever`
  protocol as optional extras, never in the core path.
- **The brain proposes; it never executes.** lodestar emits an agenda + reports.
  It must never edit the user's notes, run tasks, spend money, or delete things.
- **Config-driven, not hard-coded.** No vault-specific domain names or paths in
  the engines — read them from `LodestarConfig`.
- **Reports go to the state dir, never into the user's note corpus.**

## Tests

Every behavior change needs a test. The `lodestar demo` over the bundled sample
vault is the integration contract — it must keep producing a non-empty, diverse
agenda (the CI asserts this).

## Pull requests

Keep PRs focused. Run `pytest` and `lodestar demo` before opening. New CLI
commands or config keys should update the README and `CHANGELOG.md`.

By contributing you agree your contributions are licensed under Apache-2.0.
