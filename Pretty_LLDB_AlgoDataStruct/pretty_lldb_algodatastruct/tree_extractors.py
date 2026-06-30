# ============================================================================ #
"""
Custom tree extractors for AlgoDataStruct tree-shaped layouts.

These extractors normalize ADS structures whose storage is tree-shaped but
whose semantics belong to a specific container family. Keeping the field
inference here preserves the Pretty LLDB core boundary while still reusing the
core tree model, summaries, schema export, and renderers.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

import re

from LLDB_Formatters.plugins.api import (
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    TreeEdge,
    TreeNode,
    dereference_pointer_like,
    get_child_member_by_names,
    get_raw_pointer,
    get_value_summary,
    register_structure_extractor,
)

LEFTIST_HEAP_TOKENS = (
    "LeftistHeap",
    "MaxLeftistHeap",
    "MinLeftistHeap",
)
DEFAULT_LEFTIST_HEAP_NODE_LIMIT = 1024
DEFAULT_LEFTIST_HEAP_DEPTH_LIMIT = 512


def _safe_type_name(value):
    """Return an LLDB type name or an empty string when unavailable."""

    try:
        return value.GetTypeName() or ""
    except Exception:
        return ""


def _type_has_token(type_name, token):
    """Return whether a C++ type name contains `token` as a type identifier."""

    pattern = rf"(?<![A-Za-z0-9_]){re.escape(token)}(?=\s*<|[^A-Za-z0-9_]|$)"
    return re.search(pattern, type_name) is not None


def _safe_is_valid(value):
    """Return whether a value behaves like a valid LLDB value."""

    try:
        return bool(value and value.IsValid())
    except Exception:
        return False


def _safe_unsigned(value, default=None):
    """Read an unsigned integer from a scalar LLDB value."""

    if not _safe_is_valid(value):
        return default
    try:
        return value.GetValueAsUnsigned()
    except Exception:
        pass
    for reader_name in ("GetValue", "GetSummary"):
        try:
            text = getattr(value, reader_name)()
        except Exception:
            text = None
        if text is None:
            continue
        try:
            return int(str(text).strip().strip('"'), 0)
        except ValueError:
            continue
    return default


def _child(value, candidates):
    """Return the first concrete child matching one of `candidates`."""

    return get_child_member_by_names(value, candidates)


def _child_field_name(value, candidates):
    """Return the first debugger-visible child name matching `candidates`."""

    for candidate in candidates:
        if _child(value, (candidate,)) is not None:
            return candidate
    return None


def _resolve_node_reference(node_ref):
    """Return `(address, node)` for a non-null tree node reference."""

    if not _safe_is_valid(node_ref):
        return 0, None
    address = get_raw_pointer(node_ref)
    if address == 0:
        return 0, None
    node = dereference_pointer_like(node_ref)
    if not _safe_is_valid(node):
        return 0, None
    if _child(node, ("value", "value_", "data", "data_", "key", "key_")) is None:
        return 0, None
    return address, node


def _detect_leftist_heap(value):
    """Return whether `value` is an ADS leftist heap container."""

    type_name = _safe_type_name(value)
    return any(_type_has_token(type_name, token) for token in LEFTIST_HEAP_TOKENS)


def _record_leftist_container_fields(diagnostics, root_field, size_field):
    """Record ADS leftist heap container field resolution."""

    diagnostics.record_resolution(
        "container_root",
        ["root_", "root"],
        root_field,
    )
    diagnostics.record_resolution(
        "container_size",
        ["size_", "size"],
        size_field,
    )


def _record_leftist_node_fields(diagnostics, node):
    """Record the heap node fields that shape the normalized tree model."""

    diagnostics.record_resolution(
        "node_value",
        ["value", "value_", "data", "data_", "key", "key_"],
        _child_field_name(node, ("value", "value_", "data", "data_", "key", "key_")),
    )
    diagnostics.record_resolution(
        "node_left",
        ["left", "left_"],
        _child_field_name(node, ("left", "left_")),
    )
    diagnostics.record_resolution(
        "node_right",
        ["right", "right_"],
        _child_field_name(node, ("right", "right_")),
    )
    diagnostics.record_resolution(
        "node_npl",
        ["npl", "npl_"],
        _child_field_name(node, ("npl", "npl_")),
    )


def _leftist_child(node, field_names):
    """Return one non-empty leftist child reference and its resolved address."""

    child_ref = _child(node, field_names)
    child_address, child_node = _resolve_node_reference(child_ref)
    if child_address == 0:
        return 0, None
    return child_address, child_node


def _extract_leftist_heap(value, max_items=None):
    """Extract `ads::heaps::LeftistHeap` as a normalized binary tree."""

    diagnostics = ExtractionDiagnostics("tree")
    root_field = _child_field_name(value, ("root_", "root"))
    size_field = _child_field_name(value, ("size_", "size"))
    root_ref = _child(value, ("root_", "root"))
    size_member = _child(value, ("size_", "size"))
    declared_size = _safe_unsigned(size_member, default=None)
    _record_leftist_container_fields(diagnostics, root_field, size_field)

    extraction = ExtractedTreeStructure(
        diagnostics=diagnostics,
        size=declared_size,
        root_field=root_field,
        size_field=size_field,
        value_field="value",
        child_mode="binary",
    )
    diagnostics.note(
        "algodatastruct_leftist_heap",
        "Extracted LeftistHeap root_/size_ storage as a binary heap tree.",
    )

    if root_ref is None:
        extraction.error_message = (
            "Unsupported AlgoDataStruct LeftistHeap layout: missing root_."
        )
        diagnostics.warn("missing_root", "Could not resolve the ADS leftist heap root_ field.")
        return extraction

    root_address, root_node = _resolve_node_reference(root_ref)
    if root_address == 0:
        extraction.is_empty = declared_size in (None, 0)
        if extraction.is_empty and extraction.size is None:
            extraction.size = 0
        if not extraction.is_empty:
            extraction.error_message = (
                "Unsupported AlgoDataStruct LeftistHeap layout: root_ is not readable."
            )
            diagnostics.warn(
                "invalid_root",
                "Could not materialize the ADS leftist heap root node from root_.",
            )
        return extraction

    extraction.root_address = root_address
    limit = max_items if max_items is not None else DEFAULT_LEFTIST_HEAP_NODE_LIMIT
    stack = [(root_address, root_node, 0)]
    visited = set()
    recorded_node_fields = False
    depth_limit_warned = False

    while stack:
        if len(extraction.nodes) >= limit:
            extraction.truncated = True
            diagnostics.warn(
                "truncated",
                f"Stopped LeftistHeap extraction after {limit} nodes.",
            )
            break

        node_address, node, depth = stack.pop()
        if node_address == 0:
            continue
        if depth > DEFAULT_LEFTIST_HEAP_DEPTH_LIMIT:
            if not depth_limit_warned:
                diagnostics.warn(
                    "depth_limit_reached",
                    f"Stopped LeftistHeap extraction after depth {DEFAULT_LEFTIST_HEAP_DEPTH_LIMIT}.",
                )
                depth_limit_warned = True
            continue
        if node_address in visited:
            diagnostics.warn(
                "cycle_detected",
                f"Detected a repeated LeftistHeap node at address 0x{node_address:x}.",
            )
            continue
        visited.add(node_address)

        if not recorded_node_fields:
            _record_leftist_node_fields(diagnostics, node)
            recorded_node_fields = True

        value_child = _child(node, ("value", "value_", "data", "data_", "key", "key_"))
        if value_child is None:
            diagnostics.warn(
                "missing_node_value",
                f"LeftistHeap node at address 0x{node_address:x} has no readable value field.",
            )
            continue

        left_address, left_node = _leftist_child(node, ("left", "left_"))
        right_address, right_node = _leftist_child(node, ("right", "right_"))
        child_addresses = [
            child_address
            for child_address in (left_address, right_address)
            if child_address
        ]

        extraction.nodes.append(
            TreeNode(
                address=node_address,
                value=get_value_summary(value_child),
                children=child_addresses,
                left_child=left_address,
                right_child=right_address,
            )
        )
        for child_address in child_addresses:
            extraction.edges.append(TreeEdge(source=node_address, target=child_address))

        if right_address:
            stack.append((right_address, right_node, depth + 1))
        if left_address:
            stack.append((left_address, left_node, depth + 1))

    extraction.is_empty = len(extraction.nodes) == 0
    if extraction.size is None:
        extraction.size = len(extraction.nodes)
    elif not extraction.truncated and extraction.size != len(extraction.nodes):
        diagnostics.warn(
            "size_mismatch",
            f"Observed {len(extraction.nodes)} LeftistHeap nodes but heap reports size {extraction.size}.",
        )

    return extraction


def register_tree_extractors(plugin):
    """Register AlgoDataStruct tree-shaped custom extractors."""

    return (
        register_structure_extractor(
            "algodatastruct_leftist_heap_tree",
            priority=116,
            detector=_detect_leftist_heap,
            extractor=_extract_leftist_heap,
            source_plugin=plugin,
        ),
    )


__all__ = ["register_tree_extractors"]
