"""Unit tests: convergence detection and levels."""

from __future__ import annotations

from theoseeker.analysis.backward_engine import BackwardEngine
from theoseeker.analysis.convergence import ConvergenceDetector
from theoseeker.core.models import Hypothesis, Proof, ProofStep, Theorem
from theoseeker.graph.proof_graph import GraphBuilder


def _build(name: str, steps: list[tuple[str, str, list[str]]], hyps: list[str]) -> tuple:
    theorem = Theorem(
        name=name,
        domain="real_analysis",
        statement=f"{name} conclusion.",
        hypotheses=[Hypothesis(text=h) for h in hyps],
    )
    proof = Proof(
        theorem_id=theorem.theorem_id,
        steps=[
            ProofStep(step_id=sid, statement=stmt, dependencies=deps)
            for sid, stmt, deps in steps
        ],
    )
    return theorem, GraphBuilder().build(theorem, proof)


class TestConvergence:
    def test_shared_hypothesis_is_detected(self):
        common = "K is a compact metric space"
        t1, g1 = _build(
            "BW",
            [("S1", "Extract convergent subsequence.", [])],
            [common, "sequence is bounded"],
        )
        t2, g2 = _build(
            "HC",
            [("S1", "Prove uniform continuity.", [])],
            [common, "f is continuous"],
        )
        report = ConvergenceDetector().find_convergences([g1, g2])
        assert report.pairs_compared == 1
        assert any(common in node.text for node in report.shared_nodes)

    def test_no_convergence_for_disjoint_proofs(self):
        t1, g1 = _build("A", [("S1", "alpha statement.", [])], ["alpha hypothesis"])
        t2, g2 = _build("B", [("S1", "beta statement.", [])], ["beta hypothesis"])
        report = ConvergenceDetector().find_convergences([g1, g2])
        assert report.shared_nodes == []

    def test_symbolic_identity_convergence(self):
        t1, g1 = _build("A", [("S1", "a^2 - b^2 = (a-b)(a+b)", [])], ["h1"])
        t2, g2 = _build("B", [("S1", "x^2 - y^2 = (x-y)(x+y)", [])], ["h2"])
        report = ConvergenceDetector().find_convergences([g1, g2])
        assert any("a^2 - b^2" in node.text for node in report.shared_nodes)

    def test_single_graph_returns_empty(self):
        t1, g1 = _build("A", [("S1", "only one proof.", [])], ["h"])
        report = ConvergenceDetector().find_convergences([g1])
        assert report.pairs_compared == 0

    def test_convergence_levels(self):
        from theoseeker.core.models import SharedNode

        detector = ConvergenceDetector()
        assert detector.classify_level([]) == "none"
        local = [SharedNode(text="n", appeared_in=["a", "b"])]
        assert detector.classify_level(local) == "local"
        structural = [
            SharedNode(text="n", canonical_form="txt:x", appeared_in=["a", "b", "c"])
        ]
        assert detector.classify_level(structural) == "structural"
        generative = [
            SharedNode(text="n", canonical_form="sym:x", appeared_in=["a", "b", "c"]),
            SharedNode(text="m", canonical_form="sym:y", appeared_in=["a", "b", "c"]),
        ]
        assert detector.classify_level(generative) == "generative"


class TestBackwardEngine:
    def test_classification_of_conditions(self):
        t, g = _build(
            "T",
            [("S1", "step one.", []), ("S2", "step two.", ["S1"])],
            ["H"],
        )
        engine = BackwardEngine()
        analysis = engine.analyze(g)
        assert analysis.target == "T"
        assert analysis.nodes["T"].condition_type == "necessary"
        assert analysis.nodes["H1"].condition_type == "sufficient"
        groups = engine.necessary_vs_sufficient(analysis)
        assert "T" in groups["necessary"]
        assert "H1" in groups["sufficient"]

    def test_backward_chain_depths(self):
        t, g = _build(
            "T",
            [("S1", "one.", []), ("S2", "two.", ["S1"]), ("S3", "three.", ["S2"])],
            ["H"],
        )
        analysis = BackwardEngine().analyze(g)
        assert analysis.nodes["T"].depth == 0
        assert analysis.nodes["H1"].depth > analysis.nodes["S3"].depth
