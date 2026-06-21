# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Tests for lodestar.yaml loading + validation."""
from __future__ import annotations

from pathlib import Path

import pytest

from lodestar_brain.config import (
    ConfigError,
    LodestarConfig,
    find_config,
    load_config,
)


def _project(tmp_path: Path, body: str) -> Path:
    (tmp_path / "notes").mkdir()
    cfg = tmp_path / "lodestar.yaml"
    cfg.write_text(body, encoding="utf-8")
    return cfg


def test_minimal_config_defaults(tmp_path):
    cfg = _project(tmp_path, "corpus_dir: ./notes\n")
    config = load_config(cfg)
    assert isinstance(config, LodestarConfig)
    assert config.corpus_dir == (tmp_path / "notes").resolve()
    assert config.state_dir == (tmp_path / ".lodestar").resolve()   # default
    assert config.retrieval.backend == "bm25"                       # default
    assert config.priority_topics == ()
    assert config.excluded_domains == frozenset()


def test_relative_paths_anchor_to_config_dir(tmp_path):
    cfg = _project(tmp_path, "corpus_dir: ./notes\nstate_dir: ./out\n")
    config = load_config(cfg)
    assert config.state_dir == (tmp_path / "out").resolve()


def test_tilde_path_expands_to_home(tmp_path, monkeypatch):
    # ~ must expand to the home dir, not become a literal '~' folder under the config dir
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))   # Windows
    cfg = tmp_path / "lodestar.yaml"
    cfg.write_text("corpus_dir: ~/notes\n", encoding="utf-8")
    config = load_config(cfg, require_corpus=False)
    assert config.corpus_dir == (home / "notes").resolve()
    assert "~" not in str(config.corpus_dir)


def test_missing_corpus_dir_key_raises(tmp_path):
    cfg = tmp_path / "lodestar.yaml"
    cfg.write_text("state_dir: ./out\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="corpus_dir"):
        load_config(cfg)


def test_nonexistent_corpus_dir_raises(tmp_path):
    cfg = tmp_path / "lodestar.yaml"
    cfg.write_text("corpus_dir: ./ghost\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="does not exist"):
        load_config(cfg)


def test_require_corpus_false_skips_existence(tmp_path):
    cfg = tmp_path / "lodestar.yaml"
    cfg.write_text("corpus_dir: ./ghost\n", encoding="utf-8")
    config = load_config(cfg, require_corpus=False)   # no raise
    assert config.corpus_dir == (tmp_path / "ghost").resolve()


def test_priority_topics_full_and_shorthand(tmp_path):
    cfg = _project(
        tmp_path,
        "corpus_dir: ./notes\n"
        "priority_topics:\n"
        "  - name: Project X\n"
        "    domains: [a, b]\n"
        "    weight: 2.0\n"
        "  - Just A Name\n",   # shorthand string form
    )
    config = load_config(cfg)
    assert len(config.priority_topics) == 2
    assert config.priority_topics[0].name == "Project X"
    assert config.priority_topics[0].domains == ("a", "b")
    assert config.priority_topics[0].weight == 2.0
    assert config.priority_topics[1].name == "Just A Name"
    assert config.priority_topics[1].domains == ()


def test_priority_topic_missing_name_raises(tmp_path):
    cfg = _project(
        tmp_path,
        "corpus_dir: ./notes\npriority_topics:\n  - domains: [a]\n",
    )
    with pytest.raises(ConfigError, match="name"):
        load_config(cfg)


def test_domain_lists(tmp_path):
    cfg = _project(
        tmp_path,
        "corpus_dir: ./notes\ndata_domains: [people, media]\nmachinery_domains: [meta]\n",
    )
    config = load_config(cfg)
    assert config.data_domains == frozenset({"people", "media"})
    assert config.machinery_domains == frozenset({"meta"})
    assert config.excluded_domains == frozenset({"people", "media", "meta"})


def test_data_domains_bare_string_coerced(tmp_path):
    cfg = _project(tmp_path, "corpus_dir: ./notes\ndata_domains: people\n")
    config = load_config(cfg)
    assert config.data_domains == frozenset({"people"})


def test_unsupported_backend_raises(tmp_path):
    cfg = _project(tmp_path, "corpus_dir: ./notes\nretrieval:\n  backend: magic\n")
    with pytest.raises(ConfigError, match="backend"):
        load_config(cfg)


def test_retrieval_shorthand_string(tmp_path):
    cfg = _project(tmp_path, "corpus_dir: ./notes\nretrieval: bm25\n")
    config = load_config(cfg)
    assert config.retrieval.backend == "bm25"


def test_malformed_yaml_raises_configerror(tmp_path):
    cfg = tmp_path / "lodestar.yaml"
    cfg.write_text("corpus_dir: ./notes\n  : : bad", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(cfg)


def test_find_config_searches_parents(tmp_path):
    _project(tmp_path, "corpus_dir: ./notes\n")
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    found = find_config(nested)
    assert found == tmp_path / "lodestar.yaml"


def test_find_config_returns_none_when_absent(tmp_path):
    assert find_config(tmp_path) is None


def test_load_config_explicit_missing_path_raises(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")
