from __future__ import annotations

from pylikec4.blocks import LikeC4Parser, ViewOptions


def test_view_options_defaults():
    opts = ViewOptions(view_id="test-view")
    assert opts.view_id == "test-view"
    assert opts.browser == "true"
    assert opts.dynamic_variant == "diagram"
    assert opts.project is None
    assert opts.color_scheme == "auto"
    assert opts.renderer == "webcomponent"


def test_pattern_matches_basic_and_indented_blocks():
    markdown = "```likec4-view\nmy-view-id\n```"
    match = LikeC4Parser.PATTERN.search(markdown)
    assert match is not None
    assert match.group(1) == ""
    assert match.group(2) == ""
    assert match.group(3) == "my-view-id"

    indented = "- Item:\n    ```likec4-view browser=false\n    my-view\n    ```"
    match = LikeC4Parser.PATTERN.search(indented)
    assert match is not None
    assert match.group(1) == "    "
    assert "browser=false" in match.group(2)
    assert match.group(3).strip() == "my-view"


def test_pattern_ignores_other_and_malformed_blocks():
    assert LikeC4Parser.PATTERN.search('```python\nprint("hi")\n```') is None
    multi = "```likec4-view\nline1\nline2\n```"
    assert LikeC4Parser.PATTERN.search(multi) is None
    unclosed = "```likec4-view\nmy-view\n\n## More\n\n```python\ncode\n```"
    assert LikeC4Parser.PATTERN.search(unclosed) is None


def test_parse_options():
    opts = LikeC4Parser.parse_options(
        "browser=false dynamic-variant=sequence project=proj1 color-scheme=dark renderer=svg",
        "view",
    )
    assert opts.browser == "false"
    assert opts.dynamic_variant == "sequence"
    assert opts.project == "proj1"
    assert opts.color_scheme == "dark"
    assert opts.renderer == "svg"

    opts = LikeC4Parser.parse_options("browser=invalid color-scheme=neon renderer=nope", "v", default_color_scheme="light")
    assert opts.browser == "true"
    assert opts.color_scheme == "light"
    assert opts.renderer == "webcomponent"

    opts = LikeC4Parser.parse_options("color-scheme=auto renderer=canvas", "v", default_color_scheme="dark")
    assert opts.color_scheme == "auto"
    assert opts.renderer == "canvas"

    opts = LikeC4Parser.parse_options("", "v", default_renderer="svg")
    assert opts.renderer == "svg"


def test_is_valid_identifier():
    assert LikeC4Parser.is_valid_identifier("my-view_1") is True
    assert LikeC4Parser.is_valid_identifier("123bad") is False
    assert LikeC4Parser.is_valid_identifier('view" onclick="x') is False
    assert LikeC4Parser.is_valid_identifier("view<script>") is False
    assert LikeC4Parser.is_valid_identifier("") is False


def test_to_html_wraps_svg_and_escapes_attributes():
    opts = ViewOptions(view_id='a"b', project="proj", color_scheme="dark")
    html = LikeC4Parser.to_html(opts, "<svg></svg>")
    assert html.startswith('<figure class="pylikec4"')
    assert 'data-view-id="a&quot;b"' in html
    assert 'data-project="proj"' in html
    assert 'data-color-scheme="dark"' in html
    assert 'data-renderer="webcomponent"' in html
    assert "<svg></svg>" in html
