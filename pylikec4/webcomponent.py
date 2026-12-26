"""Interactive web component rendering of resolved LikeC4 views."""

from __future__ import annotations

import json
from html import escape as escape_html
from typing import Any

from .model import LikeC4Project
from .render import render_resolved_view
from .views import ResolvedView, evaluate_view


def _attr(value: str) -> str:
    return escape_html(value, quote=True)


def _json_for_script(value: Any) -> str:
    """Serialize data for an inline JSON script block without closing it."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


_WEBCOMPONENT_SCRIPT = r"""
(function () {
  if (!window.customElements || customElements.get('pylikec4-view')) return;
  var css = `
    :host{display:block;position:relative;margin:0;font-family:ui-sans-serif,system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:var(--plc4-text);--plc4-bg:#ffffff;--plc4-panel:#f8fafc;--plc4-border:#cbd5e1;--plc4-text:#0f172a;--plc4-muted:#64748b;--plc4-btn:#ffffff;--plc4-btn-hover:#eef2ff;--plc4-active:#e0e7ff}
    :host([color-scheme="dark"]){--plc4-bg:#0b1220;--plc4-panel:#111a2e;--plc4-border:#475569;--plc4-text:#e2e8f0;--plc4-muted:#94a3b8;--plc4-btn:#111a2e;--plc4-btn-hover:#1e1b4b;--plc4-active:#312e81}
    @media (prefers-color-scheme: dark){:host(:not([color-scheme="light"])){--plc4-bg:#0b1220;--plc4-panel:#111a2e;--plc4-border:#475569;--plc4-text:#e2e8f0;--plc4-muted:#94a3b8;--plc4-btn:#111a2e;--plc4-btn-hover:#1e1b4b;--plc4-active:#312e81}}
    *{box-sizing:border-box}
    .wrap{position:relative;border:1px solid var(--plc4-border);border-radius:12px;overflow:hidden;background:var(--plc4-bg)}
    .bar{display:flex;align-items:center;gap:6px;padding:8px 10px;border-bottom:1px solid var(--plc4-border);background:var(--plc4-panel);font-size:13px}
    .title{font-weight:600;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    button{font:inherit;cursor:pointer;border:1px solid var(--plc4-border);background:var(--plc4-btn);color:var(--plc4-text);border-radius:8px;padding:4px 9px;line-height:1.4}
    button:hover{background:var(--plc4-btn-hover);border-color:#818cf8}
    button[hidden]{display:none}
    .viewport{position:relative;overflow:hidden;height:min(70vh,480px);min-height:220px;touch-action:none;cursor:grab;background:var(--plc4-bg);outline:none}
    .viewport:focus-visible{box-shadow:inset 0 0 0 2px #818cf8}
    .viewport.dragging{cursor:grabbing}
    .inner{position:absolute;left:0;top:0;transform-origin:0 0;will-change:transform}
    .inner svg{display:block;max-width:none!important;height:auto!important}
    .browser{position:absolute;right:10px;top:48px;z-index:5;min-width:200px;max-height:70%;overflow:auto;background:var(--plc4-bg);border:1px solid var(--plc4-border);border-radius:10px;box-shadow:0 10px 30px rgba(15,23,42,.18);padding:6px;display:none}
    .browser.open{display:block}
    .browser button{display:block;width:100%;text-align:left;border:0;background:transparent;border-radius:6px;margin:0}
    .browser button:hover{background:var(--plc4-btn-hover)}
    .browser button.active{background:var(--plc4-active);font-weight:600}
    .hint{padding:4px 10px;font-size:11px;color:var(--plc4-muted);border-top:1px solid var(--plc4-border);background:var(--plc4-panel)}
  `;
  class PylikeC4View extends HTMLElement {
    static get observedAttributes(){ return ['view-id','browser','color-scheme']; }
    constructor(){
      super();
      this.attachShadow({mode:'open'});
      this._state = { viewId:null, scale:1, tx:0, ty:0, dragging:false, pointerId:null, lastX:0, lastY:0, userMoved:false };
      this._built = false;
      this._data = null;
    }
    connectedCallback(){
      if (this._built) return;
      if (this.querySelector('script.plc4-data')) { this._init(); return; }
      if (this._pendingInit) return;
      this._pendingInit = true;
      var self = this;
      var retry = function(){
        self._pendingInit = false;
        if (!self._built && self.isConnected) self._init();
      };
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', retry, {once:true});
      else setTimeout(retry, 0);
    }
    _init(){
      if (this._built) return;
      var script = this.querySelector('script.plc4-data');
      if (!script) return;
      try { this._data = JSON.parse(script.textContent || '{}'); } catch (err) { return; }
      if (!this._data || !this._data.views || !this._data.views.length) return;
      this._build();
      this._state.viewId = this.getAttribute('view-id') || this._data.viewId || this._data.views[0].id;
      this._render();
      this._fit();
    }
    disconnectedCallback(){ if (this._ro) this._ro.disconnect(); }
    attributeChangedCallback(name, oldValue, newValue){
      if (oldValue === newValue || !this._built) return;
      if (name === 'view-id' && newValue){ this._state.viewId = newValue; this._render(); this._fit(); }
      if (name === 'browser'){ this._updateBrowser(); }
    }
    _browserEnabled(){
      var attr = this.getAttribute('browser');
      if (attr === 'false') return false;
      if (this._data && this._data.browser === false) return false;
      return true;
    }
    _build(){
      this._built = true;
      var root = this.shadowRoot;
      root.innerHTML = '<style>' + css + '</style>'
        + '<div class="wrap"><div class="bar"><span class="title"></span>'
        + '<button type="button" data-act="zoom-out" aria-label="Zoom out">\u2212</button>'
        + '<button type="button" data-act="zoom-in" aria-label="Zoom in">+</button>'
        + '<button type="button" data-act="reset" aria-label="Reset zoom">Reset</button>'
        + '<button type="button" data-act="browser" aria-label="Show views" aria-expanded="false">Views</button>'
        + '</div><div class="viewport" tabindex="0" role="application" aria-label="Diagram viewport"><div class="inner"></div></div>'
        + '<div class="browser" role="menu"></div>'
        + '<div class="hint">Drag to pan. Scroll or use + and \u2212 to zoom.</div></div>';
      this._title = root.querySelector('.title');
      this._viewport = root.querySelector('.viewport');
      this._inner = root.querySelector('.inner');
      this._browser = root.querySelector('.browser');
      this._browserBtn = root.querySelector('[data-act="browser"]');
      var self = this;
      root.querySelector('[data-act="zoom-in"]').addEventListener('click', function(){ self._zoom(1.2); });
      root.querySelector('[data-act="zoom-out"]').addEventListener('click', function(){ self._zoom(1/1.2); });
      root.querySelector('[data-act="reset"]').addEventListener('click', function(){ self._fit(); });
      this._browserBtn.addEventListener('click', function(){
        var open = self._browser.classList.toggle('open');
        self._browserBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) self._updateBrowser();
      });
      this._viewport.addEventListener('pointerdown', function(e){
        if (e.button !== 0) return;
        self._state.dragging = true;
        self._state.pointerId = e.pointerId;
        self._state.lastX = e.clientX;
        self._state.lastY = e.clientY;
        self._viewport.classList.add('dragging');
        try { self._viewport.setPointerCapture(e.pointerId); } catch (err) {}
      });
      this._viewport.addEventListener('pointermove', function(e){
        if (!self._state.dragging || e.pointerId !== self._state.pointerId) return;
        var dx = e.clientX - self._state.lastX;
        var dy = e.clientY - self._state.lastY;
        self._state.lastX = e.clientX;
        self._state.lastY = e.clientY;
        self._state.tx += dx;
        self._state.ty += dy;
        self._state.userMoved = true;
        self._apply();
      });
      function endDrag(e){
        if (e.pointerId !== self._state.pointerId) return;
        self._state.dragging = false;
        self._viewport.classList.remove('dragging');
        try { self._viewport.releasePointerCapture(e.pointerId); } catch (err) {}
      }
      this._viewport.addEventListener('pointerup', endDrag);
      this._viewport.addEventListener('pointercancel', endDrag);
      this._viewport.addEventListener('wheel', function(e){
        e.preventDefault();
        var factor = Math.exp(-e.deltaY * 0.0015);
        var rect = self._viewport.getBoundingClientRect();
        self._zoom(factor, e.clientX - rect.left, e.clientY - rect.top);
      }, {passive:false});
      this._viewport.addEventListener('keydown', function(e){
        if (e.key === '+' || e.key === '=') { e.preventDefault(); self._zoom(1.2); }
        else if (e.key === '-' || e.key === '_') { e.preventDefault(); self._zoom(1/1.2); }
        else if (e.key === '0') { e.preventDefault(); self._fit(); }
      });
      this._ro = new ResizeObserver(function(){ if (!self._state.userMoved) self._fit(); });
      this._ro.observe(this._viewport);
    }
    _currentView(){
      var views = this._data.views;
      for (var i = 0; i < views.length; i++){ if (views[i].id === this._state.viewId) return views[i]; }
      return views[0];
    }
    _render(){
      var view = this._currentView();
      if (!view) return;
      this._state.viewId = view.id;
      this._inner.innerHTML = view.svg;
      this._title.textContent = view.title || view.id;
      this._updateBrowser();
    }
    _updateBrowser(){
      if (!this._browserBtn || !this._browser) return;
      var enabled = this._browserEnabled() && this._data.views.length > 1;
      this._browserBtn.hidden = !enabled;
      if (!enabled) { this._browser.classList.remove('open'); this._browserBtn.setAttribute('aria-expanded','false'); return; }
      this._browser.innerHTML = '';
      var self = this;
      this._data.views.forEach(function(view){
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.setAttribute('role','menuitem');
        btn.textContent = view.title || view.id;
        btn.title = view.id;
        if (view.id === self._state.viewId) btn.className = 'active';
        btn.addEventListener('click', function(){
          self._browser.classList.remove('open');
          self._browserBtn.setAttribute('aria-expanded','false');
          if (self._state.viewId === view.id) return;
          self._state.viewId = view.id;
          self.setAttribute('view-id', view.id);
        });
        self._browser.appendChild(btn);
      });
    }
    _fit(){
      var svg = this._inner.querySelector('svg');
      if (!svg) return;
      var vb = svg.viewBox && svg.viewBox.baseVal;
      var w = (vb && vb.width) || svg.getBoundingClientRect().width || 1;
      var h = (vb && vb.height) || svg.getBoundingClientRect().height || 1;
      var vw = this._viewport.clientWidth || w;
      var vh = this._viewport.clientHeight || h;
      var s = Math.min(1, vw / Math.max(1, w), vh / Math.max(1, h));
      s = Math.max(0.05, s);
      this._state.scale = s;
      this._state.tx = (vw - w * s) / 2;
      this._state.ty = (vh - h * s) / 2;
      this._state.userMoved = false;
      this._apply();
    }
    _zoom(factor, cx, cy){
      var st = this._state;
      var old = st.scale;
      var next = Math.max(0.15, Math.min(8, old * factor));
      if (next === old) return;
      var vw = this._viewport.clientWidth;
      var vh = this._viewport.clientHeight;
      var px = (typeof cx === 'number') ? cx : vw / 2;
      var py = (typeof cy === 'number') ? cy : vh / 2;
      st.tx = px - (px - st.tx) * (next / old);
      st.ty = py - (py - st.ty) * (next / old);
      st.scale = next;
      st.userMoved = true;
      this._apply();
    }
    _apply(){
      var st = this._state;
      this._inner.style.transform = 'translate(' + st.tx + 'px,' + st.ty + 'px) scale(' + st.scale + ')';
    }
  }
  customElements.define('pylikec4-view', PylikeC4View);
})();
"""


def render_resolved_webcomponent(
    project: LikeC4Project,
    view: ResolvedView,
    *,
    color_scheme: str = "auto",
    browser: bool = True,
    dynamic_variant: str = "diagram",
) -> str:
    """Render a resolved view as a self-contained interactive web component."""
    if color_scheme not in ("auto", "light", "dark"):
        color_scheme = "auto"
    if dynamic_variant not in ("diagram", "sequence"):
        dynamic_variant = "diagram"
    views_payload: list[dict[str, str]] = []
    for view_id in project.view_ids:
        try:
            resolved = view if view_id == view.id else evaluate_view(project, project.views[view_id])
            svg = render_resolved_view(project, resolved, color_scheme=color_scheme)
        except Exception:
            if view_id == view.id:
                raise
            continue
        views_payload.append(
            {"id": view_id, "title": resolved.title or view_id, "svg": svg}
        )
    if not any(item["id"] == view.id for item in views_payload):
        svg = render_resolved_view(project, view, color_scheme=color_scheme)
        views_payload.insert(0, {"id": view.id, "title": view.title or view.id, "svg": svg})
    if not browser:
        views_payload = [item for item in views_payload if item["id"] == view.id]
    payload = {
        "viewId": view.id,
        "title": view.title,
        "browser": bool(browser),
        "colorScheme": color_scheme,
        "views": views_payload,
    }
    data_json = _json_for_script(payload)
    title_attr = _attr(view.title or view.id)
    return (
        f'<pylikec4-view view-id="{_attr(view.id)}" browser="{str(bool(browser)).lower()}" '
        f'color-scheme="{_attr(color_scheme)}" dynamic-variant="{_attr(dynamic_variant)}" '
        f'role="group" aria-label="{title_attr}">\n'
        f'<script type="application/json" class="plc4-data">{data_json}</script>\n'
        "</pylikec4-view>\n"
        f"<script>{_WEBCOMPONENT_SCRIPT}</script>"
    )


def render_resolved_webcomponent(
    project: LikeC4Project,
    view: ResolvedView,
    *,
    color_scheme: str = "auto",
    browser: bool = True,
    dynamic_variant: str = "diagram",
) -> str:
    """Render a resolved view as a self-contained interactive web component."""
    if color_scheme not in ("auto", "light", "dark"):
        color_scheme = "auto"
    if dynamic_variant not in ("diagram", "sequence"):
        dynamic_variant = "diagram"
    views_payload: list[dict[str, str]] = []
    for view_id in project.view_ids:
        try:
            resolved = view if view_id == view.id else evaluate_view(project, project.views[view_id])
            svg = render_resolved_view(project, resolved, color_scheme=color_scheme)
        except Exception:
            if view_id == view.id:
                raise
            continue
        views_payload.append(
            {"id": view_id, "title": resolved.title or view_id, "svg": svg}
        )
    if not any(item["id"] == view.id for item in views_payload):
        svg = render_resolved_view(project, view, color_scheme=color_scheme)
        views_payload.insert(0, {"id": view.id, "title": view.title or view.id, "svg": svg})
    if not browser:
        views_payload = [item for item in views_payload if item["id"] == view.id]
    payload = {
        "viewId": view.id,
        "title": view.title,
        "browser": bool(browser),
        "colorScheme": color_scheme,
        "views": views_payload,
    }
    data_json = _json_for_script(payload)
    title_attr = _attr(view.title or view.id)
    return (
        f'<pylikec4-view view-id="{_attr(view.id)}" browser="{str(bool(browser)).lower()}" '
        f'color-scheme="{_attr(color_scheme)}" dynamic-variant="{_attr(dynamic_variant)}" '
        f'role="group" aria-label="{title_attr}">\n'
        f'<script type="application/json" class="plc4-data">{data_json}</script>\n'
        "</pylikec4-view>\n"
        f"<script>{_WEBCOMPONENT_SCRIPT}</script>"
    )
