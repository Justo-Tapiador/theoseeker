"""Ingestion of theorems and proofs from disk.

Two input formats are supported:

* **JSON** — fully structured theorems and proofs (recommended for curated
  libraries; this is what ``examples/`` ships).
* **Markdown** — a lighter format where each file is one theorem with its
  statement, hypotheses and proof text.

Ingestion is deliberately boring and strict: garbage in, garbage out would
poison the entire discovery chain, so unknown domains and malformed files are
rejected with clear errors.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from theoseeker.core.domain import is_known
from theoseeker.core.models import Hypothesis, Proof, ProofStep, Theorem, TheoremStatus


class IngestionError(ValueError):
    """Raised when input material cannot be ingested."""


def _hypotheses(raw: Any) -> list[Hypothesis]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [Hypothesis(text=h) if isinstance(h, str) else Hypothesis(**h) for h in raw]
    raise IngestionError("hypotheses must be a list of strings or hypothesis objects")


def theorem_from_dict(data: dict[str, Any]) -> Theorem:
    """Build a Theorem from a raw dict (JSON), validating its domain."""
    if "name" not in data or "statement" not in data:
        raise IngestionError("theorem requires 'name' and 'statement'")
    domain = data.get("domain", "")
    if domain and not is_known(domain):
        raise IngestionError(
            f"theorem '{data['name']}' declares unknown domain '{domain}' "
            f"(edit config/domains.yaml to add it)"
        )
    status = data.get("status", TheoremStatus.KNOWN.value)
    theorem = Theorem(
        name=data["name"],
        domain=domain,
        statement=data["statement"],
        hypotheses=_hypotheses(data.get("hypotheses")),
        conclusion=data.get("conclusion", ""),
        status=TheoremStatus(status),
        generation=int(data.get("generation", 0)),
        sources=list(data.get("sources", [])),
    )
    if data.get("theorem_id"):
        theorem.theorem_id = data["theorem_id"]
    return theorem


def proof_from_dict(data: dict[str, Any]) -> Proof:
    """Build a Proof from a raw dict (JSON)."""
    if "theorem_id" not in data:
        raise IngestionError("proof requires 'theorem_id'")
    steps = [
        ProofStep(
            step_id=s.get("id") or f"S{i + 1}",
            statement=s.get("statement", ""),
            dependencies=list(s.get("dependencies", [])),
            justification=s.get("justification", ""),
            justification_type=s.get("justification_type", "previous_step"),
        )
        for i, s in enumerate(data.get("steps", []))
    ]
    kwargs: dict[str, Any] = {}
    if data.get("proof_id"):
        # Only pass an explicit id; the model generates one otherwise (passing
        # None explicitly would fail validation).
        kwargs["proof_id"] = data["proof_id"]
    return Proof(
        theorem_id=data["theorem_id"],
        original_text=data.get("original_text", ""),
        steps=steps,
        missing_justifications=list(data.get("missing_justifications", [])),
        open_questions=list(data.get("open_questions", [])),
        **kwargs,
    )


_MD_HEADER_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
_MD_FIELD_RE = re.compile(r"^(?:\*\*(.+?):\*\*|(.+?):)\s*(.*)$", re.MULTILINE)


def theorem_from_markdown(text: str, *, domain: str, filename: str = "") -> Theorem:
    """Parse the lightweight one-theorem-per-file Markdown format.

    Expected shape::

        # Theorem name

        **Domain**: real_analysis          (optional, overrides the argument)

        **Statement**: ...

        **Hypotheses:**
        - ...
        - ...

        **Proof:**
        prose or LaTeX of the proof
    """
    header = _MD_HEADER_RE.search(text)
    if not header:
        raise IngestionError(f"markdown theorem needs an '# Title' header ({filename})")
    name = header.group(1).strip()

    def field(label: str) -> str:
        pattern = re.compile(rf"\*\*{label}\**\*?:?\*\*:?\s*\n?(.*?)(?=\n\*\*|\Z)", re.DOTALL)
        match = pattern.search(text)
        return match.group(1).strip() if match else ""

    statement = field("Statement")
    if not statement:
        raise IngestionError(f"markdown theorem '{name}' has no **Statement** section")
    declared_domain = field("Domain") or domain
    if declared_domain and not is_known(declared_domain):
        raise IngestionError(f"markdown theorem '{name}' declares unknown domain '{declared_domain}'")

    hyp_block = field("Hypotheses")
    hyps = [
        Hypothesis(text=line.strip().lstrip("-").strip())
        for line in hyp_block.splitlines()
        if line.strip().startswith("-")
    ]
    proof_text = field("Proof")

    theorem = Theorem(
        name=name,
        domain=declared_domain,
        statement=statement,
        hypotheses=hyps,
        conclusion=statement,
    )
    if proof_text:
        theorem.proof_id = f"PRF-MD-{theorem.theorem_id[4:]}"
    return theorem


def _load_json_file(path: Path) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _proof_text_from_markdown(text: str) -> str:
    """Extract the proof body from a ``proofs/*.md`` file (``## Proof`` section).

    Heading lines are matched line-by-line (no DOTALL on the title part), so
    the body is captured up to the next heading of any level. The file title
    often starts with ``# Proof: ...``; we require the heading to be exactly
    a Proof heading and take the last such section.
    """
    pattern = re.compile(
        r"^#{1,6}[ \t]+Proof[ \t]*:?[ \t]*\n(.*?)(?=^#{1,6}[ \t]|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return ""
    return matches[-1].group(1).strip()


# "euclid_infinitude_proof", "proof_of_x", "proofs" — but not "disproof_of_x.md"
# standing alone as a theorem file is unlikely; the word must start a token.
_PROOF_FILE_RE = re.compile(r"(?:^|[_\- ])proof", re.IGNORECASE)


def load_library(input_dir: str | Path) -> tuple[list[Theorem], list[Proof]]:
    """Load every theorem/proof library found under ``input_dir``.

    Recognizes:
      * ``theorems/*.json`` — theorem objects or lists of them
      * ``proofs/*.json`` — proof objects keyed by theorem_id
      * ``proofs/*.md`` — proof text files: attached to the JSON theorem with
        a matching name (the decomposer receives this text)
      * other ``*.md`` — standalone markdown theorems
    """
    root = Path(input_dir)
    if not root.exists():
        raise IngestionError(f"input directory does not exist: {root}")

    theorems: list[Theorem] = []
    proofs: list[Proof] = []
    proof_texts: dict[str, str] = {}  # lowercased md title -> proof text

    for path in sorted(root.rglob("*")):
        if path.suffix == ".json":
            data = _load_json_file(path)
            items = data if isinstance(data, list) else [data]
            for item in items:
                if not isinstance(item, dict):
                    raise IngestionError(f"{path}: expected a JSON object")
                if "statement" in item and "name" in item:
                    theorems.append(theorem_from_dict(item))
                elif "theorem_id" in item and "steps" in item:
                    proofs.append(proof_from_dict(item))
                else:
                    raise IngestionError(f"{path}: item is neither a theorem nor a proof")
        elif path.suffix == ".md":
            text = path.read_text(encoding="utf-8")
            is_proof_file = _PROOF_FILE_RE.search(path.stem) or (
                path.parent.name.lower() == "proofs" and _proof_text_from_markdown(text)
            )
            if is_proof_file:
                header = _MD_HEADER_RE.search(text)
                title = header.group(1).strip() if header else path.stem
                title = re.sub(r"^Proof:\s*", "", title, flags=re.IGNORECASE).strip()
                proof_texts[title.lower()] = _proof_text_from_markdown(text)
            else:
                theorems.append(theorem_from_markdown(text, domain="", filename=path.name))

    if not theorems:
        raise IngestionError(f"no theorems found under {root}")

    # Attach markdown proof texts to theorems whose names match.
    for theorem in theorems:
        proof_body = proof_texts.get(theorem.name.lower())
        if proof_body:
            theorem.proof_id = theorem.proof_id or f"PRF-MD-{theorem.theorem_id[4:]}"
            proof = Proof(
                proof_id=theorem.proof_id,
                theorem_id=theorem.theorem_id,
                original_text=proof_body,
            )
            proofs.append(proof)

    # Attach proof texts found in markdown back to their theorems, and
    # cross-link JSON proofs to their theorems.
    for theorem in theorems:
        for proof in proofs:
            if proof.theorem_id == theorem.theorem_id:
                theorem.proof_id = proof.proof_id
                break

    return theorems, proofs
