# ============================================================================ #
"""
Tree ordering and layout helpers for renderer payloads.

The functions here operate on normalized tree extraction models and return
deterministic sibling ordering plus stable web coordinates. Keeping them
separate from payload serialization makes the tree rendering policy easier to
test and evolve without crowding the renderer facade.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

_TREE_WEB_X_SPACING = 90
_TREE_WEB_Y_SPACING = 125


def sorted_tree_nodes(extracted_tree):
    """Return tree nodes in deterministic address order for stable rendering."""

    return sorted(extracted_tree.nodes, key=lambda node: node.address)


def sorted_tree_edges(extracted_tree):
    """Return tree edges in deterministic source/target order."""

    return sorted(extracted_tree.edges, key=lambda edge: (edge.source, edge.target))


def tree_nodes_by_address(extracted_tree):
    """Index extracted tree nodes by address for renderer-side structural lookups."""

    return {node.address: node for node in extracted_tree.nodes}


def ordered_tree_edges(extracted_tree):
    """
    Return tree edges in semantic child order rather than raw address order.

    For binary trees, preserving left-before-right matters for DOT exports and
    for any renderer that wants stable sibling semantics. We therefore prefer
    the child order captured on each extracted node and only fall back to a
    deterministic source/target sort for orphaned edge records.
    """

    edge_lookup = {(edge.source, edge.target): edge for edge in extracted_tree.edges}
    ordered_edges = []
    seen_keys = set()

    for node in sorted_tree_nodes(extracted_tree):
        ordered_targets = []
        if getattr(node, "left_child", 0):
            ordered_targets.append((node.left_child, "left"))
        if getattr(node, "right_child", 0):
            ordered_targets.append((node.right_child, "right"))

        seen_targets = {target for target, _ in ordered_targets}
        for child_address in node.children:
            if child_address not in seen_targets:
                ordered_targets.append((child_address, "child"))

        for target, slot in ordered_targets:
            edge = edge_lookup.get((node.address, target))
            if edge is None:
                continue
            ordered_edges.append((edge, slot))
            seen_keys.add((edge.source, edge.target))

    for edge in sorted_tree_edges(extracted_tree):
        key = (edge.source, edge.target)
        if key in seen_keys:
            continue
        ordered_edges.append((edge, "child"))

    return ordered_edges


def _compute_binary_tree_layout(extracted_tree):
    """Compute stable top-down positions that preserve binary left/right semantics."""

    nodes_by_address = tree_nodes_by_address(extracted_tree)
    root_address = extracted_tree.root_address
    if root_address == 0 or root_address not in nodes_by_address:
        return {}

    layout = {}
    next_x_index = 0
    visited = set()
    stack = [("enter", root_address, 0)]

    while stack:
        state, node_address, depth = stack.pop()
        if node_address == 0 or node_address not in nodes_by_address:
            continue
        if state == "visit":
            layout[node_address] = {"depth": depth, "x_index": next_x_index}
            next_x_index += 1
            continue
        if node_address in visited:
            continue
        visited.add(node_address)

        node = nodes_by_address[node_address]
        if getattr(node, "right_child", 0):
            stack.append(("enter", node.right_child, depth + 1))
        stack.append(("visit", node_address, depth))
        if getattr(node, "left_child", 0):
            stack.append(("enter", node.left_child, depth + 1))

    return {
        address: {
            "depth": values["depth"],
            "x": values["x_index"] * _TREE_WEB_X_SPACING,
            "y": values["depth"] * _TREE_WEB_Y_SPACING,
        }
        for address, values in layout.items()
    }


def _compute_generic_tree_layout(extracted_tree):
    """Compute stable tree positions for n-ary layouts using ordered leaf slots."""

    nodes_by_address = tree_nodes_by_address(extracted_tree)
    root_address = extracted_tree.root_address
    if root_address == 0 or root_address not in nodes_by_address:
        return {}

    ordered_addresses = []
    depth_by_address = {}
    seen = set()
    stack = [(root_address, 0)]

    while stack:
        node_address, depth = stack.pop()
        if node_address == 0 or node_address not in nodes_by_address or node_address in seen:
            continue
        seen.add(node_address)
        ordered_addresses.append(node_address)
        depth_by_address[node_address] = depth

        children = nodes_by_address[node_address].children
        for child_address in reversed(children):
            stack.append((child_address, depth + 1))

    next_x_index = 0
    x_by_address = {}
    for node_address in reversed(ordered_addresses):
        visible_children = [
            child_address
            for child_address in nodes_by_address[node_address].children
            if child_address in x_by_address
        ]
        if visible_children:
            x_by_address[node_address] = (
                x_by_address[visible_children[0]] + x_by_address[visible_children[-1]]
            ) / 2.0
        else:
            x_by_address[node_address] = float(next_x_index)
            next_x_index += 1

    return {
        address: {
            "depth": depth_by_address.get(address, 0),
            "x": x_by_address.get(address, 0.0) * _TREE_WEB_X_SPACING,
            "y": depth_by_address.get(address, 0) * _TREE_WEB_Y_SPACING,
        }
        for address in ordered_addresses
    }


def compute_tree_layout(extracted_tree):
    """Return stable tree node positions for hierarchical web rendering."""

    if extracted_tree.child_mode == "binary":
        return _compute_binary_tree_layout(extracted_tree)
    return _compute_generic_tree_layout(extracted_tree)


__all__ = [
    "compute_tree_layout",
    "ordered_tree_edges",
    "sorted_tree_edges",
    "sorted_tree_nodes",
    "tree_nodes_by_address",
]
