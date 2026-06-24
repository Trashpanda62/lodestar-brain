# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Configuration for lodestar-brain.

A project is described by a single ``lodestar.yaml``::

    corpus_dir: ./notes          # folder of markdown notes (required)
    state_dir: ./.lodestar       # where lodestar writes its output (default: ./.lodestar)
    retrieval:
      backend: bm25              # bm25 (default, zero-dep)
    priority_topics:             # optional — omit for pure curiosity mode
      - name: "My Project"
        domains: [project-x]
        weight: 1.0
    data_domains: []             # folders that are DATA, not knowledge (excluded from growth goals)
    machinery_domains: []        # folders that are tooling/meta (excluded from goals)

All relative paths resolve against the directory holding the config file.
Unknown keys are ignored; missing optional keys take the documented defaults.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_STATE_DIR = ".lodestar"
DEFAULT_BACKEND = "bm25"
# bm25 is the only built-in backend; bring your own by implementing the Retriever
# protocol (lodestar_brain.retrieval.Retriever).
SUPPORTED_BACKENDS = ("bm25",)
CONFIG_FILENAMES = ("lodestar.yaml", "lodestar.yml")


class ConfigError(ValueError):
    """Raised when a lodestar.yaml is missing required fields or is malformed."""


@dataclass(frozen=True)
class PriorityTopic:
    """A user-declared priority: domains the brain should weight toward.

    ``domains`` are corpus folder names (first path segment). ``weight`` scales
    the alignment boost (1.0 = nominal). Omitting all priority topics puts the
    roadmap in pure curiosity mode (graph-shape only)."""

    name: str
    domains: tuple[str, ...] = ()
    weight: float = 1.0


@dataclass(frozen=True)
class RetrievalConfig:
    """Which retrieval backend the query log / search wraps."""

    backend: str = DEFAULT_BACKEND
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LodestarConfig:
    """Resolved configuration. Paths are absolute and validated."""

    corpus_dir: Path
    state_dir: Path
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    priority_topics: tuple[PriorityTopic, ...] = ()
    data_domains: frozenset = frozenset()
    machinery_domains: frozenset = frozenset()
    source_path: Path | None = None

    @property
    def excluded_domains(self) -> frozenset:
        """Domains kept out of knowledge-growth goals (data + machinery)."""
        return self.data_domains | self.machinery_domains


def _as_str_set(value: Any, field_name: str) -> frozenset:
    if value is None:
        return frozenset()
    if isinstance(value, str):
        # a bare string is a common mistake; treat as a one-element list
        return frozenset({value.strip()})
    if not isinstance(value, (list, tuple, set)):
        raise ConfigError(f"'{field_name}' must be a list of strings, got {type(value).__name__}")
    return frozenset(str(v).strip() for v in value if str(v).strip())


def _parse_priority_topics(raw: Any) -> tuple[PriorityTopic, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ConfigError("'priority_topics' must be a list")
    topics: list[PriorityTopic] = []
    for i, item in enumerate(raw):
        if isinstance(item, str):  # shorthand: a bare topic name
            topics.append(PriorityTopic(name=item.strip()))
            continue
        if not isinstance(item, dict):
            raise ConfigError(f"priority_topics[{i}] must be a string or mapping")
        name = item.get("name")
        if not name:
            raise ConfigError(f"priority_topics[{i}] is missing required 'name'")
        domains = item.get("domains") or []
        if isinstance(domains, str):
            domains = [domains]
        try:
            weight = float(item.get("weight", 1.0))
        except (TypeError, ValueError):
            raise ConfigError(f"priority_topics[{i}].weight must be a number")
        topics.append(
            PriorityTopic(
                name=str(name).strip(),
                domains=tuple(str(d).strip() for d in domains if str(d).strip()),
                weight=weight,
            )
        )
    return tuple(topics)


def _parse_retrieval(raw: Any) -> RetrievalConfig:
    if raw is None:
        return RetrievalConfig()
    if isinstance(raw, str):  # shorthand: just the backend name
        backend = raw.strip()
        opts: dict[str, Any] = {}
    elif isinstance(raw, dict):
        backend = str(raw.get("backend", DEFAULT_BACKEND)).strip()
        opts = {k: v for k, v in raw.items() if k != "backend"}
    else:
        raise ConfigError("'retrieval' must be a string or mapping")
    if backend not in SUPPORTED_BACKENDS:
        raise ConfigError(
            f"unsupported retrieval backend '{backend}'; supported: {', '.join(SUPPORTED_BACKENDS)}"
        )
    return RetrievalConfig(backend=backend, options=opts)


def _resolve_path(raw: str, base_dir: Path) -> Path:
    """Resolve a config path: expand ``~`` first, then anchor relatives to base_dir.

    Order matters — joining base_dir before expanduser() would leave a literal
    ``~`` mid-path and the expansion would silently no-op.
    """
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = base_dir / p
    return p.resolve()


def from_dict(data: dict, base_dir: Path, source_path: Path | None = None) -> LodestarConfig:
    """Build a LodestarConfig from a parsed mapping. ``base_dir`` anchors relative paths."""
    if not isinstance(data, dict):
        raise ConfigError("config root must be a mapping (key: value pairs)")

    corpus_raw = data.get("corpus_dir")
    if not corpus_raw:
        raise ConfigError("'corpus_dir' is required (the folder of markdown notes)")
    corpus_dir = _resolve_path(str(corpus_raw), base_dir)

    state_raw = data.get("state_dir") or DEFAULT_STATE_DIR
    state_dir = _resolve_path(str(state_raw), base_dir)

    return LodestarConfig(
        corpus_dir=corpus_dir,
        state_dir=state_dir,
        retrieval=_parse_retrieval(data.get("retrieval")),
        priority_topics=_parse_priority_topics(data.get("priority_topics")),
        data_domains=_as_str_set(data.get("data_domains"), "data_domains"),
        machinery_domains=_as_str_set(data.get("machinery_domains"), "machinery_domains"),
        source_path=source_path,
    )


def find_config(start: Path | None = None) -> Path | None:
    """Search ``start`` (default: cwd) and its parents for a lodestar.yaml."""
    here = (start or Path.cwd()).expanduser().resolve()
    for directory in (here, *here.parents):
        for name in CONFIG_FILENAMES:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return None


def load_config(path: str | Path | None = None, *, require_corpus: bool = True) -> LodestarConfig:
    """Load and validate a lodestar.yaml.

    If ``path`` is None, searches the cwd and its parents. Relative ``corpus_dir``
    / ``state_dir`` resolve against the config file's directory. Set
    ``require_corpus=False`` to skip the "corpus folder exists" check (useful when
    validating a config before its corpus is populated).
    """
    if path is None:
        found = find_config()
        if found is None:
            raise ConfigError(
                "no lodestar.yaml found in this directory or its parents "
                "(run from a project root or pass an explicit path)"
            )
        path = found
    cfg_path = Path(path).expanduser().resolve()
    if not cfg_path.is_file():
        raise ConfigError(f"config file not found: {cfg_path}")

    try:
        data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"could not parse {cfg_path}: {exc}") from exc

    config = from_dict(data, base_dir=cfg_path.parent, source_path=cfg_path)

    if require_corpus and not config.corpus_dir.is_dir():
        raise ConfigError(
            f"corpus_dir does not exist: {config.corpus_dir} "
            f"(declared in {cfg_path})"
        )
    return config
