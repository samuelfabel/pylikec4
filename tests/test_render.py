from __future__ import annotations

import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from conftest import TUTORIAL_C4
from pylikec4 import (
    LikeC4Project,
    render_canvas,
    render_svg,
    render_webcomponent,
)
from pylikec4.render import render_html_figure, render_html_page

ROOT = Path(__file__).resolve().parents[1]


def parse_svg(svg: str) -> ET.Element:
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    return root


def test_render_tutorial_svg_is_valid_xml_with_content():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    svg = project.render_svg()
    root = parse_svg(svg)
    assert 'class="plc4"' in svg
    assert "Customer" in svg
    assert "Our SaaS" in svg
    assert "SYSTEM" in svg
    assert "[...]" in svg
    assert "@media (prefers-color-scheme: dark)" in svg
    assert root.attrib["role"] == "img"


def test_render_color_schemes():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    light = project.render_svg(color_scheme="light")
    assert "@media" not in light
    assert "#ffffff" in light
    dark = project.render_svg(color_scheme="dark")
    assert "@media" not in dark
    assert "#0b1220" in dark
    auto = project.render_svg(color_scheme="auto")
    assert "#ffffff" in auto and "#0b1220" in auto
    parse_svg(light)
    parse_svg(dark)
    parse_svg(auto)


def test_render_scoped_view_shows_container_and_edges():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    svg = project.render_svg("saas")
    root = parse_svg(svg)
    assert 'class="plc4-container"' in svg
    assert 'data-element="saas.ui"' in svg
    assert "opens in browser" in svg
    assert "fetches via HTTPS" in svg
    assert 'opacity="0.25"' in svg
    containers = root.findall(".//{http://www.w3.org/2000/svg}rect[@class='plc4-container']")
    assert len(containers) == 1


def test_render_escapes_text_and_attributes():
    svg = render_svg(
        """
        specification { element component }
        model {
          a = component 'A <B> & "C"' {
            description '<script>alert(1)</script>'
          }
        }
        views {
          view index { include * }
        }
        """
    )
    parse_svg(svg)
    assert "<B>" not in svg
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg


def test_render_custom_hex_color_creates_css_variant():
    project = LikeC4Project.from_source(
        """
        specification {
          color brand #33B074
          element system
        }
        model {
          sys = system 'Sys' {
            style {
              color #AABBCC
            }
          }
          other = system 'Other' {
            style {
              color brand
            }
          }
        }
        views {
          view index { include * }
        }
        """
    )
    svg = project.render_svg()
    parse_svg(svg)
    assert ".plc4-nc-hex-aabbcc .plc4-shape{fill:rgba(170,187,204," in svg
    assert "#aabbcc" in svg
    assert ".plc4-nc-hex-33b074 .plc4-shape" in svg.lower()


@pytest.mark.parametrize(
    "shape",
    ["rectangle", "browser", "component", "storage", "cylinder", "queue", "person", "document", "bucket"],
)
def test_render_all_shapes(shape):
    svg = render_svg(
        f"""
        specification {{ element component }}
        model {{ a = component 'A' {{ style {{ shape {shape} }} }} }}
        views {{ view index {{ include * }} }}
        """
    )
    parse_svg(svg)
    assert 'data-element="a"' in svg


def test_render_bidirectional_and_solid_and_dotted_lines():
    svg = render_svg(
        """
        specification { element component }
        model {
          a = component 'A'
          b = component 'B'
          a <-> b 'sync' { style { line solid color amber } }
        }
        views { view index { include * } }
        """
    )
    parse_svg(svg)
    assert 'marker-start="url(#plc4-arrow-start)"' in svg
    assert 'marker-end="url(#plc4-arrow)"' in svg
    assert "stroke-dasharray" not in svg.split('class="plc4-edge')[1].split("/>")[0]
    assert "plc4-ec-amber" in svg


def test_render_multiline_description_wraps():
    project = LikeC4Project.from_source(
        """
        specification { element component }
        model {
          a = component 'A' 'A very long summary that should wrap across multiple lines in the diagram'
        }
        views { view index { include * } }
        """
    )
    svg = project.render_svg()
    parse_svg(svg)
    assert svg.count('class="plc4-desc"') >= 2


def test_render_empty_view_message():
    svg = render_svg(
        """
        specification { element component }
        model { a = component 'A' }
        views { view empty { exclude * } }
        """
    )
    parse_svg(svg)
    assert "No elements in this view." in svg


