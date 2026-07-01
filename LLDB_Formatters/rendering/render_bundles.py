# ============================================================================ #
"""
Render-bundle construction for Pretty LLDB web visualizers.

This module converts normalized extraction models into self-contained HTML
documents plus live-update messages. Debugger command plumbing stays in
``web_visualizer`` so rendering remains testable without LLDB command state.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import html
from dataclasses import dataclass

from ..core.extraction_models import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
)
from ..core.helpers import g_config, get_raw_pointer
from ..core.model_traversal import traverse_extracted_tree_addresses
from ..core.structure_models import extract_structure_model
from ..schema.renderers import (
    build_graph_renderer_payload_from_schema,
    build_list_renderer_payload_from_schema,
    build_sequence_renderer_payload_from_schema,
    build_tree_renderer_payload_from_schema,
)
from ..schema.snapshot import build_schema_payload_from_extraction
from .assets import _json_for_html_script, materialize_visualizer_html
from .options import create_tree_traversal_strategy

# Message type understood by the bundled webview templates for in-place refresh.
UPDATE_MESSAGE_TYPE = "pretty-lldb/update"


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
        "type": UPDATE_MESSAGE_TYPE,
        "view": view,
        "nodes": nodes,
        "edges": edges,
        "infoHtml": info_html,
    }
    message.update(extra)
    return message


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


def _build_renderer_data_for_list(valobj, extracted_list=None):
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


def _build_renderer_data_for_graph(valobj, directed=True, extracted_graph=None):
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


def _generate_html(template_name, template_data):
    """
    Materialize one HTML visualizer template with the provided payload data.

    Shared CSS and JavaScript are always injected; heavy bundled libraries are
    injected only when the template actually references their placeholder, so
    the generated output stays self-contained without carrying unused assets.
    """
    try:
        return materialize_visualizer_html(template_name, template_data)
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
    list_data = _build_renderer_data_for_list(valobj, extracted_list=extracted_list)
    if not list_data:
        return None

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
        "__TYPE_INFO_HTML__": info_html,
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

    graph_data = _build_renderer_data_for_graph(
        valobj,
        directed=directed,
        extracted_graph=extracted_graph,
    )
    if not graph_data:
        return None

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
        "__TYPE_INFO_HTML__": info_html,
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


__all__ = [
    "HtmlGenerationError",
    "RenderBundle",
    "UPDATE_MESSAGE_TYPE",
    "_build_renderer_data_for_graph",
    "_build_renderer_data_for_list",
    "_build_sequence_data",
    "_compute_graph_render",
    "_compute_list_render",
    "_compute_sequence_render",
    "_compute_tree_render",
    "_extract_visualization_structure",
    "_generate_html",
    "generate_graph_visualization_html",
    "generate_list_visualization_html",
    "generate_sequence_visualization_html",
    "generate_tree_visualization_html",
]
