"""Command line interface for pylikec4."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .errors import LikeC4Error
from .model import LikeC4Project


def _load_project(paths: list[str]) -> LikeC4Project:
    if not paths:
        raise LikeC4Error("provide at least one .c4/.likec4 file or directory")
    return LikeC4Project.from_files(paths)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pylikec4",
        description="Pure-Python LikeC4 compiler and diagram renderer. No Node.js needed.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    render = sub.add_parser("render", help="Render a view to a web component, SVG, canvas or HTML page")
    render.add_argument("paths", nargs="+", help="LikeC4 files or directories")
    render.add_argument("-v", "--view", default=None, help="View id (default: index)")
    render.add_argument(
        "-f",
        "--format",
        choices=("webcomponent", "svg", "canvas", "html"),
        default="webcomponent",
        help="Output format (default: webcomponent; html is a standalone page)",
    )
    render.add_argument(
        "-r",
        "--renderer",
        choices=("webcomponent", "svg", "canvas"),
        default=None,
        help="Backend for --format html (default: webcomponent)",
    )
    render.add_argument(
        "-s",
        "--scheme",
        choices=("auto", "light", "dark"),
        default="auto",
        help="Color scheme",
    )
    render.add_argument("-o", "--out", default=None, help="Output file (default: stdout)")

    views = sub.add_parser("views", help="List views")
    views.add_argument("paths", nargs="+", help="LikeC4 files or directories")

    validate = sub.add_parser("validate", help="Parse and validate the model")
    validate.add_argument("paths", nargs="+", help="LikeC4 files or directories")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        project = _load_project(args.paths)
        if args.command == "views":
            for view_id in project.view_ids:
                view = project.views[view_id]
                title = view.title or ""
                print(f"{view_id}\t{title}".rstrip())
            return 0
        if args.command == "validate":
            for view_id in project.view_ids:
                project.evaluate_view(view_id)
            print(
                f"OK: {len(project.elements)} elements, "
                f"{len(project.relationships)} relationships, "
                f"{len(project.views)} views"
            )
            return 0
        if args.command == "render":
            if args.format == "html":
                output = project.render_html(
                    args.view,
                    color_scheme=args.scheme,
                    standalone=True,
                    renderer=args.renderer or "webcomponent",
                )
            elif args.format == "svg":
                output = project.render_svg(args.view, color_scheme=args.scheme)
            elif args.format == "canvas":
                output = project.render_canvas(args.view, color_scheme=args.scheme)
            else:
                output = project.render_webcomponent(args.view, color_scheme=args.scheme)
            if args.out:
                Path(args.out).write_text(output, encoding="utf-8")
            else:
                print(output)
            return 0
        parser.print_help()
        return 2
    except LikeC4Error as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
