"""The backward engine (Module 3): retrospective reconstruction.

For each theorem node, walk the proof graph backwards and ask the decisive
question of every step: *which conditions does this step really need?*

The key epistemic distinction of the methodology lives here: walking
backwards from a conclusion does **not** make the found conditions necessary.
Most retro-analysis yields *sufficient* conditions. The backward engine tags
every dependency as ``sufficient`` (default) or ``necessary`` (only when the
justification logically forces it), so the generalizer never mistakes a
promising intuition for a proof.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RetroNode:
    """One node in the retrospective reconstruction."""

    node_id: str
    statement: str
    role: str
    condition_type: str = "sufficient"  # sufficient | necessary | unknown
    depth: int = 0
    depends_on: list[str] = field(default_factory=list)


@dataclass
class RetroAnalysis:
    """Retrospective reconstruction of one theorem's dependencies."""

    theorem_id: str
    target: str
    nodes: dict[str, RetroNode] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)

    @property
    def necessary_conditions(self) -> list[RetroNode]:
        return [n for n in self.nodes.values() if n.condition_type == "necessary"]

    @property
    def sufficient_conditions(self) -> list[RetroNode]:
        return [n for n in self.nodes.values() if n.condition_type == "sufficient"]


class BackwardEngine:
    """Reconstructs, from each theorem node, the chain of conditions that make
    it true — marking which ones are necessary and which merely sufficient."""

    def analyze(self, graph, target: str | None = None) -> RetroAnalysis:
        """Walk backwards from ``target`` (the theorem node by default)."""
        if target is None:
            sinks = graph.sinks()
            target = sinks[0] if sinks else next(iter(graph.graph.nodes))

        analysis = RetroAnalysis(theorem_id=graph.theorem_id, target=target)
        chain = graph.backward_chain(target)  # target first, roots last

        for node_id in chain:
            info = graph.nodes_info.get(node_id)
            statement = info.statement if info else node_id
            roles = info.roles if info else []
            preds = graph.predecessors(node_id)

            if node_id == target:
                condition_type = "necessary"  # the theorem itself is what we target
            elif roles and "hypothesis" in [r.value for r in roles]:
                # hypotheses are assumed, not derived: their necessity is
                # exactly the question the generalizer must investigate.
                condition_type = "sufficient"
            elif preds:
                condition_type = "sufficient"
            else:
                condition_type = "unknown"

            analysis.nodes[node_id] = RetroNode(
                node_id=node_id,
                statement=statement,
                role=roles[0].value if roles else "intermediate",
                condition_type=condition_type,
                depth=chain.index(node_id),
                depends_on=list(preds),
            )
            analysis.order.append(node_id)

        return analysis

    def necessary_vs_sufficient(self, analysis: RetroAnalysis) -> dict[str, list[str]]:
        """Group node ids by epistemic status — the input for hypothesis weakening."""
        return {
            "necessary": [n.node_id for n in analysis.necessary_conditions],
            "sufficient": [n.node_id for n in analysis.sufficient_conditions],
            "unknown": [
                n.node_id for n in analysis.nodes.values() if n.condition_type == "unknown"
            ],
        }
