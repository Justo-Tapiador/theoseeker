"""Unit tests: symbolic canonicalization and structural equivalence."""

from __future__ import annotations

from theoseeker.ingestion.normalizer import (
    are_equivalent,
    canonicalize,
    statements_agree,
)


class TestCanonicalization:
    def test_symbolic_key_uses_sympy(self):
        key = canonicalize("a^2 - b^2 = (a-b)(a+b)")
        assert key.startswith("sym:")

    def test_text_key_for_prose(self):
        key = canonicalize("Every compact metric space is sequentially compact.")
        assert key.startswith("txt:")
        assert "metric" in key

    def test_prose_canonicalization_collapses_noise(self):
        assert canonicalize("  Hello,   world. ") == canonicalize("hello world")


class TestEquivalence:
    def test_renamed_variables_are_equivalent(self):
        assert are_equivalent("a^2-b^2=(a-b)(a+b)", "x^2-y^2=(x-y)(x+y)")

    def test_shifted_index_variables_are_equivalent(self):
        assert are_equivalent("(n+1)^2-n^2=2n+1", "(k+1)^2-k^2=2k+1")

    def test_different_identities_are_not_equivalent(self):
        assert not are_equivalent("a^2-b^2=(a-b)(a+b)", "(n+1)^2-n^2=2n+1")

    def test_identical_prose_is_not_symbolic_equivalence(self):
        # textual agreement is never proof of structural equivalence
        assert not are_equivalent(
            "every compact space is complete", "every compact space is complete"
        )

    def test_text_agreement_is_substring_based(self):
        assert statements_agree(
            "Every compact metric space is complete.",
            "every compact metric space is complete",
        )
        assert not statements_agree("compactness", "convergence")

    def test_equivalent_statements_also_agree(self):
        assert statements_agree("a^2-b^2=(a-b)(a+b)", "x^2-y^2=(x-y)(x+y)")
