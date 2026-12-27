"""Experiment reports (Markdown + JSON).

The report is the deliverable of an experiment run: what was analysed, which
convergences appeared, which candidates were proposed, which were refuted,
which survived. Numbers are counts of real pipeline artefacts, never invented
placeholders.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass
class ExperimentReport:
    """Structured summary of one experiment run."""

    domain: str = ""
    input_dir: str = ""
    provider: str = ""
    generations_run: int = 0
    theorems_analysed: list[str] = field(default_factory=list)
    shared_nodes_found: list[dict[str, Any]] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    validated: list[dict[str, Any]] = field(default_factory=list)
    refuted: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "input_dir": self.input_dir,
            "provider": self.provider,
            "generations_run": self.generations_run,
            "theorems_analysed": self.theorems_analysed,
            "shared_nodes_found": self.shared_nodes_found,
            "candidates": self.candidates,
            "validated": self.validated,
            "refuted": self.refuted,
            "events": self.events,
        }

    def summary(self) -> str:
        lines = [
            "THEOSEEKER - EXPERIMENT REPORT",
            "",
            f"Domain: {self.domain or '(general)'}",
            f"Provider: {self.provider}",
            f"Input: {self.input_dir}",
            f"Generations run: {self.generations_run}",
            f"Theorems analysed: {len(self.theorems_analysed)}",
            f"Shared structures detected: {len(self.shared_nodes_found)}",
            f"Generalization candidates: {len(self.candidates)}",
            f"Refuted candidates: {len(self.refuted)}",
            f"Validated results: {len(self.validated)}",
        ]
        return "\n".join(lines)

    def to_markdown(self) -> str:
        now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
        out: list[str] = []
        out.append("# TheoSeeker Experiment Report")
        out.append("")
        out.append(f"*Generated {now}*")
        out.append("")
        out.append("## Overview")
        out.append("")
        out.append(f"- **Domain**: {self.domain or '(general)'}")
        out.append(f"- **Reasoning engine**: {self.provider}")
        out.append(f"- **Input library**: `{self.input_dir}`")
        out.append(f"- **Generations run**: {self.generations_run}")
        out.append(f"- **Theorems analysed**: {len(self.theorems_analysed)}")
        out.append("")

        out.append("## Shared structures (convergence nodes)")
        out.append("")
        if self.shared_nodes_found:
            for node in self.shared_nodes_found:
                appeared = node.get("appeared_in") or []
                out.append(
                    f"- **{str(node.get('text', ''))[:160]}** — shared by "
                    f"{len(appeared)} proof(s)"
                )
        else:
            out.append("*No convergences were detected.*")
        out.append("")

        out.append("## Generalization candidates")
        out.append("")
        if self.candidates:
            for i, cand in enumerate(self.candidates, start=1):
                status = cand.get("validation_status", "unverified")
                out.append(f"### Candidate {i} — status: `{status}`")
                out.append("")
                out.append(f"> {cand.get('statement', '')}")
                out.append("")
                if cand.get("hypotheses"):
                    out.append("**Hypotheses:**")
                    for hyp in cand["hypotheses"]:
                        out.append(f"- {hyp}")
                    out.append("")
                if cand.get("proof_strategy"):
                    out.append(f"**Proof strategy:** {cand['proof_strategy']}")
                    out.append("")
        else:
            out.append("*No candidates were generated.*")
            out.append("")

        out.append("## Validated results")
        out.append("")
        if self.validated:
            for item in self.validated:
                out.append(f"- **{item.get('name', '')}**: {item.get('statement', '')}")
                out.append(f"  - Sources: {', '.join(item.get('sources', []) or []) or 'n/a'}")
                out.append("")
        else:
            out.append("*No candidate reached validated status in this run.*")
            out.append("")

        out.append("## Refuted candidates")
        out.append("")
        if self.refuted:
            for item in self.refuted:
                out.append(f"- {item.get('statement', '')}")
                for reason in item.get("refuted_by", []) or []:
                    out.append(f"  - refuted by: {reason}")
        else:
            out.append("*Nothing was refuted.*")
        out.append("")
        return "\n".join(out)

    def save(self, output_dir: str | Path, formats: list[str] | None = None) -> list[Path]:
        formats = formats or ["markdown", "json"]
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        written: list[Path] = []
        if "markdown" in formats:
            path = out_dir / f"experiment-{stamp}.md"
            path.write_text(self.to_markdown(), encoding="utf-8")
            written.append(path)
        if "json" in formats:
            path = out_dir / f"experiment-{stamp}.json"
            path.write_text(
                json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
            )
            written.append(path)
        return written
