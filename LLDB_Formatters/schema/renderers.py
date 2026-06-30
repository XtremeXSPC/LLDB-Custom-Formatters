# ============================================================================ #
"""
Renderer payload adapters for Pretty LLDB schema payloads.

This module keeps the versioned JSON schema as the boundary between extraction
and presentation. Existing templates still receive their legacy vis.js payloads,
but those payloads are now rebuilt from the exported schema contract.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from collections.abc import Iterable as IterableABC
from collections.abc import Mapping
from typing import Iterable, Optional

from ..core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    LinearNode,
    TreeEdge,
    TreeNode,
)
from ..rendering.renderers import (
    build_graph_renderer_payload,
    build_list_renderer_payload,
    build_sequence_renderer_payload,
    build_tree_renderer_payload,
)
from .contract import SchemaValidationError, validate_schema_payload


class SchemaRendererError(SchemaValidationError):
    """Raised when a schema payload cannot be adapted for an existing renderer."""


def _mapping(value, description):
    """Return `value` as a mapping or raise a schema-oriented error."""

    if isinstance(value, Mapping):
        return value
    raise SchemaRendererError(f"Expected {description} to be a mapping.")


def _sequence(value, description):
    """Return `value` as a list-like sequence or raise a schema-oriented error."""

    if value is None:
        return []
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, IterableABC):
        raise SchemaRendererError(f"Expected {description} to be a sequence.")
    return list(value)


def _require_schema_payload(payload, expected_kind, required_capabilities):
    """Validate the schema contract before adapting renderer data."""

    try:
        return validate_schema_payload(
            payload,
            expected_kind=expected_kind,
            required_capabilities=required_capabilities,
        )
    except SchemaValidationError as error:
        raise SchemaRendererError(str(error)) from error


def _address_from_text(value):
    """Parse a display address such as `0x10` into its integer form."""

    if value in (None, ""):
        return 0
    if isinstance(value, int):
        return value
    try:
        return int(str(value), 0)
    except (TypeError, ValueError) as error:
        raise SchemaRendererError(f"Invalid address value {value!r}.") from error


def _address(record, text_key, value_key=None):
    """Read one address from a schema record, preferring numeric side-channel data."""

    if value_key and record.get(value_key) is not None:
        return _address_from_text(record.get(value_key))
    return _address_from_text(record.get(text_key))


def _addresses(record, text_key, value_key=None):
    """Read a list of addresses from either numeric or display schema fields."""

    if value_key and record.get(value_key) is not None:
        values = record.get(value_key)
    else:
        values = record.get(text_key)
    return [_address_from_text(value) for value in _sequence(values, text_key) if value]


def _string_value(value):
    """Normalize schema values into renderer-friendly text."""

    if value is None:
        return ""
    return str(value)


def _metadata(payload):
    """Return the optional schema metadata mapping."""

    return _mapping(payload.get("metadata", {}), "schema metadata")


def _limits(payload):
    """Return the optional schema limits mapping."""

    return _mapping(payload.get("limits", {}), "schema limits")


def _metadata_value(metadata, key, default):
    """Return a metadata value unless it is explicitly absent or null."""

    value = metadata.get(key)
    if value is None:
        return default
    return value


def _indexed_record(record, description):
    """Return one indexed schema record as a mapping."""

    return _mapping(record, description)


def _linear_structure_from_schema(payload):
    """Rebuild a linear extraction model from a versioned schema payload."""

    payload = _mapping(payload, "linear schema payload")
    _require_schema_payload(payload, "linear", ("sequence",))
    metadata = _metadata(payload)
    limits = _limits(payload)

    nodes = []
    for record in _sequence(payload.get("items"), "linear items"):
        item = _mapping(record, "linear item")
        nodes.append(
            LinearNode(
                address=_address(item, "address", "address_value"),
                value=_string_value(item.get("value")),
                next_address=_address(item, "next_address", "next_address_value"),
                prev_address=_address(item, "prev_address", "prev_address_value"),
            )
        )

    return ExtractedLinearStructure(
        diagnostics=ExtractionDiagnostics("linear"),
        size=metadata.get("size"),
        head_field=metadata.get("head_field"),
        size_field=metadata.get("size_field"),
        next_field=metadata.get("next_field"),
        prev_field=metadata.get("prev_field"),
        value_field=metadata.get("value_field"),
        head_address=_address(metadata, "head_address", "head_address_value"),
        tail_address=_address(metadata, "tail_address", "tail_address_value"),
        is_empty=bool(metadata.get("is_empty", False)),
        is_doubly_linked=bool(metadata.get("is_doubly_linked", False)),
        cycle_detected=bool(limits.get("cycle_detected", False)),
        is_circular=bool(metadata.get("is_circular", False)),
        truncated=bool(limits.get("truncated", False)),
        error_message=metadata.get("error_message"),
        nodes=nodes,
        capacity=metadata.get("capacity"),
        capacity_field=metadata.get("capacity_field"),
        sequence_kind=metadata.get("sequence_kind"),
        front_index=metadata.get("front_index"),
        rear_index=metadata.get("rear_index"),
        is_contiguous=bool(metadata.get("is_contiguous", False)),
    )


def _tree_structure_from_schema(payload):
    """Rebuild a tree extraction model from a versioned schema payload."""

    payload = _mapping(payload, "tree schema payload")
    _require_schema_payload(payload, "tree", ("tree",))
    metadata = _metadata(payload)
    limits = _limits(payload)

    nodes = []
    for record in _sequence(payload.get("nodes"), "tree nodes"):
        node = _mapping(record, "tree node")
        nodes.append(
            TreeNode(
                address=_address(node, "address", "address_value"),
                value=_string_value(node.get("value")),
                children=_addresses(node, "children", "children_values"),
                left_child=_address(node, "left_child", "left_child_value"),
                right_child=_address(node, "right_child", "right_child_value"),
            )
        )

    edges = []
    for record in _sequence(payload.get("edges"), "tree edges"):
        edge = _mapping(record, "tree edge")
        edges.append(
            TreeEdge(
                source=_address(edge, "from", "from_value"),
                target=_address(edge, "to", "to_value"),
            )
        )

    return ExtractedTreeStructure(
        diagnostics=ExtractionDiagnostics("tree"),
        size=metadata.get("size"),
        root_field=metadata.get("root_field"),
        size_field=metadata.get("size_field"),
        value_field=metadata.get("value_field"),
        child_mode=metadata.get("child_mode"),
        root_address=_address(metadata, "root_address", "root_address_value"),
        is_empty=bool(metadata.get("is_empty", False)),
        truncated=bool(limits.get("truncated", False)),
        error_message=metadata.get("error_message"),
        nodes=nodes,
        edges=edges,
    )


def _graph_structure_from_schema(payload):
    """Rebuild a graph extraction model from a versioned schema payload."""

    payload = _mapping(payload, "graph schema payload")
    _require_schema_payload(payload, "graph", ("graph",))
    metadata = _metadata(payload)
    limits = _limits(payload)

    nodes = []
    for record in _sequence(payload.get("nodes"), "graph nodes"):
        node = _mapping(record, "graph node")
        nodes.append(
            GraphNode(
                address=_address(node, "address", "address_value"),
                value=_string_value(node.get("value")),
                neighbors=_addresses(node, "neighbors", "neighbor_values"),
            )
        )

    edges = []
    for record in _sequence(payload.get("edges"), "graph edges"):
        edge = _mapping(record, "graph edge")
        edges.append(
            GraphEdge(
                source=_address(edge, "from", "from_value"),
                target=_address(edge, "to", "to_value"),
            )
        )

    return ExtractedGraphStructure(
        diagnostics=ExtractionDiagnostics("graph"),
        size_field=metadata.get("size_field"),
        edge_count_field=metadata.get("edge_count_field"),
        nodes_field=metadata.get("nodes_field"),
        value_field=metadata.get("value_field"),
        neighbors_field=metadata.get("neighbors_field"),
        num_nodes=_metadata_value(metadata, "num_nodes", len(nodes)),
        num_edges=_metadata_value(metadata, "num_edges", len(edges)),
        is_empty=bool(metadata.get("is_empty", False)),
        truncated=bool(limits.get("truncated", False)),
        error_message=metadata.get("error_message"),
        nodes=nodes,
        edges=edges,
    )


def _table_payload_from_schema(payload):
    """Build an extension-facing renderer payload from a table schema payload."""

    payload = _mapping(payload, "table schema payload")
    _require_schema_payload(payload, "table", ("table", "buckets"))
    metadata = _metadata(payload)
    limits = _limits(payload)

    buckets = []
    entries_by_bucket = {}
    for record in _sequence(payload.get("buckets"), "table buckets"):
        bucket = _indexed_record(record, "table bucket")
        bucket_index = bucket.get("index")
        buckets.append(
            {
                "id": bucket.get("id"),
                "index": bucket_index,
                "address": bucket.get("address"),
                "address_value": bucket.get("address_value"),
                "state": bucket.get("state", "present"),
                "entry_count": bucket.get("entry_count"),
                "entries": [],
            }
        )
        if bucket_index is not None:
            entries_by_bucket.setdefault(bucket_index, buckets[-1]["entries"])

    entries = []
    for record in _sequence(payload.get("entries"), "table entries"):
        entry = _indexed_record(record, "table entry")
        rendered_entry = {
            "id": entry.get("id"),
            "index": entry.get("index"),
            "address": entry.get("address"),
            "address_value": entry.get("address_value"),
            "key": _string_value(entry.get("key")),
            "value": _string_value(entry.get("value")),
            "bucket_index": entry.get("bucket_index"),
            "bucket_id": entry.get("bucket_id"),
            "slot_index": entry.get("slot_index"),
            "state": entry.get("state", "occupied"),
            "hash_value": entry.get("hash_value"),
        }
        entries.append(rendered_entry)
        bucket_entries = entries_by_bucket.get(rendered_entry["bucket_index"])
        if bucket_entries is not None:
            bucket_entries.append(rendered_entry)

    bucket_count = _metadata_value(metadata, "bucket_count", len(buckets))
    capacity = _metadata_value(metadata, "capacity", bucket_count)
    occupied_count = _metadata_value(metadata, "occupied_count", len(entries))
    size = _metadata_value(metadata, "size", occupied_count)

    return {
        "table_size": size,
        "capacity": capacity,
        "bucket_count": bucket_count,
        "occupied_count": occupied_count,
        "deleted_count": _metadata_value(metadata, "deleted_count", 0),
        "load_factor": metadata.get("load_factor"),
        "max_load_factor": metadata.get("max_load_factor"),
        "bucket_mode": metadata.get("bucket_mode"),
        "is_empty": bool(metadata.get("is_empty", False)),
        "truncated": bool(limits.get("truncated", False)),
        "buckets_data": buckets,
        "entries_data": entries,
    }


def _matrix_payload_from_schema(payload):
    """Build an extension-facing renderer payload from a matrix schema payload."""

    payload = _mapping(payload, "matrix schema payload")
    _require_schema_payload(payload, "matrix", ("matrix", "coordinate-cells"))
    metadata = _metadata(payload)
    limits = _limits(payload)

    cells = []
    row_counts = {}
    column_counts = {}
    for record in _sequence(payload.get("cells"), "matrix cells"):
        cell = _indexed_record(record, "matrix cell")
        row = cell.get("row")
        column = cell.get("column")
        rendered_cell = {
            "id": cell.get("id"),
            "index": cell.get("index"),
            "row": row,
            "column": column,
            "address": cell.get("address"),
            "address_value": cell.get("address_value"),
            "value": _string_value(cell.get("value")),
            "state": cell.get("state", "stored"),
        }
        cells.append(rendered_cell)
        if row is not None:
            row_counts[row] = row_counts.get(row, 0) + 1
        if column is not None:
            column_counts[column] = column_counts.get(column, 0) + 1

    row_count = _metadata_value(metadata, "row_count", 0)
    column_count = _metadata_value(metadata, "column_count", 0)
    stored_count = _metadata_value(metadata, "stored_count", len(cells))
    non_zero_count = _metadata_value(metadata, "non_zero_count", stored_count)
    total_cells = row_count * column_count if row_count and column_count else 0

    return {
        "row_count": row_count,
        "column_count": column_count,
        "non_zero_count": non_zero_count,
        "stored_count": stored_count,
        "storage_mode": metadata.get("storage_mode"),
        "is_empty": bool(metadata.get("is_empty", False)),
        "truncated": bool(limits.get("truncated", False)),
        "density": (stored_count / total_cells) if total_cells else None,
        "cells_data": cells,
        "row_summaries": [
            {"row": row, "stored_count": row_counts[row]} for row in sorted(row_counts)
        ],
        "column_summaries": [
            {"column": column, "stored_count": column_counts[column]}
            for column in sorted(column_counts)
        ],
    }


def build_list_renderer_payload_from_schema(payload):
    """Adapt a linear schema payload into the list visualizer payload."""

    return build_list_renderer_payload(_linear_structure_from_schema(payload))


def build_sequence_renderer_payload_from_schema(payload):
    """Adapt a linear schema payload into the sequence (grid) visualizer payload."""

    return build_sequence_renderer_payload(_linear_structure_from_schema(payload))


def build_tree_renderer_payload_from_schema(
    payload,
    traversal_order: Optional[Iterable[int]] = None,
):
    """Adapt a tree schema payload into the tree visualizer payload."""

    return build_tree_renderer_payload(
        _tree_structure_from_schema(payload),
        traversal_order=traversal_order,
    )


def build_graph_renderer_payload_from_schema(payload, directed=True):
    """Adapt a graph schema payload into the graph visualizer payload."""

    return build_graph_renderer_payload(
        _graph_structure_from_schema(payload),
        directed=directed,
    )


def build_table_renderer_payload_from_schema(payload):
    """Adapt a table schema payload into an extension-facing table view payload."""

    return _table_payload_from_schema(payload)


def build_matrix_renderer_payload_from_schema(payload):
    """Adapt a matrix schema payload into an extension-facing matrix view payload."""

    return _matrix_payload_from_schema(payload)


__all__ = [
    "SchemaRendererError",
    "build_graph_renderer_payload_from_schema",
    "build_list_renderer_payload_from_schema",
    "build_matrix_renderer_payload_from_schema",
    "build_sequence_renderer_payload_from_schema",
    "build_table_renderer_payload_from_schema",
    "build_tree_renderer_payload_from_schema",
]
