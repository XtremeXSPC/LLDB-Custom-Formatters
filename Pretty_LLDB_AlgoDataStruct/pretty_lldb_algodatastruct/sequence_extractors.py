# ============================================================================ #
"""
Custom sequence extractors for AlgoDataStruct array-like layouts.

These extractors translate ADS contiguous, ring, gap-buffer, and inline array
storage, plus ADS containers composed around those storage forms, into Pretty
LLDB's normalized linear model. The result can reuse core summaries, JSON
export, and web sequence visualizers while the ADS-specific storage facts remain
inside the plugin.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

import re
from dataclasses import dataclass
from enum import Enum

from LLDB_Formatters.plugins.api import (
    ExtractedLinearStructure,
    ExtractionDiagnostics,
    LinearNode,
    get_child_member_by_names,
    get_value_summary,
    register_structure_extractor,
)

from .array_probes import snapshot_array_storage

ARRAY_SEQUENCE_TOKENS = (
    "ArrayView",
    "CircularArray",
    "DynamicArray",
    "GapBuffer",
    "StaticArray",
    "StaticVector",
)
DEFAULT_SEQUENCE_LIMIT = 256


class SequenceOrder(Enum):
    """Describe semantic ordering for a materialized storage sequence."""

    NATURAL = "natural"
    REVERSED_WHEN_COMPLETE = "reversed-when-complete"


@dataclass(frozen=True)
class StorageSequencePlan:
    """Describe how one ADS wrapper exposes its sequence storage."""

    label: str
    tokens: tuple[str, ...]
    sequence_kind: str
    storage_fields: tuple[str, ...] = ()
    order: SequenceOrder = SequenceOrder.NATURAL


STORAGE_SEQUENCE_PLANS = (
    StorageSequencePlan(
        label="stack",
        tokens=("ArrayStack", "StaticStack"),
        sequence_kind="stack",
        order=SequenceOrder.REVERSED_WHEN_COMPLETE,
    ),
    StorageSequencePlan(
        label="queue",
        tokens=("CircularArrayQueue", "StaticQueue"),
        sequence_kind="queue",
    ),
    StorageSequencePlan(
        label="deque",
        tokens=("CircularArrayDeque",),
        sequence_kind="deque",
    ),
    StorageSequencePlan(
        label="heap",
        tokens=("PriorityQueue",),
        sequence_kind="array",
        storage_fields=("heap_", "heap"),
    ),
    StorageSequencePlan(
        label="heap",
        tokens=("MaxHeap", "MinHeap", "DAryHeap", "MaxDAryHeap", "MinDAryHeap"),
        sequence_kind="array",
        storage_fields=("data_", "data"),
    ),
)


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


def _safe_object_address(value, fallback):
    """Return a stable object address for sequence node identity."""

    try:
        address = value.GetAddress().GetFileAddress()
        if address:
            return address
    except Exception:
        pass
    try:
        value_id = value.GetID()
        if value_id:
            return int(value_id)
    except Exception:
        pass
    return fallback


def _sequence_node_address(value, index):
    """Return a non-zero address for one materialized sequence item."""

    return _safe_object_address(value, fallback=0x510000 + index)


def _detect_array_sequence(value):
    """Return whether `value` is an ADS array-like sequence container."""

    type_name = _safe_type_name(value)
    return any(_type_has_token(type_name, token) for token in ARRAY_SEQUENCE_TOKENS)


def _storage_sequence_plan(value):
    """Return the storage-wrapper extraction plan for `value`, if any."""

    type_name = _safe_type_name(value)
    for plan in STORAGE_SEQUENCE_PLANS:
        if any(_type_has_token(type_name, token) for token in plan.tokens):
            return plan
    return None


def _detect_storage_sequence(value):
    """Return whether `value` is an ADS container with array-like storage."""

    return _storage_sequence_plan(value) is not None


def _storage_source(value, plan):
    """Return the LLDB value holding sequence storage for a wrapper container."""

    if not plan.storage_fields:
        return value, None
    child = get_child_member_by_names(value, plan.storage_fields)
    return (child or value), (plan.storage_fields[0] if child else None)


def _ordered_values(snapshot, plan, diagnostics):
    """Return snapshot values in the wrapper's best-effort display order."""

    match plan.order:
        case SequenceOrder.REVERSED_WHEN_COMPLETE if not snapshot.truncated:
            return tuple(reversed(snapshot.values))
        case SequenceOrder.REVERSED_WHEN_COMPLETE:
            diagnostics.warn(
                "partial_lifo_storage_order",
                "Stack exceeded the item limit; showing the bounded storage prefix.",
            )
            return snapshot.values
        case _:
            return snapshot.values


def _storage_field_from_snapshot(snapshot, fallback_field=None):
    """Return the best field name to report as the linear head/storage field."""

    if fallback_field:
        return fallback_field
    probe = snapshot.probe
    if not probe:
        return None
    return probe.data_field or probe.inline_storage_field


def _size_field_from_snapshot(snapshot):
    """Return the resolved size field from a storage snapshot."""

    probe = snapshot.probe
    return probe.size_field if probe else None


def _capacity_field_from_snapshot(snapshot):
    """Return the resolved capacity field from a storage snapshot."""

    probe = snapshot.probe
    return probe.capacity_field if probe else None


def _effective_capacity(snapshot, values):
    """Return a non-shrinking capacity for the extracted sequence grid."""

    materialized_count = len(values)
    capacity = snapshot.capacity
    if capacity is None:
        return None
    return max(int(capacity), materialized_count)


