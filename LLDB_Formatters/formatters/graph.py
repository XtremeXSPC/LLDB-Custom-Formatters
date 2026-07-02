# ============================================================================ #
"""
Graph-formatting entry points for Pretty LLDB.

This module hosts the LLDB-facing graph providers used by the project:
synthetic children for graph containers, summaries for graph nodes, and the
command that exports extracted graphs to Graphviz format.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from ..core.abi_layouts import iter_container_values
from ..commands.helpers import (
    empty_structure_message,
    find_variable,
    normalize_output_path,
    resolve_command_arguments,
    unsupported_layout_message,
)
from ..core.extraction import extract_graph_structure
from ..core.extraction_models import ExtractedGraphStructure
from ..core.helpers import (
    Colors,
    _safe_get_node_from_pointer,
    debug_print,
    g_config,
    should_use_colors,
)
from ..core.value_rendering import SUMMARY_TRUNCATION_MARKER, get_value_summary
from ..plugins.registry import register_summary, register_synthetic
from ..rendering.renderers import render_graph_dot
from ..schema.adapters import (
    get_resolved_child,
    resolve_graph_container_schema,
    resolve_graph_node_schema,
)
from ..core.summary_contract import append_incomplete_marker, unsupported_layout_summary
from ..core.synthetic_support import parse_synthetic_child_index
from ..core.structure_models import extract_structure_model
from ..rendering.options import parse_graph_export_arguments


def format_graph_container_summary_from_extraction(extraction):
    """Format a normalized graph extraction result as an LLDB summary string."""

    diagnostics_suffix = (
        extraction.diagnostics.compact_summary() if g_config.diagnostics_enabled else ""
    )
    if extraction.error_message:
        return unsupported_layout_summary("graph", diagnostics_suffix)
    if extraction.is_empty:
        return f"Graph is empty{diagnostics_suffix}"

    summary = "Graph"
    if extraction.num_nodes is not None:
        summary += f" | V = {extraction.num_nodes}"
    if extraction.num_edges is not None:
        summary += f" | E = {extraction.num_edges}"
    summary = append_incomplete_marker(summary, extraction)
    return f"{summary}{diagnostics_suffix}"


@register_synthetic(r"^(Custom|My)?Graph<.*>$")
class GraphProvider:
    """Expose the graph node container as synthetic LLDB children."""

    def __init__(self, valobj, internal_dict):
        self.valobj = valobj
        self.nodes_container = None
        self.node_entries = []
        self._loaded = False
        # update() is called on-demand to ensure it has the latest state.

    def update(self):
        """Resolve and cache the graph field that stores the node collection."""
        try:
            self.nodes_container = resolve_graph_container_schema(self.valobj).nodes_container
            self.node_entries = []
            if self.nodes_container and self.nodes_container.IsValid():
                self.node_entries = iter_container_values(
                    self.nodes_container,
                    max_items=g_config.synthetic_max_children,
                )
            self._loaded = True
        except Exception as exc:
            self.nodes_container = None
            self.node_entries = []
            self._loaded = True
            debug_print(f"GraphProvider.update() failed: {exc}")

    def _ensure_updated(self):
        """Populate the cached node container before synthetic access."""

        if not self._loaded:
            self.update()

    def num_children(self):
        """Return how many graph nodes LLDB should expose as children."""
        try:
            self._ensure_updated()
            return len(self.node_entries)
        except Exception as exc:
            debug_print(f"GraphProvider.num_children() failed: {exc}")
            return 0

    def get_child_at_index(self, index):
        """Return the node child at `index`, or `None` when it is unavailable."""
        try:
            self._ensure_updated()
            if 0 <= index < len(self.node_entries):
                child = self.node_entries[index]
                resolved_child = _safe_get_node_from_pointer(child)
                if resolved_child and resolved_child.IsValid():
                    return resolved_child
                return child
            return None
        except Exception as exc:
            debug_print(f"GraphProvider.get_child_at_index() failed: {exc}")
            return None

    def get_child_index(self, name):
        """Translate an LLDB synthetic child label into its numeric index."""

        return parse_synthetic_child_index(name)

    def get_summary(self):
        """
        Build the container-level summary shown next to the graph variable.

        The summary reports the extracted vertex and edge counts when they can
        be determined and preserves incomplete-layout diagnostics consistently
        with the rest of the formatter family.
        """
        try:
            extraction = extract_graph_structure(self.valobj)
            return format_graph_container_summary_from_extraction(extraction)
        except Exception as exc:
            debug_print(f"GraphProvider.get_summary() failed: {exc}")
            return f"<formatter error: {exc}>"


@register_summary(r"^(Custom|My)?(Graph)?Node<.*>$")
def graph_node_summary_provider(valobj, internal_dict):
    """
    Summarize one graph node and preview its immediate neighbors.

    The provider resolves the node payload and neighbor container through the
    schema layer, then emits a bounded adjacency preview suitable for the LLDB
    variables pane.
    """
    try:
        schema = resolve_graph_node_schema(valobj)
        if not schema.value_field or not schema.neighbors_field:
            return unsupported_layout_summary("graph")

        use_colors = should_use_colors()
        C_YELLOW = Colors.YELLOW if use_colors else ""
        C_RESET = Colors.RESET if use_colors else ""

        node_value = get_resolved_child(valobj, schema.value_field)
        neighbors = get_resolved_child(valobj, schema.neighbors_field)

        val_str = get_value_summary(node_value)
        summary = f"{C_YELLOW}{val_str}{C_RESET}"

        if neighbors and neighbors.IsValid() and neighbors.MightHaveChildren():
            max_neighbors = g_config.graph_max_neighbors
            neighbor_entries = iter_container_values(neighbors, max_items=max_neighbors + 1)
            neighbor_summaries = []
            is_truncated = len(neighbor_entries) > max_neighbors

            for neighbor_entry in neighbor_entries[:max_neighbors]:
                neighbor_node = _safe_get_node_from_pointer(neighbor_entry)

                if neighbor_node and neighbor_node.IsValid():
                    neighbor_schema = resolve_graph_node_schema(neighbor_node)
                    neighbor_val = get_resolved_child(neighbor_node, neighbor_schema.value_field)
                    neighbor_summary = get_value_summary(neighbor_val)
                    if neighbor_summary:
                        neighbor_summaries.append(neighbor_summary)

            if neighbor_summaries:
                summary += f" -> [{', '.join(neighbor_summaries)}]"
            if is_truncated:
                summary += f" {SUMMARY_TRUNCATION_MARKER}"

        return summary
    except Exception as exc:
        debug_print(f"graph_node_summary_provider() failed: {exc}")
        return f"<formatter error: {exc}>"


def export_graph_command(debugger, command, result, internal_dict):
    """
    Export a supported graph container to a Graphviz `.dot` file.

    The command validates the structure, resolves the requested directed or
    undirected rendering mode, and writes the renderer output to disk.
    """
    args, frame = resolve_command_arguments(
        debugger,
        command,
        result,
        "export_graph",
        "<variable> [file.dot] [directed|undirected]",
        min_args=1,
    )
    if not args or not frame:
        return

    var_name = args[0]
    try:
        output_filename, directed = parse_graph_export_arguments(args)
    except ValueError as error:
        result.SetError(str(error))
        return

    try:
        output_path = normalize_output_path(output_filename)
    except ValueError as error:
        result.SetError(str(error))
        return

    graph_val = find_variable(frame, var_name, result)
    if not graph_val:
        return

    model = extract_structure_model(graph_val, expected_type=ExtractedGraphStructure)
    extracted_graph = model.extraction
    if extracted_graph is None:
        result.SetError(unsupported_layout_message("graph"))
        return
    if extracted_graph.error_message:
        result.SetError(unsupported_layout_message("graph"))
        return
    if extracted_graph.is_empty:
        result.AppendMessage(empty_structure_message("graph"))
        return

    dot_content = render_graph_dot(extracted_graph, directed=directed)
    mode_label = "directed" if directed else "undirected"

    try:
        with open(output_path, "w") as f:
            f.write(dot_content)
        result.AppendMessage(f"Successfully exported {mode_label} graph to '{output_path}'.")
        result.AppendMessage(f"Run: dot -Tpng {output_path} -o graph.png")
    except IOError as e:
        result.SetError(f"Failed to write to file '{output_path}': {e}")
