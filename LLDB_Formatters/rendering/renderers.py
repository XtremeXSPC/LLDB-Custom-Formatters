# ============================================================================ #
"""
Renderer payload and DOT generation helpers for Pretty LLDB.

This module converts extracted list, tree, and graph structures into stable
payloads consumed by the web visualizers and into deterministic DOT output used
for export commands and regression tests.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""

# ============================================================================ #

import re
from typing import Iterable, Optional

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")
_TREE_WEB_X_SPACING = 90
_TREE_WEB_Y_SPACING = 125
_SEQUENCE_MAX_RENDERED_CELLS = 256


def _hex_address(address):
    """Format a numeric address using the hexadecimal style shown in LLDB."""

    return f"0x{address:x}"


def _dot_tree_node_id(address):
    """Return the DOT node identifier used for one extracted tree address."""

    return f"Node_{_hex_address(address)}"


def _dot_tree_placeholder_id(address, slot):
    """Return the DOT identifier used for one invisible binary-tree placeholder."""

    return f"Null_{_hex_address(address)}_{slot}"


def _escape_dot_label(text):
    """Escape label text so it remains valid inside Graphviz DOT strings."""

    return str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _strip_ansi(text):
    """Remove ANSI color sequences so web and DOT renderers receive plain text."""

    return _ANSI_ESCAPE_RE.sub("", str(text))


def _sorted_tree_nodes(extracted_tree):
    """Return tree nodes in deterministic address order for stable rendering."""

    return sorted(extracted_tree.nodes, key=lambda node: node.address)


def _sorted_tree_edges(extracted_tree):
    """Return tree edges in deterministic source/target order."""

    return sorted(extracted_tree.edges, key=lambda edge: (edge.source, edge.target))


def _tree_nodes_by_address(extracted_tree):
    """Index extracted tree nodes by address for renderer-side structural lookups."""

    return {node.address: node for node in extracted_tree.nodes}


def _ordered_tree_edges(extracted_tree):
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

    for node in _sorted_tree_nodes(extracted_tree):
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

    for edge in _sorted_tree_edges(extracted_tree):
        key = (edge.source, edge.target)
        if key in seen_keys:
            continue
        ordered_edges.append((edge, "child"))

    return ordered_edges


def _compute_binary_tree_layout(extracted_tree):
    """Compute stable top-down positions that preserve binary left/right semantics."""

    nodes_by_address = _tree_nodes_by_address(extracted_tree)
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

    nodes_by_address = _tree_nodes_by_address(extracted_tree)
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


def _compute_tree_layout(extracted_tree):
    """Return stable tree node positions for hierarchical web rendering."""

    if extracted_tree.child_mode == "binary":
        return _compute_binary_tree_layout(extracted_tree)
    return _compute_generic_tree_layout(extracted_tree)


def _sorted_graph_nodes(extracted_graph):
    """Return graph nodes in deterministic address order for tests and exports."""

    return sorted(extracted_graph.nodes, key=lambda node: node.address)


def _sorted_graph_edges(extracted_graph):
    """Return graph edges in deterministic source/target order."""

    return sorted(extracted_graph.edges, key=lambda edge: (edge.source, edge.target))


def build_list_renderer_payload(extracted_list):
    """Translate an extracted linear structure into web-renderer payload data."""

    seen_addresses = set()
    nodes_data = []
    edges_data = []

    for index, node in enumerate(extracted_list.nodes):
        node_id = _hex_address(node.address)
        nodes_data.append(
            {
                "id": node_id,
                "label": _strip_ansi(node.value),
                "value": _strip_ansi(node.value),
                "address": node_id,
                "index": index,
            }
        )

        if node.next_address != 0:
            target_id = _hex_address(node.next_address)
            is_cycle_edge = node.next_address in seen_addresses
            edges_data.append(
                {
                    "from": node_id,
                    "to": target_id,
                    "arrows": "to",
                    "kind": "cycle" if is_cycle_edge else "next",
                    "is_cycle_edge": is_cycle_edge,
                }
            )

        # Backward pointers are taken from the real `prev_` member rather than
        # being inferred from traversal order, so a corrupted or mismatched
        # prev link stays visible instead of being silently mirrored.
        if node.prev_address != 0:
            edges_data.append(
                {
                    "from": node_id,
                    "to": _hex_address(node.prev_address),
                    "arrows": "to",
                    "kind": "prev",
                    "is_cycle_edge": False,
                }
            )

        seen_addresses.add(node.address)

    # A container that is circular by contract but stores no physical tail->head
    # pointer (e.g. the ADS CircularLinkedList, whose tail `next_` is null and
    # whose circularity lives in the iterators) gets a distinct "logical wrap"
    # back-edge so the circular nature is visible, without pretending a real
    # pointer exists. It is skipped when a physical cycle edge was already
    # emitted above, and the schema serialization stays free of it.
    has_physical_cycle = any(edge["kind"] == "cycle" for edge in edges_data)
    if extracted_list.is_circular and not has_physical_cycle and nodes_data:
        edges_data.append(
            {
                "from": nodes_data[-1]["id"],
                "to": nodes_data[0]["id"],
                "arrows": "to",
                "kind": "cycle_semantic",
                "is_cycle_edge": True,
                "semantic": True,
            }
        )

    return {
        "nodes_data": nodes_data,
        "edges_data": edges_data,
        "anchors": _list_anchor_data(extracted_list),
        "head_address": (
            _hex_address(extracted_list.resolved_head_address)
            if extracted_list.resolved_head_address
            else None
        ),
        "tail_address": (
            _hex_address(extracted_list.resolved_tail_address)
            if extracted_list.resolved_tail_address
            else None
        ),
        "traversal_order": extracted_list.traversal_order,
        "list_size": extracted_list.size if extracted_list.size is not None else 0,
        "is_doubly_linked": extracted_list.is_doubly_linked,
        "cycle_detected": extracted_list.cycle_detected,
        "is_circular": extracted_list.is_circular,
        "truncated": extracted_list.truncated,
    }


def _list_anchor_data(extracted_list):
    """Build the external entry-pointer markers (head/tail) for a list view.

    An anchor must point at a node that is actually rendered, otherwise the view
    silently drops it. Some extractors report a ``head_address`` that is not the
    first traversed node (e.g. the address of the head pointer itself). Since we
    always traverse from the head, the first traversed node *is* the head, so we
    fall back to it when the reported address does not match any rendered node.
    The same reasoning applies to the tail and the last traversed node.
    """

    nodes = extracted_list.nodes
    if not nodes:
        return []

    node_addresses = {node.address for node in nodes}

    def _anchor_target(reported, fallback_address):
        if reported and reported in node_addresses:
            return reported
        return fallback_address

    anchors = []
    head = _anchor_target(extracted_list.resolved_head_address, nodes[0].address)
    if head:
        anchors.append({"label": "head", "to": _hex_address(head)})
    if extracted_list.is_doubly_linked:
        tail = _anchor_target(extracted_list.resolved_tail_address, nodes[-1].address)
        if tail:
            anchors.append({"label": "tail", "to": _hex_address(tail)})
    return anchors


def build_sequence_renderer_payload(extracted_list):
    """Translate a linear extraction into grid-cell payload data.

    The same normalized linear model that feeds the linked-list view is rendered
    here as a contiguous, indexed grid suited to arrays/vectors/stacks/queues
    and ring/deque buffers. Stored elements become ``filled`` cells; when an
    extractor reports a larger ``capacity`` the remaining slots are emitted as
    ``free`` cells so the size-vs-capacity gap is visible. Front/rear markers are
    surfaced only when the extractor provides them (ring/deque semantics).
    """

    cells = []
    for index, node in enumerate(extracted_list.nodes):
        cells.append(
            {
                "index": index,
                "id": str(index),
                "value": _strip_ansi(node.value),
                "address": _hex_address(node.address),
                "state": "filled",
            }
        )

    size = len(cells)
    capacity = extracted_list.capacity
    effective_capacity = size
    rendered_capacity = size
    capacity_truncated = False
    # Only pad with free slots when the reported capacity is a sane, larger
    # number; never invent a smaller capacity than the data we actually have.
    if isinstance(capacity, int) and capacity > size:
        effective_capacity = capacity
        rendered_capacity = max(size, min(capacity, _SEQUENCE_MAX_RENDERED_CELLS))
        capacity_truncated = rendered_capacity < capacity
        for index in range(size, rendered_capacity):
            cells.append(
                {
                    "index": index,
                    "id": str(index),
                    "value": "",
                    "address": "",
                    "state": "free",
                }
            )
    else:
        effective_capacity = size

    markers = []
    front = extracted_list.front_index
    rear = extracted_list.rear_index
    if isinstance(front, int) and 0 <= front < len(cells):
        markers.append({"label": "front", "index": front})
    if isinstance(rear, int) and 0 <= rear < len(cells):
        markers.append({"label": "rear", "index": rear})

    return {
        "cells": cells,
        "size": extracted_list.size if extracted_list.size is not None else size,
        "capacity": effective_capacity,
        "rendered_capacity": rendered_capacity,
        "capacity_truncated": capacity_truncated,
        "markers": markers,
        "sequence_kind": extracted_list.sequence_kind,
        "is_contiguous": extracted_list.is_contiguous,
        "truncated": extracted_list.truncated,
    }


def build_tree_renderer_payload(extracted_tree, traversal_order: Optional[Iterable[int]] = None):
    """Translate an extracted tree into deterministic node and edge payloads."""

    order_map = {}
    if traversal_order:
        order_map = {address: index for index, address in enumerate(traversal_order, 1)}

    layout = _compute_tree_layout(extracted_tree)
    nodes_data = []
    for node in _sorted_tree_nodes(extracted_tree):
        plain_value = _strip_ansi(node.value)
        # The visit order travels in its own field so the web view can render it
        # as a small overlaid badge instead of crowding the node label; the DOT
        # renderer, which has no badge, recomposes the "index: value" text itself.
        order = order_map.get(node.address)

        node_id = _hex_address(node.address)
        position = layout.get(node.address, {})
        nodes_data.append(
            {
                "id": node_id,
                "label": plain_value,
                "value": plain_value,
                "order": order,
                "title": f"Value: {plain_value}\nAddress: {node_id}",
                "address": node_id,
                "depth": position.get("depth"),
                "x": position.get("x"),
                "y": position.get("y"),
            }
        )

    edges_data = []
    for edge, slot in _ordered_tree_edges(extracted_tree):
        edge_data = {"from": _hex_address(edge.source), "to": _hex_address(edge.target)}
        if slot != "child":
            edge_data["slot"] = slot
        edges_data.append(edge_data)

    return {
        "nodes_data": nodes_data,
        "edges_data": edges_data,
        "root_address": (
            _hex_address(extracted_tree.root_address) if extracted_tree.root_address else None
        ),
        "tree_size": extracted_tree.size if extracted_tree.size is not None else "N/A",
        "child_mode": extracted_tree.child_mode,
    }


def build_graph_renderer_payload(extracted_graph, directed=True):
    """Translate an extracted graph into payload data for web and DOT renderers."""

    nodes_data = []
    for node in _sorted_graph_nodes(extracted_graph):
        node_id = _hex_address(node.address)
        nodes_data.append(
            {
                "id": node_id,
                "label": _strip_ansi(node.value),
                "title": f"Value: {_strip_ansi(node.value)}",
                "address": node_id,
            }
        )

    edges_data = []
    seen_undirected_edges = set()
    for edge in _sorted_graph_edges(extracted_graph):
        if not directed:
            undirected_key = tuple(sorted((edge.source, edge.target)))
            if undirected_key in seen_undirected_edges:
                continue
            seen_undirected_edges.add(undirected_key)

        edge_data = {
            "from": _hex_address(edge.source),
            "to": _hex_address(edge.target),
            "directed": directed,
        }
        if directed:
            edge_data["arrows"] = "to"
        edges_data.append(edge_data)

    return {
        "nodes_data": nodes_data,
        "edges_data": edges_data,
        "num_nodes": extracted_graph.num_nodes,
        "num_edges": len(edges_data) if not directed else extracted_graph.num_edges,
        "directed": directed,
    }


def render_tree_dot(extracted_tree, traversal_order: Optional[Iterable[int]] = None):
    """Render an extracted tree as Graphviz DOT with deterministic ordering."""

    payload = build_tree_renderer_payload(extracted_tree, traversal_order=traversal_order)

    dot_lines = [
        "digraph Tree {",
        '  graph [rankdir="TD", ordering="out", nodesep="0.35", ranksep="0.55"];',
        "  node [shape=circle, style=filled, fillcolor=lightblue];",
        "  edge [arrowhead=vee];",
    ]

    for node in payload["nodes_data"]:
        display = node["label"]
        if node.get("order") is not None:
            display = f"{node['order']}: {display}"
        label = _escape_dot_label(display)
        dot_lines.append(f'  Node_{node["address"]} [label="{label}"];')

    for edge in payload["edges_data"]:
        if edge.get("slot") == "left":
            dot_lines.append(f"  Node_{edge['from']}:sw -> Node_{edge['to']}:n;")
        elif edge.get("slot") == "right":
            dot_lines.append(f"  Node_{edge['from']}:se -> Node_{edge['to']}:n;")
        else:
            dot_lines.append(f"  Node_{edge['from']} -> Node_{edge['to']};")

    if extracted_tree.child_mode == "binary":
        for node in _sorted_tree_nodes(extracted_tree):
            parent_id = _dot_tree_node_id(node.address)
            left_child = getattr(node, "left_child", 0)
            right_child = getattr(node, "right_child", 0)

            if left_child and right_child:
                left_id = _dot_tree_node_id(left_child)
                right_id = _dot_tree_node_id(right_child)
                dot_lines.append(f"  {{ rank=same; {left_id}; {right_id}; }}")
                dot_lines.append(f'  {left_id} -> {right_id} [style="invis", weight=100];')
                continue

            if left_child and not right_child:
                left_id = _dot_tree_node_id(left_child)
                right_placeholder = _dot_tree_placeholder_id(node.address, "R")
                dot_lines.append(
                    f'  {right_placeholder} [shape=point, label="", width=0.01, style=invis];'
                )
                dot_lines.append(f'  {parent_id}:se -> {right_placeholder}:n [style="invis"];')
                dot_lines.append(f"  {{ rank=same; {left_id}; {right_placeholder}; }}")
                dot_lines.append(f'  {left_id} -> {right_placeholder} [style="invis", weight=100];')
                continue

            if right_child and not left_child:
                right_id = _dot_tree_node_id(right_child)
                left_placeholder = _dot_tree_placeholder_id(node.address, "L")
                dot_lines.append(
                    f'  {left_placeholder} [shape=point, label="", width=0.01, style=invis];'
                )
                dot_lines.append(f'  {parent_id}:sw -> {left_placeholder}:n [style="invis"];')
                dot_lines.append(f"  {{ rank=same; {left_placeholder}; {right_id}; }}")
                dot_lines.append(f'  {left_placeholder} -> {right_id} [style="invis", weight=100];')

    dot_lines.append("}")
    return "\n".join(dot_lines)


def render_graph_dot(extracted_graph, directed=True):
    """Render an extracted graph as Graphviz DOT in directed or undirected mode."""

    payload = build_graph_renderer_payload(extracted_graph, directed=directed)
    graph_keyword = "digraph" if directed else "graph"
    edge_operator = "->" if directed else "--"

    dot_lines = [
        f"{graph_keyword} Graph {{",
        '  graph [rankdir="LR"];',
        "  node [shape=circle];",
    ]

    for node in payload["nodes_data"]:
        label = _escape_dot_label(node["label"])
        dot_lines.append(f'  Node_{node["address"]} [label="{label}"];')

    for edge in payload["edges_data"]:
        dot_lines.append(f"  Node_{edge['from']} {edge_operator} Node_{edge['to']};")

    dot_lines.append("}")
    return "\n".join(dot_lines)