def _array_sequence_kind(value, snapshot):
    """Return the user-facing sequence kind for an ADS array-like container."""

    type_name = _safe_type_name(value)
    if _type_has_token(type_name, "CircularArray"):
        return "ring"
    if _type_has_token(type_name, "GapBuffer"):
        return "gap-buffer"
    if _type_has_token(type_name, "DynamicArray") or _type_has_token(
        type_name,
        "StaticVector",
    ):
        return "vector"
    if _type_has_token(type_name, "ArrayView") or _type_has_token(
        type_name,
        "StaticArray",
    ):
        return "array"
    if snapshot.storage_kind == "ring":
        return "ring"
    if snapshot.storage_kind == "gap":
        return "gap-buffer"
    return "array"


def _ring_markers(sequence_kind, snapshot, values):
    """Return logical front/rear marker indices for materialized ring buffers."""

    if sequence_kind not in {"ring", "queue", "deque"}:
        return None, None
    if snapshot.storage_kind != "ring" or not values:
        return None, None
    return 0, len(values) - 1


def _apply_sequence_metadata(extraction, *, snapshot, values, sequence_kind):
    """Populate optional sequence-view metadata on a linear extraction."""

    front_index, rear_index = _ring_markers(sequence_kind, snapshot, values)
    extraction.capacity = _effective_capacity(snapshot, values)
    extraction.capacity_field = _capacity_field_from_snapshot(snapshot)
    extraction.sequence_kind = sequence_kind
    extraction.front_index = front_index
    extraction.rear_index = rear_index
    extraction.is_contiguous = True
    return extraction


def _populate_linear_nodes(extraction, values):
    """Append normalized linear nodes for a materialized sequence."""

    addresses = [
        _sequence_node_address(item, index)
        for index, item in enumerate(values)
    ]
    for index, item in enumerate(values):
        next_address = addresses[index + 1] if index + 1 < len(addresses) else 0
        extraction.nodes.append(
            LinearNode(
                address=addresses[index],
                value=get_value_summary(item),
                next_address=next_address,
            )
        )


def _finalize_sequence_extraction(extraction, values, snapshot, limit):
    """Populate common sequence fields and truncation diagnostics."""

    if not snapshot.values and snapshot.declared_size:
        extraction.error_message = "Unsupported AlgoDataStruct sequence layout: storage is not readable."
        extraction.diagnostics.warn(
            "missing_sequence_storage",
            "Could not materialize ADS array-like storage from debugger-visible fields.",
        )
        return extraction

    _populate_linear_nodes(extraction, values)

    if snapshot.truncated:
        extraction.diagnostics.warn(
            "truncated",
            f"Stopped sequence extraction after {limit} items.",
        )

    if extraction.size is None:
        extraction.size = len(extraction.nodes)
    extraction.is_empty = len(extraction.nodes) == 0
    return extraction


def _extract_array_sequence(value, max_items=None):
    """Extract ADS array-like storage as a normalized linear sequence."""

    diagnostics = ExtractionDiagnostics("linear")
    limit = max_items if max_items is not None else DEFAULT_SEQUENCE_LIMIT
    snapshot = snapshot_array_storage(value, max_items=limit)

    extraction = ExtractedLinearStructure(
        diagnostics=diagnostics,
        size=snapshot.declared_size,
        head_field=_storage_field_from_snapshot(snapshot),
        size_field=_size_field_from_snapshot(snapshot),
        is_empty=len(snapshot.values) == 0,
        truncated=snapshot.truncated,
    )
    _apply_sequence_metadata(
        extraction,
        snapshot=snapshot,
        values=snapshot.values,
        sequence_kind=_array_sequence_kind(value, snapshot),
    )
    diagnostics.note(
        "algodatastruct_sequence",
        f"Extracted array-like storage as {snapshot.storage_kind} sequence.",
    )
    return _finalize_sequence_extraction(
        extraction,
        snapshot.values,
        snapshot,
        limit,
    )


def _extract_storage_sequence(value, max_items=None):
    """Extract ADS wrapper storage as a normalized linear sequence."""

    diagnostics = ExtractionDiagnostics("linear")
    limit = max_items if max_items is not None else DEFAULT_SEQUENCE_LIMIT
    plan = _storage_sequence_plan(value)
    source, source_field = _storage_source(value, plan)
    snapshot = snapshot_array_storage(source, max_items=limit)
    values = _ordered_values(snapshot, plan, diagnostics)

    extraction = ExtractedLinearStructure(
        diagnostics=diagnostics,
        size=snapshot.declared_size,
        head_field=_storage_field_from_snapshot(snapshot, fallback_field=source_field),
        size_field=_size_field_from_snapshot(snapshot),
        is_empty=len(values) == 0,
        truncated=snapshot.truncated,
    )
    _apply_sequence_metadata(
        extraction,
        snapshot=snapshot,
        values=values,
        sequence_kind=plan.sequence_kind,
    )
    diagnostics.note(
        "algodatastruct_sequence",
        f"Extracted {plan.label} storage as {snapshot.storage_kind} sequence.",
    )
    return _finalize_sequence_extraction(
        extraction,
        values,
        snapshot,
        limit,
    )


def register_sequence_extractors(plugin):
    """Register AlgoDataStruct sequence custom extractors."""

    return (
        register_structure_extractor(
            "algodatastruct_array_sequence",
            priority=115,
            detector=_detect_array_sequence,
            extractor=_extract_array_sequence,
            source_plugin=plugin,
        ),
        register_structure_extractor(
            "algodatastruct_storage_sequence",
            priority=114,
            detector=_detect_storage_sequence,
            extractor=_extract_storage_sequence,
            source_plugin=plugin,
        ),
    )


__all__ = ["register_sequence_extractors"]
