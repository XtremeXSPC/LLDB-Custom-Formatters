# ============================================================================ #
"""
Built-in schema adapter catalog.

The resolver facade imports these tuples as its default adapter registries, and
plugin registration appends to them at runtime through ``schema.adapters``.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from .adapter_types import AdapterDefinition, COMMON_SIZE_FIELDS, COMMON_VALUE_FIELDS


LINEAR_CONTAINER_ADAPTERS = (
    AdapterDefinition(
        name="linear_standard_container",
        roles={
            "head": ("head", "m_head", "_head", "top"),
            "tail": ("tail", "m_tail", "_tail", "rear", "back"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("head",),
        type_name_patterns=(r"list", r"stack", r"queue"),
    ),
    AdapterDefinition(
        name="linear_first_container",
        roles={
            "head": ("first", "front", "begin", "begin_", "first_node"),
            "tail": ("last", "back", "end", "end_", "tail", "rear"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("head",),
        type_name_patterns=(r"list", r"queue"),
    ),
)

LINEAR_NODE_ADAPTERS = (
    AdapterDefinition(
        name="linear_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "next": ("next", "m_next", "_next", "pNext"),
            "prev": ("prev", "m_prev", "_prev", "pPrev", "previous"),
        },
        required_roles=("value", "next"),
        type_name_patterns=(r"list", r"node", r"stack", r"queue"),
    ),
    AdapterDefinition(
        name="linear_link_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "next": ("link", "m_link", "_link", "node_next", "next_node", "next_"),
            "prev": ("back", "prev", "previous", "prev_link", "previous_link"),
        },
        required_roles=("value", "next"),
        type_name_patterns=(r"list", r"node"),
    ),
)

TREE_CONTAINER_ADAPTERS = (
    AdapterDefinition(
        name="tree_standard_container",
        roles={
            "root": ("root", "m_root", "_root"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("root",),
        type_name_patterns=(r"tree",),
    ),
    AdapterDefinition(
        name="tree_alt_container",
        roles={
            "root": ("root_node", "origin", "entry"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("root",),
        type_name_patterns=(r"tree",),
    ),
)

TREE_NODE_ADAPTERS = (
    AdapterDefinition(
        name="tree_binary_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "left": ("left", "m_left", "_left"),
            "right": ("right", "m_right", "_right"),
        },
        required_roles=("value",),
        type_name_patterns=(r"tree", r"node"),
    ),
    AdapterDefinition(
        name="tree_binary_alt_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "left": ("lhs", "left_child", "child_left"),
            "right": ("rhs", "right_child", "child_right"),
        },
        required_roles=("value",),
        type_name_patterns=(r"tree", r"node"),
    ),
    AdapterDefinition(
        name="tree_nary_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "children": ("children", "m_children", "_children"),
        },
        required_roles=("value", "children"),
        type_name_patterns=(r"tree", r"node"),
    ),
    AdapterDefinition(
        name="tree_nary_alt_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "children": ("kids", "child_nodes", "nodes", "descendants"),
        },
        required_roles=("value", "children"),
        type_name_patterns=(r"tree", r"node"),
    ),
)

GRAPH_CONTAINER_ADAPTERS = (
    AdapterDefinition(
        name="graph_standard_container",
        roles={
            "nodes": ("nodes", "m_nodes", "adj", "adjacency_list"),
            "node_count": ("num_nodes", "V", "node_count"),
            "edge_count": ("num_edges", "E", "edge_count"),
        },
        required_roles=("nodes",),
        type_name_patterns=(r"graph",),
    ),
    AdapterDefinition(
        name="graph_alt_container",
        roles={
            "nodes": ("vertices", "vertex_list", "graph_nodes"),
            "node_count": ("vertex_count", "vertices_count", "num_vertices"),
            "edge_count": ("edge_total", "edges_count", "num_edges"),
        },
        required_roles=("nodes",),
        type_name_patterns=(r"graph",),
    ),
)

GRAPH_NODE_ADAPTERS = (
    AdapterDefinition(
        name="graph_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "neighbors": ("neighbors", "adj", "edges", "adjacency"),
        },
        required_roles=("value", "neighbors"),
        type_name_patterns=(r"graph", r"vertex", r"node"),
    ),
    AdapterDefinition(
        name="graph_alt_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "neighbors": ("connections", "links", "adjacent", "neighbors_"),
        },
        required_roles=("value", "neighbors"),
        type_name_patterns=(r"graph", r"vertex", r"node"),
    ),
)


__all__ = [
    "GRAPH_CONTAINER_ADAPTERS",
    "GRAPH_NODE_ADAPTERS",
    "LINEAR_CONTAINER_ADAPTERS",
    "LINEAR_NODE_ADAPTERS",
    "TREE_CONTAINER_ADAPTERS",
    "TREE_NODE_ADAPTERS",
]
