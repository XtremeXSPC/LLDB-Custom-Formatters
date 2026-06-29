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

from .extraction import (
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
from .renderers import (
    build_graph_renderer_payload,
    build_list_renderer_payload,
    build_tree_renderer_payload,
)
from .schema_contract import SchemaValidationError, validate_schema_payload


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
            )
        )

    return ExtractedLinearStructure(
        diagnostics=ExtractionDiagnostics("linear"),
        size=metadata.get("size"),
        head_field=metadata.get("head_field"),
        size_field=metadata.get("size_field"),
        next_field=metadata.get("next_field"),
        value_field=metadata.get("value_field"),
        is_empty=bool(metadata.get("is_empty", False)),
        is_doubly_linked=bool(metadata.get("is_doubly_linked", False)),
        cycle_detected=bool(limits.get("cycle_detected", False)),
        truncated=bool(limits.get("truncated", False)),
        error_message=metadata.get("error_message"),
        nodes=nodes,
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


def build_list_renderer_payload_from_schema(payload):
    """Adapt a linear schema payload into the list visualizer payload."""

    return build_list_renderer_payload(_linear_structure_from_schema(payload))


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


__all__ = [
    "SchemaRendererError",
    "build_graph_renderer_payload_from_schema",
    "build_list_renderer_payload_from_schema",
    "build_tree_renderer_payload_from_schema",
]
