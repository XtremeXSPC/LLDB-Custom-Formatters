# ============================================================================ #
"""
Adapter-driven schema resolution for Pretty LLDB structures.

This module defines the adapter catalog used to map user-defined container and
node layouts onto the semantic roles expected by the extraction layer. The
resulting schema objects provide a stable contract for summaries, traversal
strategies, renderers, and synthetic providers.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from typing import Optional

from ..core.abi_layouts import iter_container_values
from ..core.child_lookup import get_child_member_by_names
from ..core.pointers import get_raw_pointer
from .adapter_resolution import (
    _empty_adapter_match,
    _select_node_adapter,
    _select_value_adapter,
)
from .adapter_types import (
    COMMON_SIZE_FIELDS as COMMON_SIZE_FIELDS,
    COMMON_VALUE_FIELDS as COMMON_VALUE_FIELDS,
    AdapterDefinition as AdapterDefinition,
    GraphContainerSchema,
    GraphNodeSchema,
    LinearContainerSchema,
    LinearNodeSchema,
    TreeContainerSchema,
    TreeNodeSchema,
)
from .builtin_adapters import (
    GRAPH_CONTAINER_ADAPTERS as GRAPH_CONTAINER_ADAPTERS,
    GRAPH_NODE_ADAPTERS as GRAPH_NODE_ADAPTERS,
    LINEAR_CONTAINER_ADAPTERS as LINEAR_CONTAINER_ADAPTERS,
    LINEAR_NODE_ADAPTERS as LINEAR_NODE_ADAPTERS,
    TREE_CONTAINER_ADAPTERS as TREE_CONTAINER_ADAPTERS,
    TREE_NODE_ADAPTERS as TREE_NODE_ADAPTERS,
)


def _adapter_with_source(adapter_definition, source_plugin):
    """Return an adapter carrying the requested plugin source metadata."""

    if source_plugin is not None:
        source_plugin = getattr(source_plugin, "name", str(source_plugin))
    if source_plugin is None or adapter_definition.source_plugin == source_plugin:
        return adapter_definition
    return AdapterDefinition(
        name=adapter_definition.name,
        roles=adapter_definition.roles,
        required_roles=adapter_definition.required_roles,
        type_name_patterns=adapter_definition.type_name_patterns,
        source_plugin=source_plugin,
    )


def _append_adapter(adapter_registry, adapter_definition, source_plugin=None):
    """Append one adapter to a registry unless the exact definition exists."""

    adapter = _adapter_with_source(adapter_definition, source_plugin)
    for existing in adapter_registry:
        if existing == adapter:
            return adapter, adapter_registry
    return adapter, adapter_registry + (adapter,)


def register_linear_container_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided linear container adapter."""

    global LINEAR_CONTAINER_ADAPTERS
    adapter, LINEAR_CONTAINER_ADAPTERS = _append_adapter(
        LINEAR_CONTAINER_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_linear_node_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided linear node adapter."""

    global LINEAR_NODE_ADAPTERS
    adapter, LINEAR_NODE_ADAPTERS = _append_adapter(
        LINEAR_NODE_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_tree_container_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided tree container adapter."""

    global TREE_CONTAINER_ADAPTERS
    adapter, TREE_CONTAINER_ADAPTERS = _append_adapter(
        TREE_CONTAINER_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_tree_node_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided tree node adapter."""

    global TREE_NODE_ADAPTERS
    adapter, TREE_NODE_ADAPTERS = _append_adapter(
        TREE_NODE_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_graph_container_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided graph container adapter."""

    global GRAPH_CONTAINER_ADAPTERS
    adapter, GRAPH_CONTAINER_ADAPTERS = _append_adapter(
        GRAPH_CONTAINER_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_graph_node_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided graph node adapter."""

    global GRAPH_NODE_ADAPTERS
    adapter, GRAPH_NODE_ADAPTERS = _append_adapter(
        GRAPH_NODE_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def reset_registered_adapters():
    """Restore every adapter registry to the builtin catalog.

    Plugin registration appends to the module-level registries, which persist
    for the whole debugger session. Tests and plugin reloads use this to drop
    plugin-provided adapters without reimporting the package. Note that only
    the registries in this module are authoritative: the tuples in
    ``builtin_adapters`` are never mutated and are safe to restore from.
    """

    global LINEAR_CONTAINER_ADAPTERS, LINEAR_NODE_ADAPTERS
    global TREE_CONTAINER_ADAPTERS, TREE_NODE_ADAPTERS
    global GRAPH_CONTAINER_ADAPTERS, GRAPH_NODE_ADAPTERS

    from . import builtin_adapters

    LINEAR_CONTAINER_ADAPTERS = builtin_adapters.LINEAR_CONTAINER_ADAPTERS
    LINEAR_NODE_ADAPTERS = builtin_adapters.LINEAR_NODE_ADAPTERS
    TREE_CONTAINER_ADAPTERS = builtin_adapters.TREE_CONTAINER_ADAPTERS
    TREE_NODE_ADAPTERS = builtin_adapters.TREE_NODE_ADAPTERS
    GRAPH_CONTAINER_ADAPTERS = builtin_adapters.GRAPH_CONTAINER_ADAPTERS
    GRAPH_NODE_ADAPTERS = builtin_adapters.GRAPH_NODE_ADAPTERS


def _record_resolutions(
    diagnostics, adapter, matched_fields, role_names, probe_result=None
):
    """Forward adapter field matches to the shared diagnostics collector."""

    if diagnostics is None or adapter is None:
        return

    if adapter.source_plugin and hasattr(diagnostics, "note"):
        diagnostics.note(
            "plugin_adapter",
            f"Matched adapter '{adapter.name}' from plugin '{adapter.source_plugin}'.",
            source_plugin=adapter.source_plugin,
            adapter=adapter.name,
        )

    if probe_result is not None and hasattr(diagnostics, "note"):
        diagnostics.note(
            "adapter_confidence",
            f"Matched adapter '{adapter.name}' with {probe_result.confidence.value} confidence.",
        )
        # A structural-only match means the value's fields fit but its type
        # name did not: the exact situation where an unrelated type can be
        # claimed by a formatter. Surface it as a warning, not a note, so
        # `formatter_explain` and the diag suffix make the risk visible.
        if not probe_result.type_name_matched and hasattr(diagnostics, "warn"):
            diagnostics.warn(
                "adapter_structural_match_only",
                f"Adapter '{adapter.name}' matched by field layout only; "
                "the type name did not match any adapter pattern.",
            )

    for role, candidates in adapter.roles.items():
        diagnostics.record_resolution(
            role_names[role],
            list(candidates),
            matched_fields.get(role),
        )


def resolve_linear_container_schema(value, diagnostics=None) -> LinearContainerSchema:
    """Resolve the storage schema for a supported linear container value."""

    match = (
        _select_value_adapter(value, LINEAR_CONTAINER_ADAPTERS)
        or _empty_adapter_match()
    )
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {
            "head": "container_head",
            "tail": "container_tail",
            "size": "container_size",
        },
        match.get("probe_result"),
    )
    return LinearContainerSchema(
        adapter_name=adapter.name if adapter else None,
        confidence=match.get("confidence", "none"),
        head_field=match["matched_fields"].get("head"),
        tail_field=match["matched_fields"].get("tail"),
        size_field=match["matched_fields"].get("size"),
        head_ptr=match["matched_children"].get("head"),
        tail_ptr=match["matched_children"].get("tail"),
        size_member=match["matched_children"].get("size"),
    )


def resolve_linear_node_schema(value_or_type, diagnostics=None) -> LinearNodeSchema:
    """Resolve the node schema for a supported linear structure layout."""

    match = (
        _select_node_adapter(value_or_type, LINEAR_NODE_ADAPTERS)
        or _empty_adapter_match()
    )
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {"value": "node_value", "next": "node_next", "prev": "node_prev"},
        match.get("probe_result"),
    )
    return LinearNodeSchema(
        adapter_name=adapter.name if adapter else None,
        confidence=match.get("confidence", "none"),
        value_field=match["matched_fields"].get("value"),
        next_field=match["matched_fields"].get("next"),
        prev_field=match["matched_fields"].get("prev"),
    )


def resolve_tree_container_schema(value, diagnostics=None) -> TreeContainerSchema:
    """Resolve the storage schema for a supported tree container value."""

    match = (
        _select_value_adapter(value, TREE_CONTAINER_ADAPTERS) or _empty_adapter_match()
    )
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {"root": "container_root", "size": "container_size"},
        match.get("probe_result"),
    )
    return TreeContainerSchema(
        adapter_name=adapter.name if adapter else None,
        confidence=match.get("confidence", "none"),
        root_field=match["matched_fields"].get("root"),
        size_field=match["matched_fields"].get("size"),
        root_ptr=match["matched_children"].get("root"),
        size_member=match["matched_children"].get("size"),
    )


def resolve_tree_node_schema(value_or_type, diagnostics=None) -> TreeNodeSchema:
    """Resolve the node schema for a supported binary or n-ary tree layout."""

    match = (
        _select_node_adapter(value_or_type, TREE_NODE_ADAPTERS)
        or _empty_adapter_match()
    )
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {
            "value": "node_value",
            "left": "node_left",
            "right": "node_right",
            "children": "node_children",
        },
        match.get("probe_result"),
    )
    return TreeNodeSchema(
        adapter_name=adapter.name if adapter else None,
        confidence=match.get("confidence", "none"),
        value_field=match["matched_fields"].get("value"),
        left_field=match["matched_fields"].get("left"),
        right_field=match["matched_fields"].get("right"),
        children_field=match["matched_fields"].get("children"),
    )


def resolve_graph_container_schema(value, diagnostics=None) -> GraphContainerSchema:
    """Resolve the storage schema for a supported graph container value."""

    match = (
        _select_value_adapter(value, GRAPH_CONTAINER_ADAPTERS) or _empty_adapter_match()
    )
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {
            "nodes": "container_nodes",
            "node_count": "container_node_count",
            "edge_count": "container_edge_count",
        },
        match.get("probe_result"),
    )
    return GraphContainerSchema(
        adapter_name=adapter.name if adapter else None,
        confidence=match.get("confidence", "none"),
        nodes_field=match["matched_fields"].get("nodes"),
        node_count_field=match["matched_fields"].get("node_count"),
        edge_count_field=match["matched_fields"].get("edge_count"),
        nodes_container=match["matched_children"].get("nodes"),
        node_count_member=match["matched_children"].get("node_count"),
        edge_count_member=match["matched_children"].get("edge_count"),
    )


def resolve_graph_node_schema(value_or_type, diagnostics=None) -> GraphNodeSchema:
    """Resolve the node schema for a supported graph node layout."""

    match = (
        _select_node_adapter(value_or_type, GRAPH_NODE_ADAPTERS)
        or _empty_adapter_match()
    )
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {"value": "node_value", "neighbors": "node_neighbors"},
        match.get("probe_result"),
    )
    return GraphNodeSchema(
        adapter_name=adapter.name if adapter else None,
        confidence=match.get("confidence", "none"),
        value_field=match["matched_fields"].get("value"),
        neighbors_field=match["matched_fields"].get("neighbors"),
    )


def get_resolved_child(value, field_name):
    """Return the concrete child for one previously resolved field name."""

    if not field_name:
        return None
    return get_child_member_by_names(value, [field_name])


def get_tree_children(node_struct, schema: Optional[TreeNodeSchema] = None):
    """
    Return the non-null children for a tree node using the resolved schema.

    The helper supports both n-ary container fields and classic binary
    left/right layouts, always filtering out null pointer entries.
    """

    if schema is None:
        schema = resolve_tree_node_schema(node_struct)

    children = []
    if schema.children_field:
        children_container = get_resolved_child(node_struct, schema.children_field)
        if (
            children_container
            and children_container.IsValid()
            and children_container.MightHaveChildren()
        ):
            for child in iter_container_values(children_container):
                if child and get_raw_pointer(child) != 0:
                    children.append(child)
            return children

    for field_name in (schema.left_field, schema.right_field):
        child = get_resolved_child(node_struct, field_name)
        if child and get_raw_pointer(child) != 0:
            children.append(child)

    return children
