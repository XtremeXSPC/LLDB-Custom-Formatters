# ============================================================================ #
"""
Display-oriented rendering helpers for LLDB values.

This module owns the logic that turns one ``SBValue`` payload into a compact
string used by summaries, schemas, and web visualizers. It handles scalar
values, selected STL-like wrappers, and bounded user aggregates without exposing
the rest of the formatter helper surface.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import os
import re

from .child_lookup import (
    find_descendant_child_by_names,
    get_display_child_by_names,
)


SUMMARY_CYCLE_MARKER = "[CYCLE]"
SUMMARY_TRUNCATION_MARKER = "..."
_AGGREGATE_SUMMARY_MAX_DEPTH = 2
_AGGREGATE_SUMMARY_MAX_FIELDS = 6
_FLOAT_LIKE_TYPE_RE = re.compile(r"\b(?:float|double|long double)\b", re.IGNORECASE)


def escape_dot_label(text):
    """Escape label text so it remains valid inside Graphviz DOT strings."""

    return str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _should_use_colors():
    """Return whether alert markers should include ANSI color codes."""

    if os.environ.get("NO_COLOR") is not None:
        return False
    if (os.environ.get("TERM") or "").lower() == "dumb":
        return False
    return os.environ.get("TERM_PROGRAM") == "vscode"


def _normalize_summary_text(summary):
    """Normalize LLDB summary text by trimming whitespace and outer quotes."""

    if summary is None:
        return None

    normalized = summary.strip()
    if len(normalized) >= 2 and normalized[0] == normalized[-1] == '"':
        return normalized[1:-1]
    return normalized


def _safe_type_name(value_child):
    """Read a value type name without propagating LLDB access failures."""

    try:
        return value_child.GetTypeName() or ""
    except Exception:
        return ""


def _safe_value_text(value_child):
    """Read the raw value text from an ``SBValue`` while swallowing LLDB errors."""

    try:
        return value_child.GetValue()
    except Exception:
        return None


def _safe_num_children(value_child):
    """Read the child count of an ``SBValue`` with a defensive fallback to zero."""

    try:
        return value_child.GetNumChildren()
    except Exception:
        return 0


def _safe_child_name(value_child):
    """Read a child name while tolerating LLDB exceptions."""

    try:
        return value_child.GetName()
    except Exception:
        return None


def _safe_child_at_index(value_child, index):
    """Read one child by index while tolerating LLDB exceptions."""

    try:
        return value_child.GetChildAtIndex(index)
    except Exception:
        return None


def _looks_like_float_type(type_name):
    """Return whether a type name appears to describe a primitive floating value."""

    return bool(_FLOAT_LIKE_TYPE_RE.search(type_name))


def _normalize_float_like_value(raw_value):
    """Return a shorter, more legible representation for floating-point text."""

    if raw_value is None:
        return None

    text = str(raw_value).strip()
    if not text:
        return None

    if text.lower() in {
        "nan",
        "+nan",
        "-nan",
        "inf",
        "+inf",
        "-inf",
        "infinity",
        "+infinity",
        "-infinity",
    }:
        return text

    try:
        normalized = format(float(text), ".15g")
    except Exception:
        return None

    if any(ch in text for ch in ".eE") and all(ch not in normalized for ch in ".eE"):
        normalized += ".0"
    return normalized


def _format_alert_marker(text):
    """Render one alert marker with red ANSI styling only when colors are enabled."""

    if _should_use_colors():
        return f"\x1b[31m{text}\x1b[0m"
    return text


def _looks_like_std_type(type_name, token):
    """Return whether a type name appears to contain the requested STL token."""

    return token in type_name.lower()


def _looks_like_standard_library_type(type_name):
    """Return whether a type name appears to describe standard-library storage."""

    normalized = type_name.lower()
    return any(
        token in normalized
        for token in (
            "std::",
            "std::__",
            "__gnu_cxx::",
            "__gnu_debug::",
            "std::__debug::",
        )
    )


def _get_nested_child_by_paths(value_child, paths):
    """Follow candidate field paths and return the first valid nested child found."""

    for path in paths:
        current = value_child
        for field_name in path:
            current = get_display_child_by_names(current, [field_name])
            if not current:
                break
        if current and current.IsValid():
            return current
    return None


def _parse_bool_like(child):
    """Interpret a value or summary text as a boolean-like flag when possible."""

    if not child or not child.IsValid():
        return None

    raw_text = _safe_value_text(child)
    if raw_text is None or raw_text == "":
        raw_text = child.GetSummary()
    if raw_text is None or raw_text == "":
        return None

    normalized = _normalize_summary_text(str(raw_text)).lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return None


def _render_optional_like(value_child):
    """Render an optional-like STL wrapper using its engaged flag and payload."""

    engaged_child = _get_nested_child_by_paths(
        value_child,
        [
            ("__engaged_",),
            ("__has_value_",),
            ("has_value",),
            ("_M_engaged",),
            ("_M_payload", "_M_engaged"),
            ("_M_payload", "_M_payload", "_M_engaged"),
        ],
    )
    if not engaged_child:
        engaged_child = find_descendant_child_by_names(
            value_child,
            ["__engaged_", "__has_value_", "has_value", "_M_engaged"],
        )
    engaged = _parse_bool_like(engaged_child)
    if engaged is False:
        return "nullopt"

    value_member = _get_nested_child_by_paths(
        value_child,
        [
            ("__val_",),
            ("__value_",),
            ("Value",),
            ("_M_value",),
            ("value",),
            ("_M_payload", "_M_value"),
            ("_M_payload", "__value_"),
            ("_M_payload", "_M_payload", "_M_value"),
        ],
    )
    if not value_member:
        value_member = find_descendant_child_by_names(
            value_child,
            ["__val_", "__value_", "Value", "_M_value", "value"],
        )
    if value_member and value_member.IsValid():
        return get_value_summary(value_member)

    return None


def _render_pair_like(value_child):
    """Render a pair-like object as ``(first, second)`` when fields are visible."""

    first = get_display_child_by_names(value_child, ["first"])
    second = get_display_child_by_names(value_child, ["second"])
    if not first and not second:
        return None

    first_summary = get_value_summary(first) if first else "?"
    second_summary = get_value_summary(second) if second else "?"
    return f"({first_summary}, {second_summary})"


def _render_tuple_like(value_child):
    """Render tuple-like children in index order when LLDB exposes them directly."""

    items = []
    for index in range(_safe_num_children(value_child)):
        child = value_child.GetChildAtIndex(index)
        if not child or not child.IsValid():
            continue
        child_name = _safe_child_name(child)
        if child_name and (child_name.startswith("[") or child_name.isdigit()):
            items.append(get_value_summary(child))

    if items:
        return f"({', '.join(items)})"
    return None


def _render_string_view_like(value_child):
    """Render a string-view-like object using its visible size metadata."""

    size_member = get_display_child_by_names(
        value_child,
        ["__size_", "_M_len", "size", "_M_size"],
    )
    if not size_member:
        return None

    try:
        size_value = size_member.GetValueAsUnsigned()
    except Exception:
        size_value = None

    if size_value is None:
        return None
    return f"string_view(size={size_value})"


def _value_identity(value_child):
    """Return a stable identity for recursion guards."""

    try:
        return ("lldb-id", value_child.GetID())
    except Exception:
        return ("python-id", id(value_child))


def _render_aggregate_like(value_child, aggregate_depth, seen_ids):
    """Render a user aggregate from visible fields when no scalar value exists."""

    if aggregate_depth <= 0 or not value_child or not value_child.IsValid():
        return None

    type_name = _safe_type_name(value_child)
    if _looks_like_standard_library_type(type_name):
        return None

    child_count = _safe_num_children(value_child)
    if child_count <= 0:
        return None

    value_id = _value_identity(value_child)
    if value_id in seen_ids:
        return SUMMARY_CYCLE_MARKER

    next_seen_ids = seen_ids | {value_id}
    field_summaries = []
    field_limit = min(child_count, _AGGREGATE_SUMMARY_MAX_FIELDS)
    for index in range(field_limit):
        child = _safe_child_at_index(value_child, index)
        if not child or not child.IsValid():
            continue

        child_name = _safe_child_name(child)
        if not child_name:
            child_name = f"field{index}"

        child_summary = get_value_summary(
            child,
            aggregate_depth=aggregate_depth - 1,
            seen_ids=next_seen_ids,
        )
        field_summaries.append(f"{child_name}: {child_summary}")

    if child_count > field_limit:
        field_summaries.append(SUMMARY_TRUNCATION_MARKER)

    if not field_summaries:
        return None
    return "{" + ", ".join(field_summaries) + "}"


def get_value_summary(
    value_child,
    *,
    aggregate_depth=_AGGREGATE_SUMMARY_MAX_DEPTH,
    seen_ids=None,
):
    """
    Return the best display string available for one ``SBValue``.

    The helper prefers high-level LLDB summaries, but it also contains targeted
    handling for optional-like, pair-like, tuple-like, and string-view-like
    standard-library values. As a final fallback it renders bounded user
    aggregates from visible fields, so containers whose payload is a struct keep
    useful values instead of collapsing to ``[unavailable]``.
    """

    if not value_child or not value_child.IsValid():
        return _format_alert_marker("[invalid]")

    if seen_ids is None:
        seen_ids = frozenset()

    type_name = _safe_type_name(value_child)

    if _looks_like_std_type(type_name, "optional<"):
        optional_summary = _render_optional_like(value_child)
        if optional_summary is not None:
            return optional_summary

    if _looks_like_std_type(type_name, "pair<"):
        pair_summary = _render_pair_like(value_child)
        if pair_summary is not None:
            return pair_summary

    if _looks_like_std_type(type_name, "tuple<"):
        tuple_summary = _render_tuple_like(value_child)
        if tuple_summary is not None:
            return tuple_summary

    summary = value_child.GetSummary()
    if summary:
        return _normalize_summary_text(summary)

    if _looks_like_std_type(type_name, "string_view"):
        string_view_summary = _render_string_view_like(value_child)
        if string_view_summary is not None:
            return string_view_summary

    raw_value = _safe_value_text(value_child)
    if raw_value not in (None, ""):
        if _looks_like_float_type(type_name):
            normalized_float = _normalize_float_like_value(raw_value)
            if normalized_float is not None:
                return normalized_float
        return raw_value

    aggregate_summary = _render_aggregate_like(value_child, aggregate_depth, seen_ids)
    if aggregate_summary is not None:
        return aggregate_summary

    return _format_alert_marker("[unavailable]")


__all__ = ["SUMMARY_CYCLE_MARKER", "SUMMARY_TRUNCATION_MARKER", "get_value_summary"]
