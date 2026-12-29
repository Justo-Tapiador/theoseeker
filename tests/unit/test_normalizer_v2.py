"""Unit tests: v0.2 normalizer — semantic comparison of statements."""

from __future__ import annotations

from theoseeker.ingestion.normalizer import (
    are_equivalent,
    canonicalize,
    normalize_text,
    same_text,
    similarity,
    similarity_to_any,
    statements_agree,
    tokens,
)


class TestNormalization:
    def test_iff_synonyms_fold(self):
        base = normalize_text("A metric space is compact if and only if it is complete and totally bounded.")
        assert normalize_text("A metric space is compact iff it is complete and totally bounded.") == base
        assert normalize_text("A metric space is compact ⟺ it is complete and totally bounded.") == base
        assert normalize_text(
            "Compactness exactly when completeness plus total boundedness."
        ) == normalize_text("Compactness iff completeness plus total boundedness.")

    def test_discourse_prefixes_stripped(self):
        assert normalize_text(
            "Theorem: Every bounded sequence has a convergent subsequence."
        ) == normalize_text("every bounded sequence has a convergent subsequence")
        a = normalize_text("We have x^2 = x. Hence it follows that y = 2.")
        assert a == normalize_text("x^2 = x. hence it follows that y = 2")

    def test_unicode_and_latex_fold(self):
        assert normalize_text("∀ n ≥ 1: n² ≥ n") == normalize_text("for all n >= 1: n^2 >= n")
        latex = normalize_text(r"$\forall a, b \in \mathbb{R}$: $(a+b)^2 = a^2 + 2ab + b^2$")
        assert latex == normalize_text("for all a, b in R: (a+b)^2 = a^2 + 2ab + b^2")
        assert normalize_text("2 × 3 − 1 = 5") == normalize_text("2 * 3 - 1 = 5")

    def test_smart_quotes_and_dashes(self):
        assert normalize_text("“x” – 1 ≤ 2") == normalize_text('"x" - 1 <= 2')


class TestKeys:
    def test_quantified_identity_is_symbolic(self):
        assert canonicalize("for all a, b: a^2 - b^2 = (a-b)(a+b)").startswith("sym:")
        assert are_equivalent("for all a, b: a^2 - b^2 = (a-b)(a+b)", "x^2 - y^2 = (x-y)(x+y)")

    def test_prose_stays_textual(self):
        assert canonicalize("Every compact metric space is complete.").startswith("txt:")


class TestNoveltyHelpers:
    def test_same_text_ignores_style_not_content(self):
        a = "A metric space is compact if and only if it is complete and totally bounded."
        assert same_text(a, "A metric space is compact iff it is complete and totally bounded")
        assert not same_text(a, "A metric space is compact if it is complete and totally bounded.")

    def test_similarity_ranks_related_statements(self):
        a = "A metric space is compact iff it is complete and totally bounded."
        near = "A metric space is compact exactly when it is complete and totally bounded."
        far = "The sum of the first n odd numbers equals n^2."
        assert similarity(a, near) > 0.8 > similarity(a, far)

    def test_similarity_to_any(self):
        known = ["Every bounded sequence has a convergent subsequence.", "Compact spaces are closed."]
        hit = similarity_to_any("Every bounded sequence has a convergent subsequence", known)
        assert hit == known[0]
        assert similarity_to_any("Prime numbers are infinite.", known) is None

    def test_tokens_remove_stopwords(self):
        assert "the" not in tokens("The quick brown fox")
        assert "quick" in tokens("The quick brown fox")

    def test_agreement_keeps_substring_semantics(self):
        assert statements_agree("K is compact", "K is compact and Hausdorff")
        assert not statements_agree("compact", "complete")
