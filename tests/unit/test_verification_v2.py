"""Unit tests: the v0.2 validation gauntlet (hypothesis-aware, witness-backed, honest)."""

from __future__ import annotations

from theoseeker.core.models import GeneralizationCandidate, ValidationStatus
from theoseeker.llm.mock import MockLLM
from theoseeker.llm.response_parser import validate_schema
from theoseeker.verification.numerical import probe_candidate_numerically
from theoseeker.verification.proof_validator import ProofValidator, check_proof_chain
from theoseeker.verification.symbolic import verify_candidate_detailed, verify_candidate_symbolically

BOUNDED = "Every continuous function from a compact metric space to an arbitrary metric space is bounded."


def _candidate(statement: str, hypotheses: list[str] | None = None) -> GeneralizationCandidate:
    return GeneralizationCandidate(statement=statement, hypotheses=hypotheses or [])


def _scripted(counterexamples=None, proof=None, incomplete_directions=()):
    """A mock whose adversarial and proof answers are scripted per call."""

    class Scripted(MockLLM):
        def _counterexamples(self, user_prompt: str):
            if counterexamples is None:
                return super()._counterexamples(user_prompt)
            return validate_schema(counterexamples, "find_counterexamples")

        def _proof(self, user_prompt: str):
            for direction in incomplete_directions:
                if f"'{direction}" in user_prompt:
                    return {
                        "proof_complete": False,
                        "steps": [{"id": "S1", "statement": "partial", "justification": "x"}],
                        "gaps": ["cannot close"],
                    }
            if proof is None:
                return super()._proof(user_prompt)
            return validate_schema(proof, "generate_proof")

    return Scripted()


class TestHypothesisAwareSymbolic:
    def test_true_under_hypotheses_is_recognised(self):
        v = verify_candidate_detailed(
            "for all a, b: sqrt(a*b) = sqrt(a)*sqrt(b)", ["a, b are positive real numbers"]
        )
        assert v.result is True, v.reason

    def test_same_statement_without_hypotheses_is_refuted_with_witness(self):
        v = verify_candidate_detailed("for all a, b: sqrt(a*b) = sqrt(a)*sqrt(b)", [])
        assert v.result is False
        assert v.witness is not None and "a=" in v.witness.describe()

    def test_witness_satisfies_hypotheses(self):
        v = verify_candidate_detailed("for all n: n^2 = 2n", ["n is a positive integer"])
        assert v.result is False
        point = v.witness.values["n"]
        assert int(point) >= 1  # never n = 0 or a negative value

    def test_undecided_when_no_witness_found(self, monkeypatch):
        # simplification cannot settle it and the witness search finds nothing:
        # the honest verdict is None (undecided), never False.
        import theoseeker.verification.symbolic as symbolic

        monkeypatch.setattr(symbolic, "find_counterexample", lambda *a, **k: None)
        v = symbolic.check_identity_detailed("for all n: n^2 = 2n", ["n is a positive integer"])
        assert v.result is None and "undecided" in v.reason

    def test_quantified_identity_gets_symbolic_key(self):
        assert verify_candidate_symbolically("∀ a, b ∈ ℝ: (a+b)² = a² + 2ab + b²") is True

    def test_telescoping_refutation_names_smallest_n(self):
        v = verify_candidate_detailed("sum_{k=1}^{n} k^2 = (n(n+1)/2)^2", ["n is a positive integer"])
        assert v.result is False and "n=2" in v.reason


class TestHypothesisAwareNumerical:
    def test_refutation_respects_hypotheses(self):
        ok, witnesses = probe_candidate_numerically(
            "for all n: n^2 - n = 0", hypotheses=["n is a positive integer"]
        )
        assert ok is False
        import re

        value = int(re.search(r"n=(\d+)", witnesses[0]).group(1))
        assert value >= 2  # n = 0 and n = 1 are not witnesses; negatives are excluded

    def test_bounded_domain_probed_between_integers(self):
        ok, witnesses = probe_candidate_numerically("for all x in [0,1]: x^3 = x", hypotheses=["x in [0,1]"])
        assert ok is False and "/" in witnesses[0].split(":")[0]

    def test_true_on_integers_only_not_refuted_by_fractions(self):
        # true for every integer; a fraction-free witness search must not "refute" it
        ok, _ = probe_candidate_numerically(
            "for all n: n^2 + n = 2 * (n * (n + 1) / 2)", hypotheses=["n is an integer"]
        )
        assert ok is True

    def test_undefined_points_are_not_counterexamples(self):
        ok, _ = probe_candidate_numerically("for all a: a/a = 1", hypotheses=["a is a nonzero real number"])
        assert ok is True


class TestMalformed:
    def test_structural_failure_is_malformed_not_refuted(self):
        result, events = ProofValidator(domain="real_analysis").validate(_candidate("Too short"))
        assert result.status == ValidationStatus.MALFORMED
        assert result.refuted_by == []
        assert any("ill-formed" in e.message for e in events)

    def test_markdown_leftovers_rejected(self):
        result, _ = ProofValidator().validate(_candidate("**Great** theorem ## about compactness"))
        assert result.status == ValidationStatus.MALFORMED


