"""MkDocs plugin that renders LikeC4 views as web components, SVG or canvas, without Node.js."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

try:  # mkdocs is optional; the core library works without it.
    from mkdocs.config import config_options
    from mkdocs.plugins import BasePlugin

    _MKDOCS_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only without mkdocs
    _MKDOCS_AVAILABLE = False
    BasePlugin = object  # type: ignore[assignment,misc]
    config_options = None  # type: ignore[assignment]

from .blocks import LikeC4Parser
from .errors import LikeC4Error
from .model import LikeC4Project, collect_source_files

log = logging.getLogger("mkdocs.plugins.pylikec4")

_COMMENTS_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _load_config_json(path: Path) -> dict:
    """Read a likec4.config.json file (plain JSON or JSON5-like with comments)."""
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        cleaned = _TRAILING_COMMA_RE.sub(r"\1", _COMMENTS_RE.sub("", text))
        data = json.loads(cleaned)
    return data if isinstance(data, dict) else {}


class _LikeC4PluginBase:
    def __init__(self) -> None:
        super().__init__()
        self.docs_dir: Path | None = None
        self.project_map: dict[str | None, str] = {}
        self._cache: dict[str, tuple[tuple, LikeC4Project]] = {}

    # -- config -------------------------------------------------------------

    def on_config(self, config):
        self.docs_dir = Path(config["docs_dir"])
        self._cache = {}
        self._discover_projects()
        return config

    def _discover_projects(self) -> None:
        self.project_map = {}
        if self.docs_dir is None or not self.docs_dir.exists():
            log.warning("pylikec4: docs_dir does not exist: %s", self.docs_dir)
            self.project_map[None] = "."
            return
        for config_file in sorted(self.docs_dir.rglob("likec4.config.json")):
            try:
                data = _load_config_json(config_file)
            except Exception as exc:
                log.warning("pylikec4: failed to read %s: %s", config_file, exc)
                continue
            name = data.get("name")
            if not name:
                continue
            rel = config_file.parent.relative_to(self.docs_dir).as_posix()
            self.project_map[name] = "." if rel == "." else rel
            log.info("pylikec4: discovered project '%s' at %s", name, rel)
        if not self.project_map:
            self.project_map[None] = "."
            log.info("pylikec4: no projects discovered, using default root project")

    def _find_nearest_project(self, page_path: Path) -> str | None:
        if self.docs_dir is None:
            return None
        try:
            rel = page_path.parent.resolve().relative_to(self.docs_dir.resolve())
        except ValueError:
            return None
        current = rel
        while True:
            current_s = "." if str(current) == "." else current.as_posix()
            for name, project_dir in self.project_map.items():
                if project_dir == current_s:
                    return name
            if current_s == ".":
                break
            current = current.parent
        return None

    def _project_dir(self, project_name: str | None) -> Path:
        base = self.docs_dir if self.docs_dir is not None else Path(".")
        if project_name is None:
            rel = self.project_map.get(None, ".")
        else:
            rel = self.project_map.get(project_name)
            if rel is None:
                raise LikeC4Error(f"unknown LikeC4 project '{project_name}'")
        return base / rel

    def _compile(self, project_dir: Path) -> LikeC4Project:
        files = collect_source_files(project_dir)
        if not files:
            raise LikeC4Error(f"no .c4 or .likec4 files found in {project_dir}")
        signature = tuple(
            (str(file), file.stat().st_mtime_ns, file.stat().st_size) for file in files
        )
        cached = self._cache.get(str(project_dir))
        if cached is not None and cached[0] == signature:
            return cached[1]
        project = LikeC4Project.from_files(files)
        self._cache[str(project_dir)] = (signature, project)
        return project

    # -- hooks --------------------------------------------------------------

    def on_page_markdown(self, markdown: str, page, **kwargs) -> str:
        if self.docs_dir is None:
            self.docs_dir = Path(getattr(page.file, "abs_src_path", ".")).parent
        page_path = self.docs_dir / page.file.src_path
        config = getattr(self, "config", None) or {}
        default_scheme = config.get("color_scheme", "auto")
        default_renderer = config.get("renderer", "webcomponent")

        def replacer(match: re.Match) -> str:
            indent, options_text, view_id = (
                match.group(1),
                match.group(2),
                match.group(3),
            )
            opts = LikeC4Parser.parse_options(
                options_text.strip(),
                view_id.strip(),
                default_color_scheme=default_scheme,
                default_renderer=default_renderer,
            )
            if opts.project is None:
                opts.project = self._find_nearest_project(page_path)
            try:
                if not LikeC4Parser.is_valid_identifier(opts.view_id):
                    raise LikeC4Error(f"invalid view id '{opts.view_id}'")
                project = self._compile(self._project_dir(opts.project))
                if opts.renderer == "svg":
                    body = project.render_svg(
                        opts.view_id,
                        color_scheme=opts.color_scheme,
                        dynamic_variant=opts.dynamic_variant,
                    )
                elif opts.renderer == "canvas":
                    body = project.render_canvas(
                        opts.view_id,
                        color_scheme=opts.color_scheme,
                        dynamic_variant=opts.dynamic_variant,
                    )
                else:
                    body = project.render_webcomponent(
                        opts.view_id,
                        color_scheme=opts.color_scheme,
                        browser=opts.browser == "true",
                        dynamic_variant=opts.dynamic_variant,
                    )
                return indent + LikeC4Parser.to_html(opts, body)
            except Exception as exc:  # keep the source block and keep building
                log.warning(
                    "pylikec4: could not render view '%s': %s", opts.view_id, exc
                )
                return match.group(0)

        return LikeC4Parser.PATTERN.sub(replacer, markdown)

    def on_post_build(self, config) -> None:
        self._cache = {}


if _MKDOCS_AVAILABLE:

    class LikeC4Plugin(_LikeC4PluginBase, BasePlugin):  # type: ignore[misc]
        """MkDocs plugin for embedding LikeC4 architecture diagrams."""

        config_scheme = (
            (
                "color_scheme",
                config_options.Choice(["auto", "light", "dark"], default="auto"),
            ),
            (
                "renderer",
                config_options.Choice(
                    ["webcomponent", "svg", "canvas"], default="webcomponent"
                ),
            ),
        )

else:  # pragma: no cover

    class LikeC4Plugin(_LikeC4PluginBase, BasePlugin):  # type: ignore[no-redef]
        """Placeholder used when MkDocs is not installed."""

        config_scheme: tuple = ()

        def __init__(self) -> None:
            raise ImportError(
                "mkdocs is required to use pylikec4 as an MkDocs plugin. "
                "Install it with: pip install 'pylikec4[mkdocs]'"
            )
