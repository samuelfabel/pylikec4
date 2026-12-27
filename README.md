# pylikec4

`pylikec4` compiles [LikeC4](https://likec4.dev/) models and renders their views with **pure Python**.
It does not need Node.js, `npx`, the `likec4` CLI or Graphviz.
It is a Python alternative to the build step of [mkdocs-likec4](https://github.com/doubleSlashde/mkdocs-likec4):
same `likec4-view` blocks in Markdown, same options, but the diagram is rendered to a self-contained
web component by default instead of running `npx likec4 codegen webcomponent`.

Three renderers are available:

- `webcomponent` (default): an interactive `<pylikec4-view>` custom element with pan, zoom and a views browser.
- `svg`: static SVG output.
- `canvas`: an experimental HTML5 canvas renderer with CSS `clip-path` hotspots.

## Install

```sh
pip install -e .
# with the MkDocs plugin:
pip install -e ".[mkdocs]"
```

No runtime dependencies. Python 3.10+.

## Python API

```python
from pylikec4 import LikeC4Project, compile, render_canvas, render_svg, render_webcomponent

# from one source string: web component is the default output
source = """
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
"""
web = render_webcomponent(source)

# static SVG and experimental canvas are also available
svg = render_svg(source)
canvas = render_canvas(source)

# from files or a directory
project = LikeC4Project.from_dir("examples/tutorial")
project.view_ids                    # ['index', 'saas']
project.elements                    # ordered dict of FQN -> Element
project.relationships               # list of Relationship
view = project.evaluate_view("saas")  # ResolvedView (elements, edges, styles)
web = project.render_webcomponent("saas", color_scheme="auto", browser=True)  # default
svg = project.render_svg("saas", color_scheme="auto")  # auto | light | dark
canvas = project.render_canvas("saas", color_scheme="auto")
html = project.render_html("saas", standalone=False)  # <figure> with the web component
html_svg = project.render_html("saas", standalone=False, renderer="svg")
html_canvas = project.render_html("saas", standalone=False, renderer="canvas")
```

The web component accepts the same attributes as the LikeC4 web component: `view-id`,
`browser` (`true`/`false`), `dynamic-variant` (`diagram`/`sequence`) and `color-scheme`
(`auto`/`light`/`dark`). It includes its own inline script and styles, so the snippet works on any
HTML page. Pan with drag, zoom with the mouse wheel or the toolbar buttons, and switch views from
the Views button when `browser="true"`.

`LikeC4Project.from_source()`, `from_sources({name: text})`, `from_files([...])` and `from_dir(path)`
all compile to the same model. Multiple `.c4` / `.likec4` files are merged.

## CLI

```sh
pylikec4 views examples/tutorial
pylikec4 validate examples/tutorial
pylikec4 lint examples/tutorial
pylikec4 render examples/tutorial --view saas -o saas.html                       # web component
pylikec4 render examples/tutorial --view saas --format svg -o saas.svg
pylikec4 render examples/tutorial --view saas --format canvas -o saas-canvas.html
pylikec4 render examples/tutorial --format html --scheme dark -o index.html   # standalone page
pylikec4 render examples/tutorial --format html --renderer svg -o index-svg.html
pylikec4 render mymodel --view flow --format svg --dynamic-variant sequence -o flow.svg
```

`render` without `--view` uses the `index` view (or the first view). The default format is
`webcomponent`. Use `--format svg` for static SVG, `--format canvas` for the canvas renderer, or
`--format html` for a full page (`--renderer webcomponent|svg|canvas` picks the page backend).

## MkDocs plugin

Enable the plugin in `mkdocs.yml`:

```yaml
plugins:
  - search
  - likec4:
      color_scheme: auto      # auto | light | dark
      renderer: webcomponent  # webcomponent | svg | canvas
```

Then embed a view in any Markdown page:

````markdown
```likec4-view
index
```
````

Options on the fence line are the same as mkdocs-likec4:

````markdown
```likec4-view project=myproject color-scheme=dark browser=false dynamic-variant=diagram renderer=webcomponent
saas
```
````

- `project=NAME` selects the LikeC4 project. The plugin discovers `likec4.config.json` files
  (`{"name": "..."}`) under `docs_dir` and, without the option, uses the nearest project for the page.
- `color-scheme=auto` renders light and dark palettes with a `prefers-color-scheme` media query.
- `renderer=webcomponent|svg|canvas` overrides the plugin `renderer` option for one block.
- `browser=false` hides the views browser in the web component. The SVG and canvas renderers are
  static, so they ignore `browser`.
- `dynamic-variant=sequence` renders dynamic views as sequence diagrams, in every renderer.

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
  - `dynamic view`: ordered steps `A -> B`, reverse steps `A <- B`, chains `A -> B -> C`, step titles,
    `{ title / description / style / navigateTo }` step bodies, `variant diagram|sequence`,
    `include` for context actors and actor order, and view `style` rules. Flow-control blocks
    (`parallel`/`par`, `opt`, `loop`, `break`, `alt`/`when`/`else`, `try`/`catch`/`finally`) are
    parsed and their steps are flattened in order.
  - Rendering: nested visible elements as containers, layered layout, curved edges with labels,
  shapes `rectangle`, `browser`, `component`, `storage`/`cylinder`, `queue`, `person`, `document`, `bucket`,
  named colors, custom colors, hex colors, `opacity`, `line` (`solid`, `dashed`, `dotted`), bidirectional arrows.

Accepted and skipped (no error):

- `deployment` blocks, `deployment view`, `global` blocks/styles, `import`,
  `metadata`, `link` values, `navigateTo`, `group` (its predicates are flattened into the view).
- `extend` of elements is rejected with a clear `ModelError`.

Not supported yet:

- Rendering of deployment views.
- Frames for dynamic flow-control blocks (their steps are drawn flat, without `par`/`opt` boxes).
- Icons from bundled icon packs (the `icon` property is kept in the model/style but no image is drawn).
- `where` filters on metadata and `source`/`target`; these atoms are ignored.
- View `group` boundaries (predicates are applied, grouping boxes are not drawn).

## Layout and rendering notes

All renderers share the same deterministic layout: nodes are placed in layers from the relation
directions, layers are reordered with barycenter sweeps to reduce edge crossings, containers wrap
their visible children, and edges are cubic curves with labels. Every edge anchors on a fixed port
on a side of its node; edges that share a side get evenly spaced ports sorted by the opposite
endpoint. The same edge geometry feeds SVG, the web component and the canvas scene.

- SVG: colors are defined in an embedded `<style>` block, so `color-scheme=auto` switches with the
  page theme when the SVG is inline in HTML. Text values are escaped for XML.
- Web component: the SVG of each view is embedded in the custom element, inside a shadow root.
  The toolbar adds zoom in, zoom out, reset, and the views browser. The element follows the page
  color scheme unless `color-scheme` is set.
- Dynamic views: a numbered diagram by default. Add `variant sequence` to the view, or pass
  `dynamic-variant="sequence"` to the web component / `--dynamic-variant sequence` on the CLI, to
  draw a sequence diagram with actor lifelines and numbered messages. The DSL `variant` wins when
  set. Steps are read from top to bottom in declaration order; a missing step title comes from the
  matching model relationship.
- Canvas: nodes, containers, edges and labels are drawn with the HTML5 2D canvas API. Invisible
  focusable hotspots sit over each leaf node using CSS `clip-path` to match its shape, so hover,
  focus and tooltips still work. The scene data and draw script are inline. Sequence diagrams use
  the same scene format with actor lifelines and message arrows.

## Development

```sh
cd pylikec4
python -m pip install -e ".[mkdocs]" pytest
python -m pytest -q
```
