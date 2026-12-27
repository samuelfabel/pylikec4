from __future__ import annotations

import pytest

from conftest import SAAS_C4, SIMPLE_C4, TUTORIAL_C4
from pylikec4 import LikeC4Project, ViewError


def test_tutorial_index_view_derives_and_merges_edges():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    view = project.evaluate_view()
    assert view.title == "Landscape view"
    assert view.elements == ["customer", "saas"]
    assert len(view.edges) == 1
    edge = view.edges[0]
    assert (edge.source, edge.target) == ("customer", "saas")
    assert edge.title == "[...]"
    assert set(view.styles) == {"customer", "saas"}


def test_tutorial_scoped_view_brings_related_top_level_element():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    view = project.evaluate_view("saas")
    assert view.elements == ["saas", "saas.ui", "saas.backend", "customer"]
    edges = {(e.source, e.target): e.title for e in view.edges}
    assert edges == {
        ("customer", "saas.ui"): "opens in browser",
        ("customer", "saas"): "enjoys our product",
        ("saas.ui", "saas.backend"): "fetches via HTTPS",
    }
    assert view.styles["customer"]["opacity"] == "25%"
    assert view.styles["customer"]["color"] == "muted"
    assert view.styles["saas.ui"]["opacity"] == "25%"


def test_saas_example_views():
    project = LikeC4Project.from_source(SAAS_C4)
    overview = project.evaluate_view("overview")
    assert overview.elements == ["customer", "saas"]
    scoped = project.evaluate_view("saas")
    assert "saas.db" in scoped.elements
    edges = {(e.source, e.target): e.title for e in scoped.edges}
    assert edges[("saas.backend", "saas.db")] == "reads/writes"
    assert edges[("customer", "saas.ui")] == "opens in browser"


def test_include_wildcards_and_exclude():
    project = LikeC4Project.from_source(SIMPLE_C4)
    base = project
    base.views["children"] = type(base.views["index"])(
        id="children", named=True
    )
    from pylikec4.parser import Predicate, Selector

    base.views["children"].predicates = [
        Predicate(op="include", element=Selector("pattern", parts=("cloud", "*")))
    ]
    view = base.evaluate_view("children")
    assert view.elements == ["cloud.api", "cloud.web", "cloud.db"]
    edges = {(e.source, e.target) for e in view.edges}
    assert edges == {("cloud.web", "cloud.api"), ("cloud.api", "cloud.db")}

    base.views["descendants"] = type(base.views["index"])(id="descendants", named=True)
    base.views["descendants"].predicates = [
        Predicate(op="include", element=Selector("pattern", parts=("cloud", "**")))
    ]
    view = base.evaluate_view("descendants")
    assert view.elements == ["cloud.api", "cloud.web", "cloud.db"]

    base.views["expanded"] = type(base.views["index"])(id="expanded", named=True)
    base.views["expanded"].predicates = [
        Predicate(op="include", element=Selector("pattern", parts=("cloud", "_")))
    ]
    view = base.evaluate_view("expanded")
    assert view.elements == ["cloud", "cloud.api", "cloud.web", "cloud.db"]

    base.views["scoped"] = type(base.views["index"])(
        id="scoped", named=True, scope="cloud"
    )
    base.views["scoped"].predicates = [
        Predicate(op="include", element=Selector("pattern", parts=("*",)))
    ]
    view = base.evaluate_view("scoped")
    assert view.elements[:4] == ["cloud", "cloud.api", "cloud.web", "cloud.db"]
    assert "user" in view.elements
    edges = {(e.source, e.target) for e in view.edges}
    assert ("user", "cloud.web") in edges
    assert ("cloud.web", "cloud.api") in edges

    base.views["excluded"] = type(base.views["index"])(id="excluded", named=True)
    base.views["excluded"].predicates = [
        Predicate(op="include", element=Selector("pattern", parts=("*",))),
        Predicate(op="exclude", element=Selector("pattern", parts=("other",))),
    ]
    view = base.evaluate_view("excluded")
    assert view.elements == ["user", "cloud"]
    assert {(e.source, e.target) for e in view.edges} == {("user", "cloud")}


