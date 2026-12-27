"""Markdown code block parsing for `likec4-view` blocks (mkdocs-likec4 compatible)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from html import escape

log = logging.getLogger("pylikec4")

IDENTIFIER_PATTERN = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]*$")


@dataclass
class ViewOptions:
    """Options parsed from a likec4-view code block."""

    view_id: str
    browser: str = "true"
    dynamic_variant: str = "diagram"
    project: str | None = None
    color_scheme: str = "auto"
    renderer: str = "webcomponent"


class LikeC4Parser:
    """Parser for likec4-view markdown code blocks."""

    PATTERN = re.compile(
        r"([ \t]*)```likec4-view([^\r\n]*)\r?\n([^\r\n]+)\r?\n\1```",
    )
    OPT_BROWSER = re.compile(r"\bbrowser=(true|false)\b")
    OPT_VARIANT = re.compile(r"\bdynamic-variant=(diagram|sequence)\b")
    OPT_PROJECT = re.compile(r"\bproject=([^\s]+)\b")
    OPT_COLOR_SCHEME = re.compile(r"\bcolor-scheme=(auto|light|dark)\b")
    OPT_RENDERER = re.compile(r"\brenderer=(webcomponent|svg|canvas)\b")

    @classmethod
    def is_valid_identifier(cls, value: str) -> bool:
        """Return True when the identifier is safe to use in HTML attributes."""
        return bool(IDENTIFIER_PATTERN.match(value or ""))

    @classmethod
    def parse_options(
        cls,
        options_text: str,
        view_id: str,
        default_color_scheme: str = "auto",
        default_renderer: str = "webcomponent",
    ) -> ViewOptions:
        """Parse options from the opening fence line of a likec4-view code block."""
        opts = ViewOptions(
            view_id=view_id,
            color_scheme=default_color_scheme,
            renderer=default_renderer,
        )
        if m := cls.OPT_BROWSER.search(options_text):
            opts.browser = m.group(1)
        if m := cls.OPT_VARIANT.search(options_text):
            opts.dynamic_variant = m.group(1)
        if m := cls.OPT_PROJECT.search(options_text):
            opts.project = m.group(1)
        if m := cls.OPT_COLOR_SCHEME.search(options_text):
            opts.color_scheme = m.group(1)
        if m := cls.OPT_RENDERER.search(options_text):
            opts.renderer = m.group(1)
        return opts

    @classmethod
    def to_html(cls, opts: ViewOptions, view_id: str, project, *, color_scheme: str = "auto", renderer: str = "webcomponent", dynamic_variant: str = "diagram") -> str:
        """Render a likec4-view block to HTML using the given project."""
        # This helper is used by mkdocs integration.
        return ""

    @classmethod
    def to_html(cls, opts: ViewOptions, svg: str) -> str:
        """Wrap a rendered SVG in a figure element."""
        if not cls.is_valid_identifier(opts.view_id):
            log.warning(
                "pylikec4: Invalid view ID '%s': contains unsafe characters",
                opts.view_id,
            )
        attrs = [
            f'class="pylikec4"',
            f'role="group"',
            f'aria-label="{escape(opts.view_id, quote=True)}"',
            f'data-view-id="{escape(opts.view_id, quote=True)}"',
            f'data-color-scheme="{escape(opts.color_scheme, quote=True)}"',
            f'data-renderer="{escape(opts.renderer, quote=True)}"',
        ]
        if opts.project and cls.is_valid_identifier(opts.project):
            attrs.append(f'data-project="{escape(opts.project, quote=True)}"')
        return (
            f'<figure {" ".join(attrs)} style="margin:1rem 0;max-width:100%">\n'
            f"{svg}\n"
            "</figure>"
        )
