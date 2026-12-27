from __future__ import annotations

import pytest

from conftest import SIMPLE_C4, TUTORIAL_C4
from pylikec4 import ParseError
from pylikec4.parser import Selector, parse_source


def test_parse_tutorial_specification():
    parsed = parse_source(TUTORIAL_C4)
    kinds = [k.name for k in parsed.element_kinds]
    assert kinds == ["actor", "system", "component"]
    tags = {t.name: t.color for t in parsed.tags}
    assert tags["ui"] == "#33B074"
    assert tags["version1"] == "#D6409F"
    assert tags["warn"] is None


def test_parse_tutorial_model_tree_and_relations():
    parsed = parse_source(TUTORIAL_C4)
    roots = {e.name: e for e in parsed.elements}
    assert set(roots) == {"customer", "saas"}
    saas = roots["saas"]
    assert saas.kind == "system"
    assert saas.title == "Our SaaS"
    assert saas.tags == ["version1"]
    children = {c.name: c for c in saas.children}
    assert set(children) == {"ui", "backend"}
    ui = children["ui"]
    assert ui.tags == ["ui", "warn"]
    assert ui.style["shape"] == "browser"
    assert ui.style["icon"] == "tech:nextjs-icon"
    assert [c.name for c in saas.children] == ["ui", "backend"]
    # ui -> backend is nested inside saas
    rel = saas.relations[0]
    assert (rel.source, rel.target, rel.title) == ("ui", "backend", "fetches via HTTPS")
    # customer -> ui (bubbling reference) lives at model level
    root_rels = [(r.source, r.target, r.title) for r in parsed.root_relations]
    assert root_rels == [
        ("customer", "ui", "opens in browser"),
        ("customer", "saas", "enjoys our product"),
    ]
    assert roots["customer"].description.strip() == "The regular customer of the system"
    assert "Implements business logic" in children["backend"].description


def test_parse_views_and_style_rules():
    parsed = parse_source(TUTORIAL_C4)
    views = {v.id: v for v in parsed.views}
    assert set(views) == {"index", "saas"}
    assert views["index"].title == "Landscape view"
    assert views["saas"].scope == "saas"
    assert views["saas"].predicates[0].element == Selector("pattern", parts=("*",))
    assert views["saas"].styles[0].style == {"opacity": "25%"}
    assert views["saas"].styles[1].selectors == [
        Selector("pattern", parts=("customer",))
    ]


def test_parse_spec_element_properties_and_colors():
    parsed = parse_source(
        """
        specification {
          color brand #123456
          element service {
            #backend
            style {
              color brand
              shape cylinder
            }
            title 'Service kind'
            description 'Default description'
            technology 'Python'
          }
          relationship async {
            #tcp
            title 'Asynchronous'
            technology 'Kafka'
            style {
              line dotted
              color amber
            }
          }
        }
        model {
          a = service 'A'
          b = service 'B'
          a -[async]-> b 'publishes'
        }
        """
    )
    assert parsed.colors["brand"] == "#123456"
    kind = parsed.element_kinds[0]
    assert kind.tags == ["backend"]
    assert kind.style == {"color": "brand", "shape": "cylinder"}
    assert kind.title == "Service kind"
    assert kind.description == "Default description"
    rel_kind = parsed.relationship_kinds[0]
    assert rel_kind.style == {"line": "dotted", "color": "amber"}
    rel = parsed.root_relations[0]
    assert rel.kind == "async"
    assert rel.source == "a"
    assert rel.target == "b"
    assert rel.title == "publishes"


def test_parse_relation_forms():
    parsed = parse_source(
        """
        specification {
          element service
          relationship uses
        }
        model {
          a = service 'A'
          b = service 'B'
          c = service 'C' {
            -> b 'to b'
          }
          a <-> b 'sync'
          a .uses c 'via uses'
          a -[uses]-> b 'via kind'
          a -> b 'title' 'description' 'tech'
        }
        """
    )
    root_rels = parsed.root_relations
    assert root_rels[0].bidirectional is True
    assert root_rels[0].title == "sync"
    assert root_rels[1].kind == "uses" and root_rels[1].source == "a" and root_rels[1].target == "c"
    assert root_rels[2].kind == "uses" and root_rels[2].target == "b"
    assert root_rels[3].description == "description"
    assert root_rels[3].technology == "tech"
    c_rel = parsed.elements[2].relations[0]
    assert c_rel.source is None and c_rel.target == "b" and c_rel.title == "to b"