def test_render_html_figure_and_page():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    figure = render_html_figure(project.render_svg(), "Landscape <view>")
    assert figure.startswith('<figure class="pylikec4"')
    assert "&lt;view&gt;" in figure
    page = render_html_page(project.render_svg(), "Landscape")
    assert page.startswith("<!DOCTYPE html>")
    assert "<svg" in page
    html = project.render_html("index", standalone=False)
    assert "<figure" in html and "<pylikec4-view" in html
    assert 'data-renderer="webcomponent"' in html
    svg_html = project.render_html("index", standalone=False, renderer="svg")
    assert "<svg" in svg_html and 'data-renderer="svg"' in svg_html
    canvas_html = project.render_html("index", standalone=False, renderer="canvas")
    assert "<canvas" in canvas_html and 'data-renderer="canvas"' in canvas_html
    standalone = project.render_html("index", standalone=True)
    assert standalone.startswith("<!DOCTYPE html>") and "<pylikec4-view" in standalone


def _embedded_json(html: str, class_name: str) -> dict:
    match = re.search(
        rf'<script type="application/json" class="{class_name}">(.*?)</script>',
        html,
        re.S,
    )
    assert match is not None
    return json.loads(match.group(1))


def test_webcomponent_defaults_and_options():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    html = project.render_webcomponent("index")
    assert html.startswith('<pylikec4-view view-id="index"')
    assert 'browser="true"' in html
    assert 'color-scheme="auto"' in html
    assert 'dynamic-variant="diagram"' in html
    assert "customElements.define('pylikec4-view'" in html
    data = _embedded_json(html, "plc4-data")
    assert data["viewId"] == "index"
    assert [view["id"] for view in data["views"]] == ["index", "saas"]
    assert r"\u003csvg" in html

    no_browser = project.render_webcomponent(
        "saas", browser=False, dynamic_variant="sequence", color_scheme="dark"
    )
    assert 'browser="false"' in no_browser
    assert 'dynamic-variant="sequence"' in no_browser
    data = _embedded_json(no_browser, "plc4-data")
    assert [view["id"] for view in data["views"]] == ["saas"]
    assert "#0b1220" in data["views"][0]["svg"]


def test_webcomponent_escapes_json_script_content():
    html = render_webcomponent(
        """
        specification { element component }
        model { a = component '</script><script>alert(1)</script>' }
        views { view index { include * } }
        """
    )
    data = _embedded_json(html, "plc4-data")
    svg = data["views"][0]["svg"]
    assert "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in svg
    assert "</script><script>alert(1)" not in html
    assert r"\u003csvg" in html and r"\u003c/svg\u003e" in html


def test_canvas_renderer_outputs_canvas_clip_path_and_scene():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    html = project.render_canvas("saas")
    assert html.startswith('<div class="pylikec4-canvas"')
    assert "<canvas" in html
    assert "clip-path:inset(0 round 10px)" in html
    assert "data-plc4-canvas" in html
    assert 'data-element="saas.ui"' in html
    scene = _embedded_json(html, "plc4-scene")
    assert scene["schemes"] == ["light", "dark"]
    assert scene["empty"] is False
    assert scene["containers"] and scene["edges"] and scene["nodes"]
    assert any(node["id"] == "saas.ui" for node in scene["nodes"])
    for node in scene["nodes"]:
        assert set(node["colors"]) == {"light", "dark"}
    assert "window.__plc4CanvasInit" in html


def test_canvas_color_schemes_shapes_and_empty_view():
    project = LikeC4Project.from_source(
        """
        specification { element component }
        model {
          a = component 'Queue' { style { shape queue color amber } }
          b = component 'Bucket' { style { shape bucket } }
          a -> b 'flow' { style { line dotted } }
        }
        views {
          view index { include * }
          view empty { exclude * }
        }
        """
    )
    html = project.render_canvas("index", color_scheme="dark")
    scene = _embedded_json(html, "plc4-scene")
    assert scene["schemes"] == ["dark"]
    assert "#0b1220" in scene["palettes"]["dark"]["bg"]
    assert "clip-path:polygon(6% 0" in html
    assert "clip-path:polygon(4% 0" in html
    assert scene["edges"][0]["dash"] == [1.0, 5.0]

    empty = project.render_canvas("empty")
    empty_scene = _embedded_json(empty, "plc4-scene")
    assert empty_scene["empty"] is True
    assert empty_scene["nodes"] == []
    assert 'class="plc4-hot"' not in empty


