# pylikec4

`pylikec4` compiles [LikeC4](https://likec4.dev/) models and renders their views as SVG with **pure Python**.
It does not need Node.js, `npx`, the `likec4` CLI or Graphviz.

It is a Python alternative to the build step of [mkdocs-likec4](https://github.com/doubleSlashde/mkdocs-likec4):
same `likec4-view` blocks in Markdown, same options, but the diagram is rendered to inline SVG
instead of running `npx likec4 codegen webcomponent`.

## Install

```sh
pip install -e .
# with the MkDocs plugin:
pip install -e ".[mkdocs]"
```

No runtime dependencies. Python 3.10+.

## Python API

```python
from pylikec4 import LikeC4Project, compile, render_svg

# from one source string
svg = render_svg("""
specification {
  element actor
  element system
  element component
}

model {
  user = actor 'User'
  docs = system 'Docs' {
    plugin = component 'markdown-docs'
  }
  user -> plugin 'opens the Documentation tab'
}

views {
  view index {
    include *
  }
}
""")

# from files or a directory
project = LikeC4Project.from_dir("examples/tutorial")
project.view_ids                    # ['index', 'saas']
project.elements                    # ordered dict of FQN -> Element
project.relationships               # list of Relationship
view = project.evaluate_view("saas")  # ResolvedView (elements, edges, styles)
svg = project.render_svg("saas", color_scheme="auto")  # auto | light | dark
html = project.render_html("saas", standalone=False)  # <figure> with the SVG
```

`LikeC4Project.from_source()`, `from_sources({name: text})`, `from_files([...])` and `from_dir(path)`
all compile to the same model. Multiple `.c4` / `.likec4` files are merged.

## CLI

```sh
pylikec4 views examples/tutorial
pylikec4 validate examples/tutorial
pylikec4 render examples/tutorial --view saas --format svg -o saas.svg
pylikec4 render examples/tutorial --format html --scheme dark -o index.html
```

`render` without `--view` uses the `index` view (or the first view).

## MkDocs plugin

Enable the plugin in `mkdocs.yml`:

```yaml
plugins:
  - search
  - likec4:
      color_scheme: auto  # auto | light | dark
```

Then embed a view in any Markdown page:

````markdown
```likec4-view
index
```
````

Options on the fence line are the same as mkdocs-likec4:

````markdown
```likec4-view project=myproject color-scheme=dark browser=false dynamic-variant=diagram
saas
```
````

- `project=NAME` selects the LikeC4 project. The plugin discovers `likec4.config.json` files
  (`{"name": "..."}`) under `docs_dir` and, without the option, uses the nearest project for the page.
- `color-scheme=auto` renders light and dark palettes with a `prefers-color-scheme` media query.
- `browser` is accepted for compatibility. The SVG is static, so pan/zoom/browser overlays are not included.
- `dynamic-variant=sequence` logs a warning and renders the diagram (`dynamic view` is not supported).

The plugin compiles the `.c4` / `.likec4` files of the project directory, caches them between
build passes and recompiles when a file changes. If a view fails, the code block is kept as-is and a
warning is logged; the build does not fail.

## Supported LikeC4 subset

Supported:

- `specification`: `element` kinds with styles, tags, `title`, `description`, `technology`, `notation`;
  `relationship` kinds with styles and default properties; `tag` (with `color`); `color` (hex, `rgb`, `rgba`).
- `model`: `name = kind`, `kind name`, optional inline `'title' 'summary' 'technology'`, nested elements,
  `title`, `summary`, `description` (including triple-quoted Markdown), `technology`, `icon`, `style`,
  `#tags`, `link`, `metadata` (parsed and ignored), relationships `->`, `<->`, `-[kind]->`, `.kind`,
  sourceless `-> target` inside an element, `it`/`this`, nested relationship bodies, relationship `style`.
- References: lexical scoping like LikeC4, hoisting/bubbling of unique names, full and partial
  fully-qualified names (`a.b`, `b.c`). Ambiguous or missing references raise `ModelError`.
- `views`:
  - `view [id] [of scope] [extends base]`, unnamed views, `title`, `description`
  - `include` / `exclude` with `*`, `**`, `name`, `a.b`, `a.*`, `a.**`, `a._`,
    `element.kind =/!= value`, `element.tag =/!= #tag`
  - `where` conditions with `kind`/`tag`, `is`, `is not`, `==`, `!=`, `and`, `or`, `not`, parentheses
  - relationship predicates: `A -> B`, `A <-> B`, `-> B`, `A ->`, `* -> *`, and `exclude` of them
  - `with { ... }` view overrides for elements and relationships (including `multiple true` and `title`)
  - `style` rules in a view and shared `style` rules in a `views` block
  - relation merging for derived relations, `[...]` label when merged titles differ
- Rendering: nested visible elements as containers, layered layout, curved edges with labels,
  shapes `rectangle`, `browser`, `component`, `storage`/`cylinder`, `queue`, `person`, `document`, `bucket`,
  named colors, custom colors, hex colors, `opacity`, `line` (`solid`, `dashed`, `dotted`), bidirectional arrows.

Accepted and skipped (no error):

- `deployment` blocks, `deployment view`, `dynamic view`, `global` blocks/styles, `import`,
  `metadata`, `link` values, `navigateTo`, `group` (its predicates are flattened into the view).
- `extend` of elements is rejected with a clear `ModelError`.

Not supported yet:

- Rendering of dynamic views (sequence diagrams) and deployment views.
- Icons from bundled icon packs (the `icon` property is kept in the model/style but no image is drawn).
- `where` filters on metadata and `source`/`target`; these atoms are ignored.
- View `group` boundaries (predicates are applied, grouping boxes are not drawn).

## Layout and rendering notes

Standalone SVGs are generated deterministically: nodes are placed in layers from the relation
directions, containers wrap their visible children, and edges are cubic curves with labels.
Colors are defined in an embedded `<style>` block, so `color-scheme=auto` switches with the page
theme when the SVG is inline in HTML. Text values are escaped for XML.

## Development

```sh
cd pylikec4
python -m pip install -e ".[mkdocs]" pytest
python -m pytest -q
```
