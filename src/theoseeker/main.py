"""TheoSeeker command line interface.

Examples
--------
Run a full experiment with the offline mock engine::

    python -m theoseeker.main --domain real_analysis \\
        --input examples/real_analysis --generations 2 --provider mock

Same experiment with DeepSeek (requires DEEPSEEK_API_KEY in .env)::

    python -m theoseeker.main --domain real_analysis --provider deepseek

List known domains::

    python -m theoseeker.main --list-domains
"""

from __future__ import annotations

import argparse
import logging
import sys

from theoseeker import __version__
from theoseeker.core.domain import known_keys
from theoseeker.core.pipeline import run_experiment


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="theoseeker",
        description="TheoSeeker — theorem discovery by reverse engineering of proofs.",
    )
    parser.add_argument("--version", action="version", version=f"TheoSeeker {__version__}")
    parser.add_argument("--list-domains", action="store_true", help="list known mathematical domains")
    parser.add_argument("--domain", help="mathematical domain key (see --list-domains)")
    parser.add_argument("--input", default="examples/real_analysis", help="theorem library directory")
    parser.add_argument("--generations", type=int, default=1, help="recursive generations to run")
    parser.add_argument(
        "--provider",
        default="mock",
        choices=["mock", "deepseek", "generic"],
        help="reasoning engine (mock works offline)",
    )
    parser.add_argument("--no-reports", action="store_true", help="skip writing report files")
    parser.add_argument("--verbose", action="store_true", help="chatty logging")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.list_domains:
        print("Known mathematical domains:")
        for key in known_keys():
            print(f"  - {key}")
        return 0

    if not args.domain:
        print("error: --domain is required (use --list-domains to see options)", file=sys.stderr)
        return 2

    try:
        report = run_experiment(
            domain=args.domain,
            input_dir=args.input,
            provider_name=args.provider,
            max_generations=args.generations,
            save_reports=not args.no_reports,
        )
    except Exception as exc:
        print(f"experiment failed: {exc}", file=sys.stderr)
        return 1

    print()
    print(report.summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