def test_canvas_escapes_scene_script_content():
    html = render_canvas(
        """
        specification { element component }
        model { a = component '</script><script>alert(1)</script>' }
        views { view index { include * } }
        """
    )
    scene = _embedded_json(html, "plc4-scene")
    assert scene["nodes"][0]["label"] == "</script><script>alert(1)</script>"
    assert "</script><script>alert(1)" not in html


def test_examples_render_all_views_to_valid_xml():
    for example in ("tutorial", "saas"):
        project = LikeC4Project.from_dir(ROOT / "examples" / example)
        for view_id in project.view_ids:
            for scheme in ("auto", "light", "dark"):
                svg = project.render_svg(view_id, color_scheme=scheme)
                parse_svg(svg)
                assert len(svg) > 200


def test_layered_layout_reduces_crossings():
    from pylikec4.layout import LayoutNode, _layered

    nodes = [
        LayoutNode(id=name, x=0.0, y=0.0, w=100.0, h=40.0)
        for name in ("a", "b", "c", "d")
    ]
    _layered(nodes, [(0, 3), (1, 2)])
    # a -> d and b -> c cross in input order; the second layer must flip.
    assert nodes[0].y < nodes[1].y
    assert nodes[3].y < nodes[2].y
    assert nodes[3].x > nodes[0].x


def test_edges_use_fixed_ports_shared_by_svg_and_canvas():
    from pylikec4.layout import absolute_boxes, build_layout, route_edges
    from pylikec4.render import _fmt

    project = LikeC4Project.from_source(
        """
        specification { element component }
        model {
          a = component 'A'
          b = component 'B'
          c = component 'C'
          a -> b 'one'
          a -> c 'two'
        }
        views { view index { include * } }
        """
    )
    view = project.evaluate_view()
    root_nodes, _, _ = build_layout(project, view)
    boxes = absolute_boxes(root_nodes)
    routes = route_edges(view, boxes)
    assert all(route is not None for route in routes)
    a_box = boxes["a"]
    start_ys = set()
    for edge, route in zip(view.edges, routes):
        assert route.p1[0] == pytest.approx(a_box.x + a_box.w)
        assert route.p2[0] == pytest.approx(boxes[edge.target].x)
        start_ys.add(round(route.p1[1], 3))
    assert len(start_ys) == 2

    svg = project.render_svg()
    first = routes[0]
    assert f'M{_fmt(first.p1[0])},{_fmt(first.p1[1])} C' in svg

    scene = _embedded_json(project.render_canvas(), "plc4-scene")
    for payload, route in zip(scene["edges"], routes):
        assert payload["p1"] == pytest.approx(list(route.p1))
        assert payload["p2"] == pytest.approx(list(route.p2))


DYNAMIC_C4 = """
        specification { element actor element component }
        model {
          user = actor 'User'
          cloud = component 'Cloud' {
            web = component 'Web'
            api = component 'API'
            web -> api 'calls'
          }
          user -> web 'opens'
        }
        views {
          dynamic view flow {
            variant sequence
            title 'Flow'
            user -> web 'opens'
            web -> api 'calls'
            api -> web 'returns'
            api -> api 'retries'
          }
          dynamic view flow_diagram {
            title 'Flow diagram'
            user -> web 'opens'
            web -> api 'calls'
          }
        }
        """


def test_render_dynamic_view_sequence_and_diagram_svg():
    project = LikeC4Project.from_source(DYNAMIC_C4)
    svg = project.render_svg("flow")
    parse_svg(svg)
    assert 'data-view-kind="dynamic"' in svg
    assert 'data-variant="sequence"' in svg
    assert 'class="plc4-seq-lifeline"' in svg
    assert 'class="plc4-seq-msg"' in svg
    assert 'data-step="1"' in svg and 'data-step="4"' in svg
    assert "1. opens" in svg and "4. retries" in svg
    # The DSL variant wins over a diagram request.
    assert 'data-variant="sequence"' in project.render_svg(
        "flow", dynamic_variant="diagram"
    )
    # A dynamic view without a DSL variant defaults to the numbered diagram.
    diagram = project.render_svg("flow_diagram")
    parse_svg(diagram)
    assert 'data-view-kind="dynamic"' not in diagram
    assert "1. opens" in diagram and "2. calls" in diagram
    # A sequence request draws the same view as a sequence diagram.
    seq = project.render_svg("flow_diagram", dynamic_variant="sequence")
    parse_svg(seq)
    assert 'data-variant="sequence"' in seq
    assert 'data-step="2"' in seq


