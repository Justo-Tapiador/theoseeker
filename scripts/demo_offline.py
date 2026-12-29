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
        ("number_theory", "examples/primes"),
    ]
    for domain, input_dir in experiments:
        print(f"\n=== {domain} / {input_dir} ===")
        report = run_experiment(
            domain=domain,
            input_dir=input_dir,
            provider_name="mock",
            max_generations=1,
        )
        print(report.summary())
        for item in report.refuted:
            if item.get("witnesses") or item.get("refuted_by"):
                print(f"  refuted: {item['statement'][:70]}")
                for reason in (item.get("refuted_by") or [])[:1]:
                    print(f"    - {reason[:110]}")
        for item in report.directional:
            mark = "proven" if item["validation_status"] == "proven" else "open"
            print(f"  {item['direction']:8} ({mark}): {item['statement'][:70]}")
        for item in report.review:
            print(f"  held for review: {item['statement'][:70]}")
    print("\nReports written to data/experiments/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
