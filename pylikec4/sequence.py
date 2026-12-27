"""Sequence diagram layout and SVG rendering for dynamic views."""

from __future__ import annotations

from dataclasses import dataclass, field
from xml.sax.saxutils import escape as escape_xml

from .layout import LayoutBox, leaf_dimensions
from .model import LikeC4Project
from .render import (
    _XML_ATTR_ENTITIES,
    _anchor,
    _build_css,
    _css_safe,
    _fmt,
    _render_leaf,
    resolve_color_key,
)
from .views import ResolvedFrame, ResolvedStep, ResolvedView

SEQ_MARGIN = 24.0
SEQ_ACTOR_GAP = 56.0
SEQ_FIRST_STEP = 44.0
SEQ_STEP_GAP = 46.0
SEQ_SELF_GAP = 64.0
SEQ_BOTTOM = 32.0
SEQ_SELF_LOOP_W = 44.0
SEQ_SELF_LOOP_H = 22.0
SEQ_LABEL_PAD = 12.0
SEQ_LABEL_HEIGHT = 20.0
SEQ_LABEL_MAX_CHARS = 60
SEQ_LABEL_CHAR_W = 6.4
SEQ_LABEL_MIN_W = 24.0
SEQ_LABEL_EDGE = 8.0
FRAME_TITLE_H = 20.0
FRAME_BOTTOM = 14.0
FRAME_SIDE_PAD = 36.0

_SEQUENCE_CSS = (
    ".plc4-seq-lifeline{stroke:var(--container-stroke);stroke-width:1.5;stroke-dasharray:4 4}"
    ".plc4-seq-msg{stroke:var(--edge);fill:none;stroke-width:1.5}"
    ".plc4-seq-frame-box{fill:var(--container-fill);fill-opacity:0.55;stroke:var(--container-stroke);stroke-width:1;stroke-dasharray:6 4}"
    ".plc4-seq-frame-title{fill:var(--text)}"
)


def frame_label(frame_type: str, title: str | None) -> str:
    text = frame_type.upper()
    return f"{text} {title}" if title else text


@dataclass
class SequenceFrameBox:
    type: str
    title: str | None
    depth: int
    x: float
    y: float
    w: float
    h: float


@dataclass
class SequenceRow:
    number: int
    step: ResolvedStep
    y: float
    sx: float
    tx: float
    self_loop: bool = False
    label: str = ""
    label_x: float = 0.0
    label_y: float = 0.0
    label_w: float = 0.0


@dataclass
class SequenceLayout:
    boxes: dict[str, LayoutBox] = field(default_factory=dict)
    rows: list[SequenceRow] = field(default_factory=list)
    frames: list[SequenceFrameBox] = field(default_factory=list)
    width: float = 360.0
    height: float = 120.0


def step_label(number: int, title: str | None) -> str:
    """Format and truncate a step label the same way in every renderer."""
    if not title:
        return str(number)
    text = f"{number}. {title}"
    if len(text) <= SEQ_LABEL_MAX_CHARS:
        return text
    return text[: SEQ_LABEL_MAX_CHARS - 1].rstrip() + "…"


def step_label_width(text: str) -> float:
    return max(SEQ_LABEL_MIN_W, SEQ_LABEL_CHAR_W * len(text) + 16.0)


