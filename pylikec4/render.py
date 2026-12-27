"""SVG and HTML rendering of resolved LikeC4 views."""

from __future__ import annotations

import re
from html import escape as escape_html
from typing import Any
from xml.sax.saxutils import escape as escape_xml

from .layout import (
    BROWSER_BAR,
    DESC_LINE_H,
    GAP_AFTER_KIND,
    GAP_AFTER_TITLE,
    KIND_H,
    TOP_PAD,
    TITLE_LINE_H,
    EdgeRoute,
    LayoutBox,
    absolute_boxes,
    build_layout,
    iter_nodes,
    leaf_text_layout,
    route_edges,
)
from .model import LikeC4Project
from .views import ResolvedEdge, ResolvedView, evaluate_view


_XML_ATTR_ENTITIES = {"\"": "&quot;"}

PALETTE: dict[str, dict[str, Any]] = {
    "light": {
        "bg": "#ffffff",
        "text": "#0f172a",
        "muted": "#64748b",
        "edge": "#64748b",
        "label_bg": "#ffffff",
        "container_fill": "#f8fafc",
        "container_stroke": "#94a3b8",
        "colors": {
            "primary": ("#eef2ff", "#6366f1", "#1e1b4b"),
            "secondary": ("#f1f5f9", "#64748b", "#0f172a"),
            "muted": ("#f8fafc", "#cbd5e1", "#64748b"),
            "amber": ("#fef3c7", "#d97706", "#78350f"),
            "blue": ("#dbeafe", "#2563eb", "#1e3a8a"),
            "gray": ("#f1f5f9", "#94a3b8", "#334155"),
            "green": ("#dcfce7", "#16a34a", "#14532d"),
            "indigo": ("#e0e7ff", "#4f46e5", "#312e81"),
            "red": ("#fee2e2", "#dc2626", "#7f1d1d"),
            "sky": ("#e0f2fe", "#0284c7", "#0c4a6e"),
            "slate": ("#f1f5f9", "#64748b", "#0f172a"),
        },
    },
    "dark": {
        "bg": "#0b1220",
        "text": "#e2e8f0",
        "muted": "#94a3b8",
        "edge": "#94a3b8",
        "label_bg": "#0b1220",
        "container_fill": "#111a2e",
        "container_stroke": "#475569",
        "colors": {
            "primary": ("#1e1b4b", "#818cf8", "#e0e7ff"),
            "secondary": ("#1e293b", "#94a3b8", "#f1f5f9"),
            "muted": ("#111827", "#475569", "#94a3b8"),
            "amber": ("#451a03", "#f59e0b", "#fef3c7"),
            "blue": ("#172554", "#60a5fa", "#dbeafe"),
            "gray": ("#1e293b", "#94a3b8", "#e2e8f0"),
            "green": ("#052e16", "#4ade80", "#dcfce7"),
            "indigo": ("#312e81", "#818cf8", "#e0e7ff"),
            "red": ("#450a0a", "#f87171", "#fee2e2"),
            "sky": ("#082f49", "#38bdf8", "#e0f2fe"),
            "slate": ("#1e293b", "#94a3b8", "#f1f5f9"),
        },
    },
}

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _fmt(value: float) -> str:
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _css_safe(key: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "-", key.lower())


def resolve_color_key(color: Any, spec_colors: dict[str, str] | None = None) -> str:
    if color is None:
        return "primary"
    value = str(color).strip()
    if not value:
        return "primary"
    if value.startswith("#") and _HEX_RE.match(value):
        return "hex-" + value[1:].lower()
    low = value.lower()
    if low in PALETTE["light"]["colors"]:
        return low
    if spec_colors and value in spec_colors:
        return resolve_color_key(spec_colors[value], spec_colors)
    return "primary"