def test_exclude_container_removes_descendants():
    project = LikeC4Project.from_source(
        """
        specification { element system element component }
        model {
          sys = system 'Sys' {
            a = component 'A'
            b = component 'B'
            a -> b
          }
          other = system 'Other'
        }
        views {
          view v {
            include sys.*
            exclude sys
            include sys
          }
        }
        """
    )
    view = project.evaluate_view("v")
    assert view.elements == ["sys"]
    assert view.edges == []


def test_filters_and_where_conditions():
    project = LikeC4Project.from_source(
        """
        specification {
          element system
          element component
          tag deprecated
          tag v1
        }
        model {
          sys = system 'Sys' {
            #v1
            a = component 'A' { #deprecated }
            b = component 'B'
            c = component 'C'
          }
        }
        views {
          view by_kind {
            include element.kind = component
            exclude element.tag = #deprecated
          }
          view by_where {
            include element.kind = component where tag is not #deprecated
          }
          view by_where_expr {
            include sys.* where not ( tag is #deprecated or tag is #other ) and kind is component
          }
          view by_tag {
            include element.tag = #v1
          }
        }
        """
    )
    assert project.evaluate_view("by_kind").elements == ["sys.b", "sys.c"]
    assert project.evaluate_view("by_where").elements == ["sys.b", "sys.c"]
    assert project.evaluate_view("by_where_expr").elements == ["sys.b", "sys.c"]
    assert project.evaluate_view("by_tag").elements == ["sys"]


def test_relation_predicates_include_exclude_and_outgoing():
    project = LikeC4Project.from_source(
        """
        specification { element actor element system element component }
        model {
          user = actor 'User'
          cloud = system 'Cloud' {
            api = component 'API'
            web = component 'Web'
            db = component 'DB'
            web -> api
            api -> db
          }
          user -> web 'opens'
        }
        views {
          view related {
            include user -> cloud.*
          }
          view incoming {
            include user
            include -> cloud.api
          }
          view outgoing {
            include user ->
          }
          view excluded_relation {
            include *
            exclude user -> cloud.web
          }
        }
        """
    )
    related = project.evaluate_view("related")
    assert related.elements == ["user", "cloud.api", "cloud.web", "cloud.db"]
    incoming = project.evaluate_view("incoming")
    assert set(incoming.elements) == {"user", "cloud.web", "cloud.api"}
    outgoing = project.evaluate_view("outgoing")
    assert set(outgoing.elements) == {"user", "cloud.web"}
    excluded = project.evaluate_view("excluded_relation")
    assert excluded.elements == ["user", "cloud"]
    assert excluded.edges == []


def test_multiple_relationships_and_relation_overrides():
    project = LikeC4Project.from_source(
        """
        specification { element component }
        model {
          a = component 'A'
          b = component 'B'
          a -> b 'one'
          a -> b 'two'
        }
        views {
          view merged {
            include *
          }
          view separate {
            include * 
            include a -> b with { multiple true }
          }
          view renamed {
            include *
            include a -> b with { title 'custom' color red }
          }
        }
        """
    )
    merged = project.evaluate_view("merged")
    assert [e.title for e in merged.edges] == ["[...]"]
    separate = project.evaluate_view("separate")
    assert [e.title for e in separate.edges] == ["one", "two"]
    renamed = project.evaluate_view("renamed")
    assert [e.title for e in renamed.edges] == ["custom"]
    assert renamed.edges[0].style["color"] == "red"


def test_style_order_and_include_overrides_last():
    project = LikeC4Project.from_source(
        """
        specification { element component tag warned }
        model {
          a = component 'A' { #warned style { color gray } }
          b = component 'B'
          a -> b
        }
        views {
          style * { opacity 10% }
          view v {
            include *
            style * { color red }
            style a { color green }
            style element.tag = #warned { color amber }
            include a with { color blue size large }
          }
        }
        """
    )
    view = project.evaluate_view("v")
    assert view.styles["a"]["color"] == "blue"
    assert view.styles["a"]["size"] == "large"
    assert view.styles["a"]["opacity"] == "10%"
    assert view.styles["b"]["color"] == "red"
    assert view.styles["b"]["opacity"] == "10%"