def test_webcomponent_and_canvas_draw_dynamic_views_as_sequence():
    project = LikeC4Project.from_source(DYNAMIC_C4)
    html = project.render_webcomponent("flow_diagram", dynamic_variant="sequence")
    assert 'dynamic-variant="sequence"' in html
    data = _embedded_json(html, "plc4-data")
    view_svg = next(v["svg"] for v in data["views"] if v["id"] == "flow_diagram")
    assert 'data-variant="sequence"' in view_svg

    canvas_html = project.render_canvas("flow")
    scene = _embedded_json(canvas_html, "plc4-scene")
    assert scene["kind"] == "sequence"
    assert scene["lifelines"] and scene["steps"] and scene["nodes"]
    assert scene["containers"] == [] and scene["edges"] == []
    assert scene["steps"][0]["label"]["text"] == "1. opens"
    assert scene["steps"][3]["self"] is True
    assert 'clip-path:' in canvas_html
    assert scene["steps"][0]["tx"] != scene["steps"][0]["sx"]
    # Sequence messages are solid by default, like the SVG renderer.
    assert scene["steps"][0]["dash"] == []

    diagram_scene = _embedded_json(project.render_canvas("flow_diagram"), "plc4-scene")
    assert "kind" not in diagram_scene
    assert any(edge["label"]["text"] == "1. opens" for edge in diagram_scene["edges"])


def test_sequence_labels_fit_viewbox_and_do_not_cover_self_loop():
    from pylikec4.sequence import SEQ_SELF_LOOP_W, build_sequence_layout

    project = LikeC4Project.from_source(
        """
        specification { element actor element component }
        model {
          a = actor 'A'
          b = component 'B'
          c = component 'C'
        }
        views {
          dynamic view seq {
            variant sequence
            c -> c 'a very long self call title that should stay clear of the loop'
            c -> a 'a very long message title going to the leftmost actor in the view'
            a -> b 'a very long message title crossing the middle of the diagram'
          }
        }
        """
    )
    view = project.evaluate_view("seq")
    layout = build_sequence_layout(project, view)
    for row in layout.rows:
        assert row.label_x - row.label_w / 2 >= 8.0
        assert row.label_x + row.label_w / 2 <= layout.width - 8.0
    self_row = layout.rows[0]
    assert self_row.self_loop is True
    assert self_row.label_x - self_row.label_w / 2 >= self_row.sx + SEQ_SELF_LOOP_W

    # Canvas and SVG share the same label geometry.
    scene = _embedded_json(project.render_canvas("seq"), "plc4-scene")
    for payload, row in zip(scene["steps"], layout.rows):
        assert payload["label"]["x"] == pytest.approx(row.label_x)
        assert payload["label"]["y"] == pytest.approx(row.label_y)
        assert payload["label"]["w"] == pytest.approx(row.label_w)
        assert payload["label"]["text"] == row.label
    assert scene["steps"][0]["loop"]["x"] == pytest.approx(
        self_row.sx + SEQ_SELF_LOOP_W
    )
    svg = project.render_svg("seq")
    parse_svg(svg)
    view_box = re.search(r'viewBox="0 0 ([0-9.]+) ([0-9.]+)"', svg)
    assert view_box is not None
    assert float(view_box.group(1)) == pytest.approx(layout.width)
    from pylikec4.render import _fmt

    for row in layout.rows:
        assert f'x="{_fmt(row.label_x - row.label_w / 2)}"' in svg
        assert f'y="{_fmt(row.label_y - 10)}"' in svg


