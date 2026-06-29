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

from .extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
)
from .schema_contract import (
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
        "value_field": extraction.value_field,
        "is_empty": extraction.is_empty,
        "is_doubly_linked": extraction.is_doubly_linked,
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
        }
        for index, node in enumerate(extraction.nodes)
    ]
    payload["relationships"] = [
        {
            "from": address_string(node.address),
            "from_id": schema_node_id("linear", node.address, index),
            "to": address_string(node.next_address),
            "to_id": schema_node_id("linear", node.next_address),
            "kind": "next",
        }
        for index, node in enumerate(extraction.nodes)
        if node.next_address
    ]
    return _annotate_plugin(payload)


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
            "neighbor_ids": [schema_node_id("graph", neighbor) for neighbor in node.neighbors],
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


def serialize_extracted_structure(extraction, *, structure_kind=None, type_name=None, variable_name=None):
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
    raise TypeError(f"Unsupported extraction model for schema export: {type(extraction)!r}")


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
    "serialize_tree_structure",
]
