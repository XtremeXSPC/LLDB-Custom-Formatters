# ============================================================================ #
"""
Versioned JSON schema export helpers for Pretty LLDB structures.

This module converts normalized extraction models into JSON-compatible payloads.
It is intentionally independent from the HTML and DOT renderers so debugger
commands, browser views, and future editor integrations can share one contract.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import json
from typing import Optional

from ..core.extraction_models import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
)
from .contract import (
    PRODUCER,
    SCHEMA_VERSION,
    address_string,
    schema_capabilities,
    schema_identity_payload,
    schema_node_id,
    schema_node_identity_payload,
)


def _diagnostics_payload(diagnostics: Optional[ExtractionDiagnostics]):
    """Serialize extraction diagnostics into JSON-compatible records."""

    if diagnostics is None:
        return {
            "structure_kind": None,
            "field_resolutions": [],
            "warnings": [],
            "notes": [],
        }

    return {
        "structure_kind": diagnostics.structure_kind,
        "field_resolutions": [
            {
                "role": resolution.role,
                "candidates": list(resolution.candidates),
                "matched": resolution.matched,
            }
            for resolution in diagnostics.field_resolutions
        ],
        "warnings": [
            {
                "code": warning.code,
                "message": warning.message,
            }
            for warning in diagnostics.warnings
        ],
        "notes": [
            {
                "code": note.code,
                "message": note.message,
                "metadata": dict(getattr(note, "metadata", {})),
            }
            for note in diagnostics.notes
        ],
    }


def _base_payload(structure_kind, extraction, *, type_name=None, variable_name=None):
    """Build the common schema envelope shared by all current model families."""

    return {
        "schema_version": SCHEMA_VERSION,
        "producer": PRODUCER,
        "plugin": None,
        "structure_kind": structure_kind,
        "type_name": type_name,
        "display_name": variable_name,
        "identity": schema_identity_payload(
            structure_kind,
            type_name=type_name,
            display_name=variable_name,
        ),
        "capabilities": schema_capabilities(structure_kind),
        "support_level": "json",
        "confidence": "exact",
        "limits": {
            "truncated": bool(getattr(extraction, "truncated", False)),
        },
        "diagnostics": _diagnostics_payload(getattr(extraction, "diagnostics", None)),
        "metadata": {},
        "views": [],
    }


def _annotate_plugin(payload):
    """Populate the source plugin field from diagnostics when available."""

    for note in payload["diagnostics"]["notes"]:
        if note["code"] not in {"plugin_extractor", "plugin_adapter"}:
            continue
        metadata = note.get("metadata") or {}
        source_plugin = metadata.get("source_plugin") or metadata.get("plugin")
        if source_plugin:
            payload["plugin"] = str(source_plugin)
            return payload

        # Compatibility for pre-metadata diagnostics created outside the core.
        message = note["message"]
        marker = "from plugin '"
        if marker in message:
            payload["plugin"] = message.split(marker, 1)[1].split("'", 1)[0]
        return payload
    return payload


def serialize_linear_structure(extraction, *, type_name=None, variable_name=None):
    """Serialize an extracted linear structure into the versioned schema."""

    payload = _base_payload(
        "linear",
        extraction,
        type_name=type_name,
        variable_name=variable_name,
    )
    payload["views"] = ["sequence", "linked-list"]
    payload["limits"].update(
        {
            "cycle_detected": extraction.cycle_detected,
        }
    )
    payload["metadata"] = {
        "size": extraction.size,
        "head_field": extraction.head_field,
        "size_field": extraction.size_field,
        "next_field": extraction.next_field,
        "prev_field": extraction.prev_field,
        "value_field": extraction.value_field,
        "is_empty": extraction.is_empty,
        "is_doubly_linked": extraction.is_doubly_linked,
        "is_circular": extraction.is_circular,
        "head_address": address_string(extraction.resolved_head_address),
        "head_address_value": extraction.resolved_head_address or None,
        "tail_address": address_string(extraction.resolved_tail_address),
        "tail_address_value": extraction.resolved_tail_address or None,
        # Sequence-view metadata; ``None`` for genuine pointer chains.
        "capacity": extraction.capacity,
        "capacity_field": extraction.capacity_field,
        "sequence_kind": extraction.sequence_kind,
        "front_index": extraction.front_index,
        "rear_index": extraction.rear_index,
        "is_contiguous": extraction.is_contiguous,
        "error_message": extraction.error_message,
    }
    payload["items"] = [
        {
            **schema_node_identity_payload("linear", node.address, index),
            "index": index,
            "address": address_string(node.address),
            "address_value": node.address,
            "value": node.value,
            "next_address": address_string(node.next_address),
            "next_id": schema_node_id("linear", node.next_address),
            "next_address_value": node.next_address or None,
            "prev_address": address_string(node.prev_address),
            "prev_id": schema_node_id("linear", node.prev_address),
            "prev_address_value": node.prev_address or None,
        }
        for index, node in enumerate(extraction.nodes)
    ]
    seen_addresses = set()
    relationships = []
    for index, node in enumerate(extraction.nodes):
        if node.next_address:
            relationships.append(
                {
                    "from": address_string(node.address),
                    "from_id": schema_node_id("linear", node.address, index),
                    "to": address_string(node.next_address),
                    "to_id": schema_node_id("linear", node.next_address),
                    # A next pointer that targets an already-visited node is the
                    # back-edge of a circular or cyclic list, not a forward link.
                    "kind": "cycle" if node.next_address in seen_addresses else "next",
                }
            )
        if node.prev_address:
            relationships.append(
                {
                    "from": address_string(node.address),
                    "from_id": schema_node_id("linear", node.address, index),
                    "to": address_string(node.prev_address),
                    "to_id": schema_node_id("linear", node.prev_address),
                    "kind": "prev",
                }
            )
        seen_addresses.add(node.address)
    payload["relationships"] = relationships
    payload["externals"] = [
        external
        for external in (
            _linear_external("head", extraction.resolved_head_address),
            _linear_external("tail", extraction.resolved_tail_address),
        )
        if external is not None
    ]
    return _annotate_plugin(payload)


def _linear_external(label, address):
    """Build one entry-pointer descriptor (head/tail) for a linear structure."""

    if not address:
        return None
    return {
        "label": label,
        "to": address_string(address),
        "to_id": schema_node_id("linear", address),
        "to_address_value": address,
    }


def serialize_tree_structure(extraction, *, type_name=None, variable_name=None):
    """Serialize an extracted tree structure into the versioned schema."""

    payload = _base_payload(
        "tree",
        extraction,
        type_name=type_name,
        variable_name=variable_name,
    )
    payload["views"] = ["tree"]
    payload["metadata"] = {
        "size": extraction.size,
        "root_field": extraction.root_field,
        "size_field": extraction.size_field,
        "value_field": extraction.value_field,
        "child_mode": extraction.child_mode,
        "root_address": address_string(extraction.root_address),
        "root_id": schema_node_id("tree", extraction.root_address),
        "root_address_value": extraction.root_address or None,
        "is_empty": extraction.is_empty,
        "error_message": extraction.error_message,
    }
    payload["nodes"] = [
        {
            **schema_node_identity_payload("tree", node.address, index),
            "address": address_string(node.address),
            "address_value": node.address,
            "value": node.value,
            "children": [address_string(child) for child in node.children],
            "children_ids": [schema_node_id("tree", child) for child in node.children],
            "children_values": list(node.children),
            "left_child": address_string(node.left_child),
            "left_child_id": schema_node_id("tree", node.left_child),
            "left_child_value": node.left_child or None,
            "right_child": address_string(node.right_child),
            "right_child_id": schema_node_id("tree", node.right_child),
            "right_child_value": node.right_child or None,
        }
        for index, node in enumerate(extraction.nodes)
    ]
    payload["edges"] = [
        {
            "from": address_string(edge.source),
            "from_id": schema_node_id("tree", edge.source),
            "from_value": edge.source,
            "to": address_string(edge.target),
            "to_id": schema_node_id("tree", edge.target),
            "to_value": edge.target,
        }
        for edge in extraction.edges
    ]
    return _annotate_plugin(payload)


def serialize_graph_structure(extraction, *, type_name=None, variable_name=None):
    """Serialize an extracted graph structure into the versioned schema."""

    payload = _base_payload(
        "graph",
        extraction,
        type_name=type_name,
        variable_name=variable_name,
    )
    payload["views"] = ["graph"]
    payload["metadata"] = {
        "num_nodes": extraction.num_nodes,
        "num_edges": extraction.num_edges,
        "nodes_field": extraction.nodes_field,
        "size_field": extraction.size_field,
        "edge_count_field": extraction.edge_count_field,
        "value_field": extraction.value_field,
        "neighbors_field": extraction.neighbors_field,
        "is_empty": extraction.is_empty,
        "error_message": extraction.error_message,
    }
    payload["nodes"] = [
        {
            **schema_node_identity_payload("graph", node.address, index),
            "address": address_string(node.address),
            "address_value": node.address,
            "value": node.value,
            "neighbors": [address_string(neighbor) for neighbor in node.neighbors],
            "neighbor_ids": [
                schema_node_id("graph", neighbor) for neighbor in node.neighbors
            ],
            "neighbor_values": list(node.neighbors),
        }
        for index, node in enumerate(extraction.nodes)
    ]
    payload["edges"] = [
        {
            "from": address_string(edge.source),
            "from_id": schema_node_id("graph", edge.source),
            "from_value": edge.source,
            "to": address_string(edge.target),
            "to_id": schema_node_id("graph", edge.target),
            "to_value": edge.target,
        }
        for edge in extraction.edges
    ]
    return _annotate_plugin(payload)


def _bucket_identity_payload(bucket):
    """Return a stable identity payload for one table bucket."""

    if bucket.address:
        return schema_node_identity_payload("table", bucket.address)
    return {
        "id": f"table:bucket:{bucket.index}",
        "id_stability": "bucket-index",
    }


def serialize_table_structure(extraction, *, type_name=None, variable_name=None):
    """Serialize an extracted table structure into the versioned schema."""

    payload = _base_payload(
        "table",
        extraction,
        type_name=type_name,
        variable_name=variable_name,
    )
    payload["views"] = ["table", "buckets"]
    payload["metadata"] = {
        "size": extraction.size,
        "capacity": extraction.capacity,
        "bucket_count": extraction.bucket_count,
        "occupied_count": extraction.occupied_count,
        "deleted_count": extraction.deleted_count,
        "load_factor": extraction.load_factor,
        "max_load_factor": extraction.max_load_factor,
        "buckets_field": extraction.buckets_field,
        "entries_field": extraction.entries_field,
        "size_field": extraction.size_field,
        "capacity_field": extraction.capacity_field,
        "key_field": extraction.key_field,
        "value_field": extraction.value_field,
        "bucket_mode": extraction.bucket_mode,
        "is_empty": extraction.is_empty,
        "error_message": extraction.error_message,
    }
    payload["buckets"] = [
        {
            **_bucket_identity_payload(bucket),
            "index": bucket.index,
            "address": address_string(bucket.address),
            "address_value": bucket.address,
            "state": bucket.state,
            "entry_count": bucket.entry_count,
        }
        for bucket in extraction.buckets
    ]
    payload["entries"] = [
        {
            **schema_node_identity_payload("table", entry.address, index),
            "index": index,
            "address": address_string(entry.address),
            "address_value": entry.address,
            "key": entry.key,
            "value": entry.value,
            "bucket_index": entry.bucket_index,
            "bucket_id": (
                f"table:bucket:{entry.bucket_index}"
                if entry.bucket_index is not None
                else None
            ),
            "slot_index": entry.slot_index,
            "state": entry.state,
            "hash_value": entry.hash_value,
        }
        for index, entry in enumerate(extraction.entries)
    ]
    return _annotate_plugin(payload)


def _matrix_cell_identity_payload(cell, index):
    """Return a stable identity payload for one matrix cell."""

    if cell.address:
        return schema_node_identity_payload("matrix", cell.address)
    return {
        "id": f"matrix:cell:{cell.row}:{cell.column}",
        "id_stability": "coordinate",
    }


def serialize_matrix_structure(extraction, *, type_name=None, variable_name=None):
    """Serialize an extracted matrix structure into the versioned schema."""

    payload = _base_payload(
        "matrix",
        extraction,
        type_name=type_name,
        variable_name=variable_name,
    )
    payload["views"] = ["matrix", "coordinate-cells"]
    payload["metadata"] = {
        "row_count": extraction.row_count,
        "column_count": extraction.column_count,
        "non_zero_count": extraction.non_zero_count,
        "stored_count": extraction.stored_count,
        "storage_mode": extraction.storage_mode,
        "row_count_field": extraction.row_count_field,
        "column_count_field": extraction.column_count_field,
        "row_offsets_field": extraction.row_offsets_field,
        "column_indices_field": extraction.column_indices_field,
        "values_field": extraction.values_field,
        "entries_field": extraction.entries_field,
        "is_empty": extraction.is_empty,
        "error_message": extraction.error_message,
    }
    payload["cells"] = [
        {
            **_matrix_cell_identity_payload(cell, index),
            "index": index,
            "row": cell.row,
            "column": cell.column,
            "address": address_string(cell.address),
            "address_value": cell.address,
            "value": cell.value,
            "state": cell.state,
        }
        for index, cell in enumerate(extraction.cells)
    ]
    return _annotate_plugin(payload)


def serialize_extracted_structure(
    extraction, *, structure_kind=None, type_name=None, variable_name=None
):
    """Serialize any current extraction model into a versioned schema payload."""

    if isinstance(extraction, ExtractedLinearStructure):
        return serialize_linear_structure(
            extraction,
            type_name=type_name,
            variable_name=variable_name,
        )
    if isinstance(extraction, ExtractedTreeStructure):
        return serialize_tree_structure(
            extraction,
            type_name=type_name,
            variable_name=variable_name,
        )
    if isinstance(extraction, ExtractedGraphStructure):
        return serialize_graph_structure(
            extraction,
            type_name=type_name,
            variable_name=variable_name,
        )
    if isinstance(extraction, ExtractedTableStructure):
        return serialize_table_structure(
            extraction,
            type_name=type_name,
            variable_name=variable_name,
        )
    if isinstance(extraction, ExtractedMatrixStructure):
        return serialize_matrix_structure(
            extraction,
            type_name=type_name,
            variable_name=variable_name,
        )
    raise TypeError(
        f"Unsupported extraction model for schema export: {type(extraction)!r}"
    )


def schema_payload_to_json(payload, *, indent=2):
    """Return deterministic JSON text for one schema payload."""

    return json.dumps(payload, indent=indent, sort_keys=True)


__all__ = [
    "PRODUCER",
    "SCHEMA_VERSION",
    "schema_payload_to_json",
    "serialize_extracted_structure",
    "serialize_graph_structure",
    "serialize_linear_structure",
    "serialize_matrix_structure",
    "serialize_table_structure",
    "serialize_tree_structure",
]
