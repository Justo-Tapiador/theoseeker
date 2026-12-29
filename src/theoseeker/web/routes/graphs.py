"""Graph routes: explore proof dependency graphs and convergence points.

The Graphs page rebuilds every stored proof graph (theorem + decomposed
steps), highlights the nodes that several proofs share, and offers each
graph as SVG (inline), Mermaid (docs) and GraphML (Gephi / yEd / Cytoscape).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from theoseeker.core.models import Theorem
from theoseeker.graph.graph_exporter import to_graphml, to_mermaid
from theoseeker.graph.proof_graph import GraphBuilder, ProofGraph
from theoseeker.graph.render import shared_keys_across, to_svg

router = APIRouter(prefix="", tags=["graphs"])


def _graphs(repo) -> list[tuple[Theorem, ProofGraph]]:
    """(theorem, graph) for every stored proof with decomposed steps."""
    out: list[tuple[dict, ProofGraph]] = []
    for proof in repo.list_proofs():
        loaded: Theorem | None = repo.get_theorem(proof.theorem_id)
        if loaded is None:
            continue
        out.append((loaded, GraphBuilder().build(loaded, proof)))
    return out


def _project_name(repo, project_id: str | None) -> str:
    project = repo.get_project(project_id) if project_id else None
    return project["name"] if project else ""


@router.get("/graphs", response_class=HTMLResponse)
async def graphs_page(request: Request):
    repo = request.app.state.repository
    pairs = _graphs(repo)
    shared = shared_keys_across([g for _, g in pairs])
    cards = []
    for theorem, graph in pairs:
        project_id = theorem.project_id
        project = _project_name(repo, project_id)
        cards.append(
            {
                "theorem_id": theorem.theorem_id,
                "name": theorem.name,
                "statement": theorem.statement,
                "project": project,
                "nodes": len(graph),
                "edges": graph.graph.number_of_edges(),
                "shared": sum(1 for i in graph.nodes_info.values() if i.canonical_key in shared),
                "warnings": len(graph.warnings),
                "svg": to_svg(graph, highlight=shared, title="", max_width=760),
            }
        )
    return request.app.state.templates.TemplateResponse(
        request,
        "graphs.html",
        {
            "request": request,
            "cards": cards,
            "shared_total": len(shared),
            "active": "graphs",
        },
    )


@router.get("/graphs/{theorem_id}.mermaid", response_class=PlainTextResponse)
async def graph_mermaid(request: Request, theorem_id: str):
    repo = request.app.state.repository
    proof = repo.get_proof(theorem_id)
    theorem = repo.get_theorem(theorem_id)
    if proof is None or theorem is None:
        raise HTTPException(404, "no decomposed proof stored for this theorem")
    return to_mermaid(GraphBuilder().build(theorem, proof))


@router.get("/graphs/{theorem_id}.graphml")
async def graph_graphml(request: Request, theorem_id: str):
    import tempfile

    repo = request.app.state.repository
    proof = repo.get_proof(theorem_id)
    theorem = repo.get_theorem(theorem_id)
    if proof is None or theorem is None:
        raise HTTPException(404, "no decomposed proof stored for this theorem")
    with tempfile.TemporaryDirectory() as tmp:
        path = to_graphml(GraphBuilder().build(theorem, proof), f"{tmp}/{theorem_id}.graphml")
        data = path.read_bytes()
    return Response(
        content=data,
        media_type="application/graphml+xml",
        headers={"Content-Disposition": f'attachment; filename="{theorem_id}.graphml"'},
    )


@router.get("/graphs/{theorem_id}", response_class=HTMLResponse)
async def graph_detail(request: Request, theorem_id: str):
    repo = request.app.state.repository
    proof = repo.get_proof(theorem_id)
    theorem = repo.get_theorem(theorem_id)
    if proof is None or theorem is None:
        raise HTTPException(404, "no decomposed proof stored for this theorem")
    graph = GraphBuilder().build(theorem, proof)
    shared = shared_keys_across([g for _, g in _graphs(repo)])
    rows = [
        {
            "id": node,
            "role": info.roles[0].value if info.roles else "intermediate",
            "statement": info.statement,
            "depth": graph.depth(node),
            "needs": graph.predecessors(node),
            "shared": info.canonical_key in shared,
        }
        for node, info in graph.nodes_info.items()
    ]
    return request.app.state.templates.TemplateResponse(
        request,
        "graph_detail.html",
        {
            "request": request,
            "theorem": theorem,
            "proof": proof,
            "graph": graph,
            "rows": rows,
            "svg": to_svg(graph, highlight=shared, title=theorem.name),
            "shared_total": len(shared),
            "active": "graphs",
        },
    )