def _colors_for(key: str, palette: dict[str, Any]) -> tuple[str, str, str]:
    colors = palette["colors"]
    if key in colors:
        return colors[key]
    if key.startswith("hex-"):
        hex_value = "#" + key[4:]
        h = hex_value[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        alpha = 0.16 if palette is PALETTE["light"] else 0.28
        return f"rgba({r},{g},{b},{alpha})", hex_value, palette["text"]
    return colors["primary"]


def _base_css(palette: dict[str, Any]) -> str:
    return (
        "svg.plc4{"
        f"--bg:{palette['bg']};--text:{palette['text']};--muted:{palette['muted']};"
        f"--edge:{palette['edge']};--label-bg:{palette['label_bg']};"
        f"--container-fill:{palette['container_fill']};--container-stroke:{palette['container_stroke']};"
        "font-family:ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}"
        ".plc4-bg{fill:var(--bg)}"
        ".plc4-container{fill:var(--container-fill);stroke:var(--container-stroke);stroke-dasharray:6 4}"
        ".plc4-container-title{fill:var(--text)}"
        ".plc4-kind,.plc4-desc{fill:var(--muted)}"
        ".plc4-title{fill:var(--text)}"
        ".plc4-edge{stroke:var(--edge);fill:none;stroke-width:1.5}"
        ".plc4-edge-label{fill:var(--text)}"
        ".plc4-edge-label-bg{fill:var(--label-bg)}"
        ".plc4-empty{fill:var(--muted)}"
    )


def _color_css(palette: dict[str, Any], used_colors: set[str]) -> str:
    rules: list[str] = []
    for key in sorted(used_colors):
        fill, stroke, text = _colors_for(key, palette)
        safe = _css_safe(key)
        rules.append(
            f".plc4-nc-{safe} .plc4-shape{{fill:{fill};stroke:{stroke}}}"
            f".plc4-nc-{safe} .plc4-title{{fill:{text}}}"
            f".plc4-nc-{safe} .plc4-kind,.plc4-nc-{safe} .plc4-desc{{fill:{stroke}}}"
            f".plc4-ec-{safe}{{stroke:{stroke}}}"
        )
    return "".join(rules)


def _build_css(color_scheme: str, used_colors: set[str]) -> str:
    if color_scheme == "light":
        return _base_css(PALETTE["light"]) + _color_css(PALETTE["light"], used_colors)
    if color_scheme == "dark":
        return _base_css(PALETTE["dark"]) + _color_css(PALETTE["dark"], used_colors)
    light = _base_css(PALETTE["light"]) + _color_css(PALETTE["light"], used_colors)
    dark = _base_css(PALETTE["dark"]) + _color_css(PALETTE["dark"], used_colors)
    return light + "@media (prefers-color-scheme: dark){" + dark + "}"


def _opacity(style: dict[str, Any]) -> str | None:
    raw = style.get("opacity")
    if raw is None:
        return None
    text = str(raw).strip()
    try:
        if text.endswith("%"):
            value = float(text[:-1]) / 100.0
        else:
            value = float(text)
    except ValueError:
        return None
    value = max(0.0, min(1.0, value))
    if value >= 1.0:
        return None
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _anchor(style: dict[str, Any], default_dashed: bool = True) -> str:
    line = str(style.get("line", "")).lower()
    if not line:
        line = "dashed" if default_dashed else "solid"
    if line == "solid":
        return ""
    if line == "dotted":
        return ' stroke-dasharray="1 5"'
    return ' stroke-dasharray="6 4"'


def _render_leaf(
    element,
    box: LayoutBox,
    style: dict[str, Any],
    spec_colors: dict[str, str],
) -> list[str]:
    from .icons import icon_data_uri
    key = resolve_color_key(style.get("color"), spec_colors)
    safe = _css_safe(key)
    opacity = _opacity(style)
    opacity_attr = f' opacity="{opacity}"' if opacity else ""
    width, title_lines, desc_lines, offset = leaf_text_layout(element, style)
    x, y, w, h = box.x, box.y, box.w, box.h
    shape = str(style.get("shape", "rectangle")).lower()
    cx = x + w / 2
    parts: list[str] = [
        f'<g class="plc4-node plc4-nc-{safe}" data-element="{escape_xml(element.id, _XML_ATTR_ENTITIES)}"{opacity_attr}>'
    ]
    if shape == "browser":
        parts.append(
            f'<rect class="plc4-shape" x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="8" stroke-width="1.5"/>'
            f'<path class="plc4-shape" d="M{_fmt(x)},{_fmt(y + BROWSER_BAR)} H{_fmt(x + w)}" fill="none" stroke-width="1.2"/>'
            f'<circle cx="{_fmt(x + 14)}" cy="{_fmt(y + 11)}" r="3" class="plc4-shape" stroke-width="1"/>'
            f'<circle cx="{_fmt(x + 24)}" cy="{_fmt(y + 11)}" r="3" class="plc4-shape" stroke-width="1"/>'
            f'<circle cx="{_fmt(x + 34)}" cy="{_fmt(y + 11)}" r="3" class="plc4-shape" stroke-width="1"/>'
        )
    elif shape == "component":
        parts.append(
            f'<rect class="plc4-shape" x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="8" stroke-width="1.5"/>'
            f'<rect class="plc4-shape" x="{_fmt(x - 7)}" y="{_fmt(y + 12)}" width="12" height="14" rx="2" stroke-width="1.2"/>'
            f'<rect class="plc4-shape" x="{_fmt(x - 7)}" y="{_fmt(y + h - 26)}" width="12" height="14" rx="2" stroke-width="1.2"/>'
        )
    elif shape == "cylinder" or shape == "storage":
        parts.append(
            f'<path class="plc4-shape" stroke-width="1.5" d="M{_fmt(x)},{_fmt(y + 9)} '
            f'C{_fmt(x)},{_fmt(y - 1)} {_fmt(x + w)},{_fmt(y - 1)} {_fmt(x + w)},{_fmt(y + 9)} '
            f'L{_fmt(x + w)},{_fmt(y + h - 9)} '
            f'C{_fmt(x + w)},{_fmt(y + h + 1)} {_fmt(x)},{_fmt(y + h + 1)} {_fmt(x)},{_fmt(y + h - 9)} Z"/>'
            f'<ellipse class="plc4-shape" cx="{_fmt(cx)}" cy="{_fmt(y + 9)}" rx="{_fmt(w / 2)}" ry="8" fill="none" stroke-width="1.2"/>'
        )
    elif shape == "queue":
        parts.append(
            f'<polygon class="plc4-shape" stroke-width="1.5" points="'
            f'{_fmt(x + 14)},{_fmt(y)} {_fmt(x + w - 14)},{_fmt(y)} {_fmt(x + w)},{_fmt(y + h / 2)} '
            f'{_fmt(x + w - 14)},{_fmt(y + h)} {_fmt(x + 14)},{_fmt(y + h)} {_fmt(x)},{_fmt(y + h / 2)}"/>'
        )
    elif shape == "person":
        parts.append(
            f'<rect class="plc4-shape" x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="14" stroke-width="1.5"/>'
            f'<circle class="plc4-shape" cx="{_fmt(x + 26)}" cy="{_fmt(y + h / 2 - 8)}" r="6" stroke-width="1.2"/>'
            f'<path class="plc4-shape" d="M{_fmt(x + 14)},{_fmt(y + h / 2 + 14)} '
            f'C{_fmt(x + 14)},{_fmt(y + h / 2 - 2)} {_fmt(x + 38)},{_fmt(y + h / 2 - 2)} {_fmt(x + 38)},{_fmt(y + h / 2 + 14)} Z" stroke-width="1.2"/>'
        )
    elif shape == "document":
        parts.append(
            f'<path class="plc4-shape" stroke-width="1.5" d="M{_fmt(x)},{_fmt(y)} H{_fmt(x + w)} V{_fmt(y + h - 8)} '
            f'Q{_fmt(x + w * 0.75)},{_fmt(y + h + 4)} {_fmt(cx)},{_fmt(y + h - 5)} '
            f'Q{_fmt(x + w * 0.25)},{_fmt(y + h - 14)} {_fmt(x)},{_fmt(y + h - 4)} Z"/>'
        )
    elif shape == "bucket":
        parts.append(
            f'<path class="plc4-shape" stroke-width="1.5" d="M{_fmt(x + 8)},{_fmt(y)} H{_fmt(x + w - 8)} '
            f'L{_fmt(x + w)},{_fmt(y + h)} H{_fmt(x)} Z"/>'
        )
    else:
        parts.append(
            f'<rect class="plc4-shape" x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(w)}" height="{_fmt(h)}" rx="10" stroke-width="1.5"/>'
        )

    icon_name = style.get("icon")
    if icon_name:
        icon_key = str(icon_name).split(":")[-1]
        uri = icon_data_uri(icon_key)
        if uri:
            size = 24
            parts.append(
                f'<image href="{uri}" x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(size)}" height="{_fmt(size)}"/>'
            )
    top = y + offset
    kind_y = top + TOP_PAD + 10
    parts.append(
        f'<text class="plc4-kind" x="{_fmt(cx)}" y="{_fmt(kind_y)}" text-anchor="middle" font-size="10" letter-spacing="0.8">{escape_xml(element.kind.upper())}</text>'
    )
    title_y = top + TOP_PAD + KIND_H + GAP_AFTER_KIND + 14
    for line in title_lines:
        parts.append(
            f'<text class="plc4-title" x="{_fmt(cx)}" y="{_fmt(title_y)}" text-anchor="middle" font-size="14" font-weight="600">{escape_xml(line)}</text>'
        )
        title_y += TITLE_LINE_H
    if desc_lines:
        desc_y = title_y - TITLE_LINE_H + GAP_AFTER_TITLE + 11
        for line in desc_lines:
            parts.append(
                f'<text class="plc4-desc" x="{_fmt(cx)}" y="{_fmt(desc_y)}" text-anchor="middle" font-size="11">{escape_xml(line)}</text>'
            )
            desc_y += DESC_LINE_H
    parts.append("</g>")
    return parts


def _render_edge(
    edge: ResolvedEdge,
    route: EdgeRoute | None,
    spec_colors: dict[str, str],
) -> tuple[list[str], list[str]]:
    if route is None:
        return [], []
    p1x, p1y = route.p1
    c1x, c1y = route.c1
    c2x, c2y = route.c2
    p2x, p2y = route.p2

    classes = "plc4-edge"
    if edge.style.get("color"):
        key = resolve_color_key(edge.style.get("color"), spec_colors)
        classes += f" plc4-ec-{_css_safe(key)}"
    dash = _anchor(edge.style, default_dashed=True)
    markers = f' marker-end="url(#plc4-arrow)"'
    if edge.bidirectional:
        markers += ' marker-start="url(#plc4-arrow-start)"'
    path = (
        f'<path class="{classes}" d="M{_fmt(p1x)},{_fmt(p1y)} '
        f'C{_fmt(c1x)},{_fmt(c1y)} {_fmt(c2x)},{_fmt(c2y)} {_fmt(p2x)},{_fmt(p2y)}"'
        f"{dash}{markers}/>"
    )
    parts = [path]
    labels: list[str] = []
    if edge.title:
        midx, midy = route.midpoint()
        text = edge.title if len(edge.title) <= 60 else edge.title[:59].rstrip() + "…"
        label_w = max(24.0, 6.4 * len(text) + 16.0)
        labels.append(
            f'<rect class="plc4-edge-label-bg" x="{_fmt(midx - label_w / 2)}" y="{_fmt(midy - 10)}" '
            f'width="{_fmt(label_w)}" height="20" rx="5" opacity="0.92"/>'
            f'<text class="plc4-edge-label" x="{_fmt(midx)}" y="{_fmt(midy + 4)}" text-anchor="middle" font-size="11">{escape_xml(text)}</text>'
        )
    return parts, labels


def effective_variant(view: ResolvedView, dynamic_variant: str | None = None) -> str:
    """Pick the dynamic view variant: explicit DSL setting, then request, then diagram."""
    if view.kind != "dynamic":
        return "diagram"
    if view.variant in ("diagram", "sequence"):
        return view.variant
    if dynamic_variant in ("diagram", "sequence"):
        return dynamic_variant
    return "diagram"


def render_resolved_view(
    project: LikeC4Project,
    view: ResolvedView,
    *,
    color_scheme: str = "auto",
    dynamic_variant: str = "diagram",
) -> str:
    if color_scheme not in ("auto", "light", "dark"):
        color_scheme = "auto"
    if effective_variant(view, dynamic_variant) == "sequence":
        from .sequence import render_resolved_sequence_svg

        return render_resolved_sequence_svg(project, view, color_scheme=color_scheme)
    root_nodes, width, height = build_layout(project, view)
    boxes = absolute_boxes(root_nodes)
    spec_colors = project.specification.colors

    used_colors: set[str] = set()
    for eid in view.elements:
        if project.elements[eid].children and eid in boxes:
            # Containers use neutral container colors unless explicitly styled.
            style = view.styles.get(eid, {})
            if style.get("color"):
                used_colors.add(resolve_color_key(style.get("color"), spec_colors))
            else:
                used_colors.add("primary")
            continue
        style = view.styles.get(eid, {})
        used_colors.add(resolve_color_key(style.get("color"), spec_colors))
    for edge in view.edges:
        if edge.style.get("color"):
            used_colors.add(resolve_color_key(edge.style.get("color"), spec_colors))
    used_colors.add("primary")

    css = _build_css(color_scheme, used_colors)
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="plc4" viewBox="0 0 {_fmt(width)} {_fmt(height)}" '
        f'width="{_fmt(width)}" height="{_fmt(height)}" role="img" aria-label="{escape_xml(view.title, _XML_ATTR_ENTITIES)}" '
        f'style="max-width:100%;height:auto">',
        f"<title>{escape_xml(view.title)}</title>",
        "<defs>"
        '<marker id="plc4-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke"/></marker>'
        '<marker id="plc4-arrow-start" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        '<path d="M 10 0 L 0 5 L 10 10 z" fill="context-stroke"/></marker>'
        "</defs>",
        f"<style>{css}</style>",
        f'<rect class="plc4-bg" x="0" y="0" width="{_fmt(width)}" height="{_fmt(height)}"/>',
    ]

    if not root_nodes:
        parts.append(
            f'<text class="plc4-empty" x="{_fmt(width / 2)}" y="{_fmt(height / 2)}" text-anchor="middle" font-size="13">No elements in this view.</text>'
        )
    else:
        nodes = iter_nodes(root_nodes)
        # Containers first (outer before inner).
        for node in nodes:
            if not node.container:
                continue
            box = boxes[node.id]
            element = project.elements[node.id]
            style = view.styles.get(node.id, {})
            opacity = _opacity(style)
            fill_opacity = f' fill-opacity="{opacity}"' if opacity else ""
            parts.append(
                f'<g class="plc4-container-group" data-element="{escape_xml(node.id, _XML_ATTR_ENTITIES)}">'
                f'<rect class="plc4-container" x="{_fmt(box.x)}" y="{_fmt(box.y)}" width="{_fmt(box.w)}" height="{_fmt(box.h)}" rx="12"{fill_opacity}/>'
                f'<text class="plc4-container-title" x="{_fmt(box.x + 14)}" y="{_fmt(box.y + 22)}" font-size="13" font-weight="600">{escape_xml(element.title or element.name)}</text>'
                "</g>"
            )
        # Edges below the leaf nodes.
        routes = route_edges(view, boxes)
        label_parts: list[str] = []
        for edge, route in zip(view.edges, routes):
            edge_parts, labels = _render_edge(edge, route, spec_colors)
            parts.extend(edge_parts)
            label_parts.extend(labels)
        # Leaf nodes on top.
        for node in nodes:
            if node.container:
                continue
            style = view.styles.get(node.id, {})
            parts.extend(_render_leaf(project.elements[node.id], boxes[node.id], style, spec_colors))
        # Edge labels on top of everything.
        parts.extend(label_parts)

    parts.append("</svg>")
    return "\n".join(parts)


def render_view_svg(
    project: LikeC4Project,
    view_id: str | None = None,
    *,
    color_scheme: str = "auto",
    dynamic_variant: str = "diagram",
) -> str:
    view = project.get_view(view_id)
    resolved = evaluate_view(project, view)
    return render_resolved_view(
        project,
        resolved,
        color_scheme=color_scheme,
        dynamic_variant=dynamic_variant,
    )


def _attr(value: str) -> str:
    return escape_html(value, quote=True)


def render_html_figure(svg: str, title: str) -> str:
    return (
        f'<figure class="pylikec4" role="group" aria-label="{_attr(title)}" '
        f'style="margin:1rem 0;max-width:100%">\n{svg}\n</figure>'
    )


def render_html_page(svg: str, title: str) -> str:
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{escape_html(title)}</title>\n"
        "<style>body{margin:0;padding:24px;background:#f8fafc;display:flex;justify-content:center}"
        "figure{margin:0;max-width:100%}</style>\n"
        "</head>\n<body>\n"
        f"{render_html_figure(svg, title)}\n"
        "</body>\n</html>\n"
    )
