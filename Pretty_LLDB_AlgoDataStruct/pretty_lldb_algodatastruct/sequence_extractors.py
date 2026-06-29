# ============================================================================ #
"""
Custom sequence extractors for AlgoDataStruct array-like layouts.

These extractors translate ADS contiguous, ring, gap-buffer, and inline array
storage into Pretty LLDB's normalized linear model. The result can reuse core
summaries, JSON export, and web sequence visualizers while the ADS-specific
storage facts remain inside the plugin.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from LLDB_Formatters.plugin_api import (
    ExtractedLinearStructure,
    ExtractionDiagnostics,
    LinearNode,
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
    return any(token in type_name for token in ARRAY_SEQUENCE_TOKENS)


def _extract_array_sequence(value, max_items=None):
    """Extract ADS array-like storage as a normalized linear sequence."""

    diagnostics = ExtractionDiagnostics("linear")
    limit = max_items if max_items is not None else DEFAULT_SEQUENCE_LIMIT
    snapshot = snapshot_array_storage(value, max_items=limit)
    probe = snapshot.probe
    storage_field = None
    size_field = None
    if probe:
        storage_field = probe.data_field or probe.inline_storage_field
        size_field = probe.size_field

    extraction = ExtractedLinearStructure(
        diagnostics=diagnostics,
        size=snapshot.declared_size,
        head_field=storage_field,
        size_field=size_field,
        is_empty=len(snapshot.values) == 0,
        truncated=snapshot.truncated,
    )
    diagnostics.note(
        "algodatastruct_sequence",
        f"Extracted array-like storage as {snapshot.storage_kind} sequence.",
    )

    if not snapshot.values and snapshot.declared_size:
        extraction.error_message = "Unsupported AlgoDataStruct sequence layout: storage is not readable."
        diagnostics.warn(
            "missing_sequence_storage",
            "Could not materialize ADS array-like storage from debugger-visible fields.",
        )
        return extraction

    addresses = [
        _sequence_node_address(item, index)
        for index, item in enumerate(snapshot.values)
    ]
    for index, item in enumerate(snapshot.values):
        next_address = addresses[index + 1] if index + 1 < len(addresses) else 0
        extraction.nodes.append(
            LinearNode(
                address=addresses[index],
                value=get_value_summary(item),
                next_address=next_address,
            )
        )

    if snapshot.truncated:
        diagnostics.warn("truncated", f"Stopped sequence extraction after {limit} items.")

    if extraction.size is None:
        extraction.size = len(extraction.nodes)
    extraction.is_empty = len(extraction.nodes) == 0
    return extraction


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
    )


__all__ = ["register_sequence_extractors"]
