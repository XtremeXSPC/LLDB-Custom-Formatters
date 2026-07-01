# ============================================================================ #
"""
Diagnostic reporting helpers for Pretty LLDB.

This module turns extraction diagnostics into user-facing reports and exposes
the `formatter_explain` command used to inspect how the formatter recognized a
value during a real LLDB session.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from .helpers import resolve_command_variable
from ..core.extraction import detect_structure_kind
from ..core.extraction_models import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
)
from ..schema.snapshot import (
    SchemaSnapshotError,
    build_schema_payload_from_extraction,
    safe_type_name,
)
from ..core.structure_models import extract_structure_model, model_kind_for_extraction


def _append_resolution_lines(lines, extraction):
    """Append the resolved field-role mappings recorded during extraction."""

    lines.append("Resolved fields:")
    for resolution in extraction.diagnostics.field_resolutions:
        matched = resolution.matched if resolution.matched else "<unresolved>"
        lines.append(f"  - {resolution.role} -> {matched}")


def _append_warning_lines(lines, extraction):
    """Append extraction warnings, or an explicit `none` marker when absent."""

    if not extraction.diagnostics.warnings:
        lines.append("Warnings:")
        lines.append("  - none")
        return

    lines.append("Warnings:")
    for warning in extraction.diagnostics.warnings:
        lines.append(f"  - {warning.code}: {warning.message}")


def _append_note_lines(lines, extraction):
    """Append informational diagnostics such as plugin-origin decisions."""

    notes = getattr(extraction.diagnostics, "notes", ())
    if not notes:
        return

    lines.append("Notes:")
    for note in notes:
        lines.append(f"  - {note.code}: {note.message}")


def _append_schema_snapshot_lines(
    lines,
    var_name,
    valobj,
    structure_kind,
    model_kind,
    extraction,
):
    """Append schema snapshot availability and provenance diagnostics."""

    lines.append("Schema snapshot:")
    try:
        payload = build_schema_payload_from_extraction(
            extraction,
            valobj=valobj,
            structure_kind=structure_kind,
            variable_name=var_name,
            expected_kind=model_kind,
        )
    except SchemaSnapshotError as error:
        error_payload = error.as_payload()
        lines.append("  - status: unavailable")
        lines.append(f"  - error: {error_payload['code']}")
        lines.append(f"  - message: {error_payload['message']}")
        return

    lines.append("  - status: available")
    lines.append(f"  - schema_version: {payload['schema_version']}")
    lines.append(f"  - model_kind: {payload['structure_kind']}")
    if payload.get("plugin"):
        lines.append(f"  - plugin: {payload['plugin']}")
    if payload.get("views"):
        lines.append(f"  - views: {', '.join(payload['views'])}")


def format_extraction_report(
    var_name: str,
    valobj,
    structure_kind: str,
    extraction,
    *,
    model_kind=None,
) -> str:
    """Build a human-readable explanation report for one extracted structure."""

    resolved_model_kind = model_kind or model_kind_for_extraction(extraction)
    lines = [
        f"Formatter explanation for '{var_name}'",
        f"Type: {safe_type_name(valobj) or 'unknown'}",
        f"Detected kind: {structure_kind}",
        f"Model kind: {resolved_model_kind or 'unknown'}",
    ]

    if isinstance(extraction, ExtractedLinearStructure):
        lines.extend(
            [
                f"Empty: {'yes' if extraction.is_empty else 'no'}",
                f"Reported size: {extraction.size if extraction.size is not None else 'N/A'}",
                f"Extracted nodes: {len(extraction.nodes)}",
                f"Doubly linked: {'yes' if extraction.is_doubly_linked else 'no'}",
                f"Cycle detected: {'yes' if extraction.cycle_detected else 'no'}",
                f"Truncated: {'yes' if extraction.truncated else 'no'}",
            ]
        )
    elif isinstance(extraction, ExtractedTreeStructure):
        lines.extend(
            [
                f"Empty: {'yes' if extraction.is_empty else 'no'}",
                f"Reported size: {extraction.size if extraction.size is not None else 'N/A'}",
                f"Root address: {f'0x{extraction.root_address:x}' if extraction.root_address else 'N/A'}",
                f"Extracted nodes: {len(extraction.nodes)}",
                f"Extracted edges: {len(extraction.edges)}",
                f"Child mode: {extraction.child_mode if extraction.child_mode else 'unknown'}",
                f"Truncated: {'yes' if extraction.truncated else 'no'}",
            ]
        )
    elif isinstance(extraction, ExtractedGraphStructure):
        lines.extend(
            [
                f"Empty: {'yes' if extraction.is_empty else 'no'}",
                f"Reported node count: {extraction.num_nodes if extraction.num_nodes is not None else 'N/A'}",
                f"Reported edge count: {extraction.num_edges if extraction.num_edges is not None else 'N/A'}",
                f"Extracted nodes: {len(extraction.nodes)}",
                f"Extracted edges: {len(extraction.edges)}",
                f"Truncated: {'yes' if extraction.truncated else 'no'}",
            ]
        )
    elif isinstance(extraction, ExtractedTableStructure):
        bucket_count = (
            extraction.bucket_count
            if extraction.bucket_count is not None
            else len(extraction.buckets)
        )
        deleted_count = (
            extraction.deleted_count
            if extraction.deleted_count is not None
            else "N/A"
        )
        lines.extend(
            [
                f"Empty: {'yes' if extraction.is_empty else 'no'}",
                f"Reported size: {extraction.size if extraction.size is not None else 'N/A'}",
                f"Capacity: {extraction.capacity if extraction.capacity is not None else 'N/A'}",
                f"Bucket count: {bucket_count}",
                f"Extracted entries: {len(extraction.entries)}",
                f"Deleted entries: {deleted_count}",
                f"Bucket mode: {extraction.bucket_mode if extraction.bucket_mode else 'unknown'}",
                f"Truncated: {'yes' if extraction.truncated else 'no'}",
            ]
        )
    elif isinstance(extraction, ExtractedMatrixStructure):
        non_zero_count = (
            extraction.non_zero_count
            if extraction.non_zero_count is not None
            else "N/A"
        )
        stored_cells = (
            extraction.stored_count
            if extraction.stored_count is not None
            else len(extraction.cells)
        )
        lines.extend(
            [
                f"Empty: {'yes' if extraction.is_empty else 'no'}",
                f"Shape: {extraction.row_count}x{extraction.column_count}",
                f"Non-zero count: {non_zero_count}",
                f"Stored cells: {stored_cells}",
                f"Storage mode: {extraction.storage_mode if extraction.storage_mode else 'unknown'}",
                f"Truncated: {'yes' if extraction.truncated else 'no'}",
            ]
        )

    if extraction.error_message:
        lines.append(f"Error: {extraction.error_message}")

    _append_resolution_lines(lines, extraction)
    _append_warning_lines(lines, extraction)
    _append_note_lines(lines, extraction)
    if resolved_model_kind:
        _append_schema_snapshot_lines(
            lines,
            var_name,
            valobj,
            structure_kind,
            resolved_model_kind,
            extraction,
        )
    return "\n".join(lines)


def formatter_explain_command(debugger, command, result, internal_dict):
    """Implement the `formatter_explain` LLDB command for supported structures."""

    _, var_name, valobj = resolve_command_variable(
        debugger,
        command,
        result,
        "formatter_explain",
    )
    if not valobj:
        return

    structure_kind = detect_structure_kind(valobj)
    if not structure_kind:
        result.SetError(
            f"Could not infer a supported structure kind for '{var_name}'. Supported kinds: linear, tree, graph, table, matrix."
        )
        return

    model = extract_structure_model(valobj, structure_kind=structure_kind)
    extraction = model.extraction
    if extraction is None:
        result.SetError(
            f"Could not run extractor for detected structure kind '{structure_kind}'."
        )
        return
    result.AppendMessage(
        format_extraction_report(
            var_name,
            valobj,
            structure_kind,
            extraction,
            model_kind=model.model_kind,
        )
    )
