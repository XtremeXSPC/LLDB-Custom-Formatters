# ============================================================================ #
"""
Interactive HTML visualizers for Pretty LLDB structures.

This module turns extracted list, tree, and graph data into self-contained
HTML pages backed by bundled SVG/D3 assets. It also provides the LLDB
commands that validate a structure, generate the HTML, and display it either
through CodeLLDB or a fallback browser workflow.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import os
import tempfile
import webbrowser

from ..commands.helpers import (
    empty_structure_message,
    resolve_command_variable,
    unsupported_layout_message,
)
from ..core.extraction_models import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
)
from ..core.helpers import debug_print, g_config
from . import live_refresh
from .assets import _STATIC_FILE_CACHE as _STATIC_FILE_CACHE
from .assets import _TEMPLATE_FILE_CACHE as _TEMPLATE_FILE_CACHE
from .assets import _load_static_file as _load_static_file
from .assets import _load_template_file as _load_template_file
from .assets import _resolve_path_under_base as _resolve_path_under_base
from .options import (
    create_tree_traversal_strategy,
    parse_graph_render_mode,
)
from .render_bundles import (
    HtmlGenerationError,
    _compute_graph_render,
    _compute_list_render,
    _compute_sequence_render,
    _compute_tree_render,
    _extract_visualization_structure,
)
from .render_bundles import RenderBundle as RenderBundle
from .render_bundles import _generate_html as _generate_html
from .render_bundles import generate_graph_visualization_html as generate_graph_visualization_html
from .render_bundles import generate_list_visualization_html as generate_list_visualization_html
from .render_bundles import (
    generate_sequence_visualization_html as generate_sequence_visualization_html,
)
from .render_bundles import generate_tree_visualization_html as generate_tree_visualization_html
from .webview_session import get_webview_session

# =====----- CUSTOM LLDB COMMANDS ---------------------------------------===== #
# These functions are registered in __init__.py and are callable from LLDB.
# ---------------------------------------------------------------------------- #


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
            result.AppendMessage(f"Displayed interactive visualizer for '{var_name}' in a new tab.")
            return
        except Exception as e:
            debug_print(f"Failed to use CodeLLDB display_html: {e}")

    # Fallback for standard terminals
    result.AppendMessage("CodeLLDB API not found. Falling back to a web browser.")
    try:
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".html", encoding="utf-8") as f:
            f.write(html_content)
            output_filename = f.name
        webbrowser.open(f"file://{os.path.realpath(output_filename)}")
        result.AppendMessage(f"Successfully exported visualizer to '{output_filename}'.")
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
            result.AppendMessage(f"Refreshed {view_key} visualizer for '{var_name}' in place.")
        else:
            result.AppendMessage(f"Opened {view_key} visualizer for '{var_name}' in a new tab.")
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
            lambda fresh: _compute_list_render(fresh, include_html=False),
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
            lambda fresh: _compute_sequence_render(fresh, include_html=False),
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
                fresh,
                traversal_name=resolved_traversal_name,
                include_html=False,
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
            lambda fresh: _compute_graph_render(fresh, directed=directed, include_html=False),
        )