def build_sequence_layout(project: LikeC4Project, view: ResolvedView) -> SequenceLayout:
    """Place actor headers in a row and steps on evenly spaced rows below them."""
    elements = project.elements
    actors = [eid for eid in view.elements if eid in elements]
    if not actors:
        return SequenceLayout()

    dims = {
        eid: leaf_dimensions(elements[eid], view.styles.get(eid, {}))
        for eid in actors
    }
    boxes: dict[str, LayoutBox] = {}
    x = SEQ_MARGIN
    max_h = 0.0
    for eid in actors:
        w, h = dims[eid]
        boxes[eid] = LayoutBox(x, SEQ_MARGIN, w, h)
        x += w + SEQ_ACTOR_GAP
        max_h = max(max_h, h)

    # Flatten flow-control frames and group them by their first/last step.
    frame_entries: list[tuple[ResolvedFrame, int]] = []

    def flatten_frames(frames: list[ResolvedFrame], parent: int) -> None:
        for frame in frames:
            index = len(frame_entries)
            frame_entries.append((frame, parent))
            flatten_frames(frame.children, index)

    flatten_frames(view.frames, -1)
    frames_start: dict[int, list[int]] = {}
    frames_end: dict[int, list[int]] = {}
    for index, (frame, _parent) in enumerate(frame_entries):
        frames_start.setdefault(frame.first, []).append(index)
        frames_end.setdefault(frame.last, []).append(index)

    def frame_ancestors(index: int) -> list[int]:
        result: list[int] = []
        parent = frame_entries[index][1]
        while parent >= 0:
            result.append(parent)
            parent = frame_entries[parent][1]
        return result

    def descendants_ending(index: int, last: int) -> int:
        count = 0
        for other, (frame, _parent) in enumerate(frame_entries):
            if other == index or frame.last != last:
                continue
            if index in frame_ancestors(other):
                count += 1
        return count

    y = SEQ_MARGIN + max_h + SEQ_FIRST_STEP
    rows: list[SequenceRow] = []
    for number, step in enumerate(view.steps, 1):
        y += len(frames_start.get(number, ())) * FRAME_TITLE_H
        src = boxes.get(step.source)
        tgt = boxes.get(step.target)
        if src is None or tgt is None:
            continue
        sx = src.x + src.w / 2
        tx = tgt.x + tgt.w / 2
        self_loop = step.source == step.target
        text = step_label(number, step.title)
        label_w = step_label_width(text)
        if self_loop:
            label_x = sx + SEQ_SELF_LOOP_W + SEQ_LABEL_PAD + label_w / 2
            label_y = y + SEQ_SELF_LOOP_H / 2
        else:
            label_x = (sx + tx) / 2
            label_y = y - SEQ_LABEL_HEIGHT / 2 - 3
        rows.append(
            SequenceRow(
                number=number,
                step=step,
                y=y,
                sx=sx,
                tx=tx,
                self_loop=self_loop,
                label=text,
                label_x=label_x,
                label_y=label_y,
                label_w=label_w,
            )
        )
        y += SEQ_SELF_GAP if self_loop else SEQ_STEP_GAP
        y += len(frames_end.get(number, ())) * FRAME_BOTTOM

    # Keep every actor box and label inside the viewBox: shift right when a
    # label extends past the left edge, and grow the width to fit long labels
    # and self-loops on the rightmost actor.
    min_left = min(
        [SEQ_MARGIN]
        + [box.x for box in boxes.values()]
        + [row.label_x - row.label_w / 2 for row in rows]
    )
    shift = max(0.0, SEQ_LABEL_EDGE - min_left)
    if shift:
        for box in boxes.values():
            box.x += shift
        for row in rows:
            row.sx += shift
            row.tx += shift
            row.label_x += shift

    right_edges = [box.x + box.w for box in boxes.values()]
    for row in rows:
        right_edges.append(row.label_x + row.label_w / 2)
        if row.self_loop:
            right_edges.append(row.sx + SEQ_SELF_LOOP_W)
    width = max(right_edges) + SEQ_MARGIN

    row_by_number = {row.number: row for row in rows}
    frame_boxes: list[SequenceFrameBox] = []
    for index, (frame, _parent) in enumerate(frame_entries):
        range_rows = [
            row_by_number[number]
            for number in sorted(row_by_number)
            if frame.first <= number <= frame.last
        ]
        if not range_rows:
            continue
        first_row, last_row = range_rows[0], range_rows[-1]
        centers = [center for row in range_rows for center in (row.sx, row.tx)]
        left = min(centers) - FRAME_SIDE_PAD + frame.depth * 4
        right = max(centers) + FRAME_SIDE_PAD - frame.depth * 4
        if right - left < 60:
            mid = (left + right) / 2
            left, right = mid - 30, mid + 30
        left = max(2.0, left)
        right = min(width - 2.0, right)
        if right - left < 30:
            continue
        ancestors = frame_ancestors(index)
        same_start = sum(
            1 for anc in ancestors if frame_entries[anc][0].first == frame.first
        )
        starters = len(frames_start.get(frame.first, ()))
        top = first_row.y - (starters - same_start) * FRAME_TITLE_H - 4.0
        loop_h = SEQ_SELF_LOOP_H if last_row.self_loop else 0.0
        bottom = (
            last_row.y
            + loop_h
            + FRAME_BOTTOM
            + descendants_ending(index, frame.last) * 6.0
        )
        frame_boxes.append(
            SequenceFrameBox(
                type=frame.type,
                title=frame.title,
                depth=frame.depth,
                x=left,
                y=top,
                w=right - left,
                h=bottom - top,
            )
        )

    height = max(
        [120.0, y + SEQ_BOTTOM]
        + [frame.y + frame.h + SEQ_MARGIN for frame in frame_boxes]
    )
    return SequenceLayout(
        boxes=boxes, rows=rows, frames=frame_boxes, width=width, height=height
    )


