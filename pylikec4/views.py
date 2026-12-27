"""Evaluate LikeC4 views (include/exclude predicates and styles) against a model."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import ViewError
from .model import Element, LikeC4Project, Relationship, _descendants, _resolve_ref, _scope_chain
from .parser import Condition, Predicate, Selector, StyleRule, ViewDecl


@dataclass
class ResolvedEdge:
    source: str
    target: str
    title: str | None = None
    style: dict[str, Any] = field(default_factory=dict)
    bidirectional: bool = False


@dataclass
class ResolvedStep:
    source: str
    target: str
    title: str | None = None
    style: dict[str, Any] = field(default_factory=dict)
    navigate_to: str | None = None


@dataclass
class ResolvedFrame:
    """A flow-control frame with the 1-based step range it covers."""

    type: str
    title: str | None
    first: int
    last: int
    depth: int = 0
    children: list["ResolvedFrame"] = field(default_factory=list)


@dataclass
class ResolvedView:
    id: str
    title: str
    description: str | None
    scope: str | None
    elements: list[str]
    edges: list[ResolvedEdge]
    styles: dict[str, dict[str, Any]]
    kind: str = "element"
    variant: str | None = None
    steps: list[ResolvedStep] = field(default_factory=list)
    frames: list[ResolvedFrame] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------


def _effective_tags(project: LikeC4Project, element: Element) -> set[str]:
    tags = set(element.tags)
    kind_decl = project.specification.element_kinds.get(element.kind)
    if kind_decl:
        tags.update(kind_decl.tags)
    return tags


def _condition_matches(cond: Condition, kind: str, tags: set[str]) -> bool:
    if cond.bool_op == "and":
        return all(_condition_matches(c, kind, tags) for c in cond.children)
    if cond.bool_op == "or":
        return any(_condition_matches(c, kind, tags) for c in cond.children)
    if cond.bool_op == "not":
        return not _condition_matches(cond.children[0], kind, tags)
    if cond.prop == "always":
        return True
    if cond.prop == "kind":
        if cond.op == "=":
            return kind == cond.value
        return kind != cond.value
    if cond.prop == "tag":
        want = cond.value.lstrip("#")
        if cond.op == "=":
            return want in tags
        return want not in tags
    return True


# ---------------------------------------------------------------------------
# Selector matching
# ---------------------------------------------------------------------------


def _all_descendants_inclusive(eid: str, project: LikeC4Project) -> list[str]:
    return [eid, *_descendants(eid, project.elements)]


def _match_selector(
    selector: Selector,
    project: LikeC4Project,
    scope: str | None,
    view_all: list[str],
    *,
    for_style: bool = False,
    visible: list[str] | None = None,
) -> list[str]:
    elements = project.elements
    if selector.kind == "filter":
        out: list[str] = []
        for eid, element in elements.items():
            if selector.prop == "kind":
                matched = element.kind == selector.value
            elif selector.prop == "tag":
                matched = selector.value.lstrip("#") in _effective_tags(project, element)
            else:
                matched = False
            if selector.op == "!=":
                matched = not matched
            if matched:
                out.append(eid)
        if for_style and visible is not None:
            allowed = set(visible)
            return [eid for eid in out if eid in allowed]
        return out

    parts = selector.parts
    if parts == ("*",):
        if for_style and visible is not None:
            return list(visible)
        if scope is not None:
            return _all_descendants_inclusive(scope, project)
        return [eid for eid, e in elements.items() if e.parent is None]
    if parts == ("**",):
        if for_style and visible is not None:
            return list(visible)
        return list(elements)

    chain = _scope_chain(scope, elements) if scope is not None else [None]
    if parts[-1] in ("*", "**", "_"):
        prefix_parts = parts[:-1]
        if not prefix_parts:
            return []
        prefix = ".".join(prefix_parts)
        try:
            target = _resolve_ref(prefix, chain, elements)
        except Exception:
            return []
        wildcard = parts[-1]
        if wildcard == "*":
            matched = list(elements[target].children)
        elif wildcard == "**":
            matched = _descendants(target, elements)
        else:  # "_": the element and its children
            matched = [target, *elements[target].children]
        if for_style and visible is not None:
            allowed = set(visible)
            return [eid for eid in matched if eid in allowed]
        return matched

    ref = ".".join(parts)
    try:
        return [_resolve_ref(ref, chain, elements)]
    except Exception:
        return []


def _elem_matches_set(eid: str, matched: list[str], project: LikeC4Project) -> bool:
    if eid in matched:
        return True
    # Match descendants of a selected container too (used for relations).
    parent = project.elements[eid].parent
    while parent is not None:
        if parent in matched:
            return True
        parent = project.elements[parent].parent
    return False


# ---------------------------------------------------------------------------
# View evaluation
# ---------------------------------------------------------------------------


def _collect_extended(project: LikeC4Project, view: ViewDecl) -> tuple[ViewDecl, list[ViewDecl]]:
    chain: list[ViewDecl] = []
    seen: set[str] = set()
    current: ViewDecl | None = view
    while current is not None:
        if current.id in seen:
            raise ViewError(f"circular view inheritance at '{current.id}'")
        seen.add(current.id)
        chain.append(current)
        if current.extends is None:
            break
        parent_view = project.views.get(current.extends)
        if parent_view is None:
            raise ViewError(f"view '{current.id}' extends unknown view '{current.extends}'")
        current = parent_view
    chain.reverse()  # base first, most derived last
    return chain[-1], chain


def _evaluate_dynamic_view(project: LikeC4Project, view: ViewDecl) -> ResolvedView:
    """Evaluate a dynamic view into ordered steps and the actors that take part."""
    elements = project.elements
    _final_view, chain = _collect_extended(project, view)

    scope_ref: str | None = None
    for v in reversed(chain):
        if v.scope is not None:
            scope_ref = v.scope
            break
    scope: str | None = None
    if scope_ref is not None:
        try:
            scope = _resolve_ref(scope_ref, [None], elements)
        except Exception as exc:
            raise ViewError(
                f"view '{view.id}': cannot resolve scope '{scope_ref}': {exc}"
            ) from exc

    view_title = next(
        (v.title for v in reversed(chain) if v.title is not None), None
    )
    description = next(
        (v.description for v in reversed(chain) if v.description is not None), None
    )
    variant = next(
        (v.variant for v in reversed(chain) if v.variant is not None), None
    )

    visible: list[str] = []
    overrides: dict[str, dict[str, Any]] = {}

    def add_visible(eid: str) -> None:
        if eid not in visible:
            visible.append(eid)

    def remove_visible(eid: str) -> None:
        for item in [v for v in visible if v == eid or v.startswith(eid + ".")]:
            visible.remove(item)
            overrides.pop(item, None)

    # include predicates add context elements and set their order; steps follow.
    for v in chain:
        for pred in v.predicates:
            if pred.is_relation or pred.element is None:
                continue
            matched = _match_selector(pred.element, project, scope, visible)
            if pred.condition is not None:
                matched = [
                    eid
                    for eid in matched
                    if _condition_matches(
                        pred.condition,
                        elements[eid].kind,
                        _effective_tags(project, elements[eid]),
                    )
                ]
            if pred.op == "include":
                for eid in matched:
                    add_visible(eid)
                    if pred.overrides:
                        overrides.setdefault(eid, {}).update(pred.overrides)
            else:
                for eid in matched:
                    remove_visible(eid)

    ref_scope = _scope_chain(scope, elements) if scope is not None else [None]

    def resolve_step_ref(ref: str, line: int) -> str:
        try:
            return _resolve_ref(ref, ref_scope, elements)
        except Exception as exc:
            where = f" (line {line})" if line else ""
            raise ViewError(f"dynamic view '{view.id}': {exc}{where}") from exc

    def find_relationship(source: str, target: str) -> Relationship | None:
        for rel in project.relationships:
            if rel.source == source and rel.target == target:
                return rel
        for rel in project.relationships:
            if rel.source == target and rel.target == source:
                return rel
        return None

    steps: list[ResolvedStep] = []
    decl_step_number: dict[int, int] = {}
    for v in chain:
        for decl in v.steps:
            source = resolve_step_ref(decl.source, decl.line)
            target = resolve_step_ref(decl.target, decl.line)
            rel = find_relationship(source, target)
            style = dict(rel.style) if rel is not None else {}
            style.update(decl.style)
            title = decl.title
            if title is None and rel is not None:
                title = rel.title
            decl_step_number[id(decl)] = len(steps) + 1
            steps.append(
                ResolvedStep(
                    source=source,
                    target=target,
                    title=title,
                    style=style,
                    navigate_to=decl.navigate_to,
                )
            )
            add_visible(source)
            add_visible(target)

    def build_frames(decl_frames, depth: int) -> list[ResolvedFrame]:
        result: list[ResolvedFrame] = []
        for decl in decl_frames:
            numbers: list[int] = []
            for step in decl.steps:
                number = decl_step_number.get(id(step))
                if number is not None:
                    numbers.append(number)
            children = build_frames(decl.children, depth + 1)
            for child in children:
                numbers.append(child.first)
                numbers.append(child.last)
            if not numbers:
                continue
            result.append(
                ResolvedFrame(
                    type=decl.type,
                    title=decl.title,
                    first=min(numbers),
                    last=max(numbers),
                    depth=depth,
                    children=children,
                )
            )
        return result

    resolved_frames: list[ResolvedFrame] = []
    for v in chain:
        resolved_frames.extend(build_frames(v.frames, 0))

    # Diagram variant: one edge per direction, with the step numbers in the label.
    edges: list[ResolvedEdge] = []
    grouped_edges: dict[tuple[str, str], list[tuple[int, ResolvedStep]]] = {}
    for number, step in enumerate(steps, 1):
        grouped_edges.setdefault((step.source, step.target), []).append(
            (number, step)
        )
    for (source, target), items in grouped_edges.items():
        labels: list[str] = []
        style: dict[str, Any] = {}
        for number, step in items:
            labels.append(f"{number}. {step.title}" if step.title else str(number))
            style.update(step.style)
        edges.append(
            ResolvedEdge(
                source=source,
                target=target,
                title="; ".join(labels),
                style=style,
            )
        )

    resolved_styles: dict[str, dict[str, Any]] = {
        eid: dict(elements[eid].style) for eid in visible
    }
    rules: list[StyleRule] = []
    for v in chain:
        rules.extend(v.local_styles)
        rules.extend(v.styles)
    for rule in rules:
        targets: set[str] = set()
        for selector in rule.selectors:
            targets.update(
                _match_selector(
                    selector,
                    project,
                    scope,
                    visible,
                    for_style=True,
                    visible=visible,
                )
            )
        for eid in targets:
            if eid in resolved_styles:
                resolved_styles[eid].update(rule.style)
    for eid, over in overrides.items():
        if eid in resolved_styles:
            resolved_styles[eid].update(over)

    return ResolvedView(
        id=view.id,
        title=view_title or view.id,
        description=description,
        scope=scope,
        elements=visible,
        edges=edges,
        styles=resolved_styles,
        kind="dynamic",
        variant=variant,
        steps=steps,
        frames=resolved_frames,
    )


def evaluate_view(project: LikeC4Project, view: ViewDecl) -> ResolvedView:
    if view.kind == "dynamic":
        return _evaluate_dynamic_view(project, view)
    elements = project.elements
    final_view, chain = _collect_extended(project, view)

    # Scope: first explicit scope along the inheritance chain.
    scope_ref: str | None = None
    for v in reversed(chain):
        if v.scope is not None:
            scope_ref = v.scope
            break
    scope: str | None = None
    if scope_ref is not None:
        try:
            scope = _resolve_ref(scope_ref, [None], elements)
        except Exception as exc:
            raise ViewError(f"view '{view.id}': cannot resolve scope '{scope_ref}': {exc}") from exc

    view_title = final_view.title
    if view_title is None:
        for v in reversed(chain):
            if v.title is not None:
                view_title = v.title
                break
    description = final_view.description
    if description is None:
        for v in reversed(chain):
            if v.description is not None:
                description = v.description
                break

    visible: list[str] = []
    overrides: dict[str, dict[str, Any]] = {}
    relation_overrides: list[tuple[list[str], list[str] | None, dict[str, Any]]] = []
    relation_excludes: list[tuple[list[str] | None, list[str] | None, Condition | None]] = []
    scoped_wildcard_used = False

    def add_visible(eid: str) -> None:
        if eid not in visible:
            visible.append(eid)

    def remove_visible(eid: str) -> None:
        to_remove = [v for v in visible if v == eid or v.startswith(eid + ".")]
        for item in to_remove:
            visible.remove(item)
            overrides.pop(item, None)

    def match_selector(selector: Selector | None) -> list[str]:
        if selector is None:
            return []
        return _match_selector(selector, project, scope, visible)

    predicates: list[Predicate] = []
    styles: list[StyleRule] = []
    for v in chain:
        styles.extend(v.local_styles)
        predicates.extend(v.predicates)
        styles.extend(v.styles)

    for pred in predicates:
        if not pred.is_relation:
            assert pred.element is not None
            if pred.element.parts == ("*",) and scope is not None and pred.op == "include":
                scoped_wildcard_used = True
            matched = match_selector(pred.element)
            if pred.condition is not None:
                matched = [
                    eid
                    for eid in matched
                    if _condition_matches(
                        pred.condition,
                        elements[eid].kind,
                        _effective_tags(project, elements[eid]),
                    )
                ]
            if pred.op == "include":
                for eid in matched:
                    add_visible(eid)
                    if pred.overrides:
                        overrides.setdefault(eid, {}).update(pred.overrides)
            else:
                for eid in matched:
                    remove_visible(eid)
            continue

        # Relationship predicate
        source_sel = pred.source
        target_sel = pred.target
        src_els = match_selector(source_sel)
        tgt_els = match_selector(target_sel)

        def source_ok(rel: Relationship) -> bool:
            if source_sel is None:
                return True
            return _elem_matches_set(rel.source, src_els, project)

        def target_ok(rel: Relationship) -> bool:
            if target_sel is None:
                return True
            return _elem_matches_set(rel.target, tgt_els, project)

        matching_rels = [
            rel
            for rel in project.relationships
            if source_ok(rel)
            and target_ok(rel)
            and (
                pred.condition is None
                or _condition_matches(pred.condition, rel.kind or "", set(rel.tags))
            )
        ]

        if pred.op == "exclude":
            relation_excludes.append((src_els if source_sel is not None else None,
                                       tgt_els if target_sel is not None else None,
                                       pred.condition))
            continue

        if source_sel is not None:
            for eid in src_els:
                add_visible(eid)
        if target_sel is not None:
            for eid in tgt_els:
                add_visible(eid)
        if source_sel is None:
            # Incoming: add sources of matching relationships.
            for rel in matching_rels:
                add_visible(rel.source)
        if target_sel is None:
            # Outgoing / any: add both endpoints.
            for rel in matching_rels:
                add_visible(rel.source)
                add_visible(rel.target)
        if source_sel is not None and target_sel is not None:
            for rel in matching_rels:
                add_visible(rel.source)
                add_visible(rel.target)
        if pred.overrides:
            relation_overrides.append((src_els, tgt_els if target_sel is not None else None, pred.overrides))

    def relation_is_excluded(rel: Relationship) -> bool:
        for src_els, tgt_els, cond in relation_excludes:
            if src_els is not None and not _elem_matches_set(rel.source, src_els, project):
                continue
            if tgt_els is not None and not _elem_matches_set(rel.target, tgt_els, project):
                continue
            if cond is not None and not _condition_matches(cond, rel.kind or "", set(rel.tags)):
                continue
            return True
        return False

    # Scoped wildcard brings in top-level elements that relate to the visible elements.
    if scoped_wildcard_used:
        visible_subtrees: set[str] = set()
        for eid in visible:
            visible_subtrees.update(_all_descendants_inclusive(eid, project))
        related: list[str] = []
        for rel in project.relationships:
            if relation_is_excluded(rel):
                continue
            in_src = rel.source in visible_subtrees
            in_tgt = rel.target in visible_subtrees
            if in_src ^ in_tgt:
                other = rel.target if in_src else rel.source
                root = other
                while elements[root].parent is not None:
                    root = elements[root].parent  # type: ignore[assignment]
                if root not in visible:
                    related.append(root)
        for eid in related:
            add_visible(eid)

    # Map a model element to the nearest visible ancestor (or itself).
    def to_visible(eid: str) -> str | None:
        current: str | None = eid
        visible_set = set(visible)
        while current is not None:
            if current in visible_set:
                return current
            current = elements[current].parent
        return None

    # Build edges.
    grouped: dict[tuple[str, str], list[Relationship]] = {}
    separate_edges: list[Relationship] = []
    mapped: list[tuple[Relationship, str, str]] = []
    for rel in project.relationships:
        if relation_is_excluded(rel):
            continue
        src = to_visible(rel.source)
        tgt = to_visible(rel.target)
        if src is None or tgt is None or src == tgt:
            continue
        mapped.append((rel, src, tgt))

    edges: list[ResolvedEdge] = []
    for rel, src, tgt in mapped:
        # View-level relationship overrides (with { ... }).
        rel_style = dict(rel.style)
        for src_els, tgt_els, over in relation_overrides:
            if _elem_matches_set(rel.source, src_els, project) and (
                tgt_els is None or _elem_matches_set(rel.target, tgt_els, project)
            ):
                rel_style.update(over)
        title = rel.title
        if "title" in rel_style:
            title = str(rel_style["title"])
        multiple = str(rel_style.get("multiple", "")).lower() == "true"
        if multiple:
            separate_edges.append(
                Relationship(
                    id=rel.id,
                    source=src,
                    target=tgt,
                    kind=rel.kind,
                    title=title,
                    description=rel.description,
                    technology=rel.technology,
                    tags=rel.tags,
                    style=rel_style,
                    bidirectional=rel.bidirectional,
                )
            )
        else:
            key = (src, tgt)
            copy = Relationship(
                id=rel.id,
                source=src,
                target=tgt,
                kind=rel.kind,
                title=title,
                description=rel.description,
                technology=rel.technology,
                tags=rel.tags,
                style=rel_style,
                bidirectional=rel.bidirectional,
            )
            grouped.setdefault(key, []).append(copy)

    for (src, tgt), rels in grouped.items():
        titles = [r.title for r in rels]
        if len(rels) == 1:
            edge_title = rels[0].title
        else:
            non_null = [t for t in titles if t is not None]
            if len(non_null) == 0:
                edge_title = None
            elif len(set(non_null)) == 1 and len(non_null) == len(titles):
                edge_title = non_null[0]
            else:
                edge_title = "[...]"
        style: dict[str, Any] = {}
        bidirectional = all(r.bidirectional for r in rels)
        for r in rels:
            style.update(r.style)
        edges.append(
            ResolvedEdge(
                source=src,
                target=tgt,
                title=edge_title,
                style=style,
                bidirectional=bidirectional,
            )
        )
    for rel in separate_edges:
        edges.append(
            ResolvedEdge(
                source=rel.source,
                target=rel.target,
                title=rel.title,
                style=dict(rel.style),
                bidirectional=rel.bidirectional,
            )
        )

    # Styles: base element style, then view style rules, then include/with overrides.
    resolved_styles: dict[str, dict[str, Any]] = {
        eid: dict(elements[eid].style) for eid in visible
    }
    for rule in styles:
        targets: set[str] = set()
        for selector in rule.selectors:
            matched = _match_selector(
                selector,
                project,
                scope,
                visible,
                for_style=True,
                visible=visible,
            )
            targets.update(matched)
        for eid in targets:
            if eid in resolved_styles:
                resolved_styles[eid].update(rule.style)
    for eid, over in overrides.items():
        if eid in resolved_styles:
            resolved_styles[eid].update(over)

    return ResolvedView(
        id=view.id,
        title=view_title or view.id,
        description=description,
        scope=scope,
        elements=visible,
        edges=edges,
        styles=resolved_styles,
    )
