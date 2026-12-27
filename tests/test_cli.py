from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "tutorial" / "tutorial.c4"


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pylikec4", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_views():
    result = run_cli("views", str(EXAMPLE))
    assert result.returncode == 0, result.stderr
    lines = result.stdout.strip().splitlines()
    assert lines[0].startswith("index")
    assert any(line.startswith("saas") for line in lines)


def test_cli_validate():
    result = run_cli("validate", str(EXAMPLE))
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("OK: 4 elements, 3 relationships, 2 views")


def test_cli_render_webcomponent_svg_canvas_and_html(tmp_path):
    default_out = tmp_path / "index.html"
    result = run_cli("render", str(EXAMPLE), "-o", str(default_out))
    assert result.returncode == 0, result.stderr
    default_html = default_out.read_text(encoding="utf-8")
    assert default_html.lstrip().startswith("<pylikec4-view")
    assert "customElements.define('pylikec4-view'" in default_html

    svg_out = tmp_path / "index.svg"
    result = run_cli("render", str(EXAMPLE), "--format", "svg", "-o", str(svg_out))
    assert result.returncode == 0, result.stderr
    assert svg_out.read_text(encoding="utf-8").lstrip().startswith("<svg")

    canvas_out = tmp_path / "index-canvas.html"
    result = run_cli("render", str(EXAMPLE), "--format", "canvas", "-o", str(canvas_out))
    assert result.returncode == 0, result.stderr
    canvas_html = canvas_out.read_text(encoding="utf-8")
    assert canvas_html.lstrip().startswith('<div class="pylikec4-canvas"')
    assert "clip-path:" in canvas_html

    html_out = tmp_path / "saas.html"
    result = run_cli(
        "render",
        str(EXAMPLE),
        "--view",
        "saas",
        "--format",
        "html",
        "--scheme",
        "light",
        "-o",
        str(html_out),
    )
    assert result.returncode == 0, result.stderr
    html = html_out.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert "<pylikec4-view" in html
    assert "Frontend" in html

    svg_page = tmp_path / "saas-svg.html"
    result = run_cli(
        "render", str(EXAMPLE), "--view", "saas", "--format", "html", "--renderer", "svg",
        "-o", str(svg_page),
    )
    assert result.returncode == 0, result.stderr
    svg_page_html = svg_page.read_text(encoding="utf-8")
    assert svg_page_html.startswith("<!DOCTYPE html>") and "<svg" in svg_page_html

    stdout = run_cli("render", str(EXAMPLE), "--view", "index", "--format", "svg")
    assert stdout.returncode == 0
    assert "<svg" in stdout.stdout


def test_cli_renders_dynamic_view_sequence(tmp_path):
    model = tmp_path / "dynamic.c4"
    model.write_text(
        """
        specification { element actor element component }
        model {
          user = actor 'User'
          api = component 'API'
          user -> api 'calls'
        }
        views {
          dynamic view flow { user -> api }
        }
        """,
        encoding="utf-8",
    )
    result = run_cli(
        "render", str(model), "--view", "flow", "--format", "svg",
        "--dynamic-variant", "sequence",
    )
    assert result.returncode == 0, result.stderr
    assert 'data-variant="sequence"' in result.stdout
    assert "plc4-seq-step" in result.stdout
    assert "1. calls" in result.stdout


def test_cli_errors_return_nonzero(tmp_path):
    result = run_cli("render", str(EXAMPLE), "--view", "missing")
    assert result.returncode == 1
    assert "unknown view 'missing'" in result.stderr

    bad = tmp_path / "bad.c4"
    bad.write_text("garbage {", encoding="utf-8")
    result = run_cli("validate", str(bad))
    assert result.returncode == 1
    assert "error:" in result.stderr
