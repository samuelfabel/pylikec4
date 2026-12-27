"""Architecture lint rules for pylikec4 models.

The rules are intentionally small and dependency-free so they can run in CI:

* ``cycle``: a directed cycle in the relationship graph.
* ``orphan-element``: an element with no incident relationship (and no descendant
  with one).
* ``missing-description``: an element with no description.
* ``forbidden-connection``: a relationship matching a forbidden rule or a direct
  parent/child relationship.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


@dataclass
class LintViolation:
    rule: str
    message: str
    severity: str = "error"
    path: str | None = None
    file: str | None = None
    line: int | None = None
    element: str | None = None
    source: str | None = None
    target: str | None = None
    location: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        prefix = f"{self.path}: " if self.path else ""
        return f"{prefix}{self.rule}: {self.message}"


def _elements(project: Any) -> dict[str, Any]:
    return getattr(project, "elements", {}) or {}


def _relationships(project: Any) -> list[Any]:
    return list(getattr(project, "relationships", []) or [])


def _children_map(project: Any) -> dict[str, list[str]]:
    children: dict[str, list[str]] = {eid: [] for eid in _elements(project)}
    for eid, element in _elements(project).items():
        parent = getattr(element, "parent", None)
        if parent is not None and parent in children:
            children[parent].append(eid)
    return children


def _descendants(eid: str, children: dict[str, list[str]]) -> set[str]:
    out: set[str] = set()
    stack = list(children.get(eid, []))
    while stack:
        current = stack.pop()
        out.add(current)
        stack.extend(children.get(current, []))
    return out


def _is_descendant(child: str, ancestor: str, children: dict[str, list[str]]) -> bool:
    return child in _descendants(ancestor, children)


def _find_cycles(project: Any) -> list[LintViolation]:
    adjacency: dict[str, list[str]] = {eid: [] for eid in _elements(project)}
    for rel in _relationships(project):
        source = getattr(rel, "source", None)
        target = getattr(rel, "target", None)
        if source in adjacency and target in adjacency:
            adjacency[source].append(target)

    cycles: list[list[str]] = []
    seen_cycles: set[tuple[str, ...]] = set()

    def dfs(start: str, node: str, path: list[str], visited: set[str]) -> None:
        for nxt in adjacency.get(node, []):
            if nxt == start:
                key = tuple(path)
                if key not in seen_cycles:
                    seen_cycles.add(key)
                    cycles.append(list(path) + [start])
            elif nxt > start and nxt not in visited:
                visited.add(nxt)
                path.append(nxt)
                dfs(start, nxt, path, visited)
                path.pop()
                visited.remove(nxt)

    for start in sorted(adjacency):
        dfs(start, start, [start], {start})

    # Keep the list bounded for very dense graphs.
    if len(cycles) > 100:
        cycles = cycles[:100]

    violations: list[LintViolation] = []
    for cycle in cycles:
        violations.append(
            LintViolation(
                rule="cycle",
                message="cycle detected: " + " -> ".join(cycle),
                element=cycle[0],
                source=cycle[0],
                target=cycle[-2] if len(cycle) > 2 else cycle[0],
            )
        )
    return violations


def _find_orphans(project: Any) -> list[LintViolation]:
    children = _children_map(project)
    degree = {eid: 0 for eid in _elements(project)}
    for rel in _relationships(project):
        source = getattr(rel, "source", None)
        target = getattr(rel, "target", None)
        if source in degree:
            degree[source] += 1
        if target in degree:
            degree[target] += 1

    # An element is orphan only when neither it nor any descendant has a relation.
    connected_roots: set[str] = set()
    for eid in _elements(project):
        if degree[eid] > 0:
            # Mark every ancestor as connected too.
            current = eid
            while True:
                parent = getattr(_elements(project).get(current), "parent", None) if current in _elements(project) else None
                if parent is None:
                    break
                connected_roots.add(parent)
                current = parent

    violations: list[LintViolation] = []
    for eid, element in _elements(project).items():
        descendant_connected = any(
            degree.get(desc, 0) > 0 for desc in _descendants(eid, children)
        )
        if degree.get(eid, 0) == 0 and not descendant_connected and eid not in connected_roots:
            violations.append(
                LintViolation(
                    rule="orphan-element",
                    message=f"orphan element: {eid}",
                    element=eid,
                )
            )
    return violations


def _find_missing_descriptions(project: Any) -> list[LintViolation]:
    violations: list[LintViolation] = []
    for eid, element in _elements(project).items():
        description = getattr(element, "description", None)
        if not (isinstance(description, str) and description.strip()):
            violations.append(
                LintViolation(
                    rule="missing-description",
                    message=f"element without description: {eid}",
                    element=eid,
                )
            )
    return violations


def _normalize_forbidden(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return []
        # Allow a JSON array passed as one string.
        if value.startswith("["):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except json.JSONDecodeError:
                pass
        # Allow comma or newline separated patterns.
        patterns: list[str] = []
        for line in value.splitlines():
            for part in line.split(","):
                part = part.strip()
                if part:
                    patterns.append(part)
        return patterns
    if isinstance(value, (list, tuple, set)):
        patterns = []
        for item in value:
            patterns.extend(_normalize_forbidden(item))
        return patterns
    return [str(value).strip()]


def _match_side(pattern: str, element: Any, project: Any) -> bool:
    pattern = pattern.strip()
    if pattern in ("", "*", "any", "all"):
        return True
    if pattern.startswith("kind:"):
        return getattr(element, "kind", None) == pattern[len("kind:"):]
    if pattern.startswith("tag:"):
        wanted = pattern[len("tag:"):].lstrip("#")
        tags = set(getattr(element, "tags", ()) or ())
        kind = getattr(element, "kind", None)
        spec = getattr(project, "specification", None)
        kinds = getattr(spec, "element_kinds", {}) if spec is not None else {}
        kind_decl = kinds.get(kind) if kind is not None else None
        if kind_decl is not None:
            tags.update(getattr(kind_decl, "tags", ()) or ())
        return wanted in tags
    # Match by id or short name.
    eid = getattr(element, "id", None)
    name = getattr(element, "name", None)
    return pattern == eid or pattern == name


def _parse_forbidden_pattern(pattern: str) -> tuple[str, str] | None:
    text = pattern.strip()
    # Normalize common separators.
    for sep in ("->", "=>", "→", "to"):
        if sep in text and sep != "to":
            left, right = text.split(sep, 1)
            return left.strip(), right.strip()
    if " to " in text:
        left, right = text.split(" to ", 1)
        return left.strip(), right.strip()
    # Allow "source target" as a last resort.
    parts = text.split()
    if len(parts) == 2:
        return parts[0], parts[1]
    return None


def _find_forbidden(project: Any, patterns: Iterable[str], *, include_builtin: bool = True) -> list[LintViolation]:
    elements = _elements(project)
    children = _children_map(project)
    violations: list[LintViolation] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    # Built-in: direct parent/child relationships are forbidden by LikeC4.
    if include_builtin:
        for rel in _relationships(project):
            source = getattr(rel, "source", None)
            target = getattr(rel, "target", None)
            if source not in elements or target not in elements:
                continue
            src_el = elements[source]
            tgt_el = elements[target]
            if getattr(src_el, "parent", None) == target or getattr(tgt_el, "parent", None) == source:
                key = (source, target, "builtin")
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    violations.append(
                        LintViolation(
                            rule="forbidden-connection",
                            message=f"forbidden connection (parent/child): {source} -> {target}",
                            source=source,
                            target=target,
                        )
                    )

    parsed_patterns: list[tuple[str, str]] = []
    for pattern in patterns:
        parsed = _parse_forbidden_pattern(pattern)
        if parsed is not None:
            parsed_patterns.append(parsed)

    for rel in _relationships(project):
        source = getattr(rel, "source", None)
        target = getattr(rel, "target", None)
        if source not in elements or target not in elements:
            continue
        src_el = elements[source]
        tgt_el = elements[target]
        for left, right in parsed_patterns:
            if _match_side(left, src_el, project) and _match_side(right, tgt_el, project):
                key = (source, target, left + "->" + right)
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)
                violations.append(
                    LintViolation(
                        rule="forbidden-connection",
                        message=f"forbidden connection: {source} -> {target}",
                        source=source,
                        target=target,
                    )
                )
    return violations


def lint_project(
    project: Any,
    *,
    forbidden: Any = None,
    forbidden_rules: Any = None,
    forbidden_connections: Any = None,
    forbidden_links: Any = None,
    rules: Any = None,
    check_cycles: bool = True,
    check_orphans: bool = True,
    check_descriptions: bool = True,
    check_forbidden: bool = True,
    include_builtin_forbidden: bool = True,
    cycles: bool | None = None,
    orphans: bool | None = None,
    descriptions: bool | None = None,
    forbidden_enabled: bool | None = None,
    path: str | None = None,
    **kwargs: Any,
) -> list[LintViolation]:
    """Run the architecture lint rules against a compiled project."""

    # Collect forbidden patterns from all supported aliases.
    forbidden_patterns = []
    for value in (forbidden, forbidden_rules, forbidden_connections, forbidden_links, rules):
        forbidden_patterns.extend(_normalize_forbidden(value))

    # Rule toggles from kwargs (best effort).
    if cycles is not None:
        check_cycles = bool(cycles)
    if orphans is not None:
        check_orphans = bool(orphans)
    if descriptions is not None:
        check_descriptions = bool(descriptions)
    if forbidden_enabled is not None:
        check_forbidden = bool(forbidden_enabled)

    # Some callers pass toggles as kwargs like cycles=False.
    for name, attr in (
        ("cycles", "check_cycles"),
        ("orphans", "check_orphans"),
        ("descriptions", "check_descriptions"),
        ("forbidden", "check_forbidden"),
    ):
        if name in kwargs:
            value = kwargs.pop(name)
            if isinstance(value, bool):
                if attr == "check_cycles":
                    check_cycles = value
                elif attr == "check_orphans":
                    check_orphans = value
                elif attr == "check_descriptions":
                    check_descriptions = value
                else:
                    check_forbidden = value

    # kwargs may also carry additional forbidden patterns.
    for key, value in list(kwargs.items()):
        if "forbidden" in key or "rule" in key:
            forbidden_patterns.extend(_normalize_forbidden(value))

    violations: list[LintViolation] = []
    if check_cycles:
        violations.extend(_find_cycles(project))
    if check_orphans:
        violations.extend(_find_orphans(project))
    if check_descriptions:
        violations.extend(_find_missing_descriptions(project))
    if check_forbidden:
        violations.extend(
            _find_forbidden(
                project,
                forbidden_patterns,
                include_builtin=include_builtin_forbidden,
            )
        )

    if path is not None:
        for violation in violations:
            if violation.path is None:
                violation.path = path
            if violation.file is None:
                violation.file = path

    return violations


def lint(*args: Any, **kwargs: Any) -> list[LintViolation]:
    """Convenience wrapper.

    Accepts a ``LikeC4Project`` (or a source string / path) plus the same
    keyword arguments as :func:`lint_project`.
    """
    target = args[0] if args else kwargs.pop("project", None)
    if target is None:
        raise ValueError("lint() requires a project, source string or path")

    # Lazy imports to avoid circular dependencies.
    from .model import LikeC4Project

    if isinstance(target, LikeC4Project):
        project = target
    elif isinstance(target, str):
        path = Path(target)
        if path.is_file():
            project = LikeC4Project.from_files([path])
        elif path.is_dir():
            project = LikeC4Project.from_dir(path)
        else:
            # Treat as source text.
            project = LikeC4Project.from_source(target)
    else:
        project = LikeC4Project.from_files([target])

    remaining = dict(kwargs)
    # Remove a possible positional project already consumed.
    remaining.pop("project", None)
    return lint_project(project, **remaining)


# Backwards/alias friendly names.
lint_project_rules = lint_project
run_lint = lint_project
lint_model = lint
architecture_lint = lint_project
check_architecture = lint_project
