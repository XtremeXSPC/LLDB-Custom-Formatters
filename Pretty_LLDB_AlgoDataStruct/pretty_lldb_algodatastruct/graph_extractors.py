# ============================================================================ #
"""
Custom graph extractors for AlgoDataStruct graph layouts.

AlgoDataStruct graphs store adjacency by vertex index rather than by node
pointer. These extractors translate that representation into Pretty LLDB's
normalized graph model so summaries, DOT export, and web visualization can
reuse the core graph presentation layer.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from dataclasses import dataclass
from typing import Optional, Tuple

from LLDB_Formatters.plugin_api import (
    ExtractedGraphStructure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    dereference_pointer_like,
    get_child_member_by_names,
    get_raw_pointer,
    get_value_summary,
    register_structure_extractor,
)

GRAPH_ADJACENCY_LIST_TOKEN = "GraphAdjacencyList"
GRAPH_ADJACENCY_MATRIX_TOKEN = "GraphAdjacencyMatrix"
DEFAULT_GRAPH_NODE_LIMIT = 256
DEFAULT_MATRIX_CELL_LIMIT = 65536


@dataclass(frozen=True)
class DynamicArraySnapshot:
    """Materialized view of an ADS DynamicArray-like value."""

    values: Tuple[object, ...]
    declared_size: Optional[int] = None
    truncated: bool = False


@dataclass(frozen=True)
class VertexRecord:
    """One graph vertex plus the synthetic address used in normalized output."""

    index: int
    address: int
    value: object


def _safe_type_name(value):
    """Return an LLDB type name or an empty string when unavailable."""

    try:
        return value.GetTypeName() or ""
    except Exception:
        return ""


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


def _safe_bool(value, default=False):
    """Read a boolean from a scalar LLDB value."""

    if not _safe_is_valid(value):
        return default
    try:
        return bool(value.GetValueAsUnsigned())
    except Exception:
        pass
    try:
        text = str(value.GetValue()).strip().lower()
    except Exception:
        return default
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    return default


def _safe_object_address(value, fallback):
    """Return a stable object address for extracted graph rendering."""

    if _safe_is_valid(value):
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


def _visible_children(value, max_items=None):
    """Yield valid children from values that expose indexed child access."""

    child_count = _safe_child_count(value)
    if max_items is not None:
        child_count = min(child_count, max_items)
    for index in range(child_count):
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


def _materialize_addressed_elements(container, data_pointer, size, max_items=None):
    """Yield DynamicArray elements by walking the resolved contiguous storage."""

    base_address = get_raw_pointer(data_pointer)
    if not base_address:
        return ()

    first_value = dereference_pointer_like(data_pointer)
    element_type = _pointer_element_type(data_pointer, first_value)
    if element_type is None:
        return ()

    try:
        element_size = element_type.GetByteSize()
    except Exception:
        element_size = 0
    if element_size <= 0:
        return ()

    element_count = min(size, max_items) if max_items is not None else size
    values = []
    for index in range(element_count):
        try:
            value = container.CreateValueFromAddress(
                f"[{index}]",
                base_address + (index * element_size),
                element_type,
            )
        except Exception:
            value = None
        if _safe_is_valid(value):
            values.append(value)
    return tuple(values)


def _dynamic_array_snapshot(value, *, max_items=None):
    """Return values stored by an ADS DynamicArray or a visible mock container."""

    size_member = get_child_member_by_names(value, ("size_", "size"))
    declared_size = _safe_unsigned(size_member, default=None) if size_member else None
    child_limit = max_items if max_items is not None else declared_size

    data_member = get_child_member_by_names(value, ("data_", "data"))
    if data_member and declared_size is not None:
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
                truncated=max_items is not None and declared_size > max_items,
            )

    visible_declared_size = declared_size
    if visible_declared_size is None:
        visible_declared_size = _safe_child_count(value)
    visible_values = tuple(_visible_children(value, max_items=child_limit))
    visible_size = visible_declared_size if visible_declared_size is not None else len(visible_values)
    return DynamicArraySnapshot(
        values=visible_values,
        declared_size=visible_size,
        truncated=max_items is not None and visible_size > max_items,
    )


def _vertex_records(vertices_value, max_items):
    """Return ADS vertices with deterministic normalized addresses."""

    snapshot = _dynamic_array_snapshot(vertices_value, max_items=max_items)
    records = []
    for index, vertex in enumerate(snapshot.values):
        records.append(
            VertexRecord(
                index=index,
                address=_safe_object_address(vertex, fallback=0xA000 + index),
                value=vertex,
            )
        )
    return tuple(records), snapshot


def _vertex_data(vertex):
    """Return the user payload stored by an ADS graph vertex."""

    return get_child_member_by_names(vertex, ("data", "data_", "value", "value_"))


def _edge_destination(edge):
    """Return the destination vertex index encoded by an ADS edge value."""

    destination = get_child_member_by_names(
        edge,
        ("destination", "destination_", "to", "target", "vertex"),
    )
    return _safe_unsigned(destination, default=None) if destination else None


def _matrix_cell_has_edge(cell):
    """Return whether an ADS matrix cell stores an engaged optional edge weight."""

    if not _safe_is_valid(cell):
        return False
    type_name = _safe_type_name(cell).lower()
    if "optional<" in type_name:
        return get_value_summary(cell) != "nullopt"
    return _safe_bool(cell, default=False) or get_value_summary(cell) not in {"", "0", "false"}


def _graph_common_fields(graph_value):
    """Read fields shared by ADS graph containers."""

    vertices = get_child_member_by_names(graph_value, ("vertices_", "vertices"))
    num_edges = get_child_member_by_names(graph_value, ("num_edges_", "edge_count_", "num_edges"))
    is_directed = get_child_member_by_names(graph_value, ("is_directed_", "directed_"))
    return vertices, num_edges, is_directed


def _record_edge(
    nodes_by_address,
    edges,
    edge_keys,
    source_record,
    destination_index,
    vertex_addresses,
    diagnostics,
):
    """Add one edge when the referenced destination vertex exists."""

    if destination_index is None or destination_index >= len(vertex_addresses):
        diagnostics.warn(
            "invalid_vertex_index",
            f"Skipped edge from vertex {source_record.index} to invalid vertex index {destination_index}.",
        )
        return False

    target_address = vertex_addresses[destination_index]
    source_recorded = nodes_by_address[source_record.address]
    source_recorded.neighbors.append(target_address)

    edge_key = (source_record.address, target_address)
    if edge_key in edge_keys:
        return True
    edge_keys.add(edge_key)
    edges.append(GraphEdge(source=source_record.address, target=target_address))
    return True


def _finalize_graph_extraction(extraction, records, reported_edges, is_directed, actual_arcs):
    """Fill counts and diagnostics shared by both graph extractors."""

    extraction.num_nodes = len(records)
    extraction.num_edges = reported_edges if reported_edges is not None else len(extraction.edges)
    extraction.is_empty = len(records) == 0

    if reported_edges is not None:
        expected_arcs = reported_edges if is_directed else reported_edges * 2
        if actual_arcs != expected_arcs:
            extraction.diagnostics.warn(
                "edge_count_mismatch",
                f"Observed {actual_arcs} adjacency entries but graph reports {reported_edges} edges.",
            )
    return extraction


def _extract_adjacency_list(graph_value, max_items=None):
    """Extract a normalized graph from `ads::graphs::GraphAdjacencyList`."""

    diagnostics = ExtractionDiagnostics("graph")
    vertices_value, num_edges_member, is_directed_member = _graph_common_fields(graph_value)
    extraction = ExtractedGraphStructure(
        diagnostics=diagnostics,
        nodes_field="vertices_",
        edge_count_field="num_edges_",
        value_field="data",
        neighbors_field="adjacency",
    )
    diagnostics.note("algodatastruct_graph", "Extracted GraphAdjacencyList by vertex index.")

    if not vertices_value:
        extraction.error_message = "Unsupported AlgoDataStruct graph layout: missing vertices_."
        diagnostics.warn("missing_vertices", "Could not resolve the ADS graph vertices_ field.")
        return extraction

    limit = max_items if max_items is not None else DEFAULT_GRAPH_NODE_LIMIT
    records, vertex_snapshot = _vertex_records(vertices_value, limit)
    if vertex_snapshot.truncated:
        extraction.truncated = True
        diagnostics.warn("truncated", f"Stopped graph extraction after {limit} vertices.")

    for record in records:
        extraction.nodes.append(
            GraphNode(
                address=record.address,
                value=get_value_summary(_vertex_data(record.value)),
            )
        )

    nodes_by_address = {node.address: node for node in extraction.nodes}
    vertex_addresses = tuple(record.address for record in records)
    edge_keys = set()
    actual_arcs = 0
    for record in records:
        adjacency = get_child_member_by_names(record.value, ("adjacency", "adjacency_"))
        if not adjacency:
            continue
        adjacency_snapshot = _dynamic_array_snapshot(adjacency)
        for edge in adjacency_snapshot.values:
            if _record_edge(
                nodes_by_address,
                extraction.edges,
                edge_keys,
                record,
                _edge_destination(edge),
                vertex_addresses,
                diagnostics,
            ):
                actual_arcs += 1

    return _finalize_graph_extraction(
        extraction,
        records,
        _safe_unsigned(num_edges_member, default=None) if num_edges_member else None,
        _safe_bool(is_directed_member, default=False) if is_directed_member else False,
        actual_arcs,
    )


def _extract_adjacency_matrix(graph_value, max_items=None):
    """Extract a normalized graph from `ads::graphs::GraphAdjacencyMatrix`."""

    diagnostics = ExtractionDiagnostics("graph")
    vertices_value, num_edges_member, is_directed_member = _graph_common_fields(graph_value)
    matrix_value = get_child_member_by_names(graph_value, ("matrix_", "matrix"))
    extraction = ExtractedGraphStructure(
        diagnostics=diagnostics,
        nodes_field="vertices_",
        edge_count_field="num_edges_",
        value_field="data",
        neighbors_field="matrix_",
    )
    diagnostics.note("algodatastruct_graph", "Extracted GraphAdjacencyMatrix by matrix cells.")

    if not vertices_value or not matrix_value:
        extraction.error_message = "Unsupported AlgoDataStruct graph layout: missing vertices_ or matrix_."
        diagnostics.warn(
            "missing_matrix_storage",
            "Could not resolve the ADS graph vertices_ or matrix_ fields.",
        )
        return extraction

    limit = max_items if max_items is not None else DEFAULT_GRAPH_NODE_LIMIT
    records, vertex_snapshot = _vertex_records(vertices_value, limit)
    if vertex_snapshot.truncated:
        extraction.truncated = True
        diagnostics.warn("truncated", f"Stopped graph extraction after {limit} vertices.")

    for record in records:
        extraction.nodes.append(
            GraphNode(
                address=record.address,
                value=get_value_summary(_vertex_data(record.value)),
            )
        )

    nodes_by_address = {node.address: node for node in extraction.nodes}
    vertex_addresses = tuple(record.address for record in records)
    matrix_snapshot = _dynamic_array_snapshot(matrix_value, max_items=len(records))
    edge_keys = set()
    actual_arcs = 0
    visited_cells = 0
    for row_index, row in enumerate(matrix_snapshot.values):
        if row_index >= len(records):
            break
        row_snapshot = _dynamic_array_snapshot(row, max_items=len(records))
        for column_index, cell in enumerate(row_snapshot.values):
            visited_cells += 1
            if visited_cells > DEFAULT_MATRIX_CELL_LIMIT:
                extraction.truncated = True
                diagnostics.warn(
                    "matrix_cell_limit",
                    f"Stopped matrix scan after {DEFAULT_MATRIX_CELL_LIMIT} cells.",
                )
                break
            if _matrix_cell_has_edge(cell):
                if _record_edge(
                    nodes_by_address,
                    extraction.edges,
                    edge_keys,
                    records[row_index],
                    column_index,
                    vertex_addresses,
                    diagnostics,
                ):
                    actual_arcs += 1
        if extraction.truncated and visited_cells > DEFAULT_MATRIX_CELL_LIMIT:
            break

    return _finalize_graph_extraction(
        extraction,
        records,
        _safe_unsigned(num_edges_member, default=None) if num_edges_member else None,
        _safe_bool(is_directed_member, default=False) if is_directed_member else False,
        actual_arcs,
    )


def _detect_adjacency_list(value):
    """Return whether `value` is an ADS adjacency-list graph."""

    return GRAPH_ADJACENCY_LIST_TOKEN in _safe_type_name(value)


def _detect_adjacency_matrix(value):
    """Return whether `value` is an ADS adjacency-matrix graph."""

    return GRAPH_ADJACENCY_MATRIX_TOKEN in _safe_type_name(value)


def register_graph_extractors(plugin):
    """Register AlgoDataStruct graph custom extractors."""

    return (
        register_structure_extractor(
            "algodatastruct_adjacency_list_graph",
            priority=120,
            detector=_detect_adjacency_list,
            extractor=_extract_adjacency_list,
            source_plugin=plugin,
        ),
        register_structure_extractor(
            "algodatastruct_adjacency_matrix_graph",
            priority=120,
            detector=_detect_adjacency_matrix,
            extractor=_extract_adjacency_matrix,
            source_plugin=plugin,
        ),
    )
