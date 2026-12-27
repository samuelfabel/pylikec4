"""HTML5 canvas and CSS clip-path rendering of resolved LikeC4 views."""

from __future__ import annotations

import json
from html import escape as escape_html
from typing import Any

from .layout import (
    DESC_LINE_H,
    GAP_AFTER_KIND,
    GAP_AFTER_TITLE,
    KIND_H,
    TITLE_LINE_H,
    TOP_PAD,
    absolute_boxes,
    build_layout,
    iter_nodes,
    leaf_text_layout,
    route_edges,
)
from .model import LikeC4Project
from .render import (
    PALETTE,
    _colors_for,
    _fmt,
    _opacity,
    effective_variant,
    resolve_color_key,
)
from .views import ResolvedView


def _attr(value: str) -> str:
    return escape_html(value, quote=True)


def _json_for_script(value: Any) -> str:
    """Serialize data for an inline JSON script block without closing it."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _pct(value: float, total: float) -> str:
    percent = (value / total * 100.0) if total else 0.0
    text = f"{percent:.4f}".rstrip("0").rstrip(".")
    return text + "%"


def _opacity_value(style: dict[str, Any]) -> float | None:
    raw = _opacity(style)
    return float(raw) if raw is not None else None


def _dash_array(style: dict[str, Any], *, default_dashed: bool = True) -> list[float]:
    line = str(style.get("line", "")).lower()
    if not line:
        line = "dashed" if default_dashed else "solid"
    if line == "solid":
        return []
    if line == "dotted":
        return [1.0, 5.0]
    return [6.0, 4.0]


def _clip_path_for_shape(shape: str) -> str:
    if shape == "queue":
        return "polygon(6% 0,94% 0,100% 50%,96% 100%,6% 100%,0 50%)"
    if shape == "bucket":
        return "polygon(4% 0,96% 0,100% 100%,0 100%)"
    if shape in ("cylinder", "storage"):
        return "ellipse(50% 50% at 50% 50%)"
    if shape == "person":
        return "inset(0 round 14px)"
    return "inset(0 round 10px)"


def _scheme_palette(palette: dict[str, Any]) -> dict[str, str]:
    return {
        key: str(palette[key])
        for key in (
            "bg",
            "text",
            "muted",
            "edge",
            "label_bg",
            "container_fill",
            "container_stroke",
        )
    }


def _node_colors(key: str, schemes: list[str]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for scheme in schemes:
        fill, stroke, text = _colors_for(key, PALETTE[scheme])
        out[scheme] = {"fill": fill, "stroke": stroke, "text": text}
    return out


def _edge_colors(key: str | None, schemes: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for scheme in schemes:
        if key is None:
            out[scheme] = str(PALETTE[scheme]["edge"])
        else:
            out[scheme] = _colors_for(key, PALETTE[scheme])[1]
    return out


def _canvas_node_payload(
    element,
    element_id: str,
    box,
    style: dict[str, Any],
    spec_colors: dict[str, str],
    schemes: list[str],
) -> dict[str, Any]:
    key = resolve_color_key(style.get("color"), spec_colors)
    shape = str(style.get("shape", "rectangle")).lower()
    _, title_lines, desc_lines, offset = leaf_text_layout(element, style)
    top = box.y + offset
    kind_y = top + TOP_PAD + 10
    title_y = top + TOP_PAD + KIND_H + GAP_AFTER_KIND + 14
    title_items: list[dict[str, Any]] = []
    for line in title_lines:
        title_items.append({"text": line, "y": title_y})
        title_y += TITLE_LINE_H
    desc_items: list[dict[str, Any]] = []
    if desc_lines:
        desc_y = title_y - TITLE_LINE_H + GAP_AFTER_TITLE + 11
        for line in desc_lines:
            desc_items.append({"text": line, "y": desc_y})
            desc_y += DESC_LINE_H
    label = element.title or element.name
    description = (element.description or element.summary or "").strip()
    return {
        "id": element_id,
        "x": box.x,
        "y": box.y,
        "w": box.w,
        "h": box.h,
        "shape": shape,
        "opacity": _opacity_value(style),
        "kind": element.kind.upper(),
        "kindY": kind_y,
        "title": title_items,
        "desc": desc_items,
        "colors": _node_colors(key, schemes),
        "label": label,
        "ariaLabel": f"{element.kind}: {label}",
        "tooltip": description,
    }


def _sequence_canvas_scene(
    project: LikeC4Project,
    view: ResolvedView,
    color_scheme: str,
) -> dict[str, Any]:
    from .sequence import (
        SEQ_LABEL_HEIGHT,
        SEQ_MARGIN,
        SEQ_SELF_LOOP_H,
        SEQ_SELF_LOOP_W,
        build_sequence_layout,
        frame_label,
    )

    layout = build_sequence_layout(project, view)
    spec_colors = project.specification.colors
    schemes = ["light", "dark"] if color_scheme == "auto" else [color_scheme]

    nodes: list[dict[str, Any]] = []
    lifelines: list[dict[str, float]] = []
    for eid, box in layout.boxes.items():
        element = project.elements[eid]
        style = view.styles.get(eid, {})
        nodes.append(
            _canvas_node_payload(element, eid, box, style, spec_colors, schemes)
        )
        lifelines.append(
            {
                "x": box.x + box.w / 2,
                "y1": box.y + box.h,
                "y2": layout.height - SEQ_MARGIN,
            }
        )

    steps_payload: list[dict[str, Any]] = []
    for row in layout.rows:
        step = row.step
        key = (
            resolve_color_key(step.style.get("color"), spec_colors)
            if step.style.get("color")
            else None
        )
        payload: dict[str, Any] = {
            "number": row.number,
            "sx": row.sx,
            "tx": row.tx,
            "y": row.y,
            "self": row.self_loop,
            "dash": _dash_array(step.style, default_dashed=False),
            "colors": _edge_colors(key, schemes),
            "label": {
                "text": row.label,
                "x": row.label_x,
                "y": row.label_y,
                "w": row.label_w,
                "h": SEQ_LABEL_HEIGHT,
            },
        }
        if row.self_loop:
            payload["loop"] = {
                "x": row.sx + SEQ_SELF_LOOP_W,
                "y": row.y + SEQ_SELF_LOOP_H,
                "tipX": row.sx + 2,
            }
        steps_payload.append(payload)

    frames_payload = [
        {
            "type": frame.type,
            "label": frame_label(frame.type, frame.title),
            "depth": frame.depth,
            "x": frame.x,
            "y": frame.y,
            "w": frame.w,
            "h": frame.h,
        }
        for frame in layout.frames
    ]

    return {
        "kind": "sequence",
        "width": layout.width,
        "height": layout.height,
        "title": view.title,
        "empty": not bool(layout.boxes),
        "schemes": schemes,
        "palettes": {scheme: _scheme_palette(PALETTE[scheme]) for scheme in schemes},
        "containers": [],
        "edges": [],
        "nodes": nodes,
        "lifelines": lifelines,
        "frames": frames_payload,
        "steps": steps_payload,
    }


def _canvas_scene(
    project: LikeC4Project,
    view: ResolvedView,
    color_scheme: str,
    dynamic_variant: str = "diagram",
) -> dict[str, Any]:
    if effective_variant(view, dynamic_variant) == "sequence":
        return _sequence_canvas_scene(project, view, color_scheme)
    root_nodes, width, height = build_layout(project, view)
    boxes = absolute_boxes(root_nodes)
    spec_colors = project.specification.colors
    schemes = ["light", "dark"] if color_scheme == "auto" else [color_scheme]

    containers: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    for node in iter_nodes(root_nodes):
        box = boxes[node.id]
        element = project.elements[node.id]
        style = view.styles.get(node.id, {})
        opacity = _opacity_value(style)
        if node.container:
            containers.append(
                {
                    "id": node.id,
                    "x": box.x,
                    "y": box.y,
                    "w": box.w,
                    "h": box.h,
                    "title": element.title or element.name,
                    "opacity": opacity,
                }
            )
            continue
        nodes.append(
            _canvas_node_payload(
                element, node.id, box, style, spec_colors, schemes
            )
        )

    edges: list[dict[str, Any]] = []
    routes = route_edges(view, boxes)
    for edge, route in zip(view.edges, routes):
        if route is None:
            continue
        p1x, p1y = route.p1
        c1x, c1y = route.c1
        c2x, c2y = route.c2
        p2x, p2y = route.p2
        key = (edge.style.get("color") or "")
        resolved_key = resolve_color_key(key, spec_colors) if key else None
        label_payload = None
        if edge.title:
            midx, midy = route.midpoint()
            text = edge.title if len(edge.title) <= 60 else edge.title[:59].rstrip() + "…"
            label_payload = {
                "text": text,
                "x": midx,
                "y": midy,
                "w": max(24.0, 6.4 * len(text) + 16.0),
            }
        edges.append(
            {
                "p1": [p1x, p1y],
                "c1": [c1x, c1y],
                "c2": [c2x, c2y],
                "p2": [p2x, p2y],
                "dash": _dash_array(edge.style),
                "bidirectional": edge.bidirectional,
                "colors": _edge_colors(resolved_key, schemes),
                "label": label_payload,
            }
        )

    return {
        "width": width,
        "height": height,
        "title": view.title,
        "empty": not bool(root_nodes),
        "schemes": schemes,
        "palettes": {scheme: _scheme_palette(PALETTE[scheme]) for scheme in schemes},
        "containers": containers,
        "edges": edges,
        "nodes": nodes,
    }


_CANVAS_SCRIPT = r"""
(function () {
  var FONT = "ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif";
  function rr(c, x, y, w, h, r) {
    r = Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2);
    c.beginPath();
    c.moveTo(x + r, y);
    c.lineTo(x + w - r, y);
    c.quadraticCurveTo(x + w, y, x + w, y + r);
    c.lineTo(x + w, y + h - r);
    c.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    c.lineTo(x + r, y + h);
    c.quadraticCurveTo(x, y + h, x, y + h - r);
    c.lineTo(x, y + r);
    c.quadraticCurveTo(x, y, x + r, y);
    c.closePath();
  }
  function arrow(c, from, tip) {
    var dx = tip[0] - from[0], dy = tip[1] - from[1];
    var len = Math.hypot(dx, dy) || 1;
    var ux = dx / len, uy = dy / len;
    var size = 9, half = 4.5;
    var bx = tip[0] - ux * size, by = tip[1] - uy * size;
    c.beginPath();
    c.moveTo(tip[0], tip[1]);
    c.lineTo(bx - uy * half, by + ux * half);
    c.lineTo(bx + uy * half, by - ux * half);
    c.closePath();
    c.fill();
  }
  function drawShape(c, n, col) {
    var x = n.x, y = n.y, w = n.w, h = n.h, shape = n.shape;
    c.lineWidth = 1.5;
    c.strokeStyle = col.stroke;
    c.fillStyle = col.fill;
    if (shape === 'browser') {
      rr(c, x, y, w, h, 8); c.fill(); c.stroke();
      c.beginPath(); c.moveTo(x, y + 22); c.lineTo(x + w, y + 22); c.lineWidth = 1.2; c.stroke();
      [14, 24, 34].forEach(function(off){
        c.beginPath(); c.arc(x + off, y + 11, 3, 0, Math.PI * 2); c.fillStyle = col.fill; c.fill(); c.lineWidth = 1; c.stroke();
      });
    } else if (shape === 'component') {
      rr(c, x, y, w, h, 8); c.fill(); c.stroke();
      c.lineWidth = 1.2;
      rr(c, x - 7, y + 12, 12, 14, 2); c.fill(); c.stroke();
      rr(c, x - 7, y + h - 26, 12, 14, 2); c.fill(); c.stroke();
    } else if (shape === 'cylinder' || shape === 'storage') {
      c.beginPath();
      c.moveTo(x, y + 9);
      c.bezierCurveTo(x, y - 1, x + w, y - 1, x + w, y + 9);
      c.lineTo(x + w, y + h - 9);
      c.bezierCurveTo(x + w, y + h + 1, x, y + h + 1, x, y + h - 9);
      c.closePath(); c.fill(); c.stroke();
      c.beginPath(); c.ellipse(x + w / 2, y + 9, w / 2, 8, 0, 0, Math.PI * 2); c.lineWidth = 1.2; c.stroke();
    } else if (shape === 'queue') {
      c.beginPath();
      c.moveTo(x + 14, y); c.lineTo(x + w - 14, y); c.lineTo(x + w, y + h / 2);
      c.lineTo(x + w - 14, y + h); c.lineTo(x + 14, y + h); c.lineTo(x, y + h / 2);
      c.closePath(); c.fill(); c.stroke();
    } else if (shape === 'person') {
      rr(c, x, y, w, h, 14); c.fill(); c.stroke();
      c.lineWidth = 1.2;
      c.beginPath(); c.arc(x + 26, y + h / 2 - 8, 6, 0, Math.PI * 2); c.fill(); c.stroke();
      c.beginPath();
      c.moveTo(x + 14, y + h / 2 + 14);
      c.bezierCurveTo(x + 14, y + h / 2 - 2, x + 38, y + h / 2 - 2, x + 38, y + h / 2 + 14);
      c.closePath(); c.fill(); c.stroke();
    } else if (shape === 'document') {
      c.beginPath();
      c.moveTo(x, y); c.lineTo(x + w, y); c.lineTo(x + w, y + h - 8);
      c.quadraticCurveTo(x + w * 0.75, y + h + 4, x + w / 2, y + h - 5);
      c.quadraticCurveTo(x + w * 0.25, y + h - 14, x, y + h - 4);
      c.closePath(); c.fill(); c.stroke();
    } else if (shape === 'bucket') {
      c.beginPath();
      c.moveTo(x + 8, y); c.lineTo(x + w - 8, y); c.lineTo(x + w, y + h); c.lineTo(x, y + h);
      c.closePath(); c.fill(); c.stroke();
    } else {
      rr(c, x, y, w, h, 10); c.fill(); c.stroke();
    }
  }
  function drawNode(c, n, col) {
    c.save();
    if (n.opacity !== null && n.opacity !== undefined) c.globalAlpha = n.opacity;
    drawShape(c, n, col);
    c.textAlign = 'center';
    c.textBaseline = 'alphabetic';
    c.fillStyle = col.stroke;
    c.font = '10px ' + FONT;
    c.fillText(n.kind, n.x + n.w / 2, n.kindY);
    c.fillStyle = col.text;
    c.font = '600 14px ' + FONT;
    n.title.forEach(function(line){ c.fillText(line.text, n.x + n.w / 2, line.y); });
    if (n.desc.length) {
      c.fillStyle = col.stroke;
      c.font = '11px ' + FONT;
      n.desc.forEach(function(line){ c.fillText(line.text, n.x + n.w / 2, line.y); });
    }
    c.restore();
  }
  function drawEdge(c, e, col) {
    c.save();
    c.strokeStyle = col;
    c.fillStyle = col;
    c.lineWidth = 1.5;
    c.setLineDash(e.dash || []);
    c.beginPath();
    c.moveTo(e.p1[0], e.p1[1]);
    c.bezierCurveTo(e.c1[0], e.c1[1], e.c2[0], e.c2[1], e.p2[0], e.p2[1]);
    c.stroke();
    c.setLineDash([]);
    arrow(c, e.c2, e.p2);
    if (e.bidirectional) arrow(c, e.c1, e.p1);
    c.restore();
  }
  function drawLabel(c, e, pal) {
    var l = e.label;
    if (!l) return;
    c.save();
    c.globalAlpha = 0.92;
    c.fillStyle = pal.label_bg;
    rr(c, l.x - l.w / 2, l.y - (l.h || 20) / 2, l.w, l.h || 20, 5); c.fill();
    c.globalAlpha = 1;
    c.fillStyle = pal.text;
    c.font = '11px ' + FONT;
    c.textAlign = 'center';
    c.textBaseline = 'alphabetic';
    c.fillText(l.text, l.x, l.y + 4);
    c.restore();
  }
  function initCanvas(el) {
    var canvas = el.querySelector('canvas');
    var sceneEl = el.querySelector('script.plc4-scene');
    if (!canvas || !sceneEl) return;
    var scene;
    try { scene = JSON.parse(sceneEl.textContent || '{}'); } catch (err) { return; }
    var ctx = canvas.getContext('2d');
    if (!ctx) return;
    var dpr = Math.max(1, window.devicePixelRatio || 1);
    canvas.width = Math.max(1, Math.round(scene.width * dpr));
    canvas.height = Math.max(1, Math.round(scene.height * dpr));
    var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
    function currentScheme() {
      if (scene.schemes.length === 1) return scene.schemes[0];
      return (mq && mq.matches) ? 'dark' : 'light';
    }
    function draw() {
      var s = currentScheme();
      var pal = scene.palettes[s];
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, scene.width, scene.height);
      ctx.fillStyle = pal.bg;
      ctx.fillRect(0, 0, scene.width, scene.height);
      if (scene.empty) {
        ctx.fillStyle = pal.muted;
        ctx.font = '13px ' + FONT;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'alphabetic';
        ctx.fillText('No elements in this view.', scene.width / 2, scene.height / 2);
        return;
      }
      if (scene.kind === 'sequence') {
        (scene.frames || []).forEach(function(f){
          ctx.save();
          ctx.globalAlpha = 0.55;
          ctx.fillStyle = pal.container_fill;
          rr(ctx, f.x, f.y, f.w, f.h, 8); ctx.fill();
          ctx.globalAlpha = 1;
          ctx.strokeStyle = pal.container_stroke;
          ctx.lineWidth = 1;
          ctx.setLineDash([6, 4]);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.fillStyle = pal.text;
          ctx.font = '600 11px ' + FONT;
          ctx.textAlign = 'left';
          ctx.textBaseline = 'alphabetic';
          ctx.fillText(f.label, f.x + 10, f.y + 15);
          ctx.restore();
        });
        ctx.save();
        ctx.strokeStyle = pal.container_stroke;
        ctx.lineWidth = 1.5;
        ctx.setLineDash([4, 4]);
        scene.lifelines.forEach(function(line){
          ctx.beginPath();
          ctx.moveTo(line.x, line.y1);
          ctx.lineTo(line.x, line.y2);
          ctx.stroke();
        });
        ctx.restore();
        scene.nodes.forEach(function(node){ drawNode(ctx, node, node.colors[s]); });
        scene.steps.forEach(function(step){
          var col = step.colors[s];
          ctx.save();
          ctx.strokeStyle = col;
          ctx.fillStyle = col;
          ctx.lineWidth = 1.5;
          ctx.setLineDash(step.dash || []);
          ctx.beginPath();
          if (step.self && step.loop) {
            var x2 = step.loop.x, y2 = step.loop.y, tipX = step.loop.tipX;
            ctx.moveTo(step.sx, step.y);
            ctx.lineTo(x2, step.y);
            ctx.lineTo(x2, y2);
            ctx.lineTo(tipX, y2);
            ctx.stroke();
            ctx.setLineDash([]);
            arrow(ctx, [x2, y2], [tipX, y2]);
          } else {
            ctx.moveTo(step.sx, step.y);
            ctx.lineTo(step.tx, step.y);
            ctx.stroke();
            ctx.setLineDash([]);
            arrow(ctx, [step.sx, step.y], [step.tx, step.y]);
          }
          ctx.restore();
          drawLabel(ctx, step, pal);
        });
        return;
      }
      scene.containers.forEach(function(container){
        ctx.save();
        if (container.opacity !== null && container.opacity !== undefined) ctx.globalAlpha = container.opacity;
        rr(ctx, container.x, container.y, container.w, container.h, 12);
        ctx.fillStyle = pal.container_fill;
        ctx.fill();
        ctx.strokeStyle = pal.container_stroke;
        ctx.lineWidth = 1;
        ctx.setLineDash([6, 4]);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = pal.text;
        ctx.font = '600 13px ' + FONT;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'alphabetic';
        ctx.fillText(container.title, container.x + 14, container.y + 22);
        ctx.restore();
      });
      scene.edges.forEach(function(edge){ drawEdge(ctx, edge, edge.colors[s]); });
      scene.nodes.forEach(function(node){
        drawNode(ctx, node, node.colors[s]);
      });
      scene.edges.forEach(function(edge){ drawLabel(ctx, edge, pal); });
    }
    draw();
    if (mq) {
      if (mq.addEventListener) mq.addEventListener('change', draw);
      else if (mq.addListener) mq.addListener(draw);
    }
  }
  function initRoot(root) {
    var list = (root || document).querySelectorAll('[data-plc4-canvas]');
    for (var i = 0; i < list.length; i++) {
      var el = list[i];
      if (el.getAttribute('data-plc4-init') === '1') continue;
      el.setAttribute('data-plc4-init', '1');
      initCanvas(el);
      var hots = el.querySelectorAll('.plc4-hot');
      for (var j = 0; j < hots.length; j++) {
        (function(btn){
          function on(){ btn.style.background = 'rgba(99,102,241,0.22)'; }
          function off(){ btn.style.background = 'transparent'; }
          btn.addEventListener('mouseenter', on);
          btn.addEventListener('mouseleave', off);
          btn.addEventListener('focus', on);
          btn.addEventListener('blur', off);
        })(hots[j]);
      }
    }
  }
  window.__plc4CanvasInit = window.__plc4CanvasInit || initRoot;
  window.__plc4CanvasInit(document);
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function(){ window.__plc4CanvasInit(document); });
  }
})();
"""


def render_resolved_canvas(
    project: LikeC4Project,
    view: ResolvedView,
    *,
    color_scheme: str = "auto",
    dynamic_variant: str = "diagram",
) -> str:
    """Render a resolved view with HTML5 canvas and CSS clip-path hotspots."""
    if color_scheme not in ("auto", "light", "dark"):
        color_scheme = "auto"
    scene = _canvas_scene(project, view, color_scheme, dynamic_variant)
    width = float(scene["width"])
    height = float(scene["height"])
    data_json = _json_for_script(scene)
    title_attr = _attr(view.title or view.id)
    hotspots: list[str] = []
    for node in scene["nodes"]:
        clip = _clip_path_for_shape(node["shape"])
        tooltip = node["tooltip"] or node["label"]
        hotspots.append(
            f'<button type="button" class="plc4-hot" data-element="{_attr(node["id"])}" '
            f'aria-label="{_attr(node["ariaLabel"])}" title="{_attr(tooltip)}" '
            f'style="position:absolute;left:{_pct(node["x"], width)};top:{_pct(node["y"], height)};'
            f'width:{_pct(node["w"], width)};height:{_pct(node["h"], height)};padding:0;border:0;'
            f'background:transparent;cursor:pointer;clip-path:{clip}"></button>'
        )
    return (
        f'<div class="pylikec4-canvas" data-plc4-canvas data-view-id="{_attr(view.id)}" '
        f'data-color-scheme="{_attr(color_scheme)}" '
        f'style="position:relative;width:100%;max-width:{_fmt(width)}px;'
        f'aspect-ratio:{_fmt(width)} / {_fmt(height)}">\n'
        f'<canvas role="img" aria-label="{title_attr}" '
        f'style="display:block;width:100%;height:100%"></canvas>\n'
        + "\n".join(hotspots)
        + ("\n" if hotspots else "")
        + f'<script type="application/json" class="plc4-scene">{data_json}</script>\n'
        "</div>\n"
        f"<script>{_CANVAS_SCRIPT}</script>"
    )