def test_parse_strings_triple_quotes_comments_and_escapes():
    parsed = parse_source(
        '''
        /* block comment */
        specification { element system }
        model {
          sys = system "It's \\"quoted\\"" {
            description """
            # Markdown
            Multi-line description
            """
          }
          // line comment
          other = system 'Other'
          sys -> other 'a\\'b'
        }
        '''
    )
    sys_decl = parsed.elements[0]
    assert sys_decl.title == "It's \"quoted\""
    assert "Multi-line description" in sys_decl.description
    assert parsed.root_relations[0].title == "a'b"


def test_parse_predicates_selectors_where_style_with_and_group():
    parsed = parse_source(
        """
        specification { element system element component }
        model {
          sys = system 'Sys' {
            a = component 'A'
            b = component 'B'
          }
        }
        views {
          style * { opacity 10% }
          view v {
            include sys.*, element.kind = component
            exclude element.tag = #deprecated
            include -> sys.b where kind is component
            include sys.a with { color amber }
            include * where not ( tag is #legacy or tag is #old ) and tag is not #v2
            style sys.a , element.tag != #warn { color green }
            group 'Group' {
              include sys.b
            }
          }
        }
        """
    )
    view = parsed.views[0]
    assert len(view.local_styles) == 1
    assert view.local_styles[0].style == {"opacity": "10%"}
    preds = view.predicates
    assert preds[0].op == "include" and not preds[0].is_relation
    assert preds[0].element == Selector("pattern", parts=("sys", "*"))
    assert preds[1].element == Selector("filter", prop="kind", op="=", value="component")
    assert preds[2].element == Selector("filter", prop="tag", op="=", value="#deprecated")
    assert preds[3].is_relation and preds[3].source is None
    assert preds[3].target == Selector("pattern", parts=("sys", "b"))
    assert preds[3].condition.prop == "kind" and preds[3].condition.value == "component"
    assert preds[4].element == Selector("pattern", parts=("sys", "a"))
    assert preds[4].overrides == {"color": "amber"}
    assert preds[5].condition.bool_op == "and"
    # group predicate is flattened into the view
    assert preds[6].element == Selector("pattern", parts=("sys", "b"))
    assert len(view.styles) == 1
    assert view.styles[0].selectors[1] == Selector(
        "filter", prop="tag", op="!=", value="#warn"
    )


def test_parse_dynamic_and_deployment_views():
    parsed = parse_source(
        """
        specification { element system }
        global {
          style mute * { color muted }
        }
        deployment {
          node n { instanceOf sys }
        }
        model { sys = system 'Sys' }
        views {
          global style mute
          dynamic view seq { sys -> sys 'loop' }
          deployment view dep { include * }
          view main { include * }
        }
        """
    )
    assert [v.id for v in parsed.views] == ["seq", "dep", "main"]
    assert parsed.views[0].kind == "dynamic"
    assert parsed.views[1].kind == "deployment"
    assert parsed.views[2].kind == "element"


def test_parse_dynamic_view_steps_variant_and_blocks():
    parsed = parse_source(
        """
        specification { element component }
        model { a = component 'A' b = component 'B' c = component 'C' }
        views {
          dynamic view seq {
            title 'Flow'
            variant sequence
            include c, b
            a -> b 'one' -> c
            b <- c 'back'
            a -> a { title 'self' navigateTo other }
            parallel {
              b -> c 'in parallel'
            }
            style * { opacity 50% }
          }
        }
        """
    )
    view = parsed.views[0]
    assert view.id == "seq" and view.kind == "dynamic"
    assert view.variant == "sequence"
    assert view.title == "Flow"
    assert [p.element.parts for p in view.predicates] == [("c",), ("b",)]
    assert [(s.source, s.target, s.title) for s in view.steps] == [
        ("a", "b", "one"),
        ("b", "c", None),
        ("c", "b", "back"),
        ("a", "a", "self"),
        ("b", "c", "in parallel"),
    ]
    assert view.steps[3].navigate_to == "other"
    assert view.styles and view.styles[0].style == {"opacity": "50%"}


