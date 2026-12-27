"""Parser for the LikeC4 DSL.

The parser accepts a practical subset of LikeC4::

    specification { element kind [ { ... } ]  relationship kind  tag name  color name value }
    model         { elements, nested elements, relationships }
    views         { view id [of scope] [extends base] { include/exclude/style } }
    dynamic view  { steps, variant, include, style }

Deployment views and the deployment model are accepted and skipped.
See README.md for the full list of supported statements.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import ParseError
from .lexer import Token, tokenize


# ---------------------------------------------------------------------------
# AST nodes
# ---------------------------------------------------------------------------


@dataclass
class ElementKindDecl:
    name: str
    tags: list[str] = field(default_factory=list)
    style: dict[str, Any] = field(default_factory=dict)
    title: str | None = None
    description: str | None = None
    technology: str | None = None
    notation: str | None = None
    line: int = 0


@dataclass
class RelationshipKindDecl:
    name: str
    tags: list[str] = field(default_factory=list)
    style: dict[str, Any] = field(default_factory=dict)
    title: str | None = None
    description: str | None = None
    technology: str | None = None
    line: int = 0


@dataclass
class TagDecl:
    name: str
    color: str | None = None


@dataclass
class RelationDecl:
    kind: str | None
    source: str | None
    target: str
    title: str | None = None
    description: str | None = None
    technology: str | None = None
    tags: list[str] = field(default_factory=list)
    style: dict[str, Any] = field(default_factory=dict)
    bidirectional: bool = False
    enclosing: str | None = None
    line: int = 0


@dataclass
class ElementDecl:
    name: str
    kind: str
    title: str | None = None
    summary: str | None = None
    description: str | None = None
    technology: str | None = None
    tags: list[str] = field(default_factory=list)
    style: dict[str, Any] = field(default_factory=dict)
    relations: list[RelationDecl] = field(default_factory=list)
    children: list["ElementDecl"] = field(default_factory=list)
    line: int = 0


@dataclass(frozen=True)
class Selector:
    kind: str  # "pattern" or "filter"
    parts: tuple[str, ...] = ()
    prop: str | None = None
    op: str | None = None
    value: str | None = None


@dataclass
class Condition:
    prop: str = "always"
    op: str = "="
    value: str = ""
    bool_op: str | None = None
    children: list["Condition"] = field(default_factory=list)


@dataclass
class Predicate:
    op: str  # "include" or "exclude"
    is_relation: bool = False
    element: Selector | None = None
    source: Selector | None = None
    target: Selector | None = None
    condition: Condition | None = None
    overrides: dict[str, Any] = field(default_factory=dict)


@dataclass
class StyleRule:
    selectors: list[Selector]
    style: dict[str, Any]


@dataclass
class DynamicStepDecl:
    """One interaction step of a dynamic view, in declaration order."""

    source: str
    target: str
    title: str | None = None
    description: str | None = None
    style: dict[str, Any] = field(default_factory=dict)
    navigate_to: str | None = None
    line: int = 0


@dataclass
class FlowFrameDecl:
    """A flow-control block (parallel, opt, loop, alt, try, catch, finally, ...)."""

    type: str
    title: str | None = None
    steps: list["DynamicStepDecl"] = field(default_factory=list)
    children: list["FlowFrameDecl"] = field(default_factory=list)
    line: int = 0


@dataclass
class ViewDecl:
    id: str
    kind: str = "element"
    scope: str | None = None
    extends: str | None = None
    title: str | None = None
    description: str | None = None
    variant: str | None = None
    predicates: list[Predicate] = field(default_factory=list)
    steps: list[DynamicStepDecl] = field(default_factory=list)
    frames: list[FlowFrameDecl] = field(default_factory=list)
    styles: list[StyleRule] = field(default_factory=list)
    local_styles: list[StyleRule] = field(default_factory=list)
    named: bool = True
    source: str | None = None


@dataclass
class DeploymentNodeKindDecl:
    name: str
    tags: list[str] = field(default_factory=list)
    style: dict[str, Any] = field(default_factory=dict)
    title: str | None = None
    description: str | None = None
    technology: str | None = None
    line: int = 0


@dataclass
class DeployedInstanceDecl:
    id: str | None
    element: str
    title: str | None = None
    description: str | None = None
    technology: str | None = None
    tags: list[str] = field(default_factory=list)
    style: dict[str, Any] = field(default_factory=dict)
    line: int = 0


@dataclass
class DeploymentNodeDecl:
    id: str
    kind: str
    instances: list[DeployedInstanceDecl] = field(default_factory=list)
    children: list["DeploymentNodeDecl"] = field(default_factory=list)
    title: str | None = None
    description: str | None = None
    technology: str | None = None
    tags: list[str] = field(default_factory=list)
    style: dict[str, Any] = field(default_factory=dict)
    line: int = 0


@dataclass
class ParsedSource:
    element_kinds: list[ElementKindDecl] = field(default_factory=list)
    relationship_kinds: list[RelationshipKindDecl] = field(default_factory=list)
    tags: list[TagDecl] = field(default_factory=list)
    colors: dict[str, str] = field(default_factory=dict)
    elements: list[ElementDecl] = field(default_factory=list)
    root_relations: list[RelationDecl] = field(default_factory=list)
    views: list[ViewDecl] = field(default_factory=list)
    deployment_kinds: list[DeploymentNodeKindDecl] = field(default_factory=list)
    deployment_nodes: list[DeploymentNodeDecl] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


class Parser:

    def __init__(self, tokens: list[Token], source_name: str | None = None) -> None:
        self.tokens = tokens
        self.pos = 0
        self.source_name = source_name
        self._auto_view = 0
        self._frame_stack: list[FlowFrameDecl] = []

    # -- token helpers ------------------------------------------------------

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def next(self) -> Token:
        tok = self.peek()
        if tok.kind != "EOF":
            self.pos += 1
        return tok

    def at(self, value: str) -> bool:
        tok = self.peek()
        return tok.kind != "STRING" and tok.value == value

    def at_ident(self, value: str | None = None) -> bool:
        tok = self.peek()
        if tok.kind != "IDENT":
            return False
        return value is None or tok.value == value

    def at_tag(self) -> bool:
        return self.peek().kind == "TAG"

    def accept(self, value: str) -> bool:
        if self.at(value):
            self.next()
            return True
        return False

    def expect(self, value: str) -> Token:
        tok = self.peek()
        if tok.kind == "EOF" or tok.value != value:
            self.error(f"expected {value!r} but found {tok.value!r}" if tok.kind != "EOF" else "unexpected end of input")
        return self.next()

    def expect_ident(self, what: str = "identifier") -> str:
        tok = self.peek()
        if tok.kind != "IDENT":
            self.error(f"expected {what} but found {tok.value!r}" if tok.kind != "EOF" else "unexpected end of input")
        self.next()
        return tok.value

    def expect_string(self) -> str:
        tok = self.peek()
        if tok.kind != "STRING":
            self.error(f"expected string but found {tok.value!r}" if tok.kind != "EOF" else "unexpected end of input")
        self.next()
        return tok.value

    def parse_prop_string(self) -> str:
        """Consume a 'keyword' token and an optional ':', then read a string."""
        self.next()
        self.accept(":")
        return self.expect_string()

    def parse_prop_value(self) -> Any:
        """Consume a 'keyword' token and an optional ':', then read a value."""
        self.next()
        self.accept(":")
        return self.read_value()

    def iter_body(self, eof_message: str):
        """Iterate over the tokens of a {...} body; consume the closing '}'."""
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error(eof_message)
            yield tok
        self.expect("}")

    def parse_tag_list(self, target: list[str]) -> None:
        """Consume a run of TAG tokens into target."""
        while self.at_tag():
            target.append(self.next().value)
            self.accept(",")

    def parse_style_block(self, target: dict[str, Any]) -> None:
        """Consume 'style' and merge the style props into target."""
        self.next()
        target.update(self.parse_style_props())

    def skip_link(self) -> None:
        """Consume 'link' and skip the rest of the line."""
        self.next()
        self.skip_line()

    def skip_metadata(self) -> None:
        """Consume 'metadata' and skip its block."""
        self.next()
        self.skip_block()

    def error(self, message: str) -> ParseError:
        tok = self.peek()
        raise ParseError(message, source=self.source_name, line=tok.line, col=tok.col)

    def skip_block(self) -> None:
        """Skip a balanced {...} block. The current token must be '{'."""
        self.expect("{")
        depth = 1
        while depth > 0:
            tok = self.next()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside block")
            if tok.value == "{" and tok.kind != "STRING":
                depth += 1
            elif tok.value == "}" and tok.kind != "STRING":
                depth -= 1

    def skip_line(self) -> None:
        """Skip the remaining tokens on the current source line."""
        line = self.peek().line
        while self.peek().kind != "EOF" and self.peek().line == line:
            self.next()

    # -- value helpers ------------------------------------------------------

    def read_value(self) -> str:
        tok = self.peek()
        if tok.kind == "STRING":
            self.next()
            return tok.value
        if tok.kind == "TAG":
            self.next()
            return "#" + tok.value
        if tok.kind == "NUMBER":
            self.next()
            value = tok.value
            if self.at("%"):
                self.next()
                value += "%"
            return value
        if tok.kind == "IDENT":
            self.next()
            name = tok.value
            if name in ("rgb", "rgba") and self.at("("):
                self.next()
                depth = 1
                parts: list[str] = []
                while depth > 0:
                    inner = self.next()
                    if inner.kind == "EOF":
                        self.error("unterminated color function")
                    if inner.value == "(" and inner.kind != "STRING":
                        depth += 1
                    elif inner.value == ")" and inner.kind != "STRING":
                        depth -= 1
                        if depth == 0:
                            break
                    parts.append(inner.value)
                return f"{name}({''.join(parts)})"
            if self.at(":"):
                # Bundled icon name such as tech:postgresql
                self.next()
                return f"{name}:{self.expect_ident('icon name')}"
            if self.at("/") and self.peek(1).value == "/":
                # A bare URL inside a property (links are usually handled by skip_line).
                self.skip_line()
                return name
            return name
        if tok.value == "-" and self.peek(1).kind == "NUMBER":
            self.next()
            return "-" + self.read_value()
        self.error(f"expected value but found {tok.value!r}" if tok.kind != "EOF" else "unexpected end of input")
        return ""  # pragma: no cover

    def read_ref(self) -> str:
        parts = [self.expect_ident("reference")]
        while self.at(".") and self.peek(1).kind == "IDENT":
            self.next()
            parts.append(self.next().value)
        return ".".join(parts)

    def parse_style_props(self) -> dict[str, Any]:
        self.expect("{")
        props: dict[str, Any] = {}
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside style block")
            if tok.value == "{":
                self.skip_block()
                continue
            key = self.expect_ident("style property")
            self.accept(":")
            props[key] = self.read_value()
            self.accept(",")
            self.accept(";")
        self.expect("}")
        return props

    # -- entry point --------------------------------------------------------

    def parse(self) -> ParsedSource:
        parsed = ParsedSource()
        while self.peek().kind != "EOF":
            if self.at("specification"):
                self.next()
                self.parse_specification(parsed)
            elif self.at("model"):
                self.next()
                self.parse_model(parsed)
            elif self.at("views"):
                self.next()
                self.parse_views(parsed)
            elif self.at("deployment"):
                self.next()
                if self.at("{"):
                    self.parse_deployment(parsed)
                else:
                    self.skip_line()
            elif self.at("global"):
                self.next()
                if self.at("{"):
                    self.skip_block()
                else:
                    self.skip_line()
            elif self.at("import"):
                self.next()
                self.skip_line()
            elif self.at(";"):
                self.next()
            else:
                self.error(f"unexpected top-level token {self.peek().value!r}")
        return parsed

    # -- specification ------------------------------------------------------

    def parse_specification(self, parsed: ParsedSource) -> None:
        self.expect("{")
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside specification")
            if self.at("element"):
                self.next()
                name = self.expect_ident("element kind name")
                decl = ElementKindDecl(name=name, line=tok.line)
                if self.at("{"):
                    self.parse_kind_body(decl)
                parsed.element_kinds.append(decl)
            elif self.at("deploymentNode"):
                self.next()
                name = self.expect_ident("deploymentNode kind name")
                decl = DeploymentNodeKindDecl(name=name, line=tok.line)
                if self.at("{"):
                    self.parse_kind_body(decl)
                parsed.deployment_kinds.append(decl)
            elif self.at("relationship"):
                self.next()
                name = self.expect_ident("relationship kind name")
                decl = RelationshipKindDecl(name=name, line=tok.line)
                if self.at("{"):
                    self.parse_relationship_kind_body(decl)
                parsed.relationship_kinds.append(decl)
            elif self.at("tag"):
                self.next()
                name = self.expect_ident("tag name")
                tag = TagDecl(name=name)
                if self.at("{"):
                    self.next()
                    while not self.at("}"):
                        if self.peek().kind == "EOF":
                            self.error("unexpected end of input inside tag block")
                        if self.at("color"):
                            tag.color = self.parse_prop_value()
                        elif self.peek().kind == "TAG":
                            self.next()
                        elif self.at("{"):
                            self.skip_block()
                        else:
                            self.error(f"unexpected token {self.peek().value!r} in tag block")
                    self.expect("}")
                parsed.tags.append(tag)
            elif self.at("color"):
                self.next()
                name = self.expect_ident("color name")
                parsed.colors[name] = self.read_value()
            elif self.at(";"):
                self.next()
            else:
                self.error(f"unexpected token {self.peek().value!r} in specification")
        self.expect("}")

    def parse_kind_body(self, decl: ElementKindDecl) -> None:
        self.expect("{")
        for tok in self.iter_body("unexpected end of input inside element kind"):
            if tok.kind == "TAG":
                self.parse_tag_list(decl.tags)
            elif self.at("style"):
                self.parse_style_block(decl.style)
            elif self.at("title"):
                decl.title = self.parse_prop_string()
            elif self.at("description"):
                decl.description = self.parse_prop_string()
            elif self.at("technology"):
                decl.technology = self.parse_prop_string()
            elif self.at("notation"):
                decl.notation = self.parse_prop_string()
            elif self.at("link"):
                self.skip_link()
            elif self.at("metadata"):
                self.skip_metadata()
            elif self.at("{"):
                self.skip_block()
            elif self.at(";"):
                self.next()
            else:
                self.error(f"unexpected token {tok.value!r} in element kind")

    def parse_relationship_kind_body(self, decl: RelationshipKindDecl) -> None:
        self.expect("{")
        for tok in self.iter_body("unexpected end of input inside relationship kind"):
            if tok.kind == "TAG":
                self.parse_tag_list(decl.tags)
            elif self.at("style"):
                self.parse_style_block(decl.style)
            elif self.at("title"):
                decl.title = self.parse_prop_string()
            elif self.at("description"):
                decl.description = self.parse_prop_string()
            elif self.at("technology"):
                decl.technology = self.parse_prop_string()
            elif self.at("link"):
                self.skip_link()
            elif self.at("{"):
                self.skip_block()
            elif self.at(";"):
                self.next()
            else:
                self.error(f"unexpected token {tok.value!r} in relationship kind")

    def parse_deployment(self, parsed: ParsedSource) -> None:
        self.expect("{")
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside deployment block")
            if tok.kind == "IDENT" and (
                self.peek(1).value == "="
                or (
                    self.peek(1).kind == "IDENT"
                    and self.peek(1).value not in ("of", "extends", "when", "else", "catch", "finally", "if")
                )
            ):
                node = self.parse_deployment_node()
                parsed.deployment_nodes.append(node)
            else:
                self.skip_line()
        self.expect("}")

    def parse_deployment_node(self) -> DeploymentNodeDecl:
        if not (self.peek().kind == "IDENT"):
            self.error("expected deployment node declaration")
        line = self.peek().line
        if self.peek(1).value == "=":
            name = self.next().value
            self.next()  # '='
            kind = self.expect_ident("deployment node kind")
        elif self.peek(1).kind == "IDENT":
            kind = self.next().value
            name = self.next().value
        else:
            self.error("expected 'name = kind' or 'kind name' for deployment node")
        node = DeploymentNodeDecl(id=name, kind=kind, line=line)
        if not self.at("{"):
            self.error("expected '{' after deployment node kind")
        self.next()
        self.parse_deployment_node_body(node)
        return node


    def parse_deployment_node_body(self, node: DeploymentNodeDecl) -> None:
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside deployment node")
            if self.at("instanceOf"):
                self.next()
                element = self.read_ref()
                node.instances.append(DeployedInstanceDecl(id=None, element=element, line=tok.line))
            elif (
                self.peek().kind == "IDENT"
                and self.peek(1).value == "="
                and self.peek(2).kind == "IDENT"
                and self.peek(2).value == "instanceOf"
            ):
                name = self.next().value
                self.next()  # '='
                if not self.at_ident("instanceOf"):
                    self.error("expected 'instanceOf' in named deployment instance")
                self.next()
                element = self.read_ref()
                inst = DeployedInstanceDecl(id=name, element=element, line=tok.line)
                if self.at("{"):
                    self.skip_block()
                node.instances.append(inst)
            elif tok.kind == "IDENT" and (
                self.peek(1).value == "="
                or (
                    self.peek(1).kind == "IDENT"
                    and self.peek(1).value not in ("of", "extends", "when", "else", "catch", "finally", "if")
                )
            ):
                node.children.append(self.parse_deployment_node())
            else:
                self.skip_line()
        self.expect("}")

    def parse_model(self, parsed: ParsedSource) -> None:
        self.expect("{")
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside model")
            if self.at(";"):
                self.next()
                continue
            if self.at("->") or self.at("<->") or self.at("-["):
                self.error("relationship at model level needs a source element")
            if tok.kind == "IDENT" and tok.value in ("extend", "extendWith"):
                self.error("'extend' is not supported by pylikec4")
            if tok.kind == "IDENT" and (
                self.peek(1).value in ("->", "<->", "-[") or self.peek(1).value == "."
            ):
                rel = self.parse_relation()
                parsed.root_relations.append(rel)
                continue
            decl = self.parse_element_decl()
            parsed.elements.append(decl)
        self.expect("}")

    def parse_element_decl(self) -> ElementDecl:
        tok = self.peek()
        if tok.kind != "IDENT":
            self.error(f"expected element declaration but found {tok.value!r}" if tok.kind != "EOF" else "unexpected end of input")
        line = tok.line
        if self.peek(1).value == "=":
            name = self.next().value
            self.next()  # '='
            kind = self.expect_ident("element kind")
        else:
            kind = self.next().value
            name = self.expect_ident("element name")
        decl = ElementDecl(name=name, kind=kind, line=line)
        strings: list[str] = []
        while self.peek().kind == "STRING":
            strings.append(self.next().value)
        if len(strings) >= 1:
            decl.title = strings[0]
        if len(strings) >= 2:
            decl.summary = strings[1]
        if len(strings) >= 3:
            decl.technology = strings[2]
        if self.at("{"):
            self.parse_element_body(decl)
        return decl

    def parse_element_body(self, decl: ElementDecl) -> None:
        self.expect("{")
        for tok in self.iter_body("unexpected end of input inside element"):
            if self.at(";"):
                self.next()
            elif tok.kind == "TAG":
                self.parse_tag_list(decl.tags)
            elif self.at("title"):
                decl.title = self.parse_prop_string()
            elif self.at("summary"):
                decl.summary = self.parse_prop_string()
            elif self.at("description"):
                decl.description = self.parse_prop_string()
            elif self.at("technology"):
                decl.technology = self.parse_prop_string()
            elif self.at("icon"):
                decl.style["icon"] = self.parse_prop_value()
            elif self.at("style") and self.peek(1).value == "{":
                self.parse_style_block(decl.style)
            elif self.at("metadata"):
                self.skip_metadata()
            elif self.at("link"):
                self.skip_link()
            elif self.at("->") or self.at("<->") or self.at("-["):
                decl.relations.append(self.parse_relation())
            elif tok.kind == "IDENT":
                nxt = self.peek(1)
                if nxt.value == "=":
                    decl.children.append(self.parse_element_decl())
                elif nxt.value in ("->", "<->", "-[") or nxt.value == ".":
                    decl.relations.append(self.parse_relation())
                elif nxt.kind == "IDENT":
                    decl.children.append(self.parse_element_decl())
                else:
                    self.error(f"unexpected token {nxt.value!r} in element body")
            else:
                self.error(f"unexpected token {tok.value!r} in element body")

    def parse_relation(self) -> RelationDecl:
        line = self.peek().line
        kind: str | None = None
        bidirectional = False
        source: str | None = None
        if self.at("->") or self.at("<->"):
            arrow = self.next().value
            bidirectional = arrow == "<->"
        elif self.at("-["):
            self.next()
            kind = self.expect_ident("relationship kind")
            self.expect("]")
            arrow_tok = self.next()
            if arrow_tok.value not in ("->", "<->"):
                self.error(f"expected '->' or '<->' but found {arrow_tok.value!r}")
            bidirectional = arrow_tok.value == "<->"
        else:
            parts = [self.expect_ident("relationship source")]
            while self.at(".") and self.peek(1).kind == "IDENT":
                self.next()
                parts.append(self.next().value)
            if self.at("->") or self.at("<->") or self.at("-["):
                source = ".".join(parts)
                if self.at("-["):
                    self.next()
                    kind = self.expect_ident("relationship kind")
                    self.expect("]")
                arrow_tok = self.next()
                if arrow_tok.value not in ("->", "<->"):
                    self.error(f"expected '->' or '<->' but found {arrow_tok.value!r}")
                bidirectional = arrow_tok.value == "<->"
            elif len(parts) == 2 and self.peek().kind == "IDENT":
                # frontend .uses backend
                source = parts[0]
                kind = parts[1]
            else:
                self.error("expected relationship arrow '->', '<->' or '-[kind]->'")
        target = self.read_ref()
        rel = RelationDecl(
            kind=kind,
            source=source,
            target=target,
            bidirectional=bidirectional,
            line=line,
        )
        strings: list[str] = []
        while self.peek().kind == "STRING":
            strings.append(self.next().value)
        if len(strings) >= 1:
            rel.title = strings[0]
        if len(strings) >= 2:
            rel.description = strings[1]
        if len(strings) >= 3:
            rel.technology = strings[2]
        while self.at_tag():
            rel.tags.append(self.next().value)
            self.accept(",")
        if self.at("{"):
            self.parse_relation_body(rel)
        return rel

    def parse_relation_body(self, rel: RelationDecl) -> None:
        self.expect("{")
        for tok in self.iter_body("unexpected end of input inside relationship"):
            if self.at(";"):
                self.next()
            elif tok.kind == "TAG":
                self.parse_tag_list(rel.tags)
            elif self.at("title"):
                rel.title = self.parse_prop_string()
            elif self.at("description"):
                rel.description = self.parse_prop_string()
            elif self.at("technology"):
                rel.technology = self.parse_prop_string()
            elif self.at("style"):
                self.parse_style_block(rel.style)
            elif self.at("metadata"):
                self.skip_metadata()
            elif self.at("link"):
                self.skip_link()
            elif self.at("navigateTo"):
                self.next()
                self.read_ref()
            elif self.at("{"):
                self.skip_block()
            else:
                self.error(f"unexpected token {tok.value!r} in relationship body")

    def parse_views(self, parsed: ParsedSource) -> None:
        self.expect("{")
        local_styles: list[StyleRule] = []
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside views")
            if self.at(";"):
                self.next()
            elif self.at("view"):
                self.next()
                parsed.views.append(self.parse_view(local_styles))
            elif self.at("dynamic"):
                self.next()
                if self.at("view"):
                    self.next()
                    parsed.views.append(self.parse_view(local_styles, kind="dynamic"))
                elif self.at("{"):
                    self.skip_block()
                else:
                    self.skip_line()
            elif self.at("deployment"):
                self.next()
                if self.at("view"):
                    self.next()
                    parsed.views.append(self.parse_view(local_styles, kind="deployment"))
                elif self.at("{"):
                    self.skip_block()
                else:
                    self.skip_line()
            elif self.at("style"):
                self.next()
                local_styles.append(self.parse_style_rule())
            elif self.at("global"):
                self.skip_global_ref()
            else:
                self.error(f"unexpected token {self.peek().value!r} in views")
        self.expect("}")

    def skip_aux_view(self, kind: str) -> None:
        # view id/of/extends header, then skip the body
        if self.peek().kind == "IDENT" and self.peek().value not in ("of", "extends"):
            self.next()
        if self.at("of"):
            self.next()
            self.read_ref()
        if self.at("extends"):
            self.next()
            self.read_ref()
        if self.at("{"):
            self.skip_block()
        else:
            self.skip_line()

    def skip_global_ref(self) -> None:
        self.expect("global")
        if self.peek().kind == "IDENT":
            self.next()
        if self.peek().kind == "IDENT":
            self.next()
        # A global style definition at views level may have targets and a block.
        if self.at("{"):
            self.skip_block()

    def parse_view(self, local_styles: list[StyleRule], kind: str = "element") -> ViewDecl:
        named = True
        view_id: str | None = None
        if self.peek().kind == "IDENT" and self.peek().value not in ("of", "extends"):
            view_id = self.next().value
        else:
            named = False
        scope = None
        extends = None
        if self.at("of"):
            self.next()
            scope = self.read_ref()
        if self.at("extends"):
            self.next()
            extends = self.read_ref()
        if view_id is None:
            self._auto_view += 1
            view_id = f"_view_{self._auto_view}"
        view = ViewDecl(
            id=view_id,
            kind=kind,
            scope=scope,
            extends=extends,
            named=named,
            local_styles=list(local_styles),
            source=self.source_name,
        )
        self.expect("{")
        self.parse_view_body(view)
        return view

    _DYNAMIC_BLOCKS = {
        "parallel",
        "par",
        "opt",
        "loop",
        "break",
        "alt",
        "try",
        "when",
        "else",
        "if",
        "catch",
        "finally",
    }

    def parse_view_body(self, view: ViewDecl) -> None:
        self._parse_view_items(view)
        self.expect("}")

    def _parse_view_items(self, view: ViewDecl) -> None:
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside view")
            if self.at(";"):
                self.next()
            elif tok.kind == "TAG":
                while self.at_tag():
                    self.next()
                    self.accept(",")
            elif self.at("title"):
                view.title = self.parse_prop_string()
            elif self.at("description"):
                view.description = self.parse_prop_string()
            elif self.at("link"):
                self.next()
                self.skip_line()
            elif self.at("variant") and view.kind == "dynamic":
                self.next()
                self.accept(":")
                value = self.read_value()
                if value not in ("diagram", "sequence"):
                    self.error(
                        f"expected variant 'diagram' or 'sequence' but found {value!r}"
                    )
                view.variant = value
            elif self.at("routing") or self.at("order") or self.at("autoLayout"):
                self.next()
                self.accept(":")
                if self.peek().kind != "EOF":
                    self.next()
            elif self.at("include") or self.at("exclude"):
                op = self.next().value
                view.predicates.extend(self.parse_predicates(op))
            elif self.at("style"):
                self.next()
                view.styles.append(self.parse_style_rule())
            elif self.at("group"):
                self.parse_group(view)
            elif self.at("global"):
                self.skip_global_ref()
            elif (
                view.kind == "dynamic"
                and tok.kind == "IDENT"
                and tok.value in self._DYNAMIC_BLOCKS
            ):
                self._parse_dynamic_block(view)
            elif view.kind == "dynamic" and tok.kind == "IDENT":
                self._parse_dynamic_step_line(view)
            else:
                self.error(f"unexpected token {self.peek().value!r} in view")

    def _parse_dynamic_block(self, view: ViewDecl) -> None:
        tok = self.peek()
        keyword = tok.value
        self.next()
        title = None
        if self.peek().kind == "STRING":
            title = self.next().value
        if not self.at("{"):
            self.error("expected '{' after dynamic block")
        self.next()
        frame = FlowFrameDecl(type=keyword, title=title, line=tok.line)
        self._frame_stack.append(frame)
        self._parse_view_items(view)
        self._frame_stack.pop()
        if self._frame_stack:
            self._frame_stack[-1].children.append(frame)
        else:
            view.frames.append(frame)
        self.expect("}")

    def _parse_dynamic_step_line(self, view: ViewDecl) -> None:
        line = self.peek().line
        current = self.read_ref()
        while self.at("->") or self.at("<-"):
            arrow = self.next().value
            nxt = self.read_ref()
            step = DynamicStepDecl(
                source=current if arrow == "->" else nxt,
                target=nxt if arrow == "->" else current,
                line=line,
            )
            strings: list[str] = []
            while self.peek().kind == "STRING":
                strings.append(self.next().value)
            if strings:
                step.title = strings[0]
            if len(strings) >= 2:
                step.description = strings[1]
            while self.at_tag():
                self.next()
                self.accept(",")
            if self.at("{"):
                self.parse_dynamic_step_body(step)
            view.steps.append(step)
            if self._frame_stack:
                self._frame_stack[-1].steps.append(step)
            current = nxt

    def parse_dynamic_step_body(self, step: DynamicStepDecl) -> None:
        self.expect("{")
        for tok in self.iter_body("unexpected end of input inside dynamic step"):
            if self.at(";"):
                self.next()
            elif tok.kind == "TAG":
                while self.at_tag():
                    self.next()
                    self.accept(",")
            elif self.at("title"):
                step.title = self.parse_prop_string()
            elif self.at("description"):
                step.description = self.parse_prop_string()
            elif self.at("style"):
                self.parse_style_block(step.style)
            elif self.at("navigateTo"):
                self.next()
                self.accept(":")
                step.navigate_to = self.read_ref()
            elif self.at("metadata"):
                self.skip_metadata()
            elif self.at("{"):
                self.skip_block()
            else:
                # notes, link and other optional step properties are accepted.
                self.skip_line()

    def parse_group(self, view: ViewDecl) -> None:
        self.expect("group")
        if self.peek().kind == "STRING":
            self.next()
        self.expect("{")
        while not self.at("}"):
            tok = self.peek()
            if tok.kind == "EOF":
                self.error("unexpected end of input inside group")
            if self.at("include") or self.at("exclude"):
                op = self.next().value
                view.predicates.extend(self.parse_predicates(op))
            elif self.at("style"):
                self.next()
                view.styles.append(self.parse_style_rule())
            elif self.at("group"):
                self.parse_group(view)
            elif self.at("global"):
                self.skip_global_ref()
            elif self.at(";"):
                self.next()
            else:
                self.error(f"unexpected token {self.peek().value!r} in group")
        self.expect("}")

    # -- predicates and selectors ------------------------------------------

    def parse_predicates(self, op: str) -> list[Predicate]:
        result = [self.parse_predicate(op)]
        while self.accept(","):
            result.append(self.parse_predicate(op))
        return result

    _STOP_WORDS = {
        "with",
        "where",
        "include",
        "exclude",
        "style",
        "group",
        "title",
        "description",
        "global",
        "link",
        "routing",
        "order",
        "autoLayout",
    }

    def _can_start_selector(self) -> bool:
        tok = self.peek()
        if tok.kind == "EOF":
            return False
        if tok.value in ("*", "**"):
            return True
        if tok.kind == "IDENT" and tok.value not in self._STOP_WORDS:
            return True
        return False

    def parse_predicate(self, op: str) -> Predicate:
        pred = Predicate(op=op)
        if self.at("->") or self.at("<->"):
            pred.is_relation = True
            self.next()
            pred.target = self.parse_selector()
        else:
            left = self.parse_selector()
            if self.at("->") or self.at("<->"):
                pred.is_relation = True
                pred.source = left
                self.next()
                if self._can_start_selector():
                    pred.target = self.parse_selector()
            else:
                pred.element = left
        if self.at("where"):
            self.next()
            pred.condition = self.parse_condition()
        if self.at("with"):
            self.next()
            pred.overrides = self.parse_style_props()
        return pred

    def parse_selector(self) -> Selector:
        tok = self.peek()
        if tok.value in ("*", "**"):
            self.next()
            return Selector("pattern", parts=(tok.value,))
        if tok.kind != "IDENT":
            self.error(f"expected selector but found {tok.value!r}" if tok.kind != "EOF" else "unexpected end of input")
        if (
            tok.value == "element"
            and self.peek(1).value == "."
            and self.peek(2).kind == "IDENT"
            and self.peek(2).value in ("kind", "tag")
            and self.peek(3).value in ("=", "==", "!=", "is")
        ):
            self.next()
            self.next()  # '.'
            prop = self.next().value
            if self.at("is"):
                self.next()
                if self.at("not"):
                    self.next()
                    op = "!="
                else:
                    op = "="
            elif self.at("=") or self.at("=="):
                self.next()
                op = "="
            elif self.at("!="):
                self.next()
                op = "!="
            else:
                self.error("expected comparison operator")
            value = self.read_value()
            if prop == "tag" and not value.startswith("#"):
                value = "#" + value
            return Selector("filter", prop=prop, op=op, value=value)
        parts = [self.next().value]
        while self.at("."):
            self.next()
            nxt = self.peek()
            if nxt.value in ("*", "**"):
                parts.append(self.next().value)
            elif nxt.kind == "IDENT":
                parts.append(self.next().value)
            else:
                self.error(f"expected selector part after '.' but found {nxt.value!r}")
        return Selector("pattern", parts=tuple(parts))

    def parse_style_rule(self) -> StyleRule:
        selectors = [self.parse_selector()]
        while self.accept(","):
            selectors.append(self.parse_selector())
        style = self.parse_style_props()
        return StyleRule(selectors=selectors, style=style)

    def parse_condition(self) -> Condition:
        return self.parse_cond_or()

    def parse_cond_or(self) -> Condition:
        left = self.parse_cond_and()
        while self.at("or"):
            self.next()
            right = self.parse_cond_and()
            left = Condition(bool_op="or", children=[left, right])
        return left

    def parse_cond_and(self) -> Condition:
        left = self.parse_cond_not()
        while self.at("and"):
            self.next()
            right = self.parse_cond_not()
            left = Condition(bool_op="and", children=[left, right])
        return left

    def parse_cond_not(self) -> Condition:
        if self.at("not"):
            self.next()
            return Condition(bool_op="not", children=[self.parse_cond_not()])
        if self.at("("):
            self.next()
            cond = self.parse_cond_or()
            self.expect(")")
            return cond
        return self.parse_cond_atom()

    def _condition_boundary(self) -> bool:
        tok = self.peek()
        if tok.kind == "EOF":
            return True
        if tok.value in (")", ",", "}", "with"):
            return True
        if tok.kind == "IDENT" and tok.value in self._STOP_WORDS:
            return True
        if tok.kind == "SYMBOL" and tok.value == "{":
            return True
        return False

    def _skip_remaining_condition_atom(self) -> None:
        while not self._condition_boundary():
            if self.at("and") or self.at("or"):
                return
            if self.at("("):
                # consume balanced parentheses
                depth = 1
                self.next()
                while depth > 0:
                    t = self.next()
                    if t.kind == "EOF":
                        self.error("unexpected end of input in condition")
                    if t.value == "(":
                        depth += 1
                    elif t.value == ")":
                        depth -= 1
            elif self.at("{"):
                self.skip_block()
            else:
                self.next()

    def parse_cond_atom(self) -> Condition:
        prop = self.expect_ident("condition property")
        if prop in ("kind", "tag"):
            if self.at("is"):
                self.next()
                if self.at("not"):
                    self.next()
                    op = "!="
                else:
                    op = "="
            elif self.at("==") or self.at("="):
                self.next()
                op = "="
            elif self.at("!="):
                self.next()
                op = "!="
            else:
                self.error("expected 'is', '==', '=' or '!=' in condition")
            value = self.read_value()
            if prop == "tag" and not value.startswith("#"):
                value = "#" + value
            return Condition(prop=prop, op=op, value=value)
        # Unsupported atom (e.g. metadata filter): consume it and keep the rest.
        self._skip_remaining_condition_atom()
        return Condition(prop="always", op="=", value="")


def parse_source(text: str, source_name: str | None = None) -> ParsedSource:
    """Parse LikeC4 source text into a :class:`ParsedSource`."""
    tokens = tokenize(text, source_name)
    return Parser(tokens, source_name).parse()
