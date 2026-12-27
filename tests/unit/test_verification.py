"""Unit tests: the validation gauntlet."""

from __future__ import annotations

from theoseeker.core.models import GeneralizationCandidate, ValidationStatus
from theoseeker.verification.numerical import probe_candidate_numerically
from theoseeker.verification.proof_validator import ProofValidator
from theoseeker.verification.structural import StructuralValidator
from theoseeker.verification.symbolic import verify_candidate_symbolically


class TestStructural:
    def test_well_formed_candidate_passes(self):
        c = GeneralizationCandidate(
            statement="A metric space is compact if and only if it is complete and totally bounded.",
            hypotheses=["(K, d) is a metric space"],
        )
        ok, notes = StructuralValidator().validate(c, domain="real_analysis")
        assert ok, notes

    def test_prompt_leftovers_fail(self):
        c = GeneralizationCandidate(
            statement="As an AI, I cannot prove this TODO statement here.",
            hypotheses=[],
        )
        ok, notes = StructuralValidator().validate(c, domain="real_analysis")
        assert not ok

    def test_short_statement_fails(self):
        c = GeneralizationCandidate(statement="Too short", hypotheses=[])
        ok, _ = StructuralValidator().validate(c)
        assert not ok


class TestSymbolic:
    def test_true_identity(self):
        assert verify_candidate_symbolically("for all a, b: a^2 - b^2 = (a-b)(a+b)") is True

    def test_false_identity(self):
        assert verify_candidate_symbolically("for all n: (n+1)^2 - n^2 = n") is False

    def test_prose_returns_none(self):
        assert (
            verify_candidate_symbolically("Every compact metric space is complete.") is None
        )

    def test_telescoping_sum(self):
        assert verify_candidate_symbolically("sum_{k=1}^{n} 2k-1 = n^2") is True
        assert verify_candidate_symbolically("sum_{k=1}^{n} 2k-1 = n^3") is False


class TestNumerical:
    def test_true_identity_passes_sampling(self):
        ok, _ = probe_candidate_numerically("for all a, b: a^2 - b^2 = (a-b)(a+b)")
        assert ok is True

    def test_false_identity_refuted_with_witness(self):
        ok, witnesses = probe_candidate_numerically("for all a, b: (a+b)^2 = a^2 + b^2")
        assert ok is False
        assert witnesses and "Counterexample" in witnesses[0]

    def test_prose_not_attempted(self):
        ok, witnesses = probe_candidate_numerically("Every compact space is complete.")
        assert ok is None and witnesses == []


class TestGauntlet:
    def test_refuted_by_symbolic_level(self):
        validator = ProofValidator(domain="number_theory")  # no provider: local levels only
        c = GeneralizationCandidate(
            statement="for all n: n^2 = 2n",
            hypotheses=["n is a positive integer"],
        )
        result, events = validator.validate(c)
        assert result.status == ValidationStatus.REFUTED
        assert any("symbolic" in reason for reason in result.refuted_by)

    def test_proven_candidate_without_provider_needs_full_levels(self):
        # symbolic verification settles this one exactly, but Level 'proven'
        # requires an engine proof: without a provider it stays a conjecture.
        validator = ProofValidator(domain="number_theory")
        c = GeneralizationCandidate(
            statement="for all a, b: a^2 - b^2 = (a-b)(a+b)",
            hypotheses=["a, b are positive integers"],
        )
        result, _ = validator.validate(c)
        assert result.status == ValidationStatus.SYMBOLIC_OK
        assert not result.is_proven
