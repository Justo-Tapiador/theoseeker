"""Response parsing and repair for LLM JSON outputs.

JSON mode guarantees *syntactic* structure, not mathematical correctness. In
practice providers still wrap payloads in code fences, prepend prose, or emit
trailing commas. This module turns almost-JSON into JSON and validates it
against the expected response schemas with Pydantic.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError


class DecomposedStep(BaseModel):
    id: str
    statement: str
    dependencies: list[str] = Field(default_factory=list)
    justification: str = ""
    justification_type: str = "previous_step"


class DecomposeResponse(BaseModel):
    steps: list[DecomposedStep] = Field(default_factory=list)
    missing_justifications: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class GeneralizationCandidatePayload(BaseModel):
    statement: str
    hypotheses: list[str] = Field(default_factory=list)
    conclusion: str = ""
    generalization_level: str = "structure"
    source_theorems: list[str] = Field(default_factory=list)
    shared_nodes: list[str] = Field(default_factory=list)
    proof_strategy: str = ""
    possible_counterexamples: list[str] = Field(default_factory=list)
    status: str = "conjecture"


class GeneralizeResponse(BaseModel):
    shared_structure: str = ""
    candidates: list[GeneralizationCandidatePayload] = Field(default_factory=list)


class CounterexamplePayload(BaseModel):
    description: str
    reasoning: str = ""
    confidence: str = "medium"


class CounterexampleResponse(BaseModel):
    verdict: str = "not_refuted"
    counterexamples: list[CounterexamplePayload] = Field(default_factory=list)
    notes: str = ""


class ProofStepPayload(BaseModel):
    id: str
    statement: str
    dependencies: list[str] = Field(default_factory=list)
    justification: str = ""
    justification_type: str = "previous_step"


class GeneratedProofResponse(BaseModel):
    proof_complete: bool = False
    steps: list[ProofStepPayload] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json_text(raw: str) -> str:
    """Strip code fences and surrounding prose, keeping the outermost JSON object."""
    text = raw.strip()
    if not text:
        return ""
    fenced = _FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    # Find the outermost {...} when prose wraps the payload.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    return text


def repair_json(text: str) -> str:
    """Best-effort repair of common JSON defects (trailing commas, smart quotes)."""
    repaired = text
    repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
    repaired = repaired.replace("\u201c", '"').replace("\u201d", '"')
    repaired = repaired.replace("\u2018", "'").replace("\u2019", "'")
    return repaired


def parse_json_payload(raw: str) -> dict[str, Any]:
    """Parse an LLM response into a dict, applying repairs when needed."""
    if not raw or not raw.strip():
        raise ValueError("Empty response from provider")
    text = extract_json_text(raw)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(repair_json(text))
    except json.JSONDecodeError as exc:  # pragma: no cover - defensive
        snippet = text[:200].replace("\n", " ")
        raise ValueError(f"Unparseable JSON response from provider: {exc} ... {snippet}") from exc


def validate_schema(payload: dict[str, Any], schema: str):
    """Validate a parsed payload against the named response schema."""
    schemas = {
        "decompose_proof": DecomposeResponse,
        "propose_generalization": GeneralizeResponse,
        "find_counterexamples": CounterexampleResponse,
        "generate_proof": GeneratedProofResponse,
    }
    model = schemas.get(schema)
    if model is None:
        return payload
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(f"Response does not match schema '{schema}': {exc}") from exc
