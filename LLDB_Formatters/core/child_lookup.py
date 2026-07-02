# ============================================================================ #
"""
Child lookup helpers for LLDB values.

This module centralizes common field lookup patterns used by extraction,
standard-library ABI probing, and display rendering. It intentionally stays
small: callers decide what a child means, while this module only resolves
visible and non-synthetic ``SBValue`` children defensively.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from .pointers import get_nonsynthetic_value


def get_child_member_by_names(value, names):
    """Return the first valid non-synthetic child matching a candidate name."""

    base_value = get_nonsynthetic_value(value)
    if not base_value or not base_value.IsValid():
        return None
    for name in names:
        child = base_value.GetChildMemberWithName(name)
        if child and child.IsValid():
            return child
    return None


def get_display_child_by_names(value, names):
    """Resolve a child from the display value first, then fall back to raw lookup."""

    if not value or not value.IsValid():
        return None

    for name in names:
        child = value.GetChildMemberWithName(name)
        if child and child.IsValid():
            return child

    return get_child_member_by_names(value, names)


def iter_visible_children(value, max_items=None, *, include_invalid=False):
    """Return visible children from the non-synthetic value view."""

    base_value = get_nonsynthetic_value(value)
    if not base_value or not base_value.IsValid():
        return []

    child_count = _safe_num_children(base_value)
    if max_items is not None:
        child_count = min(child_count, max_items)

    children = []
    for index in range(child_count):
        child = _safe_child_at_index(base_value, index)
        if child is None:
            continue
        if include_invalid or child.IsValid():
            children.append(child)
    return children


def _safe_num_children(value_child):
    """Read the child count of an ``SBValue`` with a defensive fallback to zero."""

    try:
        return value_child.GetNumChildren()
    except Exception:
        return 0


def _safe_child_at_index(value_child, index):
    """Read one child by index while tolerating LLDB exceptions."""

    try:
        return value_child.GetChildAtIndex(index)
    except Exception:
        return None


def find_descendant_child_by_names(value_child, names, max_depth=6, seen_ids=None):
    """Search descendants recursively for one child matching any candidate name."""

    if max_depth < 0 or not value_child or not value_child.IsValid():
        return None

    if seen_ids is None:
        seen_ids = set()

    try:
        value_id = value_child.GetID()
    except Exception:
        value_id = id(value_child)
    if value_id in seen_ids:
        return None
    seen_ids = seen_ids | {value_id}

    direct = get_display_child_by_names(value_child, names)
    if direct:
        return direct

    for index in range(_safe_num_children(value_child)):
        child = _safe_child_at_index(value_child, index)
        if not child or not child.IsValid():
            continue
        found = find_descendant_child_by_names(
            child,
            names,
            max_depth=max_depth - 1,
            seen_ids=seen_ids,
        )
        if found:
            return found

    return None


__all__ = [
    "find_descendant_child_by_names",
    "get_child_member_by_names",
    "get_display_child_by_names",
    "iter_visible_children",
]
