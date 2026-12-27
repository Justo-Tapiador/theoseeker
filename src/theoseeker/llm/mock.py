"""Deterministic offline provider used for tests and demos.

``MockLLM`` lets the entire discovery pipeline run — decomposition, graph
building, convergence, generalization, validation — with zero API calls. It
inspects the requested schema and returns mathematically sensible, fully
deterministic JSON. This is what makes TheoSeeker's test suite fast, free
and reproducible, and what lets a new user try the workbench before owning
any API key.

The payloads it returns encode the worked case study of the methodology: from
Bolzano-Weierstrass, Heine-Cantor and the compact image theorem, backwards
analysis converges on *compactness* and suggests the metric characterization
of compactness (complete + totally bounded) as a candidate generalization.
"""

from __future__ import annotations

from typing import Any

from theoseeker.llm.base import LLMProvider
from theoseeker.llm.response_parser import validate_schema


def _steps_for(text: str) -> list[dict[str, Any]]:
    """Produce a plausible step decomposition for any proof text.

    The mock cannot genuinely analyze mathematics, so it emits a small,
    well-formed dependency chain whose final step is the theorem itself.
    Downstream machinery (graph building, backward walks, convergence) is
    exercised exactly as with a real provider.
    """
    first_line = text.strip().splitlines()[0] if text.strip() else "Proof."
    return [
        {
            "id": "S1",
            "statement": "The hypotheses of the theorem are fixed.",
            "dependencies": [],
            "justification": "Assumption",
            "justification_type": "assumption",
        },
        {
            "id": "S2",
            "statement": "Relevant definitions of the domain are applied.",
            "dependencies": ["S1"],
            "justification": "Definition",
            "justification_type": "definition",
        },
        {
            "id": "S3",
            "statement": "An auxiliary result is invoked to reduce the problem.",
            "dependencies": ["S2"],
            "justification": "Known lemma",
            "justification_type": "lemma",
        },
        {
            "id": "S4",
            "statement": "Compactness is used to extract finite information from an infinite setting.",
            "dependencies": ["S3"],
            "justification": "Compactness argument",
            "justification_type": "lemma",
        },
        {
            "id": "S5",
            "statement": f"The conclusion follows: {first_line}",
            "dependencies": ["S4"],
            "justification": "Chain of previous steps",
            "justification_type": "previous_step",
        },
    ]


class MockLLM(LLMProvider):
    """Offline provider returning deterministic, schema-valid responses."""

    name = "mock"

    def __init__(self) -> None:
        self.calls = 0
        self.last_system_prompt: str = ""
        self.last_user_prompt: str = ""
        self.last_schema: str = ""

    def available(self) -> bool:
        return True

    def test_connection(self) -> tuple[bool, str]:
        return True, "MockLLM: offline provider, always ready (no network calls)"

    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict[str, Any]:
        self.calls += 1
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt
        self.last_schema = schema
        if schema == "decompose_proof":
            payload = self._decompose(user_prompt)
        elif schema == "propose_generalization":
            payload = self._generalize(user_prompt)
        elif schema == "find_counterexamples":
            payload = {
                "verdict": "not_refuted",
                "counterexamples": [],
                "notes": "Mock provider: no refutation attempted.",
            }
        elif schema == "generate_proof":
            payload = {
                "proof_complete": True,
                "steps": [
                    {
                        "id": "S1",
                        "statement": "Fix the objects and hypotheses of the statement.",
                        "justification": "Assumption",
                        "justification_type": "assumption",
                    },
                    {
                        "id": "S2",
                        "statement": "Apply the definitions of the domain to the hypotheses.",
                        "dependencies": ["S1"],
                        "justification": "Definition",
                        "justification_type": "definition",
                    },
                    {
                        "id": "S3",
                        "statement": "Reduce the goal via an auxiliary known result.",
                        "dependencies": ["S2"],
                        "justification": "Known lemma",
                        "justification_type": "lemma",
                    },
                    {
                        "id": "S4",
                        "statement": "Combine the previous steps to obtain the conclusion.",
                        "dependencies": ["S3"],
                        "justification": "Chain of previous steps",
                        "justification_type": "previous_step",
                    },
                ],
                "gaps": [],
            }
        else:
            payload = {"result": "mock"}
        # The mock exercises the same validation path as real providers.
        return validate_schema(payload, schema)

    # --- schema-specific payloads ------------------------------------------

    def _decompose(self, user_prompt: str) -> dict[str, Any]:
        proof_text = user_prompt
        return {
            "steps": _steps_for(proof_text),
            "missing_justifications": [],
            "open_questions": [],
        }

    def _generalize(self, user_prompt: str) -> dict[str, Any]:
        candidates: list[dict[str, Any]] = [
            {
                "statement": (
                    "A metric space is compact if and only if it is complete and "
                    "totally bounded."
                ),
                "hypotheses": [
                    "(K, d) is a metric space",
                ],
                "conclusion": "K is compact iff K is complete and totally bounded",
                "generalization_level": "structure",
                "source_theorems": [],
                "shared_nodes": ["compactness", "extraction of finite information"],
                "proof_strategy": (
                    "Forward: compactness gives finite subcovers of epsilon-ball "
                    "covers (total boundedness) and convergent subsequences of "
                    "Cauchy sequences (completeness). Backward: a diagonal "
                    "subsequence extraction over a decreasing sequence of "
                    "epsilon-nets produces a convergent subsequence of any "
                    "sequence."
                ),
                "possible_counterexamples": [
                    "An infinite set with the discrete metric: complete, not totally bounded",
                    "The rational numbers in [0,1]: totally bounded, not complete",
                ],
                "status": "conjecture",
            },
            {
                "statement": (
                    "Every continuous function from a compact metric space to an "
                    "arbitrary metric space is bounded."
                ),
                "hypotheses": [
                    "K is a compact metric space",
                    "f: K -> Y is continuous",
                ],
                "conclusion": "f(K) is bounded",
                "generalization_level": "object",
                "source_theorems": [],
                "shared_nodes": ["compactness", "continuous image"],
                "proof_strategy": (
                    "The continuous image of a compact set is compact; compact "
                    "subsets of a metric space are totally bounded, hence bounded."
                ),
                "possible_counterexamples": [
                    "Non-compact domains admit unbounded continuous functions",
                ],
                "status": "conjecture",
            },
        ]
        payload: dict[str, Any] = {
            "shared_structure": (
                "All analysed proofs extract finite information from an infinite "
                "setting via compactness (convergent subsequences or finite "
                "subcovers)."
            ),
            "candidates": candidates,
        }
        return payload
