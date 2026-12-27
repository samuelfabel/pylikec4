"""Command line interface for pylikec4."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .errors import LikeC4Error
from .model import LikeC4Project


def _load_project(paths: list[str]) -> LikeC4Project:
    if not paths:
        raise LikeC4Error("provide at least one .c4/.likec4 file or directory")
    return LikeC4Project.from_files(paths)


def _load_lint_config(path: str | None, project_paths: list[str]) -> tuple[list[str], dict[str, bool]]:
    patterns: list[str] = []
    toggles: dict[str, bool] = {}
    candidates: list[Path] = []
    if path:
        candidates.append(Path(path))
    else:
        # Auto-discover a small set of conventional config files.
        for raw in project_paths:
            base = Path(raw)
            root = base if base.is_dir() else base.parent
            for name in (".pylikec4-lint.json", "pylikec4.lint.json", "pylikec4-lint.json", "lint.json"):
                candidates.append(root / name)
        candidates.append(Path.cwd() / ".pylikec4-lint.json")
        candidates.append(Path.cwd() / "pylikec4.lint.json")

    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if not candidate.is_file():
            continue
        try:
            text = candidate.read_text(encoding="utf-8")
        except OSError:
            continue
        text = text.strip()
        if not text:
            continue
        # Try JSON first.
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Fall back to one pattern per non-empty line.
            for line in text.splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    patterns.append(line)
            continue
        if isinstance(data, list):
            patterns.extend(str(item).strip() for item in data if str(item).strip())
            continue
        if isinstance(data, dict):
            for key in (
                "forbidden",
                "forbidden_connections",
                "forbidden_links",
                "forbidden_rules",
                "rules",
                "patterns",
            ):
                value = data.get(key)
                if isinstance(value, list):
                    patterns.extend(str(item).strip() for item in value if str(item).strip())
                elif isinstance(value, str) and value.strip():
                    patterns.append(value.strip())
            for key, target in (
                ("cycles", "cycles"),
                ("orphans", "orphans"),
                ("descriptions", "descriptions"),
                ("forbidden", "forbidden"),
            ):
                if key in data and isinstance(data[key], bool):
                    toggles[target] = data[key]
            # Nested "rules" object with booleans.
            nested = data.get("rules")
            if isinstance(nested, dict):
                for key, target in (
                    ("cycles", "cycles"),
                    ("orphans", "orphans"),
                    ("descriptions", "descriptions"),
                    ("forbidden", "forbidden"),
                ):
                    if key in nested and isinstance(nested[key], bool):
                        toggles[target] = nested[key]
    return patterns, toggles


def _run_lint(args, project: LikeC4Project) -> int:
    import json as _json

    from .lint import lint_project

    config_patterns, toggles = _load_lint_config(args.config, args.paths)
    forbidden_patterns = list(args.forbidden or []) + config_patterns

    check_cycles = not bool(args.no_cycles)
    check_orphans = not bool(args.no_orphans)
    check_descriptions = not bool(args.no_descriptions)
    check_forbidden = not bool(args.no_forbidden)
    if "cycles" in toggles:
        check_cycles = toggles["cycles"]
    if "orphans" in toggles:
        check_orphans = toggles["orphans"]
    if "descriptions" in toggles:
        check_descriptions = toggles["descriptions"]
    if "forbidden" in toggles:
        check_forbidden = toggles["forbidden"]

    violations = lint_project(
        project,
        forbidden=forbidden_patterns,
        check_cycles=check_cycles,
        check_orphans=check_orphans,
        check_descriptions=check_descriptions,
        check_forbidden=check_forbidden,
        include_builtin_forbidden=bool(args.include_builtin_forbidden),
        path=", ".join(args.paths),
    )

    if args.format == "json":
        payload = {
            "ok": len(violations) == 0,
            "violations": [
                {
                    "rule": v.rule,
                    "message": v.message,
                    "severity": v.severity,
                    "path": v.path,
                    "element": v.element,
                    "source": v.source,
                    "target": v.target,
                }
                for v in violations
            ],
        }
        print(_json.dumps(payload, indent=2))
    else:
        if not violations:
            print(f"OK: no lint violations ({len(project.elements)} elements)")
        else:
            for violation in violations:
                line = f"error: {violation}"
                print(line)
                print(line, file=sys.stderr)
            print(
                f"Found {len(violations)} lint violation(s)", file=sys.stderr
            )
    return 0 if not violations else 1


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
        "--dynamic-variant",
        choices=("diagram", "sequence"),
        default="diagram",
        help="How to render dynamic views (default: diagram)",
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

    lint = sub.add_parser("lint", help="Lint architecture rules (cycles, orphans, missing descriptions, forbidden connections)")
    lint.add_argument("paths", nargs="+", help="LikeC4 files or directories")
    lint.add_argument(
        "--forbid",
        "--forbidden",
        "--forbidden-rule",
        "--forbidden-connection",
        "--forbidden-link",
        "--rule",
        dest="forbidden",
        action="append",
        default=[],
        help="Forbidden connection pattern, e.g. 'a -> b' or 'kind:component -> kind:database'",
    )
    lint.add_argument(
        "--config",
        "--rules",
        "--rules-file",
        "--lint-config",
        dest="config",
        default=None,
        help="JSON file with forbidden patterns and rule toggles",
    )
    lint.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text)",
    )
    lint.add_argument("--no-cycles", dest="no_cycles", action="store_true", help="Disable cycle checks")
    lint.add_argument("--no-orphans", dest="no_orphans", action="store_true", help="Disable orphan checks")
    lint.add_argument("--no-descriptions", dest="no_descriptions", action="store_true", help="Disable missing description checks")
    lint.add_argument("--no-forbidden", dest="no_forbidden", action="store_true", help="Disable forbidden connection checks")
    lint.add_argument("--include-builtin-forbidden", dest="include_builtin_forbidden", action="store_true", default=True, help="Include built-in forbidden rules (default: true)")
    lint.add_argument("--no-builtin-forbidden", dest="include_builtin_forbidden", action="store_false", help="Disable built-in forbidden rules")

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
        if args.command == "lint":
            return _run_lint(args, project)
        if args.command == "render":
            if args.format == "html":
                output = project.render_html(
                    args.view,
                    color_scheme=args.scheme,
                    standalone=True,
                    renderer=args.renderer or "webcomponent",
                    dynamic_variant=args.dynamic_variant,
                )
            elif args.format == "svg":
                output = project.render_svg(
                    args.view,
                    color_scheme=args.scheme,
                    dynamic_variant=args.dynamic_variant,
                )
            elif args.format == "canvas":
                output = project.render_canvas(
                    args.view,
                    color_scheme=args.scheme,
                    dynamic_variant=args.dynamic_variant,
                )
            else:
                output = project.render_webcomponent(
                    args.view,
                    color_scheme=args.scheme,
                    dynamic_variant=args.dynamic_variant,
                )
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
