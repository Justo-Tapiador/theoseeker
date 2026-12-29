"""Unit tests: equivalence detection, hypothesis weakening, budgets, graph rendering."""

from __future__ import annotations

from pathlib import Path

import pytest

from theoseeker.analysis.equivalence import (
    directions_of,
    duplicate_statements,
    equivalence_classes,
    split_iff,
    split_implication,
)
from theoseeker.analysis.weakening import HypothesisWeakener, necessity_record
from theoseeker.core.models import GeneralizationCandidate, ValidationResult, ValidationStatus
from theoseeker.graph.graph_exporter import to_graphml, to_mermaid
from theoseeker.graph.proof_graph import GraphBuilder
from theoseeker.graph.render import shared_keys_across, to_svg
from theoseeker.llm.base import LLMProvider
from theoseeker.llm.budget import Budget, BudgetedProvider, BudgetExhausted


def _build(name: str, steps: list[tuple[str, str, list[str]]], hyps: list[str]):
    from theoseeker.core.models import Hypothesis, Proof, ProofStep, Theorem

    theorem = Theorem(
        name=name,
        domain="real_analysis",
        statement=f"{name} conclusion.",
        hypotheses=[Hypothesis(text=h) for h in hyps],
    )
    proof = Proof(
        theorem_id=theorem.theorem_id,
        steps=[ProofStep(step_id=sid, statement=stmt, dependencies=deps) for sid, stmt, deps in steps],
    )
    return theorem, GraphBuilder().build(theorem, proof)


class TestSplitIff:
    def test_synonyms(self):
        for text in ("A iff B.", "A if and only if B.", "A ⟺ B", "A exactly when B."):
            assert split_iff(text) == ("A", "B"), text

    def test_no_connective_or_ambiguous(self):
        assert split_iff("Every compact space is closed.") is None
        assert split_iff("A iff B iff C") is None  # two connectives: not a clean split

    def test_directions(self):
        forward, backward = directions_of("A metric space is compact iff it is complete and totally bounded.")
        assert forward == ("forward", "A metric space is compact implies it is complete and totally bounded")
        assert backward[0] == "backward" and backward[1].startswith("it is complete")

    def test_implication_split(self):
        assert split_implication("If K is compact then f is bounded.") == ("K is compact", "f is bounded")
        assert split_implication("K is compact implies f is bounded") == ("K is compact", "f is bounded")
        assert split_implication("Every compact space is closed.") is None


class TestEquivalenceClasses:
    def test_symbolic_identity_groups(self):
        groups = equivalence_classes(
            {"t1": "a^2 - b^2 = (a-b)(a+b)", "t2": "x^2 - y^2 = (x-y)(x+y)", "t3": "n^2 = 2n"}
        )
        assert groups == [["t1", "t2"]]

    def test_prose_is_never_declared_equivalent(self):
        assert equivalence_classes({"a": "Compact implies closed.", "b": "Compact implies closed."}) == []
        assert duplicate_statements({"a": "Compact implies closed.", "b": "compact implies closed"}) == [
            ["a", "b"]
        ]


class TestWeakening:
    def _candidate(self, hypotheses):
        return GeneralizationCandidate(
            statement="Every continuous function from a compact metric space to a metric space is bounded.",
            hypotheses=hypotheses,
        )

    def test_one_variant_per_hypothesis_plus_unconditional(self):
        variants = HypothesisWeakener(max_variants=5).propose(
            self._candidate(["K is compact", "f is continuous"])
        )
        dropped = [v.provenance["dropped"] for v in variants]
        assert dropped == [["K is compact"], ["f is continuous"], ["K is compact", "f is continuous"]]
        assert all(v.statement == variants[0].statement for v in variants)
        assert all(v.generalization_level == "condition" for v in variants)
        assert all(v.validation_status == ValidationStatus.UNVERIFIED for v in variants)

    def test_budget_respected(self):
        assert len(HypothesisWeakener(max_variants=1).propose(self._candidate(["a", "b"]))) == 1

    def test_no_hypotheses_no_variants(self):
        assert HypothesisWeakener().propose(self._candidate([])) == []

    def test_necessity_record(self):
        refuted = ValidationResult(
            candidate_id="C", status=ValidationStatus.REFUTED, witnesses=["n=2: 2 != 0"]
        )
        record = necessity_record(["n is positive"], refuted)
        assert (
            record["status"] == "necessary"
            and "n=2" in record["evidence"]
            and record["dropped"] == "n is positive"
        )
        proven = necessity_record(["h"], ValidationResult(candidate_id="C", status=ValidationStatus.PROVEN))
        assert proven["status"] == "redundant"
        open_ = necessity_record(
            ["h"], ValidationResult(candidate_id="C", status=ValidationStatus.NUMERICALLY_TESTED)
        )
        assert open_["status"] == "possibly_redundant"


