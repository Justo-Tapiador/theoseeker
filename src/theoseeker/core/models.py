"""Structured data model for mathematical entities.

The design decision behind these models: a theorem is not a piece of text, it is
a structured mathematical object with hypotheses, a conclusion, a domain, a
provenance chain, and a validation status. This is what makes the knowledge base
queryable in the ways the methodology demands:

* which theorems originated this new result?
* which hypotheses were used, weakened, or dropped?
* which proofs depend on this lemma?
* in which discovery generation was it found?
* has it been formally verified?

Every node and every dependency keeps its source and justification. An LLM
claiming that two results are related is *not* the same thing as a proven
mathematical implication between them — ``status`` and ``validation_status``
exist to keep that distinction honest.
"""

from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def _uid(prefix: str) -> str:
    """Short, readable, collision-safe identifier."""
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _now() -> float:
    return time.time()


class NodeRole(str, Enum):
    """Function a node plays inside a proof (F_i in the methodology)."""

    HYPOTHESIS = "hypothesis"
    DEFINITION = "definition"
    LEMMA = "lemma"
    IDENTITY = "identity"
    ALGEBRA = "algebra"
    THEOREM = "theorem"
    INTERMEDIATE = "intermediate"


class TheoremStatus(str, Enum):
    """Lifecycle of a theorem inside the knowledge base."""

    KNOWN = "known"  # imported from the starting library
    DISCOVERED = "discovered"  # produced by TheoSeeker and validated
    CANDIDATE = "candidate"  # conjecture, not yet validated
    REFUTED = "refuted"  # counterexample found


class ValidationStatus(str, Enum):
    """How far a candidate has passed through the validation gauntlet."""

    UNVERIFIED = "unverified"
    STRUCTURAL_OK = "structural_ok"
    SYMBOLIC_OK = "symbolic_ok"
    NUMERICALLY_TESTED = "numerically_tested"
    REFUTED = "refuted"  # a concrete counterexample satisfying the hypotheses
    PROVEN = "proven"  # engine-verified proof chain (or Lean kernel, see proof_origin)
    MALFORMED = "malformed"  # ill-formed statement: rejected, *not* mathematically refuted


class MathematicalDomain(BaseModel):
    """A mathematical field: the mandatory first input of every experiment."""

    name: str
    key: str
    description: str = ""
    concepts: list[str] = Field(default_factory=list)
    typical_proof_techniques: list[str] = Field(default_factory=list)


class Hypothesis(BaseModel):
    """A condition under which a statement is claimed."""

    text: str
    necessary: bool = True  # provisional judgement; retro-analysis may flip it


class Theorem(BaseModel):
    theorem_id: str = Field(default_factory=lambda: _uid("THM"))
    name: str
    domain: str
    statement: str
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    conclusion: str = ""
    proof_id: str | None = None
    status: TheoremStatus = TheoremStatus.KNOWN
    generation: int = 0
    sources: list[str] = Field(default_factory=list)  # genealogy: theorem_ids of the origins
    created_at: float = Field(default_factory=_now)
    project_id: str | None = None  # set by the repository when loading from a project

    @property
    def hypothesis_texts(self) -> list[str]:
        return [h.text for h in self.hypotheses]


class ProofStep(BaseModel):
    step_id: str
    statement: str
    dependencies: list[str] = Field(default_factory=list)  # step_ids needed to establish this step
    justification: str = ""
    justification_type: str = "previous_step"
    role: NodeRole = NodeRole.INTERMEDIATE


class Proof(BaseModel):
    proof_id: str = Field(default_factory=lambda: _uid("PRF"))
    theorem_id: str
    original_text: str = ""
    steps: list[ProofStep] = Field(default_factory=list)
    missing_justifications: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class SharedNode(BaseModel):
    """A node where independent proofs converge — a generalization seed."""

    text: str
    canonical_form: str = ""  # canonical key of the statement
    roles: list[NodeRole] = Field(default_factory=list)
    appeared_in: list[str] = Field(default_factory=list)  # theorem_ids
    # "symbolic": SymPy-canonicalized identity (structural evidence);
    # "textual": normalized prose agreement (review candidate only).
    evidence: str = "textual"
    node_ids: dict[str, list[str]] = Field(default_factory=dict)  # theorem_id -> node ids

    @property
    def is_structural(self) -> bool:
        return self.evidence == "symbolic" or self.canonical_form.startswith("sym:")


