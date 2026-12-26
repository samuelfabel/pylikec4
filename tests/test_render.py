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
