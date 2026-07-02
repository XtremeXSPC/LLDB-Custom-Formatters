# ============================================================================ #
"""
Traversal helpers for normalized Pretty LLDB extraction models.

These helpers operate on extracted model data rather than live LLDB pointers,
so command, schema, DOT, and web paths can share traversal semantics for
plugin-provided structures that no longer have concrete node pointers.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from .helpers import g_config
from .value_rendering import SUMMARY_CYCLE_MARKER


def extracted_tree_child_addresses(node):
    """Return child addresses from an extracted tree node in semantic order."""

    addresses = []
    if getattr(node, "left_child", 0):
        addresses.append(node.left_child)
    if getattr(node, "right_child", 0):
        addresses.append(node.right_child)

    seen = set(addresses)
    for child_address in node.children:
        if child_address in seen:
            continue
        addresses.append(child_address)
        seen.add(child_address)
    return addresses


def _schedule_extracted_tree_frames(order, node, depth):
    """Return traversal stack frames for one extracted tree node."""

    visit_frame = ("visit", node.address, depth)
    children = extracted_tree_child_addresses(node)

    if order == "preorder":
        frames = [("enter", child, depth + 1) for child in reversed(children)]
        frames.append(visit_frame)
        return frames

    if order == "postorder":
        frames = [visit_frame]
        frames.extend(("enter", child, depth + 1) for child in reversed(children))
        return frames

    if node.left_child or node.right_child:
        frames = []
        if node.right_child:
            frames.append(("enter", node.right_child, depth + 1))
        frames.append(visit_frame)
        if node.left_child:
            frames.append(("enter", node.left_child, depth + 1))
        return frames

    frames = [("enter", child, depth + 1) for child in reversed(children[1:])]
    frames.append(visit_frame)
    if children:
        frames.append(("enter", children[0], depth + 1))
    return frames


def _extracted_tree_root_address(extraction, nodes_by_address):
    """Return the explicit or fallback root address for one extracted tree."""

    root_address = extraction.root_address
    if root_address == 0 and extraction.nodes:
        root_address = extraction.nodes[0].address
    if root_address == 0 or root_address not in nodes_by_address:
        return 0
    return root_address


def traverse_extracted_tree_values(extraction, order, max_items):
    """Traverse an extracted tree model without requiring live LLDB node pointers."""

    nodes_by_address = {node.address: node for node in extraction.nodes}
    root_address = _extracted_tree_root_address(extraction, nodes_by_address)
    if root_address == 0:
        return [], {"truncated": False, "depth_limited": False}

    values = []
    visited = set()
    depth_limited = False
    limit_reached = False
    stack = [("enter", root_address, 0)]

    while stack:
        if max_items is not None and len(values) >= max_items:
            limit_reached = True
            break

        state, node_address, depth = stack.pop()
        if state == "visit":
            values.append(nodes_by_address[node_address].value)
            continue

        if node_address == 0 or node_address not in nodes_by_address:
            continue
        if depth > g_config.tree_max_depth:
            depth_limited = True
            continue
        if node_address in visited:
            if max_items is None or len(values) < max_items:
                values.append(SUMMARY_CYCLE_MARKER)
            continue
        visited.add(node_address)

        node = nodes_by_address[node_address]
        for frame in _schedule_extracted_tree_frames(order, node, depth):
            stack.append(frame)

    return values, {
        "truncated": limit_reached or depth_limited,
        "depth_limited": depth_limited,
    }


def traverse_extracted_tree_addresses(extraction, order, max_items=None):
    """Return normalized tree node addresses in one configured traversal order."""

    nodes_by_address = {node.address: node for node in extraction.nodes}
    root_address = _extracted_tree_root_address(extraction, nodes_by_address)
    if root_address == 0:
        return []

    addresses = []
    visited = set()
    stack = [("enter", root_address, 0)]

    while stack:
        if max_items is not None and len(addresses) >= max_items:
            break

        state, node_address, depth = stack.pop()
        if state == "visit":
            addresses.append(node_address)
            continue

        if node_address == 0 or node_address not in nodes_by_address:
            continue
        if depth > g_config.tree_max_depth:
            continue
        if node_address in visited:
            continue
        visited.add(node_address)

        node = nodes_by_address[node_address]
        for frame in _schedule_extracted_tree_frames(order, node, depth):
            stack.append(frame)

    return addresses


__all__ = [
    "extracted_tree_child_addresses",
    "traverse_extracted_tree_addresses",
    "traverse_extracted_tree_values",
]