class CountingProvider(LLMProvider):
    name = "counting"

    def __init__(self, tokens_per_call: int = 100):
        self.calls = 0
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.tokens_per_call = tokens_per_call

    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict:
        self.calls += 1
        self.total_prompt_tokens += self.tokens_per_call // 2
        self.total_completion_tokens += self.tokens_per_call // 2
        return {"ok": True}


class TestBudget:
    def test_call_limit(self):
        provider = BudgetedProvider(CountingProvider(), Budget(max_calls=3))
        for _ in range(3):
            provider.ask("s", "u")
        with pytest.raises(BudgetExhausted):
            provider.ask("s", "u")
        assert provider.budget.calls == 3 and "call budget" in provider.budget.stopped_reason

    def test_token_limit(self):
        provider = BudgetedProvider(CountingProvider(tokens_per_call=60), Budget(max_tokens=200))
        for _ in range(4):
            provider.ask("s", "u")  # the call that crosses the line still runs...
        assert provider.budget.tokens == 240
        with pytest.raises(BudgetExhausted):
            provider.ask("s", "u")  # ...the next one is refused

    def test_unlimited_budget_never_blocks(self):
        provider = BudgetedProvider(CountingProvider(), Budget(max_calls=None, max_tokens=None))
        for _ in range(50):
            provider.ask("s", "u")
        assert provider.calls == 50 and provider.name == "counting"


class TestGraphRendering:
    def test_svg_layers_and_highlight(self):
        t, g = _build("BW", [("S1", "Extract convergent subsequence.", [])], ["K is a compact metric space"])
        svg = to_svg(g, highlight={"txt:k is a compact metric space"}, title="BW")
        assert svg.startswith("<svg") and svg.endswith("</svg>")
        assert svg.count("<rect") >= 2  # node boxes
        assert "#fbbf24" in svg  # amber halo for the highlighted hypothesis
        assert "H1" in svg and "S1" in svg and "T" in svg
        # theorem on top (smaller y), hypothesis at the bottom; halo marked on the node
        import re

        ys = {node: float(y) for y, node in re.findall(r'y="([\d.]+)"[^>]*data-node="(\w+)"', svg)}
        assert ys["T"] < ys["H1"]
        assert 'data-node="H1" data-role="hypothesis" data-shared' in svg

    def test_shared_keys_across(self):
        _, g1 = _build("A", [("S1", "K is compact", [])], ["h"])
        _, g2 = _build("B", [("S1", "K is compact", [])], ["h2"])
        _, g3 = _build("C", [("S1", "unrelated", [])], ["h3"])
        assert "txt:k is compact" in shared_keys_across([g1, g2, g3])

    def test_exports(self, tmp_path: Path):
        _, g = _build("BW", [("S1", "step", []), ("S2", "next", ["S1"])], ["h"])
        path = to_graphml(g, tmp_path / "g.graphml")
        text = path.read_text()
        assert "<graphml" in text and 'attr.name="roles"' in text
        mermaid = to_mermaid(g)
        assert mermaid.startswith("```mermaid") and "-->" in mermaid

    def test_builder_reports_and_survives_bad_citations(self):
        from theoseeker.core.models import Hypothesis, Proof, ProofStep, Theorem

        t = Theorem(name="T", domain="real_analysis", statement="s", hypotheses=[Hypothesis(text="h")])
        proof = Proof(
            theorem_id=t.theorem_id,
            steps=[
                ProofStep(step_id="S1", statement="a", dependencies=["S2"]),
                ProofStep(step_id="S2", statement="b", dependencies=["S1"]),
                ProofStep(step_id="S3", statement="contributes", dependencies=[]),
                ProofStep(step_id="S4", statement="concludes", dependencies=["S3"]),
            ],
        )
        g = GraphBuilder().build(t, proof)
        assert g.is_dag()  # cyclic edges refused
        assert any("not an earlier step" in m for m in proof.missing_justifications)
        assert any("S1" in q for q in proof.open_questions)  # cut off from the conclusion
        assert any("S2" in q for q in proof.open_questions)
        assert g.backward_chain("T")  # walkable