def test_parse_unnamed_view_gets_generated_id():
    parsed = parse_source("specification { element system } model { s = system } views { view of s { include * } }")
    view = parsed.views[0]
    assert view.named is False
    assert view.scope == "s"
    assert view.id.startswith("_view_")


def test_parse_errors():
    with pytest.raises(ParseError):
        parse_source("notakeyword { }")
    with pytest.raises(ParseError):
        parse_source("specification { element system } model { a = system 'unterminated }")
    with pytest.raises(ParseError):
        parse_source("specification { element system } model { -> x }")
    err = parse_source
    with pytest.raises(ParseError) as excinfo:
        err("specification { element system } model { a = system { unknown ! } }")
    assert "line" or excinfo.value.line == 1


def test_parse_simple_model_views_default_missing_views():
    parsed = parse_source(SIMPLE_C4)
    assert len(parsed.views) == 0
    assert [e.name for e in parsed.elements] == ["user", "cloud", "other"]


def test_parse_deployment_nodes_simple_syntax():
    parsed = parse_source(
        """
        specification { deploymentNode vm element system }
        model { system api }
        deployment {
          vm vm1 {
            instanceOf api
          }
        }
        """
    )
    assert len(parsed.deployment_nodes) == 1
    node = parsed.deployment_nodes[0]
    assert node.id == "vm1"
    assert node.kind == "vm"
    assert len(node.instances) == 1
    assert node.instances[0].element == "api"


def test_parse_deployment_nodes_name_equals_kind_syntax():
    parsed = parse_source(
        """
        specification { deploymentNode vm element system }
        model { system api }
        deployment {
          vm1 = vm {
            instanceOf api
          }
        }
        """
    )
    assert len(parsed.deployment_nodes) == 1
    node = parsed.deployment_nodes[0]
    assert node.id == "vm1"
    assert node.kind == "vm"
    assert len(node.instances) == 1
    assert node.instances[0].element == "api"


def test_parse_nested_deployment_nodes():
    parsed = parse_source(
        """
        specification {
          deploymentNode environment
          deploymentNode vm
          element system
        }
        model { system api }
        deployment {
          environment prod {
            zone eu {
              vm1 = vm {
                instanceOf api
              }
            }
            vm vm2 {
              app = instanceOf api
            }
          }
        }
        """
    )
    assert len(parsed.deployment_nodes) == 1
    prod = parsed.deployment_nodes[0]
    assert prod.id == "prod" and prod.kind == "environment"
    assert [child.id for child in prod.children] == ["eu", "vm2"]
    eu = prod.children[0]
    assert eu.id == "eu" and eu.kind == "zone"
    assert [child.id for child in eu.children] == ["vm1"]
    assert eu.children[0].kind == "vm"
    assert eu.children[0].instances[0].element == "api"
    vm2 = prod.children[1]
    assert vm2.instances[0].id == "app"
    assert vm2.instances[0].element == "api"


def test_parse_dynamic_flow_frames():
    parsed = parse_source(
        """
        specification { element system }
        model { a = system 'A' b = system 'B' c = system 'C' }
        views {
          dynamic view flow {
            a -> b 'one'
            parallel 'p' {
              b -> c 'p1'
            }
            opt 'o' {
              a -> b 'o1'
            }
            alt 'alt' {
              when 'w' {
                a -> b 'w1'
              }
              else 'e' {
                b -> c 'e1'
              }
            }
          }
        }
        """
    )
    view = parsed.views[0]
    assert [f.type for f in view.frames] == ["parallel", "opt", "alt"]
    assert view.frames[0].title == "p"
    assert [(s.source, s.target) for s in view.frames[0].steps] == [("b", "c")]
    alt = view.frames[2]
    assert [c.type for c in alt.children] == ["when", "else"]
    assert [c.title for c in alt.children] == ["w", "e"]
    assert [(s.source, s.target) for s in alt.children[0].steps] == [("a", "b")]
    assert [(s.source, s.target) for s in alt.children[1].steps] == [("b", "c")]