class ConvergenceReport(BaseModel):
    """Outcome of comparing the proof graphs of several theorems."""

    pairs_compared: int = 0
    shared_nodes: list[SharedNode] = Field(default_factory=list)
    convergence_degree: float = 0.0  # shared nodes / nodes compared, in [0, 1]


class GeneralizationCandidate(BaseModel):
    """A proposed new statement born from a convergence."""

    candidate_id: str = Field(default_factory=lambda: _uid("CAND"))
    statement: str
    hypotheses: list[str] = Field(default_factory=list)
    conclusion: str = ""
    shared_structure: str = ""
    source_theorems: list[str] = Field(default_factory=list)
    shared_nodes: list[str] = Field(default_factory=list)
    generalization_level: str = "structure"  # object | condition | structure
    proof_strategy: str = ""
    possible_counterexamples: list[str] = Field(default_factory=list)
    discovery_generation: int = 0
    validation_status: ValidationStatus = ValidationStatus.UNVERIFIED
    is_new_theorem: bool = False
    provenance: dict[str, Any] = Field(default_factory=dict)
    created_at: float = Field(default_factory=_now)
    # v0.2 bookkeeping
    approval_status: str = "not_required"  # pending | approved | rejected | not_required
    parent_candidate_id: str | None = None  # derived (weakened / directional) candidate
    weakening_of: str | None = None  # hypothesis-weakening variant: the source candidate id
    direction: str = ""  # forward | backward for a directional split of an iff statement


class ValidationResult(BaseModel):
    """Result of pushing a candidate through the validation levels."""

    candidate_id: str
    structural_ok: bool | None = None
    symbolic_ok: bool | None = None
    numerical_ok: bool | None = None  # None = not attempted; False = refuted
    refuted_by: list[str] = Field(default_factory=list)
    proof_steps: list[ProofStep] = Field(default_factory=list)
    proof_complete: bool = False
    proof_gaps: list[str] = Field(default_factory=list)
    lean_status: str | None = None  # None = not attempted
    status: ValidationStatus = ValidationStatus.UNVERIFIED
    notes: list[str] = Field(default_factory=list)
    # v0.2 evidence
    witnesses: list[str] = Field(default_factory=list)  # concrete counterexample points
    objections: list[str] = Field(default_factory=list)  # unresolved reviewer objections
    directions: dict[str, bool] = Field(default_factory=dict)  # iff statement: per-direction proof
    proof_origin: str = ""  # engine | lean (who verified the proof chain)

    @property
    def is_proven(self) -> bool:
        return self.status == ValidationStatus.PROVEN


class DiscoveryEvent(BaseModel):
    """Entry of the experiment activity log."""

    timestamp: float = Field(default_factory=_now)
    kind: str  # ai | math | validation | task
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)


class GuidanceInstruction(BaseModel):
    """A human steering message injected into a running experiment."""

    text: str
    created_at: float = Field(default_factory=_now)
    applied: bool = False


class GenerationResult(BaseModel):
    """State of one recursive discovery generation."""

    generation: int
    input_theorem_ids: list[str] = Field(default_factory=list)
    shared_nodes_found: list[SharedNode] = Field(default_factory=list)
    candidates: list[GeneralizationCandidate] = Field(default_factory=list)
    validated_theorem_ids: list[str] = Field(default_factory=list)
    refuted_candidate_ids: list[str] = Field(default_factory=list)
    events: list[DiscoveryEvent] = Field(default_factory=list)
    # v0.2
    validations: dict[str, ValidationResult] = Field(default_factory=dict)  # candidate_id -> result
    weakened_candidates: list[GeneralizationCandidate] = Field(default_factory=list)
    equivalence_classes: list[list[str]] = Field(default_factory=list)  # theorem id groups
    hypothesis_necessity: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    budget_exhausted: bool = False
