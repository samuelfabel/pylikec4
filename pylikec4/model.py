"""Compiled model of a LikeC4 project and the public project API."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .errors import ModelError, ParseError, ViewError
from .parser import (
    DeploymentNodeDecl,
    DeploymentNodeKindDecl,
    ElementKindDecl,
    ElementDecl,
    ParsedSource,
    RelationDecl,
    RelationshipKindDecl,
    StyleRule,
    TagDecl,
    ViewDecl,
    parse_source,
)


@dataclass
class Element:
    id: str
    name: str
    kind: str
    title: str
    summary: str | None = None
    description: str | None = None
    technology: str | None = None
    tags: tuple[str, ...] = ()
    style: dict[str, Any] = field(default_factory=dict)
    parent: str | None = None
    children: list[str] = field(default_factory=list)


@dataclass
class Relationship:
    id: str
    source: str
    target: str
    kind: str | None = None
    title: str | None = None
    description: str | None = None
    technology: str | None = None
    tags: tuple[str, ...] = ()
    style: dict[str, Any] = field(default_factory=dict)
    bidirectional: bool = False


@dataclass
class Specification:
    element_kinds: dict[str, ElementKindDecl] = field(default_factory=dict)
    relationship_kinds: dict[str, RelationshipKindDecl] = field(default_factory=dict)
    tags: dict[str, TagDecl] = field(default_factory=dict)
    colors: dict[str, str] = field(default_factory=dict)


def _dedupe(items: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _scope_chain(fqn: str | None, elements: dict[str, Element]) -> list[str | None]:
    chain: list[str | None] = []
    current = fqn
    while current is not None:
        chain.append(current)
        current = elements[current].parent
    chain.append(None)
    return chain


def _resolve_ref(
    ref: str,
    scope_chain: list[str | None],
    elements: dict[str, Element],
    enclosing: str | None = None,
) -> str:
    if ref in ("it", "this"):
        if enclosing is None:
            raise ModelError("'it'/'this' can only be used inside an element")
        return enclosing
    if "." in ref:
        if ref in elements:
            return ref
        matches = [eid for eid in elements if eid.endswith("." + ref)]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ModelError(f"ambiguous reference '{ref}': matches {', '.join(sorted(matches))}")
        raise ModelError(f"could not resolve reference '{ref}'")

    ambiguous: list[str] | None = None
    for scope in scope_chain:
        if scope is not None:
            direct = [cid for cid in elements[scope].children if elements[cid].name == ref]
        else:
            direct = [eid for eid, e in elements.items() if e.parent is None and e.name == ref]
        if len(direct) == 1:
            return direct[0]
        if len(direct) > 1:
            ambiguous = direct
            break
        # Hoisting / bubbling: search descendants of this scope for a unique name.
        if scope is not None:
            descendants = _descendants(scope, elements)
            candidates = [eid for eid in descendants if elements[eid].name == ref]
        else:
            candidates = [eid for eid, e in elements.items() if e.name == ref]
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1 and ambiguous is None:
            ambiguous = candidates
    if ambiguous:
        raise ModelError(f"ambiguous reference '{ref}': matches {', '.join(sorted(ambiguous))}")
    raise ModelError(f"could not resolve reference '{ref}'")


def _descendants(eid: str, elements: dict[str, Element]) -> list[str]:
    out: list[str] = []
    stack = list(reversed(elements[eid].children))
    while stack:
        current = stack.pop()
        out.append(current)
        stack.extend(reversed(elements[current].children))
    return out


def _merge_specification(parsed_list: list[ParsedSource]) -> Specification:
    spec = Specification()
    for parsed in parsed_list:
        for kind in parsed.element_kinds:
            spec.element_kinds[kind.name] = kind
        for kind in parsed.relationship_kinds:
            spec.relationship_kinds[kind.name] = kind
        for tag in parsed.tags:
            spec.tags[tag.name] = tag
        spec.colors.update(parsed.colors)
    return spec


def _build_elements(
    decl: ElementDecl,
    parent: str | None,
    spec: Specification,
    elements: dict[str, Element],
    pending: list[tuple[RelationDecl, list[str | None], str | None]],
    source: str | None,
) -> None:
    fqn = decl.name if parent is None else f"{parent}.{decl.name}"
    if fqn in elements:
        raise ModelError(f"duplicate element '{fqn}'")
    kind_decl = spec.element_kinds.get(decl.kind)
    if kind_decl is None:
        raise ModelError(f"element '{fqn}' uses unknown kind '{decl.kind}'")
    style = dict(kind_decl.style)
    style.update(decl.style)
    tags = _dedupe([*kind_decl.tags, *decl.tags])
    element = Element(
        id=fqn,
        name=decl.name,
        kind=decl.kind,
        title=decl.title if decl.title is not None else (kind_decl.title or decl.name),
        summary=decl.summary,
        description=decl.description if decl.description is not None else kind_decl.description,
        technology=decl.technology if decl.technology is not None else kind_decl.technology,
        tags=tags,
        style=style,
        parent=parent,
    )
    elements[fqn] = element
    if parent is not None:
        elements[parent].children.append(fqn)
    chain = _scope_chain(fqn, elements)
    for rel in decl.relations:
        pending.append((rel, chain, fqn))
    for child in decl.children:
        _build_elements(child, fqn, spec, elements, pending, source)


def _build_deployment_elements(
    parsed_list: list[ParsedSource],
    elements: dict[str, Element],
) -> dict[str, Element]:
    """Build deployment nodes and deployed instances from the parsed deployment model."""
    kind_decls: dict[str, DeploymentNodeKindDecl] = {}
    for parsed in parsed_list:
        for kd in parsed.deployment_kinds:
            kind_decls[kd.name] = kd

    deployment_elements: dict[str, Element] = {}

    def add_node(node: DeploymentNodeDecl, parent_id: str | None) -> None:
        kind_decl = kind_decls.get(node.kind)
        if kind_decl is None:
            raise ModelError(f"deployment node '{node.id}' uses unknown kind '{node.kind}'")
        full_node_id = f"{parent_id}.{node.id}" if parent_id else node.id
        style = dict(kind_decl.style)
        style.update(node.style)
        tags = _dedupe([*kind_decl.tags, *node.tags])
        node_el = Element(
            id=full_node_id,
            name=node.id,
            kind=node.kind,
            title=node.title if node.title is not None else (kind_decl.title or node.id),
            description=node.description,
            technology=node.technology,
            tags=tags,
            style=style,
            parent=parent_id,
        )
        deployment_elements[full_node_id] = node_el
        if parent_id is not None:
            deployment_elements[parent_id].children.append(full_node_id)
        for inst in node.instances:
            try:
                eid = _resolve_ref(inst.element, [None], elements)
            except Exception as exc:
                raise ModelError(
                    f"instance '{inst.id or inst.element}' of node '{full_node_id}': {exc}"
                ) from exc
            if eid not in elements:
                raise ModelError(f"unknown logical element '{inst.element}'")
            logical = elements[eid]
            instance_id = inst.id if inst.id is not None else logical.name
            full_id = f"{full_node_id}.{instance_id}"
            inst_style = dict(logical.style)
            inst_style.update(inst.style)
            inst_tags = _dedupe([*logical.tags, *inst.tags])
            inst_el = Element(
                id=full_id,
                name=instance_id,
                kind=logical.kind,
                title=inst.title if inst.title is not None else logical.title,
                description=inst.description,
                technology=inst.technology,
                tags=inst_tags,
                style=inst_style,
                parent=full_node_id,
            )
            deployment_elements[full_id] = inst_el
            node_el.children.append(full_id)
        for child in node.children:
            add_node(child, full_node_id)

    for parsed in parsed_list:
        for node in parsed.deployment_nodes:
            add_node(node, None)
    return deployment_elements


def compile_parsed(parsed_list: list[ParsedSource]) -> "LikeC4Project":
    spec = _merge_specification(parsed_list)
    elements: dict[str, Element] = {}
    pending: list[tuple[RelationDecl, list[str | None], str | None]] = []
    for parsed in parsed_list:
        for decl in parsed.elements:
            _build_elements(decl, None, spec, elements, pending, None)
        for rel in parsed.root_relations:
            pending.append((rel, [None], None))

    relationships: list[Relationship] = []
    for index, (rel, chain, enclosing) in enumerate(pending):
        if rel.source is None:
            if enclosing is None:
                raise ModelError("relationship at model level needs a source element")
            source = enclosing
        else:
            source = _resolve_ref(rel.source, chain, elements, enclosing)
        target = _resolve_ref(rel.target, chain, elements, enclosing)
        kind_decl = None
        if rel.kind is not None:
            kind_decl = spec.relationship_kinds.get(rel.kind)
            if kind_decl is None:
                raise ModelError(f"unknown relationship kind '{rel.kind}'")
        style = dict(kind_decl.style) if kind_decl else {}
        style.update(rel.style)
        tags = _dedupe(
            [*(kind_decl.tags if kind_decl else []), *rel.tags]
        )
        title = rel.title
        if title is None and kind_decl is not None:
            title = kind_decl.title
        description = rel.description
        if description is None and kind_decl is not None:
            description = kind_decl.description
        technology = rel.technology
        if technology is None and kind_decl is not None:
            technology = kind_decl.technology
        relationships.append(
            Relationship(
                id=f"rel-{index + 1}",
                source=source,
                target=target,
                kind=rel.kind,
                title=title,
                description=description,
                technology=technology,
                tags=tags,
                style=style,
                bidirectional=rel.bidirectional,
            )
        )

    # Merge views, synthesize a default index view when none is defined.
    views: dict[str, ViewDecl] = {}
    for parsed in parsed_list:
        for view in parsed.views:
            if view.id in views:
                raise ModelError(f"duplicate view id '{view.id}'")
            views[view.id] = view
    if not views:
        views["index"] = ViewDecl(
            id="index",
            named=True,
            predicates=[],
        )
        from .parser import Predicate, Selector

        views["index"].predicates.append(
            Predicate(op="include", element=Selector("pattern", parts=("*",)))
        )

    deployment_elements = _build_deployment_elements(parsed_list, elements)

    return LikeC4Project(
        specification=spec,
        elements=elements,
        relationships=relationships,
        views=views,
        deployment_elements=deployment_elements,
    )


@dataclass
class LikeC4Project:
    specification: Specification
    elements: dict[str, Element]
    relationships: list[Relationship]
    views: dict[str, ViewDecl]
    deployment_elements: dict[str, Element] = field(default_factory=dict)

    # -- constructors -------------------------------------------------------

    @classmethod
    def from_source(cls, source: str, name: str | None = None) -> "LikeC4Project":
        """Compile one LikeC4 source string."""
        return compile_parsed([parse_source(source, name)])

    @classmethod
    def from_sources(cls, sources: dict[str, str]) -> "LikeC4Project":
        """Compile several LikeC4 sources, merged into one model."""
        return compile_parsed(
            [parse_source(text, name) for name, text in sources.items()]
        )

    @classmethod
    def from_files(cls, paths: Iterable[str | Path]) -> "LikeC4Project":
        """Compile the given `.c4` / `.likec4` files."""
        sources: dict[str, str] = {}
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                for child in collect_source_files(path):
                    sources[str(child)] = child.read_text(encoding="utf-8")
            else:
                if not path.is_file():
                    raise ModelError(f"source file not found: {path}")
                sources[str(path)] = path.read_text(encoding="utf-8")
        if not sources:
            raise ModelError("no LikeC4 source files found")
        return cls.from_sources(sources)

    @classmethod
    def from_dir(cls, path: str | Path) -> "LikeC4Project":
        """Compile every `.c4` / `.likec4` file found under a directory."""
        return cls.from_files([Path(path)])

    def lint(self, **kwargs):
        """Run architecture lint rules against this project."""
        from .lint import lint_project

        return lint_project(self, **kwargs)

    # -- queries ------------------------------------------------------------

    @property
    def view_ids(self) -> list[str]:
        return list(self.views)

    @property
    def default_view_id(self) -> str:
        if "index" in self.views:
            return "index"
        if self.views:
            return next(iter(self.views))
        raise ViewError("the project has no views")

    def get_view(self, view_id: str | None = None) -> ViewDecl:
        if view_id is None:
            view_id = self.default_view_id
        if view_id not in self.views:
            raise ViewError(
                f"unknown view '{view_id}'. Available views: {', '.join(self.views) or '(none)'}"
            )
        return self.views[view_id]

    def evaluate_view(self, view_id: str | None = None):
        """Evaluate a view and return a :class:`~pylikec4.views.ResolvedView`."""
        from .views import evaluate_view

        view = self.get_view(view_id)
        if view.kind == "deployment":
            tmp = LikeC4Project(
                specification=self.specification,
                elements=self.deployment_elements,
                relationships=[],
                views={},
            )
            resolved = evaluate_view(tmp, view)
            # Deployment views show nested nodes and instances with their parent.
            elements = self.deployment_elements
            expanded: list[str] = []
            seen: set[str] = set()

            def visit(eid: str) -> None:
                if eid in seen or eid not in elements:
                    return
                seen.add(eid)
                expanded.append(eid)
                for child_id in elements[eid].children:
                    visit(child_id)

            for eid in resolved.elements:
                visit(eid)
            resolved.elements = expanded
            for eid in expanded:
                resolved.styles.setdefault(eid, dict(elements[eid].style))
            return resolved
        return evaluate_view(self, view)

    # -- rendering ----------------------------------------------------------

    def render_svg(
        self,
        view_id: str | None = None,
        *,
        color_scheme: str = "auto",
        dynamic_variant: str = "diagram",
    ) -> str:
        """Render a view to an SVG string."""
        from .render import render_view_svg

        return render_view_svg(
            self,
            view_id,
            color_scheme=color_scheme,
            dynamic_variant=dynamic_variant,
        )

    def render_webcomponent(
        self,
        view_id: str | None = None,
        *,
        color_scheme: str = "auto",
        browser: bool = True,
        dynamic_variant: str = "diagram",
    ) -> str:
        """Render a view as a self-contained interactive web component."""
        from .webcomponent import render_resolved_webcomponent

        view = self.get_view(view_id)
        resolved = self.evaluate_view(view.id)
        return render_resolved_webcomponent(
            self,
            resolved,
            color_scheme=color_scheme,
            browser=browser,
            dynamic_variant=dynamic_variant,
        )

    def render_canvas(
        self,
        view_id: str | None = None,
        *,
        color_scheme: str = "auto",
        dynamic_variant: str = "diagram",
    ) -> str:
        """Render a view with HTML5 canvas and CSS clip-path hotspots."""
        from .canvas_render import render_resolved_canvas

        view = self.get_view(view_id)
        resolved = self.evaluate_view(view.id)
        return render_resolved_canvas(
            self,
            resolved,
            color_scheme=color_scheme,
            dynamic_variant=dynamic_variant,
        )

    def render_html(
        self,
        view_id: str | None = None,
        *,
        color_scheme: str = "auto",
        standalone: bool = True,
        renderer: str = "webcomponent",
        browser: bool = True,
        dynamic_variant: str = "diagram",
    ) -> str:
        """Render a view to an HTML figure or a full standalone HTML page.

        ``renderer`` selects ``webcomponent`` (default), ``svg`` or ``canvas``.
        """
        from html import escape as escape_html

        from .canvas_render import render_resolved_canvas
        from .render import render_html_page, render_view_svg
        from .webcomponent import render_resolved_webcomponent

        view = self.get_view(view_id)
        resolved = self.evaluate_view(view.id)
        if renderer == "svg":
            body = render_view_svg(
                self,
                view.id,
                color_scheme=color_scheme,
                dynamic_variant=dynamic_variant,
            )
        elif renderer == "canvas":
            body = render_resolved_canvas(
                self,
                resolved,
                color_scheme=color_scheme,
                dynamic_variant=dynamic_variant,
            )
        elif renderer == "webcomponent":
            body = render_resolved_webcomponent(
                self,
                resolved,
                color_scheme=color_scheme,
                browser=browser,
                dynamic_variant=dynamic_variant,
            )
        else:
            raise ViewError(
                f"unknown renderer '{renderer}'. Choose webcomponent, svg or canvas."
            )
        title = resolved.title or view.id
        if standalone:
            return render_html_page(body, title)
        title_attr = escape_html(title, quote=True)
        return (
            f'<figure class="pylikec4" role="group" aria-label="{title_attr}" '
            f'data-renderer="{renderer}" style="margin:1rem 0;max-width:100%">\n'
            f"{body}\n</figure>"
        )


def collect_source_files(root: Path) -> list[Path]:
    """Return all LikeC4 source files under a directory, sorted."""
    skip_dirs = {".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__"}
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix not in (".c4", ".likec4"):
            continue
        if any(part in skip_dirs or part.startswith(".") for part in path.relative_to(root).parts):
            continue
        files.append(path)
    return files


# Public helpers ------------------------------------------------------------

def compile_source(source: str, name: str | None = None) -> LikeC4Project:
    return LikeC4Project.from_source(source, name)


__all__ = [
    "Element",
    "LikeC4Project",
    "Relationship",
    "Specification",
    "compile_source",
    "compile_parsed",
    "collect_source_files",
]

# Keep imports used in type checking / re-exported helpers alive.
_ = (ParseError, StyleRule)
