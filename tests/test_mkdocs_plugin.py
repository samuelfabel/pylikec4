from __future__ import annotations

import logging
from pathlib import Path
import pytest

pytest.importorskip("mkdocs")

from conftest import TUTORIAL_C4
from pylikec4.mkdocs_plugin import LikeC4Plugin


class _File:
    def __init__(self, src_path: str):
        self.src_path = src_path


class _Page:
    def __init__(self, src_path: str):
        self.file = _File(src_path)


def _setup(tmp_path: Path) -> LikeC4Plugin:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "likec4.config.json").write_text('{"name": "main"}', encoding="utf-8")
    (docs / "tutorial.c4").write_text(TUTORIAL_C4, encoding="utf-8")
    plugin = LikeC4Plugin()
    plugin.config = {"color_scheme": "auto"}
    plugin.on_config({"docs_dir": str(docs)})
    return plugin


def test_plugin_renders_view_block_as_webcomponent_by_default(tmp_path):
    plugin = _setup(tmp_path)
    page = _Page("index.md")
    markdown = "# Docs\n\n```likec4-view\nindex\n```\n"
    result = plugin.on_page_markdown(markdown, page)
    assert '<figure class="pylikec4"' in result
    assert 'data-renderer="webcomponent"' in result
    assert "<pylikec4-view" in result
    assert "customElements.define('pylikec4-view'" in result
    assert "Our SaaS" in result
    assert "```likec4-view" not in result


def test_plugin_svg_and_canvas_renderer_options(tmp_path):
    plugin = _setup(tmp_path)
    page = _Page("index.md")
    svg_result = plugin.on_page_markdown(
        "```likec4-view renderer=svg\nindex\n```", page
    )
    assert 'data-renderer="svg"' in svg_result
    assert "<svg" in svg_result
    assert "Our SaaS" in svg_result

    canvas_result = plugin.on_page_markdown(
        "```likec4-view renderer=canvas\nindex\n```", page
    )
    assert 'data-renderer="canvas"' in canvas_result
    assert "<canvas" in canvas_result
    assert "clip-path:" in canvas_result


def test_plugin_renderer_config_default(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "model.c4").write_text(
        "specification { element system } model { s = system 'Config System' } views { view index { include * } }",
        encoding="utf-8",
    )
    plugin = LikeC4Plugin()
    plugin.config = {"color_scheme": "auto", "renderer": "svg"}
    plugin.on_config({"docs_dir": str(docs)})
    result = plugin.on_page_markdown("```likec4-view\nindex\n```", _Page("index.md"))
    assert 'data-renderer="svg"' in result
    assert "<svg" in result
    assert "Config System" in result


def test_plugin_passes_options_and_project_discovery(tmp_path):
    plugin = _setup(tmp_path)
    markdown = "```likec4-view project=main color-scheme=dark\nsaas\n```"
    result = plugin.on_page_markdown(markdown, _Page("sub/page.md"))
    assert 'data-color-scheme="dark"' in result
    assert 'data-project="main"' in result
    assert "#0b1220" in result
    assert "Frontend" in result


def test_plugin_nearest_project_for_pages_in_subfolder(tmp_path):
    docs = tmp_path / "docs"
    sub = docs / "team"
    sub.mkdir(parents=True)
    (sub / "likec4.config.json").write_text('{"name": "team"}', encoding="utf-8")
    (sub / "model.c4").write_text(
        "specification { element system } model { sys = system 'Team System' } views { view index { include * } }",
        encoding="utf-8",
    )
    plugin = LikeC4Plugin()
    plugin.config = {"color_scheme": "auto"}
    plugin.on_config({"docs_dir": str(docs)})
    result = plugin.on_page_markdown("```likec4-view\nindex\n```", _Page("team/guide.md"))
    assert "Team System" in result
    assert 'data-project="team"' in result


def test_plugin_keeps_block_on_error(tmp_path, caplog):
    plugin = _setup(tmp_path)
    markdown = "```likec4-view\nmissing-view\n```"
    with caplog.at_level(logging.WARNING, logger="mkdocs.plugins.pylikec4"):
        result = plugin.on_page_markdown(markdown, _Page("index.md"))
    assert result == markdown
    assert "could not render view 'missing-view'" in caplog.text


def test_plugin_handles_invalid_project_and_invalid_view_id(tmp_path):
    plugin = _setup(tmp_path)
    assert plugin.on_page_markdown("```likec4-view project=nope\nindex\n```", _Page("index.md")) == "```likec4-view project=nope\nindex\n```"
    bad = '```likec4-view\nbad"view\n```'
    assert plugin.on_page_markdown(bad, _Page("index.md")) == bad


def test_plugin_reads_json5_like_config_and_clears_cache(tmp_path):
    docs = tmp_path / "docs"
    other = docs / "other"
    other.mkdir(parents=True)
    (other / "likec4.config.json").write_text(
        '{\n  // comment\n  "name": "other",\n}\n', encoding="utf-8"
    )
    (other / "m.c4").write_text(
        "specification { element system } model { s = system 'Other System' } views { view index { include * } }",
        encoding="utf-8",
    )
    plugin = LikeC4Plugin()
    plugin.config = {"color_scheme": "auto"}
    plugin.on_config({"docs_dir": str(docs)})
    assert plugin.project_map["other"] == "other"
    result = plugin.on_page_markdown("```likec4-view project=other\nindex\n```", _Page("other/a.md"))
    assert "Other System" in result
    plugin.on_post_build({})
    assert plugin._cache == {}


def test_plugin_renders_dynamic_view_as_sequence(tmp_path, caplog):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "model.c4").write_text(
        """
        specification { element actor element component }
        model {
          user = actor 'User'
          api = component 'API'
          user -> api 'calls'
        }
        views {
          dynamic view flow { variant sequence user -> api 'calls' }
        }
        """,
        encoding="utf-8",
    )
    plugin = LikeC4Plugin()
    plugin.config = {"color_scheme": "auto"}
    plugin.on_config({"docs_dir": str(docs)})
    with caplog.at_level(logging.WARNING, logger="mkdocs.plugins.pylikec4"):
        result = plugin.on_page_markdown(
            "```likec4-view\nflow\n```",
            _Page("index.md"),
        )
    assert "<pylikec4-view" in result
    assert "plc4-seq-step" in result
    assert "1. calls" in result
    assert "not supported" not in caplog.text


def test_plugin_default_root_project_without_config(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "model.c4").write_text(
        "specification { element system } model { s = system 'Root System' } views { view index { include * } }",
        encoding="utf-8",
    )
    plugin = LikeC4Plugin()
    plugin.config = {}
    plugin.on_config({"docs_dir": str(docs)})
    result = plugin.on_page_markdown("```likec4-view\nindex\n```", _Page("index.md"))
    assert "Root System" in result
    # Default scheme falls back to auto
    assert "@media (prefers-color-scheme: dark)" in result
    plugin.on_post_build({})
    assert plugin._cache == {}
