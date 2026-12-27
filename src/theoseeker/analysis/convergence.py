"""Convergence detection (Module 4): where independent proofs meet.

This is the heart of the methodology. If different proofs of apparently
independent results keep needing the same property, that property is a
privileged candidate for a more general principle — the *principle of
retrospective convergence*.

Matching is layered, from strongest to weakest evidence:

1. **Symbolic** — SymPy-canonicalized keys coincide: the same identity under
   renamed variables. Counted as structural convergence.
2. **Textual** — normalized statements agree (one contains the other).
   Counted as candidate convergence, flagged for review.

Textual similarity is never treated as proof of equivalence; it only queues
nodes for the generalizer (and, ultimately, the human) to examine.
"""

from __future__ import annotations

from itertools import combinations

from theoseeker.core.models import ConvergenceReport, NodeRole, SharedNode
from theoseeker.graph.proof_graph import ProofGraph
from theoseeker.ingestion.normalizer import are_equivalent, statements_agree


class ConvergenceDetector:
    """Detects shared nodes across the dependency graphs of several proofs."""

    def __init__(self, *, min_occurrences: int = 2) -> None:
        self.min_occurrences = min_occurrences

    # --- pairwise ------------------------------------------------------------

    def compare(self, graph_a: ProofGraph, graph_b: ProofGraph) -> ConvergenceReport:
        """Compare two proof graphs node by node."""
        shared: dict[str, SharedNode] = {}
        compared = 0
        for id_a, info_a in graph_a.nodes_info.items():
            for id_b, info_b in graph_b.nodes_info.items():
                if id_a == id_b:  # same node id (e.g. shared hypothesis id)
                    key = info_a.canonical_key or f"raw:{id_a}"
                    self._record(shared, key, info_a.statement, info_a.roles,
                                 graph_a.theorem_id, graph_b.theorem_id, structural=True)
                    compared += 1
                    continue
                if are_equivalent(info_a.statement, info_b.statement):
                    key = info_a.canonical_key
                    self._record(shared, key, info_a.statement, info_a.roles,
                                 graph_a.theorem_id, graph_b.theorem_id, structural=True)
                    compared += 1
                elif statements_agree(info_a.statement, info_b.statement):
                    key = f"txt:{info_a.canonical_key.removeprefix('txt:').removeprefix('sym:')}"
                    self._record(shared, f"~{key}", info_a.statement, info_a.roles,
                                 graph_a.theorem_id, graph_b.theorem_id, structural=False)
                    compared += 1
        return self._report(shared, pairs=1, compared=max(compared, 1))

    # --- multi-graph ---------------------------------------------------------

    def find_convergences(self, graphs: list[ProofGraph]) -> ConvergenceReport:
        """Full pairwise scan across all graphs; merged shared-node table."""
        if len(graphs) < 2:
            return ConvergenceReport(pairs_compared=0)

        shared: dict[str, SharedNode] = {}
        pairs = 0
        compared = 0
        for ga, gb in combinations(graphs, 2):
            pairs += 1
            for id_a, info_a in ga.nodes_info.items():
                for id_b, info_b in gb.nodes_info.items():
                    structural = False
                    if id_a == id_b:
                        # Same node id is only evidence when the statements
                        # also agree: ids like S1/T repeat in every graph.
                        if not statements_agree(info_a.statement, info_b.statement):
                            continue
                        structural = True
                        key = info_a.canonical_key or f"raw:{id_a}"
                    elif are_equivalent(info_a.statement, info_b.statement):
                        structural = True
                        key = info_a.canonical_key
                    elif statements_agree(info_a.statement, info_b.statement):
                        key = info_a.canonical_key
                    else:
                        continue
                    compared += 1
                    prefix = "" if structural else "~"
                    self._record(shared, prefix + key, info_a.statement, info_a.roles,
                                 ga.theorem_id, gb.theorem_id, structural=structural)

        return self._report(shared, pairs=pairs, compared=max(compared, 1))

    # --- helpers -------------------------------------------------------------

    def _record(
        self,
        shared: dict[str, SharedNode],
        key: str,
        statement: str,
        roles: list[NodeRole],
        theorem_a: str,
        theorem_b: str,
        *,
        structural: bool,
    ) -> None:
        entry = shared.get(key)
        appeared = [theorem_a, theorem_b]
        if entry is None:
            shared[key] = SharedNode(
                text=statement,
                canonical_form=key,
                roles=list(roles),
                appeared_in=appeared,
            )
        else:
            for t in appeared:
                if t not in entry.appeared_in:
                    entry.appeared_in.append(t)

    def _report(self, shared: dict[str, SharedNode], *, pairs: int, compared: int) -> ConvergenceReport:
        nodes = [n for n in shared.values() if len(n.appeared_in) >= self.min_occurrences]
        nodes.sort(key=lambda n: (-len(n.appeared_in), n.text))
        sum(n.appeared_in and len(n.appeared_in) for n in shared.values())
        degree = (len(nodes) / compared) if compared else 0.0
        return ConvergenceReport(
            pairs_compared=pairs,
            shared_nodes=nodes,
            convergence_degree=min(degree, 1.0),
        )

    # --- convergence levels (methodology) ------------------------------------

    @staticmethod
    def classify_level(shared_nodes: list[SharedNode]) -> str:
        """The three convergence levels of the methodology:

        * **local** — two proofs share a lemma;
        * **structural** — different lemmas reduce to the same abstract property;
        * **generative** — the shared property already produced candidates.
        """
        if not shared_nodes:
            return "none"
        max_occurrences = max(len(n.appeared_in) for n in shared_nodes)
        all_structural = all(n.canonical_form.startswith("sym:") for n in shared_nodes)
        if max_occurrences >= 3 and all_structural:
            return "generative"
        if max_occurrences >= 3:
            return "structural"
        return "local"
