"""Server-side SVG rendering of proof graphs (no JavaScript, no CDN).

The workbench's Graphs page draws each proof graph as a layered SVG:
hypotheses at the bottom, the theorem at the top, each step at the depth of
its longest path from the roots. Nodes taking part in a convergence are
highlighted, so the shared structure the methodology talks about is visible
at a glance. Rendering is pure Python string assembly — the workbench must
keep working offline, and an SVG is also easy to paste into a paper.
"""

from __future__ import annotations

from html import escape

from theoseeker.graph.proof_graph import ProofGraph

_ROLE_COLORS = {
    "hypothesis": ("#2dd4bf", "#0f766e"),
    "theorem": ("#fbbf24", "#b45309"),
    "definition": ("#60a5fa", "#1d4ed8"),
    "lemma": ("#c084fc", "#7e22ce"),
    "identity": ("#4ade80", "#15803d"),
    "algebra": ("#4ade80", "#15803d"),
    "intermediate": ("#8b949e", "#30363d"),
}

_NODE_W = 196
_NODE_H = 46
_COL_GAP = 22
_ROW_GAP = 58
_MARGIN = 36
_FONT = 12


def _wrap(text: str, width: int = 30, lines: int = 2) -> list[str]:
    words = text.split()
    out: list[str] = [""]

    for word in words:
        candidate = (out[-1] + " " + word).strip()
        if len(candidate) <= width:
            out[-1] = candidate
        elif len(out) < lines:
            out.append(word)
        else:
            out[-1] = out[-1][: width - 1] + "…"
            break
    for i, line in enumerate(out):
        if len(line) > width:
            out[i] = line[: width - 1] + "…"
    return out


def to_svg(
    graph: ProofGraph,
    *,
    highlight: set[str] | None = None,
    title: str = "",
    max_width: int = 1400,
) -> str:
    """Render ``graph`` as an SVG string.

    ``highlight`` holds canonical keys of nodes that are shared with other
    proofs (convergence nodes); those nodes get an amber halo.
    """
    highlight = highlight or set()
    layers: dict[int, list[str]] = {}
    for node in graph.graph.nodes:
        layers.setdefault(graph.depth(node), []).append(node)
    if not layers:
        layers[0] = [n for n in graph.graph.nodes] or []

    # Keep sibling order stable: hypotheses first, then step ids.
    for nodes in layers.values():
        nodes.sort(key=lambda n: (0 if n.startswith("H") else 1 if n.startswith("S") else 2, n))

    width: float = max(
        _MARGIN * 2 + max(len(nodes) for nodes in layers.values()) * (_NODE_W + _COL_GAP) - _COL_GAP,
        480,
    )
    width = min(width, max_width)
    height = _MARGIN * 2 + (max(layers) + 1) * (_NODE_H + _ROW_GAP)
    # The theorem is at the top: invert the depth for the y coordinate.
    max_depth = max(layers)

    pos: dict[str, tuple[float, float]] = {}
    for depth, nodes in layers.items():
        row_w = len(nodes) * (_NODE_W + _COL_GAP) - _COL_GAP
        x0 = (width - row_w) / 2
        y = _MARGIN + (max_depth - depth) * (_NODE_H + _ROW_GAP)
        for i, node in enumerate(nodes):
            pos[node] = (x0 + i * (_NODE_W + _COL_GAP), y)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" height="{height}" role="img" class="proof-graph" '
        f'aria-label="{escape(title or "proof graph")}">',
        "<defs>",
        '<marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" '
        'orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#8b949e"/></marker>',
        "</defs>",
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="10" fill="#0a0e14"/>',
    ]
    if title:
        parts.append(
            f'<text x="{_MARGIN}" y="22" fill="#e6edf3" font-size="14" font-weight="600" '
            f'font-family="Inter, Segoe UI, sans-serif">{escape(title[:90])}</text>'
        )

    for source, target in graph.graph.edges():
        sx, sy = pos[source]
        tx, ty = pos[target]
        x1, y1 = sx + _NODE_W / 2, sy
        x2, y2 = tx + _NODE_W / 2, ty + _NODE_H
        parts.append(
            f'<path d="M{x1:.1f},{y1:.1f} C{x1:.1f},{(y1 + y2) / 2:.1f} {x2:.1f},{(y1 + y2) / 2:.1f} '
            f'{x2:.1f},{y2:.1f}" fill="none" stroke="#8b949e" stroke-width="1.4" '
            'marker-end="url(#arrow)" opacity="0.85"/>'
        )

    for node, (x, y) in pos.items():
        info = graph.nodes_info.get(node)
        role = info.roles[0].value if info and info.roles else "intermediate"
        fill, stroke = _ROLE_COLORS.get(role, _ROLE_COLORS["intermediate"])
        is_shared = bool(info and info.canonical_key and info.canonical_key in highlight)
        if is_shared:
            parts.append(
                f'<rect x="{x - 5}" y="{y - 5}" width="{_NODE_W + 10}" height="{_NODE_H + 10}" rx="12" '
                'fill="none" stroke="#fbbf24" stroke-width="2.5"/>'
            )
        statement = info.statement if info else node
        full = escape(statement, quote=True)
        shared_attr = ' data-shared="1"' if is_shared else ""
        parts.append(
            f'<rect x="{x}" y="{y}" width="{_NODE_W}" height="{_NODE_H}" rx="8" fill="{fill}" '
            f'fill-opacity="0.14" stroke="{stroke}" stroke-width="1.4" class="node" '
            f'data-node="{escape(node)}" data-role="{role}"{shared_attr}>'
            f"<title>{full}</title></rect>"
        )
        lines = _wrap(statement)
        parts.append("<g>")
        for i, line in enumerate(lines):
            parts.append(
                f'<text x="{x + 10}" y="{y + 18 + i * 15}" fill="#e6edf3" font-size="{_FONT}" '
                f'font-family="Inter, Segoe UI, sans-serif">{escape(line)}</text>'
            )
        tag = node + (" · shared" if is_shared else "")
        parts.append(
            f'<text x="{x + 10}" y="{y + _NODE_H - 5}" fill="{stroke}" font-size="10" '
            f'font-family="ui-monospace, monospace">{escape(tag)}</text></g>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def shared_keys_across(graphs: list[ProofGraph]) -> set[str]:
    """Canonical keys that appear in at least two of the given graphs."""
    seen: dict[str, int] = {}
    for graph in graphs:
        for info in graph.nodes_info.values():
            seen[info.canonical_key] = seen.get(info.canonical_key, 0) + 1
    return {key for key, count in seen.items() if count >= 2 and key}
