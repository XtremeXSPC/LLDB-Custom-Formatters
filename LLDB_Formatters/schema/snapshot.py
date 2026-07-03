# ============================================================================ #
"""
Shared schema snapshot facade for debugger-facing Pretty LLDB clients.

This module centralizes the extraction, schema serialization, and contract
validation path used by LLDB commands, HTML visualizers, and future editor
bridges. Callers should cross this boundary before handing payloads to an
external consumer.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..core.structure_models import (
    ExtractionType,
    StructureModel,
    extract_structure_model,
    model_kind_for_extraction,
)
from .contract import SchemaValidationError, validate_schema_payload
from .export import serialize_extracted_structure


class SchemaSnapshotError(ValueError):
    """Base error for failures while building a schema snapshot."""

    code = "schema_snapshot_error"

    def __init__(self, message, *, structure_kind=None):
        """Initialize the error and retain the best known structure kind."""

        super().__init__(message)
        self.structure_kind = structure_kind or "structure"

    def as_payload(self):
        """Return this error as a JSON-compatible diagnostic payload."""

        return {
            "code": self.code,
            "message": str(self),
            "structure_kind": self.structure_kind,
        }


class UnsupportedSchemaModelError(SchemaSnapshotError):
    """Raised when a debugger value cannot be represented as schema JSON."""

    code = "unsupported_schema_model"


class SchemaSnapshotValidationError(SchemaSnapshotError):
    """Raised when a serialized payload violates the schema contract."""

    code = "schema_snapshot_validation_failed"


@dataclass(frozen=True)
class SchemaSnapshot:
    """Represent one validated schema payload and its extraction provenance."""

    detected_kind: str | None
    model_kind: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class SchemaSnapshotResult:
    """Represent a non-throwing schema snapshot bridge result."""

    snapshot: SchemaSnapshot | None = None
    error: SchemaSnapshotError | None = None

    def __post_init__(self):
        """Ensure a result carries either a snapshot or an error, but not both."""

        if (self.snapshot is None) == (self.error is None):
            raise ValueError("SchemaSnapshotResult requires exactly one snapshot or error.")

    @property
    def ok(self):
        """Return whether this result contains a successful snapshot."""

        return self.snapshot is not None

    @property
    def schema_payload(self):
        """Return the successful schema payload, or ``None`` on failure."""

        if self.snapshot is None:
            return None
        return self.snapshot.payload

    @property
    def error_payload(self):
        """Return the error diagnostic payload, or ``None`` on success."""

        if self.error is None:
            return None
        return self.error.as_payload()

    def require_snapshot(self):
        """Return the snapshot or raise its captured error."""

        if self.snapshot is not None:
            return self.snapshot
        error = self.error
        if error is None:
            raise ValueError("SchemaSnapshotResult is missing an error.")
        raise error

    def as_payload(self):
        """Return a stable JSON-compatible result envelope for editor bridges."""

        return {
            "ok": self.ok,
            "detected_kind": self.snapshot.detected_kind if self.snapshot else None,
            "model_kind": self.snapshot.model_kind if self.snapshot else None,
            "snapshot": self.schema_payload,
            "error": self.error_payload,
        }


def safe_type_name(valobj):
    """Return an LLDB value type name without propagating debugger failures."""

    try:
        return valobj.GetTypeName()
    except Exception:
        return None


def safe_display_name(valobj):
    """Return an LLDB value display name without propagating debugger failures."""

    try:
        return valobj.GetName()
    except Exception:
        return None


def _validation_error_kind(payload, fallback_kind):
    """Return the best structure kind to report for a failed payload validation."""

    if isinstance(payload, dict):
        return payload.get("structure_kind") or fallback_kind
    return fallback_kind


def build_schema_payload_from_extraction(
    extraction,
    *,
    valobj=None,
    structure_kind=None,
    type_name=None,
    variable_name=None,
    expected_kind=None,
    required_capabilities=(),
):
    """
    Serialize and validate one normalized extraction model.

    `valobj` is optional for pre-extracted callers such as visualizers. When it
    is provided, the helper derives missing type/name metadata defensively from
    LLDB without letting debugger API failures escape.
    """

    model_kind = model_kind_for_extraction(extraction)
    schema_kind = expected_kind or model_kind or structure_kind or "structure"
    if type_name is None and valobj is not None:
        type_name = safe_type_name(valobj)
    if variable_name is None and valobj is not None:
        variable_name = safe_display_name(valobj)

    try:
        payload = serialize_extracted_structure(
            extraction,
            structure_kind=structure_kind,
            type_name=type_name,
            variable_name=variable_name,
        )
    except TypeError as error:
        raise UnsupportedSchemaModelError(
            f"Unsupported extraction model for schema snapshot: {type(extraction)!r}",
            structure_kind=schema_kind,
        ) from error

    try:
        return validate_schema_payload(
            payload,
            expected_kind=expected_kind,
            required_capabilities=required_capabilities,
        )
    except SchemaValidationError as error:
        raise SchemaSnapshotValidationError(
            str(error),
            structure_kind=_validation_error_kind(payload, schema_kind),
        ) from error


def build_schema_snapshot(
    valobj,
    *,
    variable_name=None,
    max_items=None,
    structure_kind=None,
    expected_type: ExtractionType | None = None,
    expected_kind=None,
    required_capabilities=(),
):
    """Extract, serialize, and validate one debugger value as a schema snapshot."""

    model: StructureModel = extract_structure_model(
        valobj,
        max_items=max_items,
        structure_kind=structure_kind,
        expected_type=expected_type,
    )
    if not model.is_supported:
        raise UnsupportedSchemaModelError(
            f"Unsupported schema model for {model.unsupported_kind}.",
            structure_kind=model.unsupported_kind,
        )

    display_name = variable_name if variable_name is not None else safe_display_name(valobj)
    payload = build_schema_payload_from_extraction(
        model.extraction,
        valobj=valobj,
        structure_kind=model.detected_kind,
        type_name=safe_type_name(valobj),
        variable_name=display_name,
        expected_kind=expected_kind or model.model_kind,
        required_capabilities=required_capabilities,
    )
    return SchemaSnapshot(
        detected_kind=model.detected_kind,
        model_kind=model.model_kind,
        payload=payload,
    )


def build_schema_snapshot_result(valobj, **kwargs):
    """Return a non-throwing result for editor and command bridge callers."""

    try:
        snapshot = build_schema_snapshot(valobj, **kwargs)
    except SchemaSnapshotError as error:
        return SchemaSnapshotResult(error=error)
    return SchemaSnapshotResult(snapshot=snapshot)


def build_schema_payload(valobj, **kwargs):
    """Return only the validated payload for callers that do not need metadata."""

    return build_schema_snapshot(valobj, **kwargs).payload


__all__ = [
    "SchemaSnapshot",
    "SchemaSnapshotError",
    "SchemaSnapshotResult",
    "SchemaSnapshotValidationError",
    "UnsupportedSchemaModelError",
    "build_schema_payload",
    "build_schema_payload_from_extraction",
    "build_schema_snapshot",
    "build_schema_snapshot_result",
    "safe_display_name",
    "safe_type_name",
]