def render_resolved_sequence_svg(
    project: LikeC4Project,
    view: ResolvedView,
    *,
    color_scheme: str = "auto",
) -> str:
    """Render a dynamic view as a sequence diagram in SVG."""
    if color_scheme not in ("auto", "light", "dark"):
        color_scheme = "auto"
    layout = build_sequence_layout(project, view)
    boxes = layout.boxes
    width, height = layout.width, layout.height
    spec_colors = project.specification.colors

    used_colors: set[str] = set()
    for eid in boxes:
        used_colors.add(
            resolve_color_key(view.styles.get(eid, {}).get("color"), spec_colors)
        )
    for step in view.steps:
        if step.style.get("color"):
            used_colors.add(resolve_color_key(step.style.get("color"), spec_colors))
    used_colors.add("primary")

    css = _build_css(color_scheme, used_colors) + _SEQUENCE_CSS
    title = view.title or view.id
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="plc4" data-view-kind="dynamic" '
        f'data-variant="sequence" viewBox="0 0 {_fmt(width)} {_fmt(height)}" '
        f'width="{_fmt(width)}" height="{_fmt(height)}" role="img" '
        f'aria-label="{escape_xml(title, _XML_ATTR_ENTITIES)}" '
        f'style="max-width:100%;height:auto">',
        f"<title>{escape_xml(title)}</title>",
        "<defs>"
        '<marker id="plc4-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke"/></marker>'
        "</defs>",
        f"<style>{css}</style>",
        f'<rect class="plc4-bg" x="0" y="0" width="{_fmt(width)}" height="{_fmt(height)}"/>',
    ]

    for frame in layout.frames:
        label = frame_label(frame.type, frame.title)
        parts.append(
            f'<g class="plc4-seq-frame" data-frame-type="{escape_xml(frame.type, _XML_ATTR_ENTITIES)}" '
            f'data-frame-depth="{frame.depth}">'
            f'<rect class="plc4-seq-frame-box" x="{_fmt(frame.x)}" y="{_fmt(frame.y)}" '
            f'width="{_fmt(frame.w)}" height="{_fmt(frame.h)}" rx="8"/>'
            f'<text class="plc4-seq-frame-title" x="{_fmt(frame.x + 10)}" '
            f'y="{_fmt(frame.y + 14)}" font-size="11" font-weight="600">{escape_xml(label)}</text>'
            "</g>"
        )

    if not boxes:
        parts.append(
            f'<text class="plc4-empty" x="{_fmt(width / 2)}" y="{_fmt(height / 2)}" '
            'text-anchor="middle" font-size="13">No elements in this view.</text>'
        )
        parts.append("</svg>")
        return "\n".join(parts)

    # Lifelines first, behind actors and messages.
    for eid in view.elements:
        box = boxes.get(eid)
        if box is None:
            continue
        cx = box.x + box.w / 2
        parts.append(
            f'<line class="plc4-seq-lifeline" x1="{_fmt(cx)}" y1="{_fmt(box.y + box.h)}" '
            f'x2="{_fmt(cx)}" y2="{_fmt(height - SEQ_MARGIN)}"/>'
        )
    for eid in view.elements:
        box = boxes.get(eid)
        if box is None:
            continue
        parts.extend(
            _render_leaf(
                project.elements[eid],
                box,
                view.styles.get(eid, {}),
                spec_colors,
            )
        )

    for row in layout.rows:
        step = row.step
        sx, tx, y = row.sx, row.tx, row.y
        classes = "plc4-seq-msg"
        if step.style.get("color"):
            key = resolve_color_key(step.style.get("color"), spec_colors)
            classes += f" plc4-ec-{_css_safe(key)}"
        dash = _anchor(step.style, default_dashed=False)
        if row.self_loop:
            loop_x = sx + SEQ_SELF_LOOP_W
            loop_y = y + SEQ_SELF_LOOP_H
            path = (
                f"M{_fmt(sx)},{_fmt(y)} L{_fmt(loop_x)},{_fmt(y)} "
                f"L{_fmt(loop_x)},{_fmt(loop_y)} "
                f"L{_fmt(sx + 2)},{_fmt(loop_y)}"
            )
        else:
            path = f"M{_fmt(sx)},{_fmt(y)} L{_fmt(tx)},{_fmt(y)}"

        label_x, label_y, label_w = row.label_x, row.label_y, row.label_w
        parts.append(
            f'<g class="plc4-seq-step" data-step="{row.number}" '
            f'data-source="{escape_xml(step.source, _XML_ATTR_ENTITIES)}" '
            f'data-target="{escape_xml(step.target, _XML_ATTR_ENTITIES)}">'
            f'<path class="{classes}" d="{path}"{dash} marker-end="url(#plc4-arrow)"/>'
            f'<rect class="plc4-edge-label-bg" x="{_fmt(label_x - label_w / 2)}" '
            f'y="{_fmt(label_y - SEQ_LABEL_HEIGHT / 2)}" width="{_fmt(label_w)}" '
            f'height="{_fmt(SEQ_LABEL_HEIGHT)}" rx="5" opacity="0.92"/>'
            f'<text class="plc4-edge-label" x="{_fmt(label_x)}" y="{_fmt(label_y + 4)}" '
            f'text-anchor="middle" font-size="11">{escape_xml(row.label)}</text>'
            "</g>"
        )

    parts.append("</svg>")
    return "\n".join(parts)
