"""Unit tests: proof graph construction and retrospection."""

from __future__ import annotations

from theoseeker.core.models import Hypothesis, Proof, ProofStep, Theorem
from theoseeker.graph.proof_graph import GraphBuilder, merge_graphs


def _theorem() -> Theorem:
    return Theorem(
        name="Sample theorem",
        domain="real_analysis",
        statement="The conclusion holds.",
        hypotheses=[Hypothesis(text="K is compact"), Hypothesis(text="f is continuous")],
    )


def _proof(tid: str) -> Proof:
    return Proof(
        theorem_id=tid,
        steps=[
            ProofStep(step_id="S1", statement="Fix the setting.", dependencies=[]),
            ProofStep(step_id="S2", statement="Apply compactness.", dependencies=["S1"]),
            ProofStep(step_id="S3", statement="Conclude.", dependencies=["S2"]),
        ],
    )


class TestGraphBuilder:
    def test_graph_contains_hypotheses_steps_and_theorem(self):
        t = _theorem()
        g = GraphBuilder().build(t, _proof(t.theorem_id))
        assert set(g.graph.nodes) == {"H1", "H2", "S1", "S2", "S3", "T"}

    def test_graph_is_dag(self):
        t = _theorem()
        g = GraphBuilder().build(t, _proof(t.theorem_id))
        assert g.is_dag()

    def test_roots_and_sinks(self):
        t = _theorem()
        g = GraphBuilder().build(t, _proof(t.theorem_id))
        assert set(g.roots()) == {"H1", "H2"}
        assert g.sinks() == ["T"]

    def test_ancestors_of_theorem_is_full_closure(self):
        t = _theorem()
        g = GraphBuilder().build(t, _proof(t.theorem_id))
        assert g.ancestors("T") == {"H1", "H2", "S1", "S2", "S3"}

    def test_backward_chain_starts_at_target(self):
        t = _theorem()
        g = GraphBuilder().build(t, _proof(t.theorem_id))
        chain = g.backward_chain("T")
        assert chain[0] == "T"
        assert chain[-1] in {"H1", "H2"}

    def test_export_includes_theorem_id(self):
        t = _theorem()
        g = GraphBuilder().build(t, _proof(t.theorem_id))
        data = g.export()
        assert data["theorem_id"] == t.theorem_id
        assert len(data["nodes"]) == 6


class TestMerge:
    def test_merge_preserves_all_nodes(self):
        t1, t2 = _theorem(), _theorem()
        g1 = GraphBuilder().build(t1, _proof(t1.theorem_id))
        g2 = GraphBuilder().build(t2, _proof(t2.theorem_id))
        merged = merge_graphs([g1, g2])
        assert merged.number_of_nodes() == 6  # ids coincide, so union is 6
        assert merged.number_of_edges() == 5
