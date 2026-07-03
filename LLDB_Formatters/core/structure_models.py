# ============================================================================ #
"""
Shared dispatch helpers for normalized Pretty LLDB structure models.

This module keeps extraction-model identification, expected-family validation,
and summary dispatch in one place so commands, plugins, diagnostics, and future
editor integrations do not need to duplicate `isinstance` ladders.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias

from .extraction import extract_supported_structure
from .extraction_models import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
)
from .summary_contract import append_incomplete_marker, unsupported_layout_summary

SupportedExtraction: TypeAlias = (
    ExtractedLinearStructure
    | ExtractedTreeStructure
    | ExtractedGraphStructure
    | ExtractedTableStructure
    | ExtractedMatrixStructure
)
ExtractionType: TypeAlias = type[SupportedExtraction]

_MODEL_KIND_BY_TYPE: tuple[tuple[ExtractionType, str], ...] = (
    (ExtractedLinearStructure, "linear"),
    (ExtractedTreeStructure, "tree"),
    (ExtractedGraphStructure, "graph"),
    (ExtractedTableStructure, "table"),
    (ExtractedMatrixStructure, "matrix"),
)


@dataclass(frozen=True)
class StructureModel:
    """Represent one detected normalized structure model."""

    detected_kind: str | None
    model_kind: str | None
    extraction: SupportedExtraction | None

    @property
    def is_supported(self) -> bool:
        """Return whether extraction produced a known normalized model."""

        return self.extraction is not None and self.model_kind is not None

    @property
    def unsupported_kind(self) -> str:
        """Return the best user-facing kind name for unsupported-layout errors."""

        return self.model_kind or self.detected_kind or "structure"


def model_kind_for_extraction(extraction) -> str | None:
    """Return the normalized model family for one extraction object."""

    for model_type, model_kind in _MODEL_KIND_BY_TYPE:
        if isinstance(extraction, model_type):
            return model_kind
    return None


def matches_expected_model(extraction, expected_type: ExtractionType | None) -> bool:
    """Return whether extraction satisfies an optional expected model family."""

    if extraction is None:
        return False
    if expected_type is None:
        return model_kind_for_extraction(extraction) is not None
    return isinstance(extraction, expected_type)


def extract_structure_model(
    valobj,
    *,
    max_items: int | None = None,
    structure_kind: str | None = None,
    expected_type: ExtractionType | None = None,
) -> StructureModel:
    """Extract one supported structure and wrap it in the shared model contract."""

    detected_kind, extraction = extract_supported_structure(
        valobj,
        max_items=max_items,
        structure_kind=structure_kind,
    )
    model_kind = model_kind_for_extraction(extraction)
    if not matches_expected_model(extraction, expected_type):
        extraction = None
        model_kind = None
    return StructureModel(
        detected_kind=detected_kind,
        model_kind=model_kind,
        extraction=extraction,
    )


def format_summary_from_model(model: StructureModel) -> str:
    """Dispatch one normalized extraction model through the core summary policy."""

    if not model.is_supported:
        return unsupported_layout_summary(model.unsupported_kind)

    if isinstance(model.extraction, ExtractedLinearStructure):
        from ..formatters.linear import format_linear_summary_from_extraction

        return format_linear_summary_from_extraction(model.extraction)
    if isinstance(model.extraction, ExtractedTreeStructure):
        from ..formatters.tree import format_tree_summary_from_extraction

        return format_tree_summary_from_extraction(model.extraction)
    if isinstance(model.extraction, ExtractedGraphStructure):
        from ..formatters.graph import format_graph_container_summary_from_extraction

        return format_graph_container_summary_from_extraction(model.extraction)
    if isinstance(model.extraction, ExtractedTableStructure):
        return format_table_summary_from_extraction(model.extraction)
    if isinstance(model.extraction, ExtractedMatrixStructure):
        return format_matrix_summary_from_extraction(model.extraction)

    return unsupported_layout_summary(model.unsupported_kind)


def format_table_summary_from_extraction(extraction: ExtractedTableStructure) -> str:
    """Format a compact summary for normalized table-like structures."""

    if extraction.error_message:
        return f"Table [unsupported layout: {extraction.error_message}]"

    size = extraction.size
    if size is None:
        size = extraction.occupied_count
    if size is None:
        size = len(extraction.entries)

    capacity = extraction.capacity
    if capacity is None:
        capacity = extraction.bucket_count
    if capacity is None:
        capacity = len(extraction.buckets)

    parts = [f"Table | size = {size}"]
    if capacity is not None:
        parts.append(f"capacity = {capacity}")
    if extraction.deleted_count:
        parts.append(f"deleted = {extraction.deleted_count}")
    if extraction.bucket_mode:
        parts.append(f"mode = {extraction.bucket_mode}")
    return append_incomplete_marker(" | ".join(parts), extraction)


def format_matrix_summary_from_extraction(extraction: ExtractedMatrixStructure) -> str:
    """Format a compact summary for normalized matrix structures."""

    if extraction.error_message:
        return f"Matrix [unsupported layout: {extraction.error_message}]"

    rows = extraction.row_count
    columns = extraction.column_count
    stored = extraction.stored_count
    if stored is None:
        stored = extraction.non_zero_count
    if stored is None:
        stored = len(extraction.cells)

    parts = [f"Matrix | shape = {rows}x{columns}", f"stored = {stored}"]
    if extraction.storage_mode:
        parts.append(f"mode = {extraction.storage_mode}")
    return append_incomplete_marker(" | ".join(parts), extraction)


__all__ = [
    "ExtractionType",
    "StructureModel",
    "SupportedExtraction",
    "extract_structure_model",
    "format_matrix_summary_from_extraction",
    "format_table_summary_from_extraction",
    "format_summary_from_model",
    "matches_expected_model",
    "model_kind_for_extraction",
]
