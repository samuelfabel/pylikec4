"""pylikec4: compile LikeC4 models and render diagrams with pure Python.

No Node.js and no LikeC4 CLI are needed.
"""

from __future__ import annotations

from .errors import LikeC4Error, ModelError, ParseError, ViewError
from .lint import (
    LintViolation,
    architecture_lint,
    check_architecture,
    lint,
    lint_model,
    lint_project,
    run_lint,
)
from .model import (
    Element,
    LikeC4Project,
    Relationship,
    Specification,
    collect_source_files,
    compile_parsed,
    compile_source,
)
from .parser import parse_source
from .canvas_render import render_resolved_canvas
from .render import (
    render_html_figure,
    render_html_page,
    render_resolved_view,
    render_view_svg,
)
from .webcomponent import render_resolved_webcomponent
from .views import ResolvedEdge, ResolvedView, evaluate_view

__version__ = "0.1.0"


def compile(source: str, name: str | None = None) -> LikeC4Project:
    """Compile a LikeC4 source string into a project."""
    return LikeC4Project.from_source(source, name)


def render_svg(
    source: str,
    view_id: str | None = None,
    *,
    color_scheme: str = "auto",
    dynamic_variant: str = "diagram",
) -> str:
    """Compile a LikeC4 source string and render one view to SVG."""
    return compile(source).render_svg(
        view_id,
        color_scheme=color_scheme,
        dynamic_variant=dynamic_variant,
    )


def render_webcomponent(
    source: str,
    view_id: str | None = None,
    *,
    color_scheme: str = "auto",
    browser: bool = True,
    dynamic_variant: str = "diagram",
) -> str:
    """Compile a LikeC4 source string and render one view as a web component."""
    return compile(source).render_webcomponent(
        view_id,
        color_scheme=color_scheme,
        browser=browser,
        dynamic_variant=dynamic_variant,
    )


def render_canvas(
    source: str,
    view_id: str | None = None,
    *,
    color_scheme: str = "auto",
    dynamic_variant: str = "diagram",
) -> str:
    """Compile a LikeC4 source string and render one view to HTML5 canvas."""
    return compile(source).render_canvas(
        view_id,
        color_scheme=color_scheme,
        dynamic_variant=dynamic_variant,
    )


__all__ = [
    "Element",
    "LikeC4Error",
    "LikeC4Project",
    "ModelError",
    "ParseError",
    "Relationship",
    "ResolvedEdge",
    "ResolvedView",
    "Specification",
    "ViewError",
    "LintViolation",
    "architecture_lint",
    "collect_source_files",
    "check_architecture",
    "lint",
    "lint_model",
    "lint_project",
    "run_lint",
    "compile",
    "compile_parsed",
    "compile_source",
    "evaluate_view",
    "parse_source",
    "render_canvas",
    "render_html_figure",
    "render_html_page",
    "render_resolved_canvas",
    "render_resolved_view",
    "render_resolved_webcomponent",
    "render_svg",
    "render_view_svg",
    "render_webcomponent",
]
