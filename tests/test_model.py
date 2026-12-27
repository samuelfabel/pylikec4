from __future__ import annotations

from pathlib import Path

import pytest

from conftest import SAAS_C4, SIMPLE_C4, TUTORIAL_C4
from pylikec4 import LikeC4Project, ModelError, ViewError
from pylikec4.parser import parse_source
from pylikec4.model import compile_parsed

ROOT = Path(__file__).resolve().parents[1]


def test_compile_tutorial_model():
    project = LikeC4Project.from_source(TUTORIAL_C4)
    assert list(project.elements) == [
        "customer",
        "saas",
        "saas.ui",
        "saas.backend",
    ]
    customer = project.elements["customer"]
    assert customer.title == "Customer"
    assert customer.tags == ()
    saas = project.elements["saas"]
    assert saas.parent is None and saas.children == ["saas.ui", "saas.backend"]
    ui = project.elements["saas.ui"]
    assert ui.parent == "saas"
    assert ui.tags == ("ui", "warn")
    assert ui.style["shape"] == "browser"
    rels = [(r.source, r.target, r.title) for r in project.relationships]
    assert rels == [
        ("saas.ui", "saas.backend", "fetches via HTTPS"),
        ("customer", "saas.ui", "opens in browser"),
        ("customer", "saas", "enjoys our product"),
    ]
    assert project.default_view_id == "index"


def test_compile_saas_example_with_sourceless_relation_and_kind_style():
    project = LikeC4Project.from_source(SAAS_C4)
    customer = project.elements["customer"]
    # style inherited from the actor kind
    assert customer.style["shape"] == "person"
    db = project.elements["saas.db"]
    assert db.style["shape"] == "storage"
    assert db.style["icon"] == "tech:postgresql"
    rels = {(r.source, r.target): r.title for r in project.relationships}
    assert rels[("saas.backend", "saas.db")] == "reads/writes"
    assert rels[("customer", "saas.ui")] == "opens in browser"


def test_default_index_view_is_synthesized_without_views():
    project = LikeC4Project.from_source(SIMPLE_C4)
    assert project.view_ids == ["index"]
    view = project.evaluate_view()
    assert view.elements == ["user", "cloud", "other"]


def test_resolution_bubbling_unique_and_partial_fqn():
    project = LikeC4Project.from_source(
        """
        specification { element service element component }
        model {
          s1 = service 'S1' { api = component 'API' }
          s2 = service 'S2' { web = component 'Web' }
          s2.web -> api 'bubbles'
          s2.web -> s1.api 'full'
        }
        """
    )
    rels = [(r.source, r.target) for r in project.relationships]
    assert rels == [("s2.web", "s1.api"), ("s2.web", "s1.api")]


def test_resolution_ambiguous_reference_errors():
    with pytest.raises(ModelError, match="ambiguous"):
        LikeC4Project.from_source(
            """
            specification { element service element component }
            model {
              s1 = service 'S1' { api = component 'API' }
              s2 = service 'S2' { api = component 'API' }
              s1 -> api
            }
            """
        )


def test_unknown_kind_and_duplicate_element_and_duplicate_view_errors():
    with pytest.raises(ModelError, match="unknown kind"):
        LikeC4Project.from_source(
            "specification { element system } model { a = component 'A' }"
        )
    with pytest.raises(ModelError, match="duplicate element"):
        LikeC4Project.from_source(
            "specification { element system } model { a = system a = system }"
        )
    with pytest.raises(ModelError, match="duplicate view"):
        LikeC4Project.from_source(
            "specification { element system } model { a = system } views { view v { include * } view v { include * } }"
        )


def test_unknown_view_raises_view_error():
    project = LikeC4Project.from_source(SIMPLE_C4)
    with pytest.raises(ViewError, match="unknown view"):
        project.render_svg("missing")


def test_this_it_and_relationship_kind_inheritance():
    project = LikeC4Project.from_source(
        """
        specification {
          element component
          relationship async {
            #tcp
            title 'Asynchronous'
            technology 'Kafka'
            style { line dotted color amber }
          }
          tag tcp
        }
        model {
          a = component 'A' {
            b = component 'B'
            -> b 'nested source'
            b -> this 'back to parent'
          }
          a -[async]-> a.b
        }
        """
    )
    assert [(r.source, r.target, r.title) for r in project.relationships] == [
        ("a", "a.b", "nested source"),
        ("a.b", "a", "back to parent"),
        ("a", "a.b", "Asynchronous"),
    ]
    async_rel = project.relationships[2]
    assert async_rel.kind == "async"
    assert async_rel.tags == ("tcp",)
    assert async_rel.technology == "Kafka"
    assert async_rel.style == {"line": "dotted", "color": "amber"}


def test_merge_multiple_sources_and_files(tmp_path):
    (tmp_path / "spec.c4").write_text(
        "specification { element system element component }", encoding="utf-8"
    )
    (tmp_path / "model.c4").write_text(
        "model { a = system 'A' { b = component 'B' } }", encoding="utf-8"
    )
    (tmp_path / "views.c4").write_text(
        "views { view index { include * } }", encoding="utf-8"
    )
    project = LikeC4Project.from_dir(tmp_path)
    assert set(project.elements) == {"a", "a.b"}
    assert project.view_ids == ["index"]

    merged = LikeC4Project.from_sources(
        {
            "one.c4": "specification { element system } model { a = system 'A' }",
            "two.c4": "model { b = system 'B' } views { view v { include * } }",
        }
    )
    assert set(merged.elements) == {"a", "b"}
    assert merged.view_ids == ["v"]


def test_from_files_examples():
    project = LikeC4Project.from_files(
        [ROOT / "examples" / "tutorial" / "tutorial.c4"]
    )
    assert "index" in project.views

    with pytest.raises(ModelError):
        LikeC4Project.from_dir(ROOT / "does-not-exist")


def test_compile_parsed_rejects_root_sourceless_relation_via_ast():
    parsed = parse_source("specification { element system } model { }")
    from pylikec4.parser import RelationDecl

    parsed.root_relations.append(RelationDecl(kind=None, source=None, target="x"))
    with pytest.raises(ModelError, match="needs a source"):
        compile_parsed([parsed])


def test_deployment_model_nodes_and_instances():
    project = LikeC4Project.from_source(
        """
        specification { deploymentNode vm element system }
        model { system api }
        deployment {
          vm vm1 {
            instanceOf api
          }
        }
        views { deployment view dep { include * } }
        """
    )
    assert set(project.deployment_elements) == {"vm1", "vm1.api"}
    view = project.evaluate_view("dep")
    assert view.elements == ["vm1", "vm1.api"]


def test_nested_deployment_nodes_are_nested_in_deployment_view():
    project = LikeC4Project.from_source(
        """
        specification {
          deploymentNode environment
          deploymentNode vm
          element system
        }
        model { system api }
        deployment {
          environment prod {
            vm vm1 {
              user_app = instanceOf api
            }
          }
        }
        views { deployment view dep { include * } }
        """
    )
    assert project.deployment_elements["prod"].parent is None
    assert project.deployment_elements["prod.vm1"].parent == "prod"
    assert project.deployment_elements["prod.vm1.user_app"].parent == "prod.vm1"
    view = project.evaluate_view("dep")
    assert view.elements == ["prod", "prod.vm1", "prod.vm1.user_app"]
