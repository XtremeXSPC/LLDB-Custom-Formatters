# ============================================================================ #
"""
Shared low-level helpers for Pretty LLDB.

This module collects low-level utilities used across the formatter package:
LLDB value inspection helpers, debug logging support, and ANSI color constants.
Display-oriented value rendering is re-exported here for compatibility.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import os

from .config import g_config
from .child_lookup import get_child_member_by_names as get_child_member_by_names
from .pointers import (
    dereference_pointer_like,
    get_nonsynthetic_value as get_nonsynthetic_value,
    get_raw_pointer,
    resolve_pointer_like,
)
from .value_rendering import (
    SUMMARY_CYCLE_MARKER as SUMMARY_CYCLE_MARKER,
    SUMMARY_TRUNCATION_MARKER as SUMMARY_TRUNCATION_MARKER,
    get_value_summary as get_value_summary,
)


# ----- ANSI Color Codes ----- #
# A simple class to hold ANSI escape sequences for colored console output.
class Colors:
    """ANSI escape sequences used by console-oriented formatter output."""

    RESET = "\x1b[0m"
    BOLD_CYAN = "\x1b[1;36m"
    YELLOW = "\x1b[33m"
    GREEN = "\x1b[32m"
    MAGENTA = "\x1b[35m"
    RED = "\x1b[31m"


_TYPE_FIELD_NAME_CACHE = {}
_MAX_TYPE_FIELD_NAME_CACHE_ENTRIES = 2048


def debug_print(message):
    """Emit a formatter debug message only when debug logging is enabled."""

    if getattr(g_config, "debug_enabled", False):
        print(f"[Formatter Debug] {message}")


# ----------------------------- GENERIC HELPERS ------------------------------ #


def should_use_colors():
    """
    Return whether console output should include ANSI color codes.

    The formatter currently treats the VS Code terminal environment as the
    primary signal that colored console output is appropriate.
    """
    if os.environ.get("NO_COLOR") is not None:
        return False

    if (os.environ.get("TERM") or "").lower() == "dumb":
        return False

    return os.environ.get("TERM_PROGRAM") == "vscode"


def type_has_field(type_obj, field_name):
    """
    Check whether an `SBType` exposes a field with the requested name.

    The helper inspects the type metadata directly instead of relying on child
    lookup, which can be less predictable for synthetic or display-oriented
    values.
    """
    if not type_obj:
        return False

    try:
        cache_key = type_obj.GetName() or None
    except Exception:
        cache_key = None

    if cache_key in {None, "", "MockType"}:
        cache_key = None

    field_names = _TYPE_FIELD_NAME_CACHE.get(cache_key)
    if field_names is None:
        names = set()
        try:
            field_count = type_obj.GetNumberOfFields()
        except Exception:
            field_count = 0

        for index in range(field_count):
            try:
                field = type_obj.GetFieldAtIndex(index)
                name = field.GetName() if field else None
            except Exception:
                name = None
            if name:
                names.add(name)

        field_names = frozenset(names)
        if cache_key is not None:
            if len(_TYPE_FIELD_NAME_CACHE) >= _MAX_TYPE_FIELD_NAME_CACHE_ENTRIES:
                _TYPE_FIELD_NAME_CACHE.clear()
            _TYPE_FIELD_NAME_CACHE[cache_key] = field_names

    return field_name in field_names


def _safe_type_name(value_child):
    """Read a value type name without propagating LLDB access failures."""

    try:
        return value_child.GetTypeName() or ""
    except Exception:
        return ""


# ----------------- Tree-specific Helpers (Centralized) ----------------- #


def _safe_get_node_from_pointer(node_ptr, diagnostics=None, context="node"):
    """
    Resolve a pointer-like node reference and dereference it safely.

    The helper accepts raw pointers, smart pointers, and pointer-like wrappers
    handled by the pointer-resolution layer, while also emitting debug details
    that explain how the dereference was resolved.
    """
    if not node_ptr or not node_ptr.IsValid():
        return None

    resolution = resolve_pointer_like(node_ptr)
    if resolution.kind == "invalid" or resolution.is_null:
        return None

    pointerish_type = _safe_type_name(node_ptr).lower()
    should_warn_fallback = any(
        token in pointerish_type
        for token in ("unique_ptr", "shared_ptr", "weak_ptr", "_ptr", "pointer")
    )

    if resolution.kind == "object_address_fallback":
        if (
            diagnostics is not None
            and not any(
                warning.code == "object_address_fallback"
                for warning in diagnostics.warnings
            )
            and should_warn_fallback
        ):
            diagnostics.warn(
                "object_address_fallback",
                f"Resolved {context} via object-address fallback; LLDB did not expose a raw pointer layout.",
            )
        debug_print("   - Using object-address fallback for non-pointer node storage.")
    elif resolution.matched_path:
        debug_print(
            f"   - Pointer resolver matched {'/'.join(resolution.matched_path)} "
            f"({resolution.kind})."
        )
    else:
        debug_print(f"   - Pointer resolver matched {resolution.kind}.")

    return dereference_pointer_like(node_ptr)


def _get_node_children(node_struct):
    """
    Return child node references from either n-ary or binary tree layouts.

    The helper first looks for a container-style `children` member and, when it
    is absent, falls back to the classic `left` / `right` binary-tree fields.
    """
    children = []

    # First, attempt to find an n-ary style 'children' container (e.g., std::vector).
    children_container = get_child_member_by_names(
        node_struct, ["children", "m_children"]
    )
    if (
        children_container
        and children_container.IsValid()
        and children_container.MightHaveChildren()
    ):
        for i in range(children_container.GetNumChildren()):
            child = children_container.GetChildAtIndex(i)
            # Ensure the child is a valid pointer before adding.
            if child and get_raw_pointer(child) != 0:
                children.append(child)
        return children

    # If no 'children' container is found, fall back to binary tree style.
    left = get_child_member_by_names(node_struct, ["left", "m_left", "_left"])
    if left and get_raw_pointer(left) != 0:
        children.append(left)

    right = get_child_member_by_names(node_struct, ["right", "m_right", "_right"])
    if right and get_raw_pointer(right) != 0:
        children.append(right)

    return children
