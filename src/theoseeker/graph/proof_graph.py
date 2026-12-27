"""Logical dependency graphs of proofs.

Each proof becomes a directed graph ``G = (V, E)``:

* ``V`` — propositions: hypotheses, definitions, lemmas, identities, theorems
  and intermediate results, each carrying its domain, conditions and role.
* ``E`` — logical dependency: an edge ``u -> v`` means *u contributes to
  establishing v*.

Direction matters: walking **backwards** from the theorem node through its
ancestors is exactly the retrospective traversal of the methodology. A node
may belong to several mathematical domains at once — one inequality can be an
analysis fact, an algebra fact and a number theory fact simultaneously; the
graph keeps the domain list, not a single label.

One caution baked into the design: a dependency graph does not encode the full
logic of a proof. ``needs ALL of`` versus ``needs ANY of`` requires edge
metadata; the ``conjunctive`` flag keeps that distinction explicit, and the
retrospective analysis reports both readings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import networkx as nx

from theoseeker.core.models import NodeRole, Proof, ProofStep, Theorem
from theoseeker.ingestion.normalizer import canonicalize


@dataclass
class NodeInfo:
    """Metadata attached to each graph node (P_i, D_i, C_i, F_i of the methodology)."""

    node_id: str
    statement: str
    roles: list[NodeRole] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    canonical_key: str = ""
    source: str = "proof"  # proof | imported | discovered

    def as_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "statement": self.statement,
            "roles": [r.value for r in self.roles],
            "domains": self.domains,
            "conditions": self.conditions,
            "canonical_key": self.canonical_key,
            "source": self.source,
        }


class ProofGraph:
    """Directed dependency graph for one proof, plus retrospection helpers."""

    def __init__(self, theorem_id: str) -> None:
        self.theorem_id = theorem_id
        self.graph = nx.DiGraph()
        self._node_infos: dict[str, NodeInfo] = {}

    # --- construction ------------------------------------------------------

    def add_step(self, step: ProofStep, *, domains: list[str] | None = None) -> None:
        role = (
            NodeRole(step.justification_type)
            if step.justification_type in NodeRole._value2member_map_
            else NodeRole.INTERMEDIATE
        )
        self._upsert_node(
            step.step_id,
            statement=step.statement,
            role=role,
            domains=domains or [],
        )

    def add_node_info(self, info: NodeInfo) -> None:
        self._upsert_node(
            info.node_id,
            statement=info.statement,
            roles=info.roles,
            domains=info.domains,
            conditions=info.conditions,
            source=info.source,
        )

    def _upsert_node(
        self,
        node_id: str,
        *,
        statement: str,
        role: NodeRole | None = None,
        roles: list[NodeRole] | None = None,
        domains: list[str] | None = None,
        conditions: list[str] | None = None,
        source: str = "proof",
    ) -> None:
        if node_id in self._node_infos:
            info = self._node_infos[node_id]
            if role is not None and role not in info.roles:
                info.roles.append(role)
            for d in domains or []:
                if d not in info.domains:
                    info.domains.append(d)
        else:
            info = NodeInfo(
                node_id=node_id,
                statement=statement,
                roles=roles or ([role] if role is not None else []),
                domains=list(domains or []),
                conditions=list(conditions or []),
                canonical_key=canonicalize(statement),
                source=source,
            )
            self._node_infos[node_id] = info
        self.graph.add_node(node_id, **info.as_dict())

    def add_dependency(self, source: str, target: str, *, conjunctive: bool = True) -> None:
        """Record that ``source`` is needed to establish ``target``."""
        self.graph.add_edge(source, target, conjunctive=conjunctive)

    # --- introspection -----------------------------------------------------

    @property
    def nodes_info(self) -> dict[str, NodeInfo]:
        return self._node_infos

    def node_statement(self, node_id: str) -> str:
        info = self._node_infos.get(node_id)
        return info.statement if info else node_id

    def predecessors(self, node_id: str) -> list[str]:
        return list(self.graph.predecessors(node_id))

    def successors(self, node_id: str) -> list[str]:
        return list(self.graph.successors(node_id))

    def ancestors(self, node_id: str) -> set[str]:
        """All nodes the given node logically depends on (backwards closure)."""
        return set(nx.ancestors(self.graph, node_id))

    def backward_chain(self, node_id: str) -> list[str]:
        """Dependency chain from ``node_id`` back to its roots, topologically."""
        closure = self.ancestors(node_id) | {node_id}
        sub = self.graph.subgraph(closure)
        # reverse topological order: start from the deepest dependencies
        return list(reversed(list(nx.topological_sort(sub))))

    def roots(self) -> list[str]:
        return [n for n in self.graph.nodes if self.graph.in_degree(n) == 0]

    def sinks(self) -> list[str]:
        return [n for n in self.graph.nodes if self.graph.out_degree(n) == 0]

    def is_dag(self) -> bool:
        return nx.is_directed_acyclic_graph(self.graph)

    def __len__(self) -> int:
        return self.graph.number_of_nodes()

    # --- export ------------------------------------------------------------

    def export(self) -> dict[str, Any]:
        """Node-link JSON representation (for the web UI and reports)."""
        data = nx.node_link_data(self.graph)
        data["theorem_id"] = self.theorem_id
        return data


class GraphBuilder:
    """Builds a ProofGraph from a Theorem + its decomposed Proof."""

    def build(self, theorem: Theorem, proof: Proof) -> ProofGraph:
        graph = ProofGraph(theorem.theorem_id)

        # Hypotheses enter as root nodes.
        for i, hyp in enumerate(theorem.hypotheses, start=1):
            node_id = f"H{i}"
            graph.add_node_info(
                NodeInfo(
                    node_id=node_id,
                    statement=hyp.text,
                    roles=[NodeRole.HYPOTHESIS],
                    domains=[theorem.domain] if theorem.domain else [],
                    conditions=[hyp.text],
                    source="imported",
                )
            )

        # Proof steps, with their declared dependencies.
        for step in proof.steps:
            graph.add_step(step, domains=[theorem.domain] if theorem.domain else [])

        for step in proof.steps:
            deps = step.dependencies or []
            if deps:
                for dep in deps:
                    if dep in graph.graph:  # avoid edges to unknown ids
                        graph.add_dependency(dep, step.step_id)
            else:
                # Root steps hang directly off the hypotheses (conjunctively used).
                for i in range(1, len(theorem.hypotheses) + 1):
                    graph.add_dependency(f"H{i}", step.step_id, conjunctive=False)

        # The theorem itself as the terminal node.
        theorem_node = "T"
        graph.add_node_info(
            NodeInfo(
                node_id=theorem_node,
                statement=theorem.statement,
                roles=[NodeRole.THEOREM],
                domains=[theorem.domain] if theorem.domain else [],
                source="imported",
            )
        )
        terminal_steps = proof.steps[-1:] if proof.steps else []
        for step in terminal_steps:
            graph.add_dependency(step.step_id, theorem_node)
        if not proof.steps and not theorem.hypotheses:
            # Degenerate: still add the theorem node.
            pass

        return graph


def merge_graphs(graphs: list[ProofGraph]) -> nx.DiGraph:
    """Union of several proof graphs, for cross-proof convergence analysis."""
    merged = nx.DiGraph()
    for pg in graphs:
        merged.add_edges_from(pg.graph.edges(data=True))
        for node_id, data in pg.graph.nodes(data=True):
            if node_id in merged:
                merged.nodes[node_id]["domains"] = sorted(
                    set(merged.nodes[node_id].get("domains", [])) | set(data.get("domains", []))
                )
            else:
                merged.add_node(node_id, **data)
    return merged
