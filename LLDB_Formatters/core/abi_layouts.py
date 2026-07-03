# ============================================================================ #
"""
ABI-specific layout helpers for Pretty LLDB.

This module isolates standard-library field layout probing that would otherwise
leak into formatter logic, starting with the storage layout resolution required
to summarize `std::vector` across common libc++ and libstdc++ implementations.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import re
from dataclasses import dataclass
from typing import Optional

from .child_lookup import (
    find_descendant_child_by_names,
    get_child_member_by_names,
    iter_visible_children,
)
from .pointers import get_raw_pointer

# Hard ceiling on elements materialized from raw storage pointers when the
# caller does not pass an explicit limit. Storage pointers read from
# uninitialized or corrupted memory can imply a span of gigabytes; without a
# cap the CreateValueFromAddress loop below would hang the debugger.
MAX_MATERIALIZED_VECTOR_ELEMENTS = 4096


@dataclass
class VectorStorageLayout:
    """Describe the resolved pointer fields for one `std::vector` layout."""

    abi_family: str = "unknown"
    begin_ptr: Optional[object] = None
    end_ptr: Optional[object] = None
    end_cap_ptr: Optional[object] = None

    @property
    def is_complete(self):
        """Return whether the layout exposes enough storage pointers to iterate."""

        return self.begin_ptr is not None and self.end_ptr is not None


def _safe_type_name(value) -> str:
    """Return the LLDB type name for a value, or an empty string on failure."""

    if not value or not value.IsValid():
        return ""

    try:
        return value.GetTypeName() or ""
    except Exception:
        return ""


_VECTOR_TYPE_TOKEN_RE = re.compile(r"(?:^|[^a-z0-9_])vector<")


def _looks_like_vector_type(value) -> bool:
    """Return whether a value looks like a `std::vector`-style container.

    The token must start at a name boundary so user containers such as
    ``MyVector<T>`` are not routed through STL storage probing.
    """

    return _VECTOR_TYPE_TOKEN_RE.search(_safe_type_name(value).lower()) is not None


def _warn_once(diagnostics, code, message):
    """Emit one warning code/message pair at most once on a diagnostics object."""

    if diagnostics is None or not hasattr(diagnostics, "warn"):
        return

    if any(
        warning.code == code and warning.message == message
        for warning in getattr(diagnostics, "warnings", ())
    ):
        return
    diagnostics.warn(code, message)


def _record_vector_storage_diagnostics(storage, diagnostics):
    """Surface vector ABI layout quality through extraction diagnostics."""

    if diagnostics is None:
        return storage

    if hasattr(diagnostics, "note"):
        diagnostics.note(
            "vector_abi_layout",
            f"Resolved std::vector storage as {storage.abi_family} ABI layout.",
            abi_family=storage.abi_family,
            complete=storage.is_complete,
            has_capacity_pointer=storage.end_cap_ptr is not None,
        )

    if storage.abi_family == "unknown":
        _warn_once(
            diagnostics,
            "vector_abi_unknown",
            "Resolved std::vector storage through unknown ABI fallback probing.",
        )
    if not storage.is_complete:
        _warn_once(
            diagnostics,
            "vector_storage_incomplete",
            "Resolved std::vector storage is incomplete; falling back to visible children.",
        )
    return storage


def resolve_vector_storage_layout(valobj, diagnostics=None) -> VectorStorageLayout:
    """Resolve vector storage pointers for common libc++ and libstdc++ layouts."""

    # `__cap_` covers LLVM 19+ libc++, where the compressed-pair wrapper was
    # replaced and the capacity pointer became a plain member.
    libcxx_cap_names = ["__end_cap_", "__end_cap", "__cap_"]
    begin_ptr = get_child_member_by_names(valobj, ["__begin_", "__begin"])
    end_ptr = get_child_member_by_names(valobj, ["__end_", "__end"])
    end_cap_ptr = get_child_member_by_names(valobj, libcxx_cap_names)
    if not begin_ptr or not end_ptr:
        begin_ptr = find_descendant_child_by_names(valobj, ["__begin_", "__begin"])
        end_ptr = find_descendant_child_by_names(valobj, ["__end_", "__end"])
        end_cap_ptr = find_descendant_child_by_names(valobj, libcxx_cap_names)
    if begin_ptr and end_ptr:
        return _record_vector_storage_diagnostics(
            VectorStorageLayout(
                abi_family="libcxx",
                begin_ptr=begin_ptr,
                end_ptr=end_ptr,
                end_cap_ptr=end_cap_ptr,
            ),
            diagnostics,
        )

    impl = get_child_member_by_names(valobj, ["_M_impl"])
    if not impl:
        impl = find_descendant_child_by_names(valobj, ["_M_impl"])
    if impl and impl.IsValid():
        begin_ptr = get_child_member_by_names(impl, ["_M_start"])
        end_ptr = get_child_member_by_names(impl, ["_M_finish"])
        end_cap_ptr = get_child_member_by_names(impl, ["_M_end_of_storage"])
        if begin_ptr and end_ptr:
            return _record_vector_storage_diagnostics(
                VectorStorageLayout(
                    abi_family="libstdcxx",
                    begin_ptr=begin_ptr,
                    end_ptr=end_ptr,
                    end_cap_ptr=end_cap_ptr,
                ),
                diagnostics,
            )

    begin_ptr = get_child_member_by_names(valobj, ["_M_start"])
    end_ptr = get_child_member_by_names(valobj, ["_M_finish"])
    end_cap_ptr = get_child_member_by_names(valobj, ["_M_end_of_storage"])
    if not begin_ptr or not end_ptr:
        begin_ptr = find_descendant_child_by_names(valobj, ["_M_start"])
        end_ptr = find_descendant_child_by_names(valobj, ["_M_finish"])
        end_cap_ptr = find_descendant_child_by_names(valobj, ["_M_end_of_storage"])
    return _record_vector_storage_diagnostics(
        VectorStorageLayout(
            abi_family="unknown",
            begin_ptr=begin_ptr,
            end_ptr=end_ptr,
            end_cap_ptr=end_cap_ptr,
        ),
        diagnostics,
    )


def iter_vector_storage_values(valobj, max_items=None, diagnostics=None):
    """
    Materialize vector elements from resolved storage pointers.

    The helper returns `None` when the value does not expose a recognizable
    vector layout. Empty vectors are represented as an empty list.
    """

    storage = resolve_vector_storage_layout(valobj, diagnostics=diagnostics)
    if not storage.begin_ptr or not storage.end_ptr:
        return None

    try:
        begin_type = storage.begin_ptr.GetType()
    except Exception:
        begin_type = None
    if not begin_type or not begin_type.IsPointerType():
        return None

    try:
        elem_type = begin_type.GetPointeeType()
        element_size = elem_type.GetByteSize()
    except Exception:
        return None

    if not elem_type or element_size <= 0:
        return None

    begin_addr = get_raw_pointer(storage.begin_ptr)
    end_addr = get_raw_pointer(storage.end_ptr)
    if end_addr < begin_addr:
        return None

    storage_span = end_addr - begin_addr
    if storage_span % element_size != 0:
        # A span that is not a whole number of elements means the storage
        # pointers do not belong to a live vector (uninitialized, moved-from,
        # or corrupted memory). Fall back instead of walking garbage.
        _warn_once(
            diagnostics,
            "vector_storage_misaligned",
            "Vector storage span is not a multiple of the element size; "
            "falling back to visible children.",
        )
        return None

    element_count = storage_span // element_size
    if max_items is not None:
        element_count = min(element_count, max_items)
    if element_count > MAX_MATERIALIZED_VECTOR_ELEMENTS:
        _warn_once(
            diagnostics,
            "vector_element_cap",
            f"Vector storage implies {element_count} elements; materializing "
            f"only the first {MAX_MATERIALIZED_VECTOR_ELEMENTS}.",
        )
        element_count = MAX_MATERIALIZED_VECTOR_ELEMENTS

    values = []
    for index in range(element_count):
        element_addr = begin_addr + (index * element_size)
        try:
            element = valobj.CreateValueFromAddress(
                f"[{index}]", element_addr, elem_type
            )
        except Exception:
            element = None
        if element and element.IsValid():
            values.append(element)
    return values


def iter_container_values(valobj, max_items=None, diagnostics=None):
    """
    Return the logical elements of a container as LLDB values.

    `std::vector`-style containers are iterated through their storage pointers
    so debug-wrapper implementations do not leak internal bookkeeping nodes.
    All other containers fall back to LLDB-visible indexed children.
    """

    if _looks_like_vector_type(valobj):
        vector_values = iter_vector_storage_values(
            valobj,
            max_items=max_items,
            diagnostics=diagnostics,
        )
        if vector_values is not None:
            return vector_values
    return iter_visible_children(valobj, max_items=max_items)
