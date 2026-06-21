# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The lodestar-brain authors.
"""The ``lodestar`` command-line entry point.

S1 ships ``--version`` and ``info`` (load config + summarize the corpus). The
``graph`` / ``insights`` / ``roadmap`` / ``run`` commands land in later slices.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter

from . import __version__
from .config import ConfigError, load_config
from .corpus import load_corpus


def _cmd_info(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    corpus = load_corpus(config)
    by_domain = Counter(n.domain for n in corpus)
    print(f"lodestar-brain {__version__}")
    print(f"  config      : {config.source_path}")
    print(f"  corpus_dir  : {config.corpus_dir}")
    print(f"  state_dir   : {config.state_dir}")
    print(f"  retrieval   : {config.retrieval.backend}")
    print(f"  notes       : {len(corpus)}")
    print(f"  domains     : {len(by_domain)}")
    if config.priority_topics:
        names = ", ".join(t.name for t in config.priority_topics)
        print(f"  priorities  : {names}")
    else:
        print("  priorities  : (none — curiosity mode)")
    if by_domain:
        top = ", ".join(f"{d}({c})" for d, c in by_domain.most_common(8))
        print(f"  top domains : {top}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lodestar",
        description="A self-directing second brain over your markdown notes.",
    )
    parser.add_argument(
        "--version", action="version", version=f"lodestar-brain {__version__}"
    )
    sub = parser.add_subparsers(dest="command")

    info = sub.add_parser("info", help="load the config and summarize the corpus")
    info.add_argument(
        "-c", "--config", default=None,
        help="path to lodestar.yaml (default: search cwd and parents)",
    )
    info.set_defaults(func=_cmd_info)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 0
    return func(args)


if __name__ == "__main__":
    raise SystemExit(main())
