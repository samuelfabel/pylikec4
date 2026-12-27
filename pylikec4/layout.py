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
EDGE_LABEL_MAX_CHARS = 60
EDGE_LABEL_CHAR_W = 6.4
EDGE_LABEL_MIN_W = 24.0
EDGE_LABEL_PAD = 16.0


def edge_label_text(title: str | None) -> str:
    """Truncate an edge label the same way in every renderer."""
    if not title:
        return ""
    if len(title) <= EDGE_LABEL_MAX_CHARS:
        return title
    return title[: EDGE_LABEL_MAX_CHARS - 1].rstrip() + "…"


def edge_label_width(text: str) -> float:
    return max(EDGE_LABEL_MIN_W, EDGE_LABEL_CHAR_W * len(text) + EDGE_LABEL_PAD)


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


@dataclass
class EdgeRoute:
    """Cubic bezier geometry of one edge, shared by all renderers."""

    p1: tuple[float, float]
    c1: tuple[float, float]
    c2: tuple[float, float]
    p2: tuple[float, float]

    def midpoint(self) -> tuple[float, float]:
        return (
            (self.p1[0] + 3 * self.c1[0] + 3 * self.c2[0] + self.p2[0]) / 8,
            (self.p1[1] + 3 * self.c1[1] + 3 * self.c2[1] + self.p2[1]) / 8,
        )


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


def _count_crossings(
    layers: list[list[int]], edges: list[tuple[int, int]]
) -> int:
    """Count pairs of edges that cross between the same two layers."""
    layer_of: dict[int, int] = {}
    pos: dict[int, int] = {}
    for rank, layer in enumerate(layers):
        for index, node in enumerate(layer):
            layer_of[node] = rank
            pos[node] = index
    unique = [(a, b) for a, b in edges if a != b]
    crossings = 0
    for i, (a1, b1) in enumerate(unique):
        span1 = frozenset((layer_of[a1], layer_of[b1]))
        for a2, b2 in unique[i + 1 :]:
            if a1 == a2 or b1 == b2:
                continue
            if span1 != frozenset((layer_of[a2], layer_of[b2])):
                continue
            if (pos[a1] - pos[a2]) * (pos[b1] - pos[b2]) < 0:
                crossings += 1
    return crossings


def _sort_layer(
    layer: list[int],
    ref: dict[int, int],
    neighbors: dict[int, set[int]],
    initial: dict[int, int],
) -> list[int]:
    """Order one layer by the average position of its neighbours in `ref`."""
    current_index = {node: index for index, node in enumerate(layer)}

    def key(node: int) -> tuple[float, int]:
        positions = [ref[n] for n in neighbors[node] if n in ref]
        if positions:
            barycenter = sum(positions) / len(positions)
        else:
            barycenter = float(current_index[node])
        return barycenter, initial[node]

    return sorted(layer, key=key)


def _order_layers(
    layers: list[list[int]], edges: list[tuple[int, int]]
) -> list[list[int]]:
    """Reduce edge crossings with barycenter sweeps, keeping the best order."""
    if len(layers) < 2:
        return layers
    initial = {node: i for layer in layers for i, node in enumerate(layer)}
    neighbors: dict[int, set[int]] = {node: set() for node in initial}
    for a, b in edges:
        if a != b:
            neighbors[a].add(b)
            neighbors[b].add(a)
    current = [list(layer) for layer in layers]
    best = [list(layer) for layer in current]
    best_count = _count_crossings(best, edges)
    for _ in range(6):
        for rank in range(1, len(current)):
            ref = {node: i for i, node in enumerate(current[rank - 1])}
            current[rank] = _sort_layer(current[rank], ref, neighbors, initial)
        for rank in range(len(current) - 2, -1, -1):
            ref = {node: i for i, node in enumerate(current[rank + 1])}
            current[rank] = _sort_layer(current[rank], ref, neighbors, initial)
        count = _count_crossings(current, edges)
        if count < best_count:
            best = [list(layer) for layer in current]
            best_count = count
        if best_count == 0:
            break
    return best


def _layered(
    nodes: list[LayoutNode],
    edges: list[tuple[int, int]],
    edge_labels: list[float] | None = None,
) -> tuple[float, float]:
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
    layers = _order_layers(layers, edges)
    col_w = [max(nodes[i].w for i in layer) for layer in layers]

    # Widen the gap between two neighbouring layers when an edge label does not
    # fit in the default gap, so labels never cover the node boxes.
    gaps = [GAP_H] * max(0, len(layers) - 1)
    if edge_labels:
        for (a, b), label_w in zip(edges, edge_labels):
            if a == b or label_w <= 0:
                continue
            ra, rb = rank[a], rank[b]
            if abs(ra - rb) != 1:
                continue
            boundary = min(ra, rb)
            gaps[boundary] = max(gaps[boundary], label_w + 2 * EDGE_LABEL_PAD)
    col_x: list[float] = []
    if col_w:
        col_x.append(0.0)
        for r in range(1, len(col_w)):
            col_x.append(col_x[-1] + col_w[r - 1] + gaps[r - 1])
    total_w = (col_x[-1] + col_w[-1]) if col_w else 0.0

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