def test_inheritance_with_extends():
    project = LikeC4Project.from_source(
        """
        specification { element component }
        model {
          a = component 'A'
          b = component 'B'
          c = component 'C'
          a -> b
        }
        views {
          view base of a {
            include base_only
          }
          view base2 {
            title 'Base'
            include a, b
          }
          view child extends base2 {
            include c
            style * { color green }
          }
          view scoped_base of a { include * }
          view scoped_child extends scoped_base { style * { opacity 20% } }
        }
        """
    )
    child = project.evaluate_view("child")
    assert child.title == "Base"
    assert child.elements == ["a", "b", "c"]
    assert child.styles["a"]["color"] == "green"
    scoped_child = project.evaluate_view("scoped_child")
    assert set(scoped_child.elements) == {"a", "b"}
    assert scoped_child.styles["a"]["opacity"] == "20%"


def test_dynamic_view_steps_include_and_derived_labels():
    project = LikeC4Project.from_source(
        """
        specification { element actor element component }
        model {
          user = actor 'User'
          sys = component 'Sys' {
            web = component 'Web'
            api = component 'API'
            web -> api 'calls'
          }
          user -> web 'opens'
        }
        views {
          dynamic view flow {
            title 'Flow'
            user -> web
            web -> api
            web <- api 'returns'
            api -> api 'loops'
            include sys
            style sys { color muted }
          }
          dynamic view seq {
            variant sequence
            user -> web -> api
          }
        }
        """
    )
    flow = project.evaluate_view("flow")
    assert flow.kind == "dynamic" and flow.variant is None
    assert flow.title == "Flow"
    assert flow.elements == ["sys", "user", "sys.web", "sys.api"]
    assert [(s.source, s.target, s.title) for s in flow.steps] == [
        ("user", "sys.web", "opens"),
        ("sys.web", "sys.api", "calls"),
        ("sys.api", "sys.web", "returns"),
        ("sys.api", "sys.api", "loops"),
    ]
    assert flow.styles["sys"]["color"] == "muted"
    edges = {(e.source, e.target): e.title for e in flow.edges}
    assert edges[("user", "sys.web")] == "1. opens"
    assert edges[("sys.web", "sys.api")] == "2. calls"
    assert edges[("sys.api", "sys.web")] == "3. returns"
    assert edges[("sys.api", "sys.api")] == "4. loops"

    seq = project.evaluate_view("seq")
    assert seq.variant == "sequence"
    assert [(s.source, s.target) for s in seq.steps] == [
        ("user", "sys.web"),
        ("sys.web", "sys.api"),
    ]


def test_dynamic_view_unknown_reference_raises_view_error():
    project = LikeC4Project.from_source(
        "specification { element component } model { a = component 'A' } "
        "views { dynamic view d { a -> missing } }"
    )
    with pytest.raises(ViewError, match="missing"):
        project.evaluate_view("d")


def test_view_errors():
    project = LikeC4Project.from_source(
        "specification { element system } model { a = system } views { view v { include * } }"
    )
    from pylikec4.parser import ViewDecl

    project.views["bad_ext"] = ViewDecl(id="bad_ext", extends="missing")
    with pytest.raises(ViewError, match="extends unknown view"):
        project.evaluate_view("bad_ext")
    project.views["bad_scope"] = ViewDecl(id="bad_scope", scope="nope")
    with pytest.raises(ViewError, match="cannot resolve scope"):
        project.evaluate_view("bad_scope")
    project.views["loop1"] = ViewDecl(id="loop1", extends="loop2")
    project.views["loop2"] = ViewDecl(id="loop2", extends="loop1")
    with pytest.raises(ViewError, match="circular"):
        project.evaluate_view("loop1")