class TestAdversarialConfidence:
    def test_low_confidence_objection_does_not_refute(self):
        provider = _scripted(
            counterexamples={
                "verdict": "refuted",
                "counterexamples": [
                    {"description": "vague doubt", "reasoning": "unsure", "confidence": "low"}
                ],
                "notes": "",
            }
        )
        result, _ = ProofValidator(provider, domain="real_analysis").validate(
            _candidate(
                "A metric space is compact if and only if it is complete and totally bounded.",
                ["(K, d) is a metric space"],
            )
        )
        assert result.status != ValidationStatus.REFUTED
        assert result.objections and "low confidence" in result.objections[0]

    def test_medium_objection_blocks_proven_by_default(self):
        provider = _scripted(
            counterexamples={
                "verdict": "not_refuted",
                "counterexamples": [
                    {"description": "maybe non-Hausdorff", "reasoning": "hmm", "confidence": "medium"}
                ],
                "notes": "",
            }
        )
        result, events = ProofValidator(provider, domain="real_analysis").validate(
            _candidate(
                BOUNDED,
                ["K is a compact metric space", "f: K -> Y is continuous"],
            )
        )
        assert result.status != ValidationStatus.PROVEN
        assert any("objection" in e.message for e in events)

    def test_medium_objection_can_be_allowed_to_prove(self):
        provider = _scripted(
            counterexamples={
                "verdict": "not_refuted",
                "counterexamples": [{"description": "doubt", "reasoning": "hmm", "confidence": "medium"}],
                "notes": "",
            }
        )
        result, _ = ProofValidator(provider, domain="real_analysis", objections_block_proof=False).validate(
            _candidate(
                BOUNDED,
                ["K is a compact metric space", "f: K -> Y is continuous"],
            )
        )
        assert result.status == ValidationStatus.PROVEN

    def test_high_confidence_refutes(self):
        provider = _scripted(
            counterexamples={
                "verdict": "refuted",
                "counterexamples": [
                    {"description": "n = 5", "reasoning": "5 is 1 mod 4", "confidence": "high"}
                ],
                "notes": "",
            }
        )
        result, _ = ProofValidator(provider).validate(
            _candidate("Every integer n >= 2 has a prime divisor 3 (mod 4).")
        )
        assert result.status == ValidationStatus.REFUTED
        assert result.refuted_by and result.refuted_by[0].startswith("adversarial")


class TestProofChain:
    def _chain(self, deps):
        return {
            "proof_complete": True,
            "gaps": [],
            "steps": [
                {
                    "id": f"S{i + 1}",
                    "statement": f"step {i + 1}",
                    "dependencies": d,
                    "justification_type": "previous_step",
                }
                for i, d in enumerate(deps)
            ],
        }

    def _steps(self, deps):
        from theoseeker.core.models import ProofStep

        payload = validate_schema(self._chain(deps), "generate_proof")
        return [
            ProofStep(
                step_id=s.id,
                statement=s.statement,
                dependencies=s.dependencies,
                justification_type=s.justification_type,
            )
            for s in payload.steps
        ]

    def test_dangling_dependency_is_a_gap(self):
        defects = check_proof_chain(self._steps([[], ["S1", "GHOST"], ["S2"]]))
        assert any("GHOST" in d for d in defects)

    def test_forward_citation_is_a_gap(self):
        defects = check_proof_chain(self._steps([["S2"], [], ["S1"]]))
        assert any("not an earlier step" in d for d in defects)

    def test_clean_chain_has_no_defects(self):
        assert check_proof_chain(self._steps([[], ["S1"], ["S2"]])) == []

    def test_validator_rejects_dangling_proof(self):
        provider = _scripted(proof=self._chain([[], ["S1", "GHOST-LEMMA"], ["S2"]]))
        result, events = ProofValidator(provider, domain="real_analysis").validate(
            _candidate(
                BOUNDED,
                ["K is a compact metric space"],
            )
        )
        assert result.status != ValidationStatus.PROVEN
        assert any("rejected" in e.message for e in events)


class TestEquivalenceDirections:
    IFF = "A metric space is compact if and only if it is complete and totally bounded."

    def test_both_directions_proven(self):
        result, _ = ProofValidator(MockLLM(), domain="real_analysis").validate(
            _candidate(self.IFF, ["(K, d) is a metric space"])
        )
        assert result.directions == {"forward": True, "backward": False}  # the mock declines the converse
        assert result.status != ValidationStatus.PROVEN

    def test_one_direction_is_not_the_whole_equivalence(self):
        provider = _scripted(incomplete_directions=("backward",))
        result, events = ProofValidator(provider, domain="real_analysis").validate(_candidate(self.IFF))
        assert result.directions == {"forward": True, "backward": False}
        assert result.status != ValidationStatus.PROVEN
        assert any("backward direction" in e.message and "incomplete" in e.message for e in events)

    def test_non_iff_records_no_directions(self):
        result, _ = ProofValidator(MockLLM(), domain="real_analysis").validate(_candidate(BOUNDED))
        assert result.directions == {} and result.status == ValidationStatus.PROVEN
        assert result.proof_origin == "engine"