def arrange(
    nodes: list[LayoutNode],
    edges: list[tuple[int, int]],
    edge_labels: list[float] | None = None,
) -> tuple[float, float]:
    """Place sibling nodes relative to (0, 0) and return the content size."""
    if not nodes:
        return 0.0, 0.0
    if not edges:
        return _grid(nodes)
    return _layered(nodes, edges, edge_labels)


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

    def local_edges(
        parent_id: str | None, siblings: list[str]
    ) -> tuple[list[tuple[int, int]], list[float]]:
        index = {eid: i for i, eid in enumerate(siblings)}
        out: list[tuple[int, int]] = []
        widths: list[float] = []
        for edge in view.edges:
            a = map_endpoint(edge.source, parent_id)
            b = map_endpoint(edge.target, parent_id)
            if a is None or b is None or a == b:
                continue
            out.append((index[a], index[b]))
            widths.append(edge_label_width(edge_label_text(edge.title)))
        return out, widths

    def build_node(eid: str) -> LayoutNode:
        element = elements[eid]
        style = view.styles.get(eid, {})
        child_ids = children_map[eid]
        if not child_ids:
            width, height = leaf_dimensions(element, style)
            return LayoutNode(id=eid, x=0.0, y=0.0, w=width, h=height, container=False)
        child_nodes = [build_node(child) for child in child_ids]
        edges, labels = local_edges(eid, child_ids)
        content_w, content_h = arrange(child_nodes, edges, labels)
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
    edges, labels = local_edges(None, roots)
    arrange(root_nodes, edges, labels)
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


def _side_pair(src: LayoutBox, tgt: LayoutBox) -> tuple[str, str]:
    """Pick facing sides of two boxes from their relative position."""
    dx = (tgt.x + tgt.w / 2) - (src.x + src.w / 2)
    dy = (tgt.y + tgt.h / 2) - (src.y + src.h / 2)
    if abs(dx) >= abs(dy):
        return ("right", "left") if dx >= 0 else ("left", "right")
    return ("bottom", "top") if dy >= 0 else ("top", "bottom")


def _port_point(box: LayoutBox, side: str, fraction: float) -> tuple[float, float]:
    if side == "right":
        return box.x + box.w, box.y + box.h * fraction
    if side == "left":
        return box.x, box.y + box.h * fraction
    if side == "bottom":
        return box.x + box.w * fraction, box.y + box.h
    return box.x + box.w * fraction, box.y


def route_edges(
    view: ResolvedView, boxes: dict[str, LayoutBox]
) -> list[EdgeRoute | None]:
    """Anchor every edge on fixed ports and return its bezier geometry.

    Each node side has evenly spaced ports. Edges sharing a side are sorted by
    the position of the opposite endpoint, so their ports never overlap.
    """
    routes: list[EdgeRoute | None] = [None] * len(view.edges)
    ports: dict[tuple[str, str], list[tuple[float, int, str]]] = {}
    for index, edge in enumerate(view.edges):
        src = boxes.get(edge.source)
        tgt = boxes.get(edge.target)
        if src is None or tgt is None or edge.source == edge.target:
            continue
        src_side, tgt_side = _side_pair(src, tgt)
        other_tgt = (
            tgt.y + tgt.h / 2 if src_side in ("left", "right") else tgt.x + tgt.w / 2
        )
        other_src = (
            src.y + src.h / 2 if tgt_side in ("left", "right") else src.x + src.w / 2
        )
        ports.setdefault((edge.source, src_side), []).append(
            (other_tgt, index, "source")
        )
        ports.setdefault((edge.target, tgt_side), []).append(
            (other_src, index, "target")
        )

    endpoints: list[dict[str, tuple[float, float]]] = [
        {} for _ in view.edges
    ]
    for (node_id, side), entries in ports.items():
        entries.sort(key=lambda item: (item[0], item[1], item[2]))
        total = len(entries)
        for position, (_, edge_index, end) in enumerate(entries):
            fraction = (position + 1) / (total + 1)
            endpoints[edge_index][end] = _port_point(boxes[node_id], side, fraction)

    for index, edge in enumerate(view.edges):
        src = boxes.get(edge.source)
        tgt = boxes.get(edge.target)
        if src is None or tgt is None:
            continue
        if edge.source == edge.target:
            p1 = _port_point(src, "right", 0.35)
            p2 = _port_point(src, "right", 0.65)
            reach = max(48.0, src.w * 0.35)
            routes[index] = EdgeRoute(
                p1, (p1[0] + reach, p1[1]), (p2[0] + reach, p2[1]), p2
            )
            continue
        p1 = endpoints[index]["source"]
        p2 = endpoints[index]["target"]
        src_side = _side_pair(src, tgt)[0]
        if src_side in ("left", "right"):
            sign = 1.0 if src_side == "right" else -1.0
            reach = max(30.0, abs(p2[0] - p1[0]) * 0.45)
            c1 = (p1[0] + sign * reach, p1[1])
            c2 = (p2[0] - sign * reach, p2[1])
        else:
            sign = 1.0 if src_side == "bottom" else -1.0
            reach = max(30.0, abs(p2[1] - p1[1]) * 0.45)
            c1 = (p1[0], p1[1] + sign * reach)
            c2 = (p2[0], p2[1] - sign * reach)
        routes[index] = EdgeRoute(p1, c1, c2, p2)
    return routes


def iter_nodes(root_nodes: list[LayoutNode]) -> list[LayoutNode]:
    out: list[LayoutNode] = []

    def walk(node: LayoutNode) -> None:
        out.append(node)
        for child in node.children:
            walk(child)

    for root in root_nodes:
        walk(root)
    return out
