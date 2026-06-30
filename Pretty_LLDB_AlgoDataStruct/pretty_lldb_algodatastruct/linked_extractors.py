# ============================================================================ #
"""
Custom linked-list extractors for AlgoDataStruct layouts.

These extractors keep AlgoDataStruct-specific semantics in the plugin while
returning Pretty LLDB's normalized linear model. In particular, ADS
CircularLinkedList is semantically circular even though the current real header
stores nodes as a null-terminated unique_ptr chain.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

import re

from LLDB_Formatters.plugins.api import (
    ExtractedLinearStructure,
    ExtractionDiagnostics,
    LinearNode,
    dereference_pointer_like,
    get_child_member_by_names,
    get_raw_pointer,
    get_value_summary,
    register_structure_extractor,
)

DEFAULT_LINKED_LIMIT = 256


def _type_has_token(type_name, token):
    """Return whether a C++ type name contains `token` as a type identifier."""

    pattern = rf"(?<![A-Za-z0-9_]){re.escape(token)}(?=\s*<|[^A-Za-z0-9_]|$)"
    return re.search(pattern, type_name) is not None


def _safe_type_name(value):
    """Return an LLDB type name or an empty string when unavailable."""

    try:
        return value.GetTypeName() or ""
    except Exception:
        return ""


def _safe_unsigned(value):
    """Return an unsigned scalar value when LLDB exposes one."""

    if value is None:
        return None
    try:
        return value.GetValueAsUnsigned()
    except Exception:
        return None


def _detect_circular_linked_list(value):
    """Return whether `value` is an ADS CircularLinkedList container."""

    return _type_has_token(_safe_type_name(value), "CircularLinkedList")


def _node_from_pointer_like(value):
    """Dereference pointer-like wrappers while tolerating direct node values."""

    node = dereference_pointer_like(value)
    return node or value


def _child_with_field(node, candidates):
    """Resolve a child and report the matched field name."""

    for candidate in candidates:
        child = get_child_member_by_names(node, (candidate,))
        if child is not None:
            return child, candidate
    return None, None


def _bounded_declared_limit(declared_size, max_items):
    """Return the traversal cap for a declared-size linked container."""

    limit = max_items if max_items is not None else DEFAULT_LINKED_LIMIT
    if declared_size is None:
        return limit
    return max(0, min(int(declared_size), limit))


def _extract_circular_linked_list(value, max_items=None):
    """Extract ADS CircularLinkedList as a semantic circular linear model."""

    diagnostics = ExtractionDiagnostics("linear")
    head_member, head_field = _child_with_field(value, ("head_", "head"))
    tail_member, _ = _child_with_field(value, ("tail_", "tail"))
    size_member, size_field = _child_with_field(
        value,
        ("size_", "size", "length_", "length", "count_", "count"),
    )
    declared_size = _safe_unsigned(size_member)
    limit = _bounded_declared_limit(declared_size, max_items)
    head_address = get_raw_pointer(head_member)
    tail_address = get_raw_pointer(tail_member)

    extraction = ExtractedLinearStructure(
        diagnostics=diagnostics,
        size=declared_size,
        head_field=head_field,
        size_field=size_field,
        head_address=head_address,
        tail_address=tail_address,
        is_empty=head_address == 0,
        is_circular=True,
    )
    diagnostics.note(
        "algodatastruct_circular_list",
        "Extracted ADS CircularLinkedList as a semantic circular list.",
    )

    if head_address == 0:
        if extraction.size is None:
            extraction.size = 0
        return extraction

    current_ptr = head_member
    visited = set()
    physical_cycle = False

    while get_raw_pointer(current_ptr) != 0:
        if len(extraction.nodes) >= limit:
            extraction.truncated = True
            diagnostics.warn(
                "truncated",
                f"Stopped CircularLinkedList extraction after {limit} items.",
            )
            break

        node_address = get_raw_pointer(current_ptr)
        if node_address in visited:
            extraction.cycle_detected = True
            diagnostics.warn(
                "cycle_detected",
                f"Detected a repeated linked-list node at address 0x{node_address:x}.",
            )
            break
        visited.add(node_address)

        node = _node_from_pointer_like(current_ptr)
        if not node or not node.IsValid():
            diagnostics.warn(
                "invalid_node",
                f"Could not dereference node at address 0x{node_address:x}.",
            )
            break

        value_child, value_field = _child_with_field(
            node,
            ("data_", "data", "value_", "value", "item_", "item", "key_", "key"),
        )
        next_child, next_field = _child_with_field(node, ("next_", "next"))
        prev_child, prev_field = _child_with_field(
            node,
            ("prev_", "prev", "previous_", "previous"),
        )

        if value_field and extraction.value_field is None:
            extraction.value_field = value_field
        if next_field and extraction.next_field is None:
            extraction.next_field = next_field
        if prev_field and extraction.prev_field is None:
            extraction.prev_field = prev_field
            extraction.is_doubly_linked = True

        next_address = get_raw_pointer(next_child)
        extraction.nodes.append(
            LinearNode(
                address=node_address,
                value=get_value_summary(value_child),
                next_address=next_address,
                prev_address=get_raw_pointer(prev_child) if prev_child else 0,
            )
        )

        if next_address == head_address:
            extraction.cycle_detected = True
            physical_cycle = True
            break

        if next_address in visited:
            extraction.cycle_detected = True
            diagnostics.warn(
                "cycle_detected",
                f"Detected a non-head cycle at node address 0x{next_address:x}.",
            )
            break

        if next_address == 0 or not next_child:
            break
        current_ptr = next_child

    if extraction.nodes and extraction.tail_address == 0:
        extraction.tail_address = extraction.nodes[-1].address
    if extraction.size is None:
        extraction.size = len(extraction.nodes)
    if physical_cycle:
        diagnostics.note(
            "physical_cycle",
            "The stored next member points back to the head node.",
        )
    elif extraction.cycle_detected:
        diagnostics.note(
            "detected_cycle",
            "The stored next member repeats a node other than the head.",
        )
    else:
        diagnostics.note(
            "semantic_cycle",
            "The real ADS header exposes circular behavior over linear node storage.",
        )
    return extraction


def register_linked_extractors(plugin):
    """Register AlgoDataStruct linked-list custom extractors."""

    return (
        register_structure_extractor(
            "algodatastruct_circular_linked_list",
            priority=116,
            detector=_detect_circular_linked_list,
            extractor=_extract_circular_linked_list,
            source_plugin=plugin,
        ),
    )


__all__ = ["register_linked_extractors"]
