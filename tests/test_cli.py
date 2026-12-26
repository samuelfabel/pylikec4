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


def test_cli_render_svg_and_html(tmp_path):
    svg_out = tmp_path / "index.svg"
    result = run_cli("render", str(EXAMPLE), "-o", str(svg_out))
    assert result.returncode == 0, result.stderr
    assert svg_out.read_text(encoding="utf-8").lstrip().startswith("<svg")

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
    assert "Frontend" in html

    stdout = run_cli("render", str(EXAMPLE), "--view", "index")
    assert stdout.returncode == 0
    assert "<svg" in stdout.stdout


def test_cli_errors_return_nonzero(tmp_path):
    result = run_cli("render", str(EXAMPLE), "--view", "missing")
    assert result.returncode == 1
    assert "unknown view 'missing'" in result.stderr

    bad = tmp_path / "bad.c4"
    bad.write_text("garbage {", encoding="utf-8")
    result = run_cli("validate", str(bad))
    assert result.returncode == 1
    assert "error:" in result.stderr
