# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""Read a folder of Markdown notes into a queryable :class:`Corpus`.

Deliberately tolerant: notes need no particular frontmatter. Missing fields
degrade to sensible defaults (title -> filename stem, domain -> top folder).
Obsidian-style ``[[wikilinks]]`` are the edge syntax; YAML frontmatter (if
present) is parsed for ``title``, ``domain``, ``aliases``, and friends.

This module is the single shared substrate every higher layer (graph, insight,
roadmap) reads from — there is exactly one frontmatter parser, one wikilink
parser, and one link resolver in the whole package.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, Optional

import yaml

# [[target]], [[target|alias]], [[target#anchor]], ![[embed]] — capture the inner ref.
_WIKILINK = re.compile(r"\[\[([^\[\]]+?)\]\]")
_FM_FENCE = "---"


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Split YAML frontmatter from body. Returns ``(frontmatter_dict, body)``.

    Tolerant: a missing/blank/invalid frontmatter block yields ``({}, text)``
    rather than raising — a malformed note never breaks a corpus load. A leading
    UTF-8 BOM (common from Notepad / PowerShell ``Set-Content -Encoding utf8``) is
    stripped so it never hides the frontmatter fence.
    """
    text = text.lstrip("﻿")
    if not text.startswith(_FM_FENCE):
        return {}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != _FM_FENCE:
        return {}, text
    for i in range(1, len(lines)):
        if lines[i].strip() == _FM_FENCE:
            block = "\n".join(lines[1:i])
            body = "\n".join(lines[i + 1:])
            try:
                data = yaml.safe_load(block)
            except yaml.YAMLError:
                return {}, body
            if not isinstance(data, dict):
                return {}, body
            return data, body
    # opening fence with no close -> treat whole thing as body
    return {}, text


def parse_wikilinks(body: str) -> list[str]:
    """Extract wikilink targets from a note body (alias/anchor stripped, deduped, order-preserving).

    NOTE (policy): links inside fenced code blocks and inline code spans ARE
    currently counted. Vaults that document their own ``[[link]]`` syntax can thus
    produce phantom edges; the graph layer (S3) strips code regions before edge
    building. Pinned by test so the behavior is explicit.
    """
    seen: set[str] = set()
    out: list[str] = []
    for match in _WIKILINK.finditer(body):
        target = match.group(1).strip()
        target = target.split("|", 1)[0]   # drop |alias
        target = target.split("#", 1)[0]   # drop #anchor / #^block
        target = target.strip()
        if target and target not in seen:
            seen.add(target)
            out.append(target)
    return out


def _coerce_aliases(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple, set)):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


@dataclass(eq=False)
class Note:
    """A single markdown note.

    ``eq=False`` gives identity equality + hashability, so the graph layer can use
    ``set[Note]`` / ``dict[Note, float]`` directly. Use ``note.path`` as the stable
    serialization id."""

    path: str               # POSIX-style path relative to the corpus root (stable id)
    abs_path: Path
    domain: str             # frontmatter `domain`, else top folder, else "root"
    title: str              # frontmatter `title`, else filename stem
    stem: str               # filename without extension
    frontmatter: dict = field(default_factory=dict)
    body: str = ""
    links: list[str] = field(default_factory=list)   # raw wikilink targets (resolve via Corpus)
    aliases: list[str] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return len(self.body.split())


def _domain_for(rel: Path, frontmatter: dict, default_root: str = "root") -> str:
    declared = frontmatter.get("domain")
    if declared:
        return str(declared).strip()
    parts = rel.parts
    # nested note -> first folder; top-level note -> default
    return parts[0] if len(parts) > 1 else default_root


def _note_from_file(abs_path: Path, root: Path) -> Optional[Note]:
    try:
        # utf-8-sig consumes a leading BOM if present; decodes plain utf-8 too.
        text = abs_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    rel = abs_path.relative_to(root)
    frontmatter, body = parse_frontmatter(text)
    stem = abs_path.stem
    title = str(frontmatter.get("title") or stem).strip() or stem
    return Note(
        path=rel.as_posix(),
        abs_path=abs_path,
        domain=_domain_for(rel, frontmatter),
        title=title,
        stem=stem,
        frontmatter=frontmatter,
        body=body,
        links=parse_wikilinks(body),
        aliases=_coerce_aliases(frontmatter.get("aliases") or frontmatter.get("alias")),
    )


class Corpus:
    """An in-memory collection of notes with a wikilink resolver."""

    def __init__(self, notes: Iterable[Note], root: Path):
        self.root = root
        self.notes: list[Note] = list(notes)
        # resolution indices (case-insensitive); first writer wins on collision
        self._by_path: dict[str, Note] = {}
        self._by_title: dict[str, Note] = {}
        self._by_stem: dict[str, Note] = {}
        self._by_alias: dict[str, Note] = {}
        for note in self.notes:
            self._by_path.setdefault(note.path.lower(), note)
            self._by_stem.setdefault(note.stem.lower(), note)
            self._by_title.setdefault(note.title.lower(), note)
            for alias in note.aliases:
                self._by_alias.setdefault(alias.lower(), note)

    def __len__(self) -> int:
        return len(self.notes)

    def __iter__(self) -> Iterator[Note]:
        return iter(self.notes)

    @property
    def domains(self) -> set[str]:
        return {n.domain for n in self.notes}

    def resolve(self, target: str) -> Optional[Note]:
        """Resolve a wikilink target to a Note, or None if it's a dead link.

        A link can name a full relative path (with or without ``.md``), or — when
        *unqualified* (no ``/``) — a title, bare filename, or alias. A *qualified*
        link (``folder/Note``) that does not path-resolve returns None rather than
        guessing an unrelated same-named note in another folder, so it never
        manufactures a wrong edge. Unqualified collisions resolve first-writer
        (Obsidian-like)."""
        if not target:
            return None
        key = target.strip().strip("/").lower()
        if not key:
            return None
        # exact relative path, with and without extension
        for candidate in (key, f"{key}.md"):
            hit = self._by_path.get(candidate)
            if hit:
                return hit
        # a qualified link that didn't path-resolve is a dead link — don't guess.
        if "/" in key:
            return None
        # unqualified: title -> bare filename -> alias
        for index in (self._by_title, self._by_stem, self._by_alias):
            hit = index.get(key)
            if hit:
                return hit
        return None


def _iter_markdown(root: Path, skip_dirs: frozenset) -> Iterator[Path]:
    skip_lower = {d.lower() for d in skip_dirs}
    for path in root.rglob("*.md"):
        rel = path.relative_to(root)
        # skip hidden dirs/files and any configured skip dir anywhere in the path
        if any(part.startswith(".") for part in rel.parts):
            continue
        if any(part.lower() in skip_lower for part in rel.parts):
            continue
        if path.is_file():
            yield path


def load_corpus(config=None, *, corpus_dir: str | Path | None = None,
                state_dir: str | Path | None = None) -> Corpus:
    """Load every ``*.md`` under the corpus root into a :class:`Corpus`.

    Pass a ``LodestarConfig`` (preferred) or an explicit ``corpus_dir``. The
    configured ``state_dir`` (where lodestar writes its own output) is skipped so
    the tool never ingests the reports it generates. Hidden dirs are skipped.
    """
    if config is not None:
        root = Path(config.corpus_dir)
        state = Path(config.state_dir)
    else:
        if corpus_dir is None:
            raise ValueError("load_corpus requires a config or an explicit corpus_dir")
        root = Path(corpus_dir).expanduser().resolve()
        state = Path(state_dir).expanduser().resolve() if state_dir else None
    if not root.is_dir():
        raise FileNotFoundError(f"corpus_dir does not exist: {root}")

    skip: set[str] = set()
    # if state_dir lives inside the corpus, skip that folder name
    if state is not None:
        try:
            rel_state = state.relative_to(root)
            if rel_state.parts:
                skip.add(rel_state.parts[0])
        except ValueError:
            pass  # state_dir is outside the corpus — nothing to skip

    notes = [
        note
        for path in _iter_markdown(root, frozenset(skip))
        if (note := _note_from_file(path, root)) is not None
    ]
    return Corpus(notes, root)