def test_diagram_edge_labels_do_not_cover_nodes():
    from pylikec4.layout import absolute_boxes, build_layout, edge_label_text, edge_label_width, route_edges

    project = LikeC4Project.from_source(
        """
        specification { element actor element component }
        model {
          a = actor 'Customer'
          b = component 'Storefront Web Application'
          c = component 'Orders API'
          d = component 'Orders Database'
          a -> b 'opens the storefront in a browser'
          b -> c 'sends a very long request title to create a new order'
          c -> d 'stores the order'
        }
        views {
          dynamic view flow {
            a -> b 'opens the storefront in a browser'
            b -> c 'sends a very long request title to create a new order'
            c -> d 'stores the order'
          }
        }
        """
    )
    view = project.evaluate_view("flow")
    root_nodes, width, _ = build_layout(project, view)
    boxes = absolute_boxes(root_nodes)
    routes = route_edges(view, boxes)
    for edge, route in zip(view.edges, routes):
        assert route is not None
        midx, midy = route.midpoint()
        label_w = edge_label_width(edge_label_text(edge.title))
        left, right = midx - label_w / 2, midx + label_w / 2
        top, bottom = midy - 10, midy + 10
        for eid, box in boxes.items():
            overlaps = (
                left < box.x + box.w
                and right > box.x
                and top < box.y + box.h
                and bottom > box.y
            )
            assert not overlaps, f"label of {edge.source}->{edge.target} covers {eid}"
        assert left >= 0 and right <= width
    assert width > 0


def test_self_loop_uses_fixed_ports():
    from pylikec4.layout import LayoutBox, route_edges
    from pylikec4.views import ResolvedEdge, ResolvedView

    boxes = {"a": LayoutBox(10.0, 20.0, 100.0, 60.0)}
    view = ResolvedView(
        id="index",
        title="",
        description=None,
        scope=None,
        elements=["a"],
        edges=[ResolvedEdge(source="a", target="a", title="calls itself")],
        styles={},
    )
    routes = route_edges(view, boxes)
    assert len(routes) == 1 and routes[0] is not None
    route = routes[0]
    assert route.p1[0] == pytest.approx(boxes["a"].x + boxes["a"].w)
    assert route.p2[0] == pytest.approx(boxes["a"].x + boxes["a"].w)
    assert route.p1[1] < route.p2[1]


def test_render_bundled_icon():
    project = LikeC4Project.from_source(
        """
        specification { element component }
        model {
          ui = component 'UI' {
            style {
              icon tech:nextjs-icon
            }
          }
        }
        views { view index { include ui } }
        """
    )
    svg = project.render_svg("index")
    assert "data:image/svg+xml" in svg
    assert "<image" in svg


def test_sequence_render_draws_flow_control_frames_everywhere():
    source = """
        specification { element actor element component }
        model {
          a = actor 'A'
          b = component 'B'
          c = component 'C'
        }
        views {
          dynamic view flow {
            variant sequence
            a -> b 'one'
            parallel 'p' {
              b -> c 'p1'
            }
            opt 'o' {
              alt 'a' {
                when 'w' {
                  a -> c 'w1'
                }
                else 'e' {
                  c -> a 'e1'
                }
              }
            }
          }
        }
        """
    project = LikeC4Project.from_source(source)
    svg = project.render_svg("flow")
    parse_svg(svg)
    assert 'class="plc4-seq-frame"' in svg
    assert 'data-frame-type="parallel"' in svg
    assert 'data-frame-type="alt"' in svg
    assert 'data-frame-type="when"' in svg
    assert 'data-frame-type="else"' in svg
    assert "PARALLEL p" in svg and "ALT a" in svg
    assert "WHEN w" in svg and "ELSE e" in svg

    canvas_html = project.render_canvas("flow")
    scene = _embedded_json(canvas_html, "plc4-scene")
    frames = scene["frames"]
    assert [f["type"] for f in frames] == [
        "parallel",
        "opt",
        "alt",
        "when",
        "else",
    ]
    parallel = next(f for f in frames if f["type"] == "parallel")
    assert parallel["label"] == "PARALLEL p"
    assert parallel["w"] > 0 and parallel["h"] > 0
    step = next(s for s in scene["steps"] if s["number"] == 2)
    assert parallel["x"] <= step["sx"] <= parallel["x"] + parallel["w"]
    assert parallel["y"] <= step["y"] <= parallel["y"] + parallel["h"]

    html = project.render_webcomponent("flow", dynamic_variant="sequence")
    data = _embedded_json(html, "plc4-data")
    view_svg = next(v["svg"] for v in data["views"] if v["id"] == "flow")
    assert 'class="plc4-seq-frame"' in view_svg
    assert "PARALLEL p" in view_svg
