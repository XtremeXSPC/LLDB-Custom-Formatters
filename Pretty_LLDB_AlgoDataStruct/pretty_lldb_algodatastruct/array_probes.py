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

from LLDB_Formatters.plugins.api import (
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


_MISSING = object()


class _ArrayProbeContext:
    """Cache one ADS storage-probe pass over an LLDB value."""

    def __init__(self, value):
        self.value = value
        self._children = {}
        self._unsigned_fields = {}
        self._types = {}
        self._type_sizes = {}
        self._child_counts = {}
        self._addresses = {}
        self._template_element_type = _MISSING

    def child(self, field_name):
        """Return one named child from the root value, caching misses too."""

        if not field_name:
            return None
        if field_name not in self._children:
            self._children[field_name] = get_child_member_by_names(
                self.value,
                (field_name,),
            )
        return self._children[field_name]

    def child_match(self, candidates):
        """Return the first matching root child among candidate field names."""

        for candidate in candidates:
            child = self.child(candidate)
            if child is not None:
                return candidate, child
        return None, None

    def unsigned_field(self, field_name, default=None):
        """Read and cache one unsigned root field."""

        if not field_name:
            return default
        key = (field_name, default)
        if key not in self._unsigned_fields:
            child = self.child(field_name)
            self._unsigned_fields[key] = (
                _safe_unsigned(child, default=default) if child else default
            )
        return self._unsigned_fields[key]

    def type_of(self, value):
        """Return and cache the LLDB type object for a value."""

        key = id(value)
        if key not in self._types:
            self._types[key] = _safe_type(value)
        return self._types[key]

    def type_byte_size(self, type_obj):
        """Return and cache the positive byte size for a type object."""

        key = id(type_obj)
        if key not in self._type_sizes:
            self._type_sizes[key] = _safe_type_byte_size(type_obj)
        return self._type_sizes[key]

    def child_count(self, value):
        """Return and cache the visible child count for a value."""

        key = id(value)
        if key not in self._child_counts:
            self._child_counts[key] = _safe_child_count(value)
        return self._child_counts[key]

    def value_address(self, value):
        """Return and cache the address for a value."""

        key = id(value)
        if key not in self._addresses:
            self._addresses[key] = _safe_value_address(value)
        return self._addresses[key]

    def template_element_type(self):
        """Return and cache the first usable template argument type."""

        if self._template_element_type is _MISSING:
            type_obj = self.type_of(self.value)
            element_type = None
            if type_obj is not None:
                try:
                    candidate = type_obj.GetTemplateArgumentType(0)
                except Exception:
                    candidate = None
                if self.type_byte_size(candidate):
                    element_type = candidate
            self._template_element_type = element_type
        return self._template_element_type

    def inline_storage_capacity(self, storage_value, element_type, fallback_size=None):
        """Infer inline storage capacity with cached type/count lookups."""

        storage_byte_size = self.type_byte_size(self.type_of(storage_value))
        element_size = self.type_byte_size(element_type)
        if storage_byte_size and element_size:
            return max(fallback_size or 0, storage_byte_size // element_size)

        child_count = self.child_count(storage_value)
        if child_count:
            return max(fallback_size or 0, child_count)
        return fallback_size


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


def _child_match(value, candidates, context=None):
    """Return the first matching child field and value."""

    if context is not None:
        return context.child_match(candidates)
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


def _safe_positive_int(value):
    """Return `value` when it is a positive integer, otherwise `None`."""

    if isinstance(value, int) and value > 0:
        return value
    return None


def _safe_type(value):
    """Return the LLDB type for a value when available."""

    try:
        return value.GetType()
    except Exception:
        return None


def _safe_type_byte_size(type_obj):
    """Return the byte size for an LLDB type when it is a positive integer."""

    if type_obj is None:
        return None
    try:
        return _safe_positive_int(type_obj.GetByteSize())
    except Exception:
        return None


def _safe_value_address(value):
    """Return a value's load/file address when LLDB exposes one."""

    if not _safe_is_valid(value):
        return 0
    try:
        address = value.GetAddress()
        file_address = address.GetFileAddress()
    except Exception:
        return 0
    return file_address if isinstance(file_address, int) and file_address >= 0 else 0


def _container_template_element_type(value, context=None):
    """Return the first template argument type for ADS containers when usable."""

    if context is not None:
        return context.template_element_type()

    type_obj = _safe_type(value)
    if type_obj is None:
        return None
    try:
        element_type = type_obj.GetTemplateArgumentType(0)
    except Exception:
        return None
    return element_type if _safe_type_byte_size(element_type) else None


def _inline_storage_capacity(storage_value, element_type, fallback_size=None, context=None):
    """Infer how many typed elements fit in raw inline storage."""

    if context is not None:
        return context.inline_storage_capacity(
            storage_value,
            element_type,
            fallback_size=fallback_size,
        )

    storage_byte_size = _safe_type_byte_size(_safe_type(storage_value))
    element_size = _safe_type_byte_size(element_type)
    if storage_byte_size and element_size:
        return max(fallback_size or 0, storage_byte_size // element_size)

    child_count = _safe_child_count(storage_value)
    if child_count:
        return max(fallback_size or 0, child_count)
    return fallback_size


def _visible_children(value, max_items=None):
    """Yield valid children from values that expose indexed child access."""

    child_count = _safe_child_count(value)
    if max_items is not None:
        child_count = min(child_count, max_items)
    for index in range(child_count):
        child = _safe_child_at_index(value, index)
        if child is not None:
            yield child


def _visible_children_at_indices(value, indices):
    """Yield visible children at selected physical indices."""

    for index in indices:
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


def _limited_indices(size, max_items=None):
    """Return the physical indices to materialize from a contiguous range."""

    element_count = min(size, max_items) if max_items is not None else size
    return tuple(range(max(0, element_count)))


def _ring_physical_indices(logical_start, size, capacity, max_items=None):
    """Return physical storage indices for the requested logical ring prefix."""

    if capacity is None or capacity <= 0 or size is None:
        return ()
    count = min(size, max_items) if max_items is not None else size
    return tuple((logical_start + offset) % capacity for offset in range(max(0, count)))


def _materialize_addressed_elements(
    container,
    data_pointer,
    size,
    *,
    max_items=None,
    indices=None,
    element_type=None,
    base_address=None,
):
    """Yield array elements by walking resolved contiguous storage."""

    if base_address is None:
        base_address = get_raw_pointer(data_pointer)
    if not base_address:
        return ()

    if element_type is None:
        first_value = dereference_pointer_like(data_pointer)
        element_type = _pointer_element_type(data_pointer, first_value)
    if element_type is None:
        return ()

    element_size = _safe_type_byte_size(element_type)
    if element_size is None:
        return ()

    physical_indices = tuple(indices) if indices is not None else _limited_indices(size, max_items)
    values = []
    for logical_index, physical_index in enumerate(physical_indices):
        try:
            value = container.CreateValueFromAddress(
                f"[{logical_index}]",
                base_address + (physical_index * element_size),
                element_type,
            )
        except Exception:
            value = None
        if _safe_is_valid(value):
            values.append(value)
    return tuple(values)


def probe_array_storage(value, _context=None):
    """Infer the ADS array storage family from observable member fields."""

    context = _context or _ArrayProbeContext(value)
    data_field, _ = _child_match(value, ("data_", "data"), context=context)
    size_field, _ = _child_match(
        value,
        ("size_", "size", "length_", "length"),
        context=context,
    )
    capacity_field, _ = _child_match(value, ("capacity_", "capacity"), context=context)
    logical_start_field, _ = _child_match(value, ("head_", "front_"), context=context)
    gap_begin_field, _ = _child_match(
        value,
        ("gap_begin_", "gap_begin"),
        context=context,
    )
    gap_end_field, _ = _child_match(value, ("gap_end_", "gap_end"), context=context)
    inline_storage_field, _ = _child_match(
        value,
        ("storage_", "storage", "data_"),
        context=context,
    )

    has_ring_storage = (data_field or inline_storage_field) and logical_start_field

    if gap_begin_field and gap_end_field:
        kind = ArrayStorageKind.GAP
    elif has_ring_storage and size_field:
        kind = ArrayStorageKind.RING
    elif data_field and size_field:
        kind = ArrayStorageKind.CONTIGUOUS
    elif inline_storage_field:
        kind = ArrayStorageKind.INLINE
    elif context.child_count(value):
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


def _field_unsigned(value, field_name, default=None, context=None):
    """Read one unsigned field from `value` when present."""

    if not field_name:
        return default
    if context is not None:
        return context.unsigned_field(field_name, default=default)
    child = get_child_member_by_names(value, (field_name,))
    return _safe_unsigned(child, default=default) if child else default


def snapshot_array_storage(value, *, max_items=None):
    """Return a materialized ADS array-like snapshot when debugger data permits it."""

    context = _ArrayProbeContext(value)
    probe = probe_array_storage(value, _context=context)
    declared_size = _field_unsigned(
        value,
        probe.size_field,
        default=None,
        context=context,
    )
    capacity = _field_unsigned(value, probe.capacity_field, default=None, context=context)
    logical_start = _field_unsigned(
        value,
        probe.logical_start_field,
        default=0,
        context=context,
    )

    if probe.kind == ArrayStorageKind.GAP:
        gap_begin = (
            _field_unsigned(value, probe.gap_begin_field, default=0, context=context)
            or 0
        )
        gap_end = (
            _field_unsigned(
                value,
                probe.gap_end_field,
                default=gap_begin,
                context=context,
            )
            or gap_begin
        )
        if capacity is not None:
            declared_size = max(0, capacity - max(0, gap_end - gap_begin))

    data_member = context.child(probe.data_field)
    inline_storage_member = context.child(probe.inline_storage_field)
    if data_member and declared_size is not None:
        if probe.kind == ArrayStorageKind.RING and capacity:
            values = _materialize_addressed_elements(
                value,
                data_member,
                capacity,
                indices=_ring_physical_indices(
                    logical_start or 0,
                    declared_size,
                    capacity,
                    max_items=max_items,
                ),
            )
        else:
            values = _materialize_addressed_elements(
                value,
                data_member,
                declared_size,
                max_items=max_items,
            )
        if values:
            return DynamicArraySnapshot(
                values=values,
                declared_size=declared_size,
                capacity=capacity,
                logical_start=logical_start,
                storage_kind=probe.kind.value,
                truncated=max_items is not None and declared_size > max_items,
                probe=probe,
            )

    if inline_storage_member and declared_size is not None:
        element_type = _container_template_element_type(value, context=context)
        inline_capacity = _inline_storage_capacity(
            inline_storage_member,
            element_type,
            fallback_size=capacity or declared_size,
            context=context,
        )
        if probe.kind == ArrayStorageKind.RING and inline_capacity:
            inline_indices = _ring_physical_indices(
                logical_start or 0,
                declared_size,
                inline_capacity,
                max_items=max_items,
            )
        else:
            inline_indices = None
        values = _materialize_addressed_elements(
            value,
            inline_storage_member,
            declared_size,
            max_items=max_items,
            indices=inline_indices,
            element_type=element_type,
            base_address=context.value_address(inline_storage_member),
        )
        if values:
            return DynamicArraySnapshot(
                values=values,
                declared_size=declared_size,
                capacity=inline_capacity or capacity,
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
        if inline_storage_member:
            capacity = _inline_storage_capacity(
                inline_storage_member,
                _container_template_element_type(value, context=context),
                fallback_size=visible_declared_size,
                context=context,
            )
        else:
            capacity = context.child_count(visible_source) or visible_declared_size
    if probe.kind == ArrayStorageKind.RING and capacity is None:
        if inline_storage_member:
            capacity = _inline_storage_capacity(
                inline_storage_member,
                _container_template_element_type(value, context=context),
                fallback_size=visible_declared_size,
                context=context,
            )
        else:
            capacity = context.child_count(visible_source) or visible_declared_size
    if (
        probe.kind == ArrayStorageKind.RING
        and capacity is not None
        and visible_declared_size is not None
    ):
        visible_values = tuple(
            _visible_children_at_indices(
                visible_source,
                _ring_physical_indices(
                    logical_start or 0,
                    visible_declared_size,
                    capacity,
                    max_items=max_items,
                ),
            )
        )
    else:
        child_limit = visible_declared_size
        if max_items is not None:
            child_limit = (
                min(max_items, visible_declared_size)
                if visible_declared_size is not None
                else max_items
            )
        visible_values = tuple(_visible_children(visible_source, max_items=child_limit))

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
