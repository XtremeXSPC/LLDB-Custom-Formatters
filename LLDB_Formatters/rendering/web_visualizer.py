# ============================================================================ #
"""
Interactive HTML visualizers for Pretty LLDB structures.

This module turns extracted list, tree, and graph data into self-contained
HTML pages backed by the bundled `vis.js` assets. It also provides the LLDB
commands that validate a structure, generate the HTML, and display it either
through CodeLLDB or a fallback browser workflow.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import html
import json
import os
import re
import tempfile
import webbrowser
from dataclasses import dataclass

from ..commands.helpers import (
    empty_structure_message,
    resolve_command_variable,
    unsupported_layout_message,
)
from ..core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
)
from ..core.helpers import debug_print, g_config, get_raw_pointer
from ..core.model_traversal import traverse_extracted_tree_addresses
from ..schema.renderers import (
    build_graph_renderer_payload_from_schema,
    build_list_renderer_payload_from_schema,
    build_sequence_renderer_payload_from_schema,
    build_tree_renderer_payload_from_schema,
)
from ..schema.snapshot import build_schema_payload_from_extraction
from ..core.structure_models import extract_structure_model
from .options import (
    create_tree_traversal_strategy,
    parse_graph_render_mode,
)
from .webview_session import get_webview_session
from . import live_refresh

_TEMPLATE_PLACEHOLDER_RE = re.compile(r"__[A-Z0-9_]+__")
_PACKAGE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TEMPLATE_ROOT = os.path.join(_PACKAGE_ROOT, "templates")

# Message type understood by the bundled webview templates for in-place refresh.
_UPDATE_MESSAGE_TYPE = "pretty-lldb/update"


@dataclass(frozen=True)
class RenderBundle:
    """
    One visualizer payload in both forms a webview session may need.

    ``html`` is the full self-contained document used when a panel is created;
    ``message`` is the structured ``pretty-lldb/update`` payload pushed through
    ``post_message`` to refresh an already-open panel without a reload.
    """

    html: str
    message: dict


class HtmlGenerationError(RuntimeError):
    """Raised when a visualizer template cannot be materialized."""


def _update_message(view, *, info_html, nodes=None, edges=None, **extra):
    """Assemble one structured live-update payload for the webview templates.

    ``nodes``/``edges`` are optional so cell-based views (the sequence grid) can
    carry their own payload (``cells``/``markers``) through ``extra`` instead.
    """

    message = {
        "type": _UPDATE_MESSAGE_TYPE,
        "view": view,
        "nodes": nodes,
        "edges": edges,
        "infoHtml": info_html,
    }
    message.update(extra)
    return message


# ----------------------------------------------------------------------- #
# SECTION 1: PRIVATE HELPER FUNCTIONS
# These functions are for internal use within this module.
# ----------------------------------------------------------------------- #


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


def _visualization_node_limit():
    """Return the configured node cap used by interactive visualizers."""

    return max(1, getattr(g_config, "visualization_max_nodes", 256))


def _extract_visualization_structure(valobj, expected_type):
    """Extract a supported structure and ensure it matches one renderer family."""

    model = extract_structure_model(
        valobj,
        max_items=_visualization_node_limit(),
        expected_type=expected_type,
    )
    return model.extraction


def _schema_payload_for_visualizer(valobj, extraction):
    """Serialize one extraction result with the selected variable metadata."""

    return build_schema_payload_from_extraction(
        extraction,
        valobj=valobj,
    )


# Cache of bundled static assets keyed by absolute path -> (mtime_ns, content).
# Large assets (e.g. elk.bundled.js, ~1.6 MB) would otherwise be re-read from
# disk on every command invocation. Keying on the modification time keeps edits
# picked up automatically without restarting the debug session.
_STATIC_FILE_CACHE = {}
_TEMPLATE_FILE_CACHE = {}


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


def _build_visjs_data_for_list(valobj, extracted_list=None):
    """
    Extract and convert a list value into the payload expected by the renderer.

    The helper returns `None` when the structure is empty or unsupported, which
    allows the caller to reuse a single validation path for LLDB commands.
    """
    if extracted_list is None:
        extracted_list = _extract_visualization_structure(
            valobj, ExtractedLinearStructure
        )
    if extracted_list is None:
        return None
    if extracted_list.error_message or extracted_list.is_empty:
        return None
    schema_payload = _schema_payload_for_visualizer(valobj, extracted_list)
    return build_list_renderer_payload_from_schema(schema_payload)


def _build_sequence_data(valobj, extracted_list=None):
    """
    Extract and convert a contiguous container into grid-cell payload data.

    Reuses the normalized linear extraction and renders it as a sequence (grid)
    instead of a linked list. Returns ``None`` for empty or unsupported values.
    """
    if extracted_list is None:
        extracted_list = _extract_visualization_structure(
            valobj, ExtractedLinearStructure
        )
    if extracted_list is None:
        return None
    if extracted_list.error_message or extracted_list.is_empty:
        return None
    schema_payload = _schema_payload_for_visualizer(valobj, extracted_list)
    return build_sequence_renderer_payload_from_schema(schema_payload)


def _build_visjs_data_for_graph(valobj, directed=True, extracted_graph=None):
    """
    Extract and convert a graph value into the payload expected by the renderer.

    The `directed` flag only affects the rendered edge semantics; extraction
    still operates on the same normalized graph model.
    """
    if extracted_graph is None:
        extracted_graph = _extract_visualization_structure(
            valobj, ExtractedGraphStructure
        )
    if extracted_graph is None:
        return None
    if extracted_graph.is_empty or extracted_graph.error_message:
        return None
    schema_payload = _schema_payload_for_visualizer(valobj, extracted_graph)
    return build_graph_renderer_payload_from_schema(schema_payload, directed=directed)


def _build_type_info_html(section_title, info):
    """Render one escaped info table block for the visualizer side panel."""

    rows = []
    for key, value in info.items():
        safe_key = html.escape(str(key))
        safe_value = html.escape(str(value))
        rows.append(f"<tr><th>{safe_key}</th><td>{safe_value}</td></tr>")
    return f"<h3>{html.escape(section_title)}</h3><table>{''.join(rows)}</table>"


# ----------------------------------------------------------------------- #
# SECTION 2: PUBLIC REUSABLE HTML GENERATORS
# These functions orchestrate the creation of the final HTML content.
# ----------------------------------------------------------------------- #


# Heavy bundled assets are injected only when a template references them, so a
# lightweight SVG view never pays for the vis.js bundle, and vice versa.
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


def _generate_html(template_name, template_data):
    """
    Materialize one HTML visualizer template with the provided payload data.

    Shared CSS and JavaScript are always injected; heavy bundled libraries are
    injected only when the template actually references their placeholder, so
    the generated output stays self-contained without carrying unused assets.
    """
    template_values = dict(template_data)
    template_values["__SHARED_CSS__"] = _load_shared_css()
    template_values["__SHARED_JS__"] = _load_shared_js()

    try:
        final_html = _load_template_file(template_name)

        for placeholder, loader in _BUNDLED_ASSET_LOADERS.items():
            if placeholder in final_html:
                template_values[placeholder] = loader()

        # Replace all placeholders with their corresponding data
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
    except Exception as error:
        raise HtmlGenerationError(
            f"Failed to generate visualizer from template '{template_name}': {error}"
        ) from error


def _compute_list_render(valobj, extracted_list=None):
    """
    Build the renderable list payload once for both HTML and live updates.

    Returns a ``RenderBundle`` with the generated document and the structured
    refresh message, or ``None`` when the structure is missing, empty, or
    unsupported.
    """
    list_data = _build_visjs_data_for_list(valobj, extracted_list=extracted_list)
    if not list_data:
        return None

    # ----- UNIFIED INFO TABLE GENERATION ------ #
    info = {
        "Variable Name": valobj.GetName(),
        "Type Name": valobj.GetTypeName(),
        "Size": list_data["list_size"],
        "Is Doubly Linked": "Yes" if list_data["is_doubly_linked"] else "No",
        "Is Circular": "Yes" if list_data.get("is_circular") else "No",
        "Truncated": "Yes" if list_data["truncated"] else "No",
    }
    info_html = _build_type_info_html("List Information", info)

    render_payload = {
        "nodes": list_data["nodes_data"],
        "edges": list_data["edges_data"],
        "anchors": list_data.get("anchors", []),
        "isDoublyLinked": list_data["is_doubly_linked"],
        "isCircular": list_data.get("is_circular", False),
        "headAddress": list_data.get("head_address"),
        "tailAddress": list_data.get("tail_address"),
    }
    template_data = {
        "__LIST_PAYLOAD__": _json_for_html_script(render_payload),
        "__TYPE_INFO_HTML__": info_html,
    }
    html_document = _generate_html("list_visualizer_svg.html", template_data)
    message = _update_message(
        "list",
        nodes=list_data["nodes_data"],
        edges=list_data["edges_data"],
        info_html=info_html,
        anchors=list_data.get("anchors", []),
        traversalOrder=list_data["traversal_order"],
        isDoublyLinked=list_data["is_doubly_linked"],
        cycleDetected=list_data["cycle_detected"],
        isCircular=list_data.get("is_circular", False),
        headAddress=list_data.get("head_address"),
        tailAddress=list_data.get("tail_address"),
    )
    return RenderBundle(html_document, message)


def generate_list_visualization_html(valobj, extracted_list=None):
    """Generate the full HTML document used to visualize a linear container."""

    bundle = _compute_list_render(valobj, extracted_list=extracted_list)
    return bundle.html if bundle is not None else None


def _compute_sequence_render(valobj, extracted_list=None):
    """
    Build the renderable grid payload once for both HTML and live updates.

    Returns a ``RenderBundle`` with the generated document and the structured
    refresh message, or ``None`` when the structure is missing, empty, or
    unsupported.
    """
    seq = _build_sequence_data(valobj, extracted_list=extracted_list)
    if not seq:
        return None

    # ----- UNIFIED INFO TABLE GENERATION ------ #
    info = {
        "Variable Name": valobj.GetName(),
        "Type Name": valobj.GetTypeName(),
        "Kind": seq.get("sequence_kind") or "sequence",
        "Size": seq["size"],
        "Capacity": seq["capacity"],
        "Truncated": "Yes" if seq["truncated"] else "No",
    }
    info_html = _build_type_info_html("Sequence Information", info)

    render_payload = {
        "cells": seq["cells"],
        "markers": seq["markers"],
        "size": seq["size"],
        "capacity": seq["capacity"],
        "sequenceKind": seq.get("sequence_kind"),
    }
    template_data = {
        "__SEQUENCE_PAYLOAD__": _json_for_html_script(render_payload),
        "__TYPE_INFO_HTML__": info_html,
    }
    html_document = _generate_html("sequence_visualizer_svg.html", template_data)
    message = _update_message(
        "sequence",
        info_html=info_html,
        cells=seq["cells"],
        markers=seq["markers"],
        size=seq["size"],
        capacity=seq["capacity"],
        sequenceKind=seq.get("sequence_kind"),
    )
    return RenderBundle(html_document, message)


def generate_sequence_visualization_html(valobj, extracted_list=None):
    """Generate the full HTML document used to visualize a contiguous container."""

    bundle = _compute_sequence_render(valobj, extracted_list=extracted_list)
    return bundle.html if bundle is not None else None


def _compute_tree_render(valobj, traversal_name=None, extracted_tree=None):
    """
    Build the renderable tree payload once for both HTML and live updates.

    Returns a ``RenderBundle`` with the generated document and the structured
    refresh message, or ``None`` when the structure is missing, empty, or
    unsupported.
    """
    if extracted_tree is None:
        extracted_tree = _extract_visualization_structure(
            valobj, ExtractedTreeStructure
        )
    if extracted_tree is None:
        return None
    if extracted_tree.is_empty or extracted_tree.error_message:
        return None

    root_ptr = extracted_tree.root_ptr
    traversal_addresses = None
    _, resolved_traversal_name = create_tree_traversal_strategy(
        traversal_name,
        default_mode=g_config.tree_traversal_strategy,
    )
    if root_ptr and get_raw_pointer(root_ptr) != 0:
        strategy, _ = create_tree_traversal_strategy(
            resolved_traversal_name,
            default_mode=g_config.tree_traversal_strategy,
        )
        traversal_addresses = strategy.ordered_addresses(root_ptr)
    else:
        traversal_addresses = traverse_extracted_tree_addresses(
            extracted_tree,
            resolved_traversal_name,
            _visualization_node_limit(),
        )

    schema_payload = _schema_payload_for_visualizer(valobj, extracted_tree)
    tree_data = build_tree_renderer_payload_from_schema(
        schema_payload,
        traversal_order=traversal_addresses,
    )

    # ----- UNIFIED INFO TABLE GENERATION ------ #
    info = {
        "Variable Name": valobj.GetName(),
        "Type Name": valobj.GetTypeName(),
        "Size": tree_data["tree_size"],
        "Root Address": tree_data["root_address"],
        "Traversal": resolved_traversal_name or "n/a",
        "Truncated": "Yes" if extracted_tree.truncated else "No",
    }
    info_html = _build_type_info_html("Tree Information", info)

    render_payload = {
        "nodes": tree_data["nodes_data"],
        "edges": tree_data["edges_data"],
    }
    template_data = {
        "__TREE_PAYLOAD__": _json_for_html_script(render_payload),
        "__TYPE_INFO_HTML__": info_html,  # Pass the full HTML block
    }
    html_document = _generate_html("tree_visualizer_svg.html", template_data)
    message = _update_message(
        "tree",
        nodes=tree_data["nodes_data"],
        edges=tree_data["edges_data"],
        info_html=info_html,
    )
    return RenderBundle(html_document, message)


def generate_tree_visualization_html(valobj, traversal_name=None, extracted_tree=None):
    """
    Generate the full HTML document used to visualize a tree container.

    When a traversal name is supplied, the corresponding strategy is resolved
    and its visit order is embedded so the page can annotate that sequence.
    """
    bundle = _compute_tree_render(
        valobj,
        traversal_name=traversal_name,
        extracted_tree=extracted_tree,
    )
    return bundle.html if bundle is not None else None


def _compute_graph_render(valobj, directed=True, extracted_graph=None):
    """
    Build the renderable graph payload once for both HTML and live updates.

    Returns a ``RenderBundle`` with the generated document and the structured
    refresh message, or ``None`` when the structure is missing, empty, or
    unsupported.
    """
    if extracted_graph is None:
        extracted_graph = _extract_visualization_structure(
            valobj, ExtractedGraphStructure
        )
    if extracted_graph is None:
        return None
    if extracted_graph.is_empty or extracted_graph.error_message:
        return None

    graph_data = _build_visjs_data_for_graph(
        valobj,
        directed=directed,
        extracted_graph=extracted_graph,
    )
    if not graph_data:
        return None

    # ----- UNIFIED INFO TABLE GENERATION ------ #
    info = {
        "Variable Name": valobj.GetName(),
        "Type Name": valobj.GetTypeName(),
        "Nodes (V)": extracted_graph.num_nodes,
        "Edges (E)": graph_data["num_edges"],
        "Mode": "Directed" if graph_data["directed"] else "Undirected",
        "Truncated": "Yes" if extracted_graph.truncated else "No",
    }
    info_html = _build_type_info_html("Graph Information", info)

    render_payload = {
        "nodes": graph_data["nodes_data"],
        "edges": graph_data["edges_data"],
        "directed": graph_data["directed"],
    }
    template_data = {
        "__GRAPH_PAYLOAD__": _json_for_html_script(render_payload),
        "__TYPE_INFO_HTML__": info_html,  # Pass the full HTML block
    }
    html_document = _generate_html("graph_visualizer_svg.html", template_data)
    message = _update_message(
        "graph",
        nodes=graph_data["nodes_data"],
        edges=graph_data["edges_data"],
        info_html=info_html,
        directed=graph_data["directed"],
    )
    return RenderBundle(html_document, message)


def generate_graph_visualization_html(valobj, directed=True, extracted_graph=None):
    """Generate the full HTML document used to visualize a graph container."""

    bundle = _compute_graph_render(
        valobj,
        directed=directed,
        extracted_graph=extracted_graph,
    )
    return bundle.html if bundle is not None else None


# ----------------------------------------------------------------------- #
# SECTION 3: CUSTOM LLDB COMMANDS
# These functions are registered in __init__.py and are callable from LLDB.
# ----------------------------------------------------------------------- #


def _display_html_content(html_content, var_name, result):
    """
    Display generated HTML through CodeLLDB or a browser-based fallback.

    This helper centralizes the environment-dependent display logic so the
    export commands only need to focus on validation and payload generation.
    """
    if not html_content:
        result.AppendMessage(
            f"Could not generate visualization for '{var_name}'. The variable might be empty or invalid."
        )
        return

    # Try to use the direct CodeLLDB API for in-IDE visualization
    display_html = None
    try:
        from debugger import display_html  # type: ignore
    except ImportError:
        display_html = None

    if display_html:
        try:
            display_html(html_content)
            result.AppendMessage(
                f"Displayed interactive visualizer for '{var_name}' in a new tab."
            )
            return
        except Exception as e:
            debug_print(f"Failed to use CodeLLDB display_html: {e}")

    # Fallback for standard terminals
    result.AppendMessage("CodeLLDB API not found. Falling back to a web browser.")
    try:
        with tempfile.NamedTemporaryFile(
            "w", delete=False, suffix=".html", encoding="utf-8"
        ) as f:
            f.write(html_content)
            output_filename = f.name
        webbrowser.open(f"file://{os.path.realpath(output_filename)}")
        result.AppendMessage(
            f"Successfully exported visualizer to '{output_filename}'."
        )
    except Exception as e:
        result.SetError(f"Failed to create or open the HTML file: {e}")


# Human-readable panel titles keyed by the webview session identity.
_WEBVIEW_TITLES = {
    "list": "Pretty LLDB - List Visualizer",
    "sequence": "Pretty LLDB - Sequence Visualizer",
    "tree": "Pretty LLDB - Tree Visualizer",
    "graph": "Pretty LLDB - Graph Visualizer",
}


def _present_render_bundle(view_key, bundle, var_name, result):
    """
    Display a render bundle, preferring the stateful CodeLLDB webview session.

    The webview path fixes the closed-tab regression and refreshes an already
    open panel in place through ``post_message``; when CodeLLDB is unavailable
    the helper falls back to the legacy one-shot HTML display. ``bundle`` may be
    ``None`` to surface the standard "nothing to render" message.

    Returns the live :class:`WebviewSession` when the stateful webview path
    handled the request (so the caller can pin it for live refresh), or ``None``
    when the legacy fallback was used or there was nothing to render.
    """
    if bundle is None:
        _display_html_content(None, var_name, result)
        return None

    title = _WEBVIEW_TITLES.get(view_key, "Pretty LLDB Visualizer")
    session = get_webview_session(view_key, title)
    was_open = session.is_open
    if session.show_or_update(bundle.html, message=bundle.message):
        if was_open:
            result.AppendMessage(
                f"Refreshed {view_key} visualizer for '{var_name}' in place."
            )
        else:
            result.AppendMessage(
                f"Opened {view_key} visualizer for '{var_name}' in a new tab."
            )
        return session

    _display_html_content(bundle.html, var_name, result)
    return None


def _register_live_view(debugger, view_key, var_name, session, recompute):
    """Pin a freshly opened view so the stop-hook refreshes it while stepping.

    ``recompute`` takes a freshly resolved ``SBValue`` and returns a
    ``RenderBundle`` (or ``None``); it is replayed on every process stop.
    """

    live_refresh.pin_view(view_key, var_name, session, recompute)
    live_refresh.ensure_stop_hook_installed(debugger)


def _validate_visualizable_structure(result, structure_name, extraction):
    """Validate that a structure is supported and non-empty before rendering."""

    if extraction.error_message:
        result.SetError(unsupported_layout_message(structure_name))
        return False
    if extraction.is_empty:
        result.AppendMessage(empty_structure_message(structure_name))
        return False
    return True


def _set_html_generation_error(result, error):
    """Surface template-generation failures as command errors."""

    result.SetError(str(error))


def export_list_web_command(debugger, command, result, internal_dict):
    """Generate and display the interactive HTML visualizer for a list."""

    _, var_name, valobj = resolve_command_variable(
        debugger,
        command,
        result,
        "weblist",
    )
    if not valobj:
        return
    extraction = _extract_visualization_structure(valobj, ExtractedLinearStructure)
    if extraction is None:
        result.SetError(unsupported_layout_message("list"))
        return
    if not _validate_visualizable_structure(result, "list", extraction):
        return
    try:
        bundle = _compute_list_render(valobj, extracted_list=extraction)
    except HtmlGenerationError as error:
        _set_html_generation_error(result, error)
        return
    session = _present_render_bundle("list", bundle, var_name, result)
    if session is not None:
        _register_live_view(
            debugger,
            "list",
            var_name,
            session,
            lambda fresh: _compute_list_render(fresh),
        )


def export_sequence_web_command(debugger, command, result, internal_dict):
    """Generate and display the interactive grid visualizer for a sequence."""

    _, var_name, valobj = resolve_command_variable(
        debugger,
        command,
        result,
        "webseq",
    )
    if not valobj:
        return
    extraction = _extract_visualization_structure(valobj, ExtractedLinearStructure)
    if extraction is None:
        result.SetError(unsupported_layout_message("sequence"))
        return
    if not _validate_visualizable_structure(result, "sequence", extraction):
        return
    try:
        bundle = _compute_sequence_render(valobj, extracted_list=extraction)
    except HtmlGenerationError as error:
        _set_html_generation_error(result, error)
        return
    session = _present_render_bundle("sequence", bundle, var_name, result)
    if session is not None:
        _register_live_view(
            debugger,
            "sequence",
            var_name,
            session,
            lambda fresh: _compute_sequence_render(fresh),
        )


def export_tree_web_command(debugger, command, result, internal_dict):
    """Generate and display the interactive HTML visualizer for a tree."""

    args, var_name, valobj = resolve_command_variable(
        debugger,
        command,
        result,
        "webtree",
        "<variable> [preorder|inorder|postorder]",
    )
    if not valobj:
        return
    traversal_name = args[1] if len(args) > 1 else None
    try:
        _, resolved_traversal_name = create_tree_traversal_strategy(
            traversal_name,
            default_mode=g_config.tree_traversal_strategy,
        )
    except ValueError as error:
        result.SetError(str(error))
        return
    extraction = _extract_visualization_structure(valobj, ExtractedTreeStructure)
    if extraction is None:
        result.SetError(unsupported_layout_message("tree"))
        return
    if not _validate_visualizable_structure(result, "tree", extraction):
        return
    try:
        bundle = _compute_tree_render(
            valobj,
            traversal_name=resolved_traversal_name,
            extracted_tree=extraction,
        )
    except HtmlGenerationError as error:
        _set_html_generation_error(result, error)
        return
    session = _present_render_bundle("tree", bundle, var_name, result)
    if session is not None:
        _register_live_view(
            debugger,
            "tree",
            var_name,
            session,
            lambda fresh: _compute_tree_render(
                fresh, traversal_name=resolved_traversal_name
            ),
        )


def export_graph_web_command(debugger, command, result, internal_dict):
    """Generate and display the interactive HTML visualizer for a graph."""

    args, var_name, valobj = resolve_command_variable(
        debugger,
        command,
        result,
        "webgraph",
        "<variable> [directed|undirected]",
    )
    if not valobj:
        return
    mode_token = args[1] if len(args) > 1 else None
    try:
        directed = parse_graph_render_mode(mode_token)
    except ValueError as error:
        result.SetError(str(error))
        return
    extraction = _extract_visualization_structure(valobj, ExtractedGraphStructure)
    if extraction is None:
        result.SetError(unsupported_layout_message("graph"))
        return
    if not _validate_visualizable_structure(result, "graph", extraction):
        return
    try:
        bundle = _compute_graph_render(
            valobj,
            directed=directed,
            extracted_graph=extraction,
        )
    except HtmlGenerationError as error:
        _set_html_generation_error(result, error)
        return
    session = _present_render_bundle("graph", bundle, var_name, result)
    if session is not None:
        _register_live_view(
            debugger,
            "graph",
            var_name,
            session,
            lambda fresh: _compute_graph_render(fresh, directed=directed),
        )
