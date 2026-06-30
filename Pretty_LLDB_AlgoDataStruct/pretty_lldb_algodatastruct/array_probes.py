# ============================================================================ #
"""
Array-storage probes for AlgoDataStruct plugin extractors.

AlgoDataStruct uses several array-like layouts: contiguous dynamic storage,
logical ring buffers, gap buffers, fixed inline arrays, and LLDB-visible mock
containers. These probes centralize the field inference needed by plugin
extractors without adding ADS-specific assumptions to Pretty LLDB core.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

from LLDB_Formatters.plugin_api import (
    dereference_pointer_like,
    get_child_member_by_names,
    get_raw_pointer,
)


class ArrayStorageKind(str, Enum):
    """Describe the ADS array-storage representation inferred from fields."""

    CONTIGUOUS = "contiguous"
    RING = "ring"
    GAP = "gap"
    INLINE = "inline"
    VISIBLE_CHILDREN = "visible-children"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ArrayStorageProbe:
    """Record field-level evidence for one ADS array-like value."""

    kind: ArrayStorageKind
    data_field: Optional[str] = None
    size_field: Optional[str] = None
    capacity_field: Optional[str] = None
    logical_start_field: Optional[str] = None
    gap_begin_field: Optional[str] = None
    gap_end_field: Optional[str] = None
    inline_storage_field: Optional[str] = None


@dataclass(frozen=True)
class DynamicArraySnapshot:
    """Materialized view of an ADS array-like value."""

    values: Tuple[object, ...]
    declared_size: Optional[int] = None
    capacity: Optional[int] = None
    logical_start: Optional[int] = None
    storage_kind: str = ArrayStorageKind.UNKNOWN.value
    truncated: bool = False
    probe: Optional[ArrayStorageProbe] = None


def _safe_is_valid(value):
    """Return whether a value behaves like a valid LLDB value."""

    try:
        return bool(value and value.IsValid())
    except Exception:
        return False


def _safe_unsigned(value, default=0):
    """Read an unsigned integer from a value with a defensive fallback."""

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


def _child_match(value, candidates):
    """Return the first matching child field and value."""

    for candidate in candidates:
        child = get_child_member_by_names(value, (candidate,))
        if child is not None:
            return candidate, child
    return None, None


def _safe_child_at_index(value, index):
    """Return one visible child by index when LLDB exposes it."""

    try:
        child = value.GetChildAtIndex(index)
    except Exception:
        child = None
    return child if _safe_is_valid(child) else None


def _safe_child_count(value):
    """Return the visible child count exposed by LLDB or zero."""

    try:
        return value.GetNumChildren()
    except Exception:
        return 0


def _visible_children(value, max_items=None):
    """Yield valid children from values that expose indexed child access."""

    child_count = _safe_child_count(value)
    if max_items is not None:
        child_count = min(child_count, max_items)
    for index in range(child_count):
        child = _safe_child_at_index(value, index)
        if child is not None:
            yield child


def _pointer_element_type(pointer_value, pointee_value):
    """Return the element type represented by an ADS storage pointer."""

    if _safe_is_valid(pointee_value):
        try:
            return pointee_value.GetType()
        except Exception:
            pass
    try:
        pointer_type = pointer_value.GetType()
    except Exception:
        pointer_type = None
    if pointer_type is not None:
        try:
            if pointer_type.IsPointerType():
                return pointer_type.GetPointeeType()
        except Exception:
            pass
    return None


def _materialize_addressed_elements(container, data_pointer, size, max_items=None):
    """Yield array elements by walking resolved contiguous storage."""

    base_address = get_raw_pointer(data_pointer)
    if not base_address:
        return ()

    first_value = dereference_pointer_like(data_pointer)
    element_type = _pointer_element_type(data_pointer, first_value)
    if element_type is None:
        return ()

    try:
        element_size = element_type.GetByteSize()
    except Exception:
        element_size = 0
    if not isinstance(element_size, int):
        return ()
    if element_size <= 0:
        return ()

    element_count = min(size, max_items) if max_items is not None else size
    values = []
    for index in range(element_count):
        try:
            value = container.CreateValueFromAddress(
                f"[{index}]",
                base_address + (index * element_size),
                element_type,
            )
        except Exception:
            value = None
        if _safe_is_valid(value):
            values.append(value)
    return tuple(values)


def probe_array_storage(value):
    """Infer the ADS array storage family from observable member fields."""

    data_field, _ = _child_match(value, ("data_", "data"))
    size_field, _ = _child_match(value, ("size_", "size", "length_", "length"))
    capacity_field, _ = _child_match(value, ("capacity_", "capacity"))
    logical_start_field, _ = _child_match(value, ("head_", "front_"))
    gap_begin_field, _ = _child_match(value, ("gap_begin_", "gap_begin"))
    gap_end_field, _ = _child_match(value, ("gap_end_", "gap_end"))
    inline_storage_field, _ = _child_match(value, ("storage_", "storage", "data_"))

    has_ring_storage = (data_field or inline_storage_field) and logical_start_field

    if gap_begin_field and gap_end_field:
        kind = ArrayStorageKind.GAP
    elif has_ring_storage and size_field:
        kind = ArrayStorageKind.RING
    elif data_field and size_field:
        kind = ArrayStorageKind.CONTIGUOUS
    elif inline_storage_field:
        kind = ArrayStorageKind.INLINE
    elif _safe_child_count(value):
        kind = ArrayStorageKind.VISIBLE_CHILDREN
    else:
        kind = ArrayStorageKind.UNKNOWN

    return ArrayStorageProbe(
        kind=kind,
        data_field=data_field,
        size_field=size_field,
        capacity_field=capacity_field,
        logical_start_field=logical_start_field,
        gap_begin_field=gap_begin_field,
        gap_end_field=gap_end_field,
        inline_storage_field=inline_storage_field,
    )


def _field_unsigned(value, field_name, default=None):
    """Read one unsigned field from `value` when present."""

    if not field_name:
        return default
    child = get_child_member_by_names(value, (field_name,))
    return _safe_unsigned(child, default=default) if child else default


def _materialize_logical_ring(values, logical_start, size, max_items=None):
    """Return visible ring-buffer values in logical order."""

    if not values:
        return ()
    count = min(size, max_items) if max_items is not None else size
    ordered = []
    for logical_index in range(count):
        ordered.append(values[(logical_start + logical_index) % len(values)])
    return tuple(ordered)


def snapshot_array_storage(value, *, max_items=None):
    """Return a materialized ADS array-like snapshot when debugger data permits it."""

    probe = probe_array_storage(value)
    declared_size = _field_unsigned(value, probe.size_field, default=None)
    capacity = _field_unsigned(value, probe.capacity_field, default=None)
    logical_start = _field_unsigned(value, probe.logical_start_field, default=0)

    if probe.kind == ArrayStorageKind.GAP:
        gap_begin = _field_unsigned(value, probe.gap_begin_field, default=0) or 0
        gap_end = _field_unsigned(value, probe.gap_end_field, default=gap_begin) or gap_begin
        if capacity is not None:
            declared_size = max(0, capacity - max(0, gap_end - gap_begin))

    data_member = (
        get_child_member_by_names(value, (probe.data_field,)) if probe.data_field else None
    )
    inline_storage_member = (
        get_child_member_by_names(value, (probe.inline_storage_field,))
        if probe.inline_storage_field
        else None
    )
    if data_member and declared_size is not None:
        values = _materialize_addressed_elements(
            value,
            data_member,
            capacity if probe.kind == ArrayStorageKind.RING and capacity else declared_size,
            max_items=None if probe.kind == ArrayStorageKind.RING else max_items,
        )
        if values:
            if probe.kind == ArrayStorageKind.RING:
                values = _materialize_logical_ring(
                    values,
                    logical_start or 0,
                    declared_size,
                    max_items=max_items,
                )
            return DynamicArraySnapshot(
                values=values,
                declared_size=declared_size,
                capacity=capacity,
                logical_start=logical_start,
                storage_kind=probe.kind.value,
                truncated=max_items is not None and declared_size > max_items,
                probe=probe,
            )

    visible_source = data_member or inline_storage_member or value
    visible_declared_size = declared_size
    if visible_declared_size is None:
        visible_declared_size = _safe_child_count(visible_source)
    if capacity is None and probe.kind in (
        ArrayStorageKind.INLINE,
        ArrayStorageKind.VISIBLE_CHILDREN,
    ):
        capacity = _safe_child_count(visible_source) or visible_declared_size
    if probe.kind == ArrayStorageKind.RING and capacity is None:
        capacity = _safe_child_count(visible_source) or visible_declared_size
    if probe.kind == ArrayStorageKind.RING and capacity is not None:
        child_limit = capacity
    else:
        child_limit = visible_declared_size
        if max_items is not None:
            child_limit = (
                min(max_items, visible_declared_size)
                if visible_declared_size is not None
                else max_items
            )
    visible_values = tuple(_visible_children(visible_source, max_items=child_limit))
    if probe.kind == ArrayStorageKind.RING and visible_values and declared_size is not None:
        visible_values = _materialize_logical_ring(
            visible_values,
            logical_start or 0,
            declared_size,
            max_items=max_items,
        )

    return DynamicArraySnapshot(
        values=visible_values,
        declared_size=visible_declared_size,
        capacity=capacity,
        logical_start=logical_start,
        storage_kind=probe.kind.value,
        truncated=max_items is not None and visible_declared_size > max_items,
        probe=probe,
    )


__all__ = [
    "ArrayStorageKind",
    "ArrayStorageProbe",
    "DynamicArraySnapshot",
    "probe_array_storage",
    "snapshot_array_storage",
]
