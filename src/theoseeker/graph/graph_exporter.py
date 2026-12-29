"""Graph exporters: JSON (web UI), GraphML (external tools), Mermaid (docs)."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path
from typing import Any

import networkx as nx

from theoseeker.graph.proof_graph import ProofGraph


def to_json(graph: ProofGraph) -> dict:
    """Node-link JSON, ready for the web UI graph viewer."""
    return graph.export()


def to_graphml(graph: ProofGraph, path: str | Path) -> Path:
    """Write a GraphML file importable in Gephi / yEd / Cytoscape.

    GraphML attributes must be scalars: list/dict node attributes (roles,
    domains, conditions) are serialized as JSON strings, and booleans kept.
    """
    exportable = nx.DiGraph()
    for node_id, data in graph.graph.nodes(data=True):
        exportable.add_node(node_id, **dict(_graphml_value(k, v) for k, v in data.items()))
    for source, target, data in graph.graph.edges(data=True):
        exportable.add_edge(source, target, **dict(_graphml_value(k, v) for k, v in data.items()))
    nx.write_graphml(exportable, str(path))
    return Path(path)


def _graphml_value(key: str, value) -> tuple[str, Any]:
    if isinstance(value, (list, dict)):
        return key, json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return key, value
    if isinstance(value, (int, float)):
        return key, value
    return key, str(value)


def to_mermaid(graph: ProofGraph, *, direction: str = "BT") -> str:
    """Render a Mermaid flowchart (bottom-to-top by default, so the theorem
    appears at the top and dependencies flow upward)."""
    out = StringIO()
    out.write(f"```mermaid\nflowchart {direction}\n")
    safe_ids: dict[str, str] = {}
    for node_id in graph.graph.nodes:
        safe = node_id.replace(" ", "_").replace("-", "_")
        if not safe.isalnum():
            safe = "".join(ch if ch.isalnum() else "_" for ch in node_id)
        safe_ids[node_id] = f"n{len(safe_ids)}_{safe}"
    for node_id, data in graph.graph.nodes(data=True):
        statement = (data.get("statement") or node_id).replace('"', "'")
        if len(statement) > 60:
            statement = statement[:57] + "..."
        role = data.get("roles") or []
        shape = f'["{statement}"]'
        if "theorem" in role:
            shape = f'[/"{statement}"/]'
        elif "hypothesis" in role:
            shape = f'("{statement}")'
        out.write(f'    {safe_ids[node_id]}{shape}\n')
    for source, target in graph.graph.edges():
        out.write(f"    {safe_ids[source]} --> {safe_ids[target]}\n")
    out.write("```\n")
    return out.getvalue()
