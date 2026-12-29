"""Convergence detection (Module 4): where independent proofs meet.

This is the heart of the methodology. If different proofs of apparently
independent results keep needing the same property, that property is a
privileged candidate for a more general principle — the *principle of
retrospective convergence*.

Matching is layered, from strongest to weakest evidence:

1. **Symbolic** — SymPy-canonicalized keys coincide: the same identity under
   renamed variables or re-arranged sides. Counted as structural convergence.
2. **Textual** — normalized statements are equal, or one contains the other.
   Counted as a candidate convergence, flagged for review.

Textual similarity is never treated as proof of equivalence; it only queues
nodes for the generalizer (and, ultimately, the human) to examine.

v0.2: every node carries its canonical key once (computed when the graph is
built, cached by the normalizer), so the pairwise scan is a comparison of
strings instead of a SymPy simplification per node pair, and the convergence
degree is the fraction of *distinct* nodes that are shared.
"""

from __future__ import annotations

from itertools import combinations

from theoseeker.core.models import ConvergenceReport, NodeRole, SharedNode
from theoseeker.graph.proof_graph import NodeInfo, ProofGraph
from theoseeker.ingestion.normalizer import canonical_text, tokens


class ConvergenceDetector:
    """Detects shared nodes across the dependency graphs of several proofs."""

    def __init__(self, *, min_occurrences: int = 2) -> None:
        self.min_occurrences = min_occurrences

    # --- multi-graph ---------------------------------------------------------

    def compare(self, graph_a: ProofGraph, graph_b: ProofGraph) -> ConvergenceReport:
        """Compare two proof graphs node by node."""
        return self.find_convergences([graph_a, graph_b])

    def find_convergences(self, graphs: list[ProofGraph]) -> ConvergenceReport:
        """Full pairwise scan across all graphs; merged shared-node table.

        Two nodes agree when their canonical keys are identical (symbolic or
        textual equality) or, for textual keys only, when one normalized
        statement contains the other. Each shared node records which node
        ids of which proofs it covers and the kind of evidence.
        """
        if len(graphs) < 2:
            return ConvergenceReport(pairs_compared=0)

        shared: dict[str, SharedNode] = {}
        distinct_keys: set[str] = set()
        pairs = 0
        for ga, gb in combinations(graphs, 2):
            pairs += 1
            for id_a, info_a in ga.nodes_info.items():
                distinct_keys.add(info_a.canonical_key)
                for id_b, info_b in gb.nodes_info.items():
                    distinct_keys.add(info_b.canonical_key)
                    match = self._evidence(info_a, info_b)
                    if match is None:
                        continue
                    evidence, key, representative = match
                    self._record(
                        shared,
                        key,
                        representative,
                        info_a.roles,
                        ga.theorem_id,
                        gb.theorem_id,
                        id_a,
                        id_b,
                        evidence=evidence,
                    )

        nodes = [n for n in shared.values() if len(n.appeared_in) >= self.min_occurrences]
        nodes.sort(key=lambda n: (-len(n.appeared_in), n.text))
        degree = len(nodes) / len(distinct_keys) if distinct_keys else 0.0
        return ConvergenceReport(
            pairs_compared=pairs,
            shared_nodes=nodes,
            convergence_degree=min(degree, 1.0),
        )

    # --- helpers -------------------------------------------------------------

    @staticmethod
    def _evidence(info_a: NodeInfo, info_b: NodeInfo) -> tuple[str, str, str] | None:
        """(evidence, key, representative_text) when two nodes agree, else None.

        The key is stable across pairs: identical keys use that key; a
        containment match uses the *shorter* statement (the more general one)
        as representative, under a ``~`` prefix that keeps it apart from
        exact equalities.
        """
        key_a, key_b = info_a.canonical_key, info_b.canonical_key
        if key_a == key_b:
            return ("symbolic" if key_a.startswith("sym:") else "textual"), key_a, info_a.statement
        if key_a.startswith("sym:") and key_b.startswith("sym:"):
            return None  # two different symbolic keys are different identities
        text_a, text_b = canonical_text(info_a.statement), canonical_text(info_b.statement)
        shorter_info = info_a if len(text_a) <= len(text_b) else info_b
        # A tiny fragment ("n >= 2") is contained in everything that mentions
        # it: not a shared structure. Require some substance.
        substantial = len(tokens(shorter_info.statement)) >= 3
        if substantial and text_a and text_b and (text_a in text_b or text_b in text_a):
            if len(text_a) <= len(text_b):
                return "textual", "~" + key_a, info_a.statement
            return "textual", "~" + key_b, info_b.statement
        return None

    def _record(
        self,
        shared: dict[str, SharedNode],
        key: str,
        statement: str,
        roles: list[NodeRole],
        theorem_a: str,
        theorem_b: str,
        node_a: str,
        node_b: str,
        *,
        evidence: str,
    ) -> None:
        entry = shared.get(key)
        appeared = [theorem_a, theorem_b]
        if entry is None:
            entry = SharedNode(
                text=statement,
                canonical_form=key.removeprefix("~"),
                roles=list(roles),
                appeared_in=[],
                evidence=evidence,
                node_ids={},
            )
            shared[key] = entry
        for theorem, node_id in zip(appeared, (node_a, node_b)):
            if theorem not in entry.appeared_in:
                entry.appeared_in.append(theorem)
            ids = entry.node_ids.setdefault(theorem, [])
            if node_id not in ids:
                ids.append(node_id)
        for role in roles:
            if role not in entry.roles:
                entry.roles.append(role)
        if evidence == "symbolic":
            entry.evidence = "symbolic"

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
        all_structural = all(n.is_structural for n in shared_nodes)
        if max_occurrences >= 3 and all_structural:
            return "generative"
        if max_occurrences >= 3:
            return "structural"
        return "local"
