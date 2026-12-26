"""Positioning of diagram nodes and containers."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .model import Element, LikeC4Project
from .views import ResolvedView, ResolvedEdge

MARGIN = 24.0
LEAF_PAD_X = 16.0
TOP_PAD = 12.0
KIND_H = 13.0
GAP_AFTER_KIND = 4.0
TITLE_LINE_H = 18.0
GAP_AFTER_TITLE = 4.0
DESC_LINE_H = 14.0
BOTTOM_PAD = 12.0
BROWSER_BAR = 22.0

CONTAINER_HEADER = 34.0
CONTAINER_PAD = 18.0
GAP_H = 96.0
GAP_V = 48.0
GRID_GAP_H = 40.0
GRID_GAP_V = 32.0


@dataclass
class LayoutNode:
    id: str
    x: float
    y: float
    w: float
    h: float
    children: list["LayoutNode"] = field(default_factory=list)
    container: bool = False


@dataclass
class LayoutBox:
    x: float
    y: float
    w: float
    h: float


def wrap_text(text: str, max_chars: int, max_lines: int | None = None) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_chars:
            word = word[:max_chars]
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        if len(last) > max_chars - 1:
            last = last[: max_chars - 1].rstrip()
        lines[-1] = last + "…"
    return lines


def leaf_text_layout(element: Element, style: dict) -> tuple[float, list[str], list[str], float]:
    title = element.title or element.name
    width = min(320.0, max(190.0, 76.0 + 8.0 * len(title)))
    max_chars = max(12, int((width - 2 * LEAF_PAD_X) / 7.2))
    title_lines = wrap_text(title, max_chars, 3)
    desc = (element.description or element.summary or "").strip()
    desc_lines = wrap_text(desc, max_chars, 2) if desc else []
    offset = BROWSER_BAR if str(style.get("shape", "")).lower() == "browser" else 0.0
    return width, title_lines, desc_lines, offset


def leaf_height(title_lines: list[str], desc_lines: list[str], offset: float) -> float:
    height = offset + TOP_PAD + KIND_H + GAP_AFTER_KIND
    height += len(title_lines) * TITLE_LINE_H
    if desc_lines:
        height += GAP_AFTER_TITLE + len(desc_lines) * DESC_LINE_H
    height += BOTTOM_PAD
    return height


def leaf_dimensions(element: Element, style: dict) -> tuple[float, float]:
    width, title_lines, desc_lines, offset = leaf_text_layout(element, style)
    return width, leaf_height(title_lines, desc_lines, offset)


def _grid(nodes: list[LayoutNode]) -> tuple[float, float]:
    n = len(nodes)
    if n == 0:
        return 0.0, 0.0
    cols = max(1, int(math.ceil(math.sqrt(n))))
    rows = int(math.ceil(n / cols))
    col_w = [0.0] * cols
    row_h = [0.0] * rows
    for index, node in enumerate(nodes):
        c, r = index % cols, index // cols
        col_w[c] = max(col_w[c], node.w)
        row_h[r] = max(row_h[r], node.h)
    col_x: list[float] = []
    x = 0.0
    for cw in col_w:
        col_x.append(x)
        x += cw + GRID_GAP_H
    total_w = x - GRID_GAP_H
    row_y: list[float] = []
    y = 0.0
    for rh in row_h:
        row_y.append(y)
        y += rh + GRID_GAP_V
    total_h = y - GRID_GAP_V
    for index, node in enumerate(nodes):
        c, r = index % cols, index // cols
        node.x = col_x[c] + (col_w[c] - node.w) / 2
        node.y = row_y[r] + (row_h[r] - node.h) / 2
    return total_w, total_h


def _layered(nodes: list[LayoutNode], edges: list[tuple[int, int]]) -> tuple[float, float]:
    n = len(nodes)
    preds: list[list[int]] = [[] for _ in range(n)]
    for a, b in edges:
        if a == b:
            continue
        if a not in preds[b]:
            preds[b].append(a)

    order = list(range(n))
    remaining = set(order)
    rank: dict[int, int] = {}
    while remaining:
        ready = [
            i for i in order if i in remaining and all(p not in remaining for p in preds[i])
        ]
        if not ready:
            ready = [next(i for i in order if i in remaining)]
        for i in ready:
            rank[i] = max((rank[p] + 1 for p in preds[i] if p in rank), default=0)
        for i in ready:
            remaining.remove(i)

    max_rank = max(rank.values())
    layers = [[i for i in order if rank[i] == r] for r in range(max_rank + 1)]
    col_w = [max(nodes[i].w for i in layer) for layer in layers]
    col_x: list[float] = []
    x = 0.0
    for cw in col_w:
        col_x.append(x)
        x += cw + GAP_H
    total_w = x - GAP_H

    stack_h = [
        sum(nodes[i].h for i in layer) + GAP_V * (len(layer) - 1) for layer in layers
    ]
    total_h = max(stack_h) if stack_h else 0.0
    for r, layer in enumerate(layers):
        y = (total_h - stack_h[r]) / 2
        for i in layer:
            node = nodes[i]
            node.x = col_x[r] + (col_w[r] - node.w) / 2
            node.y = y
            y += node.h + GAP_V
    return total_w, total_h


def arrange(nodes: list[LayoutNode], edges: list[tuple[int, int]]) -> tuple[float, float]:
    """Place sibling nodes relative to (0, 0) and return the content size."""
    if not nodes:
        return 0.0, 0.0
    if not edges:
        return _grid(nodes)
    return _layered(nodes, edges)


def build_layout(
    project: LikeC4Project, view: ResolvedView
) -> tuple[list[LayoutNode], float, float]:
    elements = project.elements
    visible = set(view.elements)
    in_view_parent: dict[str, str | None] = {}
    children_map: dict[str, list[str]] = {eid: [] for eid in view.elements}
    roots: list[str] = []
    for eid in view.elements:
        parent = elements[eid].parent
        while parent is not None and parent not in visible:
            parent = elements[parent].parent
        in_view_parent[eid] = parent
        if parent is None:
            roots.append(eid)
        else:
            children_map[parent].append(eid)

    def map_endpoint(eid: str, parent_id: str | None) -> str | None:
        current: str | None = eid
        while current is not None:
            if in_view_parent.get(current) == parent_id:
                return current
            current = in_view_parent.get(current)
        return None

    def local_edges(parent_id: str | None, siblings: list[str]) -> list[tuple[int, int]]:
        index = {eid: i for i, eid in enumerate(siblings)}
        out: list[tuple[int, int]] = []
        for edge in view.edges:
            a = map_endpoint(edge.source, parent_id)
            b = map_endpoint(edge.target, parent_id)
            if a is None or b is None or a == b:
                continue
            out.append((index[a], index[b]))
        return out

    def build_node(eid: str) -> LayoutNode:
        element = elements[eid]
        style = view.styles.get(eid, {})
        child_ids = children_map[eid]
        if not child_ids:
            width, height = leaf_dimensions(element, style)
            return LayoutNode(id=eid, x=0.0, y=0.0, w=width, h=height, container=False)
        child_nodes = [build_node(child) for child in child_ids]
        edges = local_edges(eid, child_ids)
        content_w, content_h = arrange(child_nodes, edges)
        for node in child_nodes:
            node.x += CONTAINER_PAD
            node.y += CONTAINER_HEADER + CONTAINER_PAD
        width = max(220.0, content_w + 2 * CONTAINER_PAD)
        height = CONTAINER_HEADER + content_h + 2 * CONTAINER_PAD
        return LayoutNode(
            id=eid,
            x=0.0,
            y=0.0,
            w=width,
            h=height,
            children=child_nodes,
            container=True,
        )

    if not roots:
        return [], 360.0, 120.0

    root_nodes = [build_node(root) for root in roots]
    edges = local_edges(None, roots)
    arrange(root_nodes, edges)
    for node in root_nodes:
        node.x += MARGIN
        node.y += MARGIN
    total_w = max(node.x + node.w for node in root_nodes) + MARGIN
    total_h = max(node.y + node.h for node in root_nodes) + MARGIN
    return root_nodes, total_w, total_h


def absolute_boxes(root_nodes: list[LayoutNode]) -> dict[str, LayoutBox]:
    boxes: dict[str, LayoutBox] = {}

    def walk(node: LayoutNode, offset_x: float, offset_y: float) -> None:
        ax = offset_x + node.x
        ay = offset_y + node.y
        boxes[node.id] = LayoutBox(ax, ay, node.w, node.h)
        for child in node.children:
            walk(child, ax, ay)

    for root in root_nodes:
        walk(root, 0.0, 0.0)
    return boxes


def iter_nodes(root_nodes: list[LayoutNode]) -> list[LayoutNode]:
    out: list[LayoutNode] = []

    def walk(node: LayoutNode) -> None:
        out.append(node)
        for child in node.children:
            walk(child)

    for root in root_nodes:
        walk(root)
    return out
