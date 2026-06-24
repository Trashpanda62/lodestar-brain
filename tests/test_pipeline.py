# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""End-to-end pipeline + CLI demo tests (the contract the whole package upholds)."""
from __future__ import annotations

from collections import Counter
from datetime import date
from pathlib import Path

from lodestar_brain.cli import main
from lodestar_brain.config import from_dict
from lodestar_brain.pipeline import analyze_vault, write_outputs


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "notes"
    (root / "ml").mkdir(parents=True)
    (root / "big").mkdir()
    (root / "ml" / "a.md").write_text("---\ntitle: A\n---\nsee [[B]]", encoding="utf-8")
    (root / "ml" / "b.md").write_text("---\ntitle: B\n---\nsee [[A]]", encoding="utf-8")
    for i in range(12):
        (root / "big" / f"n{i}.md").write_text(
            f"---\ntitle: N{i}\n---\nsee [[N{(i + 1) % 12}]] and [[A]]", encoding="utf-8")
    return root


def test_analyze_vault_in_process(tmp_path):
    # the whole chain runs passing objects — no .vault-meta/*.json round-trip
    cfg = from_dict({"corpus_dir": str(_project(tmp_path))}, base_dir=tmp_path)
    a = analyze_vault(cfg, today=date(2026, 6, 24))
    assert a.report["totals"]["notes"] == 14
    assert isinstance(a.goals, list)
    assert "synthesis_candidates" in a.insights
    assert a.curiosity_mode is True
    # nothing was written
    assert not (tmp_path / ".lodestar").exists()


def test_write_outputs_creates_all_reports(tmp_path):
    cfg = from_dict({"corpus_dir": str(_project(tmp_path)), "state_dir": str(tmp_path / "out")},
                    base_dir=tmp_path)
    written = write_outputs(cfg, analyze_vault(cfg, today=date(2026, 6, 24)))
    for name in ("graph.json", "brain-map.md", "insights.json", "insights.md",
                 "roadmap.json", "AGENDA.md"):
        assert written[name].is_file()
    assert (tmp_path / "out" / "AGENDA.md").read_text(encoding="utf-8").startswith("# Agenda")


def test_demo_yields_nonempty_diverse_agenda(capsys):
    # the CI gate: `lodestar demo` over the bundled sample produces a non-empty agenda
    rc = main(["demo"])
    assert rc == 0
    out = capsys.readouterr().out
    assert out.startswith("# Agenda")
    assert "Bridge" in out                       # bridge goal fired
    assert "(priority:" in out                   # alignment goal fired
    assert "Observations (L6 insights)" in out   # insights present


def test_demo_fires_all_goal_types():
    # build the sample agenda directly and assert every goal type is represented
    from importlib import resources
    from lodestar_brain.corpus import load_corpus
    from lodestar_brain.config import PriorityTopic
    from lodestar_brain.graph import build_graph
    from lodestar_brain.roadmap import derive
    sample = resources.files("lodestar_brain").joinpath("sample", "notes")
    corpus = load_corpus(corpus_dir=Path(str(sample)))
    goals = derive(build_graph(corpus),
                   priority_topics=(PriorityTopic(name="Focus", domains=("journal",)),))
    types = set(Counter(g["type"] for g in goals))
    assert {"sparse_domain", "bridge", "near_orphan", "alignment"} <= types
