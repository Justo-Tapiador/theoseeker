#!/usr/bin/env python3
"""Offline demonstration: the full reverse-engineering pipeline with MockLLM.

Runs both shipped case studies (real analysis compactness + number theory
telescoping) with zero API calls and writes Markdown/JSON reports.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from theoseeker.core.pipeline import run_experiment  # noqa: E402


def main() -> int:
    experiments = [
        ("real_analysis", "examples/real_analysis"),
        ("number_theory", "examples/number_theory"),
    ]
    for domain, input_dir in experiments:
        print(f"\n=== {domain} ===")
        report = run_experiment(
            domain=domain,
            input_dir=input_dir,
            provider_name="mock",
            max_generations=1,
        )
        print(report.summary())
    print("\nReports written to data/experiments/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
