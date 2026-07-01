# ============================================================================ #
"""
Bundled asset and template loading for Pretty LLDB web visualizers.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import json
import os
import re

from ..core.helpers import debug_print

_TEMPLATE_PLACEHOLDER_RE = re.compile(r"__[A-Z0-9_]+__")
_PACKAGE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TEMPLATE_ROOT = os.path.join(_PACKAGE_ROOT, "templates")

_STATIC_FILE_CACHE = {}
_TEMPLATE_FILE_CACHE = {}


def _resolve_path_under_base(base_dir, *relative_parts):
    """Resolve one bundled asset path and assert it stays under `base_dir`."""

    normalized_base = os.path.abspath(base_dir)
    full_path = os.path.abspath(os.path.join(normalized_base, *relative_parts))
    if os.path.commonpath([full_path, normalized_base]) != normalized_base:
        raise ValueError(f"Bundled asset path escaped base directory: {full_path}")
    return full_path


def _json_for_html_script(value):
    """Serialize JSON so it is safe to embed inside an HTML `<script>` block."""

    return (
        json.dumps(value, ensure_ascii=True)
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )


def _load_text_file_cached(cache, full_path):
    """Load a bundled text file with mtime-based invalidation."""

    mtime = os.stat(full_path).st_mtime_ns
    cached = cache.get(full_path)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    with open(full_path, "r", encoding="utf-8") as f:
        content = f.read()
    cache[full_path] = (mtime, content)
    return content


def _load_static_file(file_path):
    """Load one bundled static asset used by the HTML visualizer templates."""

    try:
        full_path = _resolve_path_under_base(
            os.path.join(_TEMPLATE_ROOT, "static"),
            file_path,
        )
        return _load_text_file_cached(_STATIC_FILE_CACHE, full_path)
    except Exception as e:
        debug_print(f"Failed to load static file {file_path}: {e}")
        return f"/* FAILED TO LOAD {file_path} */"


def _load_template_file(template_name):
    """Load one bundled HTML visualizer template with mtime invalidation."""

    template_path = _resolve_path_under_base(
        _TEMPLATE_ROOT,
        template_name,
    )
    return _load_text_file_cached(_TEMPLATE_FILE_CACHE, template_path)


def _load_shared_css():
    """Return the shared stylesheet injected into visualizer pages."""

    return _load_static_file("style.css")


def _load_shared_js():
    """Return the shared JavaScript helpers injected into visualizer pages."""

    return _load_static_file("common.js")


_BUNDLED_ASSET_LOADERS = {
    "__D3_LIBRARY__": lambda: _load_static_file("d3.min.js"),
    "__ELK_LIBRARY__": lambda: _load_static_file("elk.bundled.js"),
    "__SVG_LIST_RENDERER__": lambda: _load_static_file("svg_list_renderer.js"),
    "__LIST_CONTROLLER__": lambda: _load_static_file("list_controller.js"),
    "__SVG_SEQUENCE_RENDERER__": lambda: _load_static_file("svg_sequence_renderer.js"),
    "__SEQUENCE_CONTROLLER__": lambda: _load_static_file("sequence_controller.js"),
    "__SVG_TREE_RENDERER__": lambda: _load_static_file("svg_tree_renderer.js"),
    "__TREE_CONTROLLER__": lambda: _load_static_file("tree_controller.js"),
    "__SVG_GRAPH_RENDERER__": lambda: _load_static_file("svg_graph_renderer.js"),
    "__GRAPH_CONTROLLER__": lambda: _load_static_file("graph_controller.js"),
}


def materialize_visualizer_html(template_name, template_data):
    """Materialize one self-contained visualizer HTML document."""

    template_values = dict(template_data)
    template_values["__SHARED_CSS__"] = _load_shared_css()
    template_values["__SHARED_JS__"] = _load_shared_js()
    final_html = _load_template_file(template_name)

    for placeholder, loader in _BUNDLED_ASSET_LOADERS.items():
        if placeholder in final_html:
            template_values[placeholder] = loader()

    for placeholder, value in template_values.items():
        final_html = final_html.replace(placeholder, str(value))

    unreplaced = sorted(set(_TEMPLATE_PLACEHOLDER_RE.findall(final_html)))
    if unreplaced:
        placeholder_text = ", ".join(unreplaced)
        raise ValueError(
            f"Template '{template_name}' still contains unreplaced placeholders: "
            f"{placeholder_text}"
        )
    return final_html


__all__ = [
    "_STATIC_FILE_CACHE",
    "_TEMPLATE_FILE_CACHE",
    "_json_for_html_script",
    "_load_static_file",
    "_load_template_file",
    "_resolve_path_under_base",
    "materialize_visualizer_html",
]
