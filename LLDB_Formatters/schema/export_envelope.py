# ============================================================================ #
"""
Shared schema export envelope helpers.

This module owns diagnostics serialization, common schema metadata, and plugin
provenance promotion. Structure-specific serializers live in ``schema.export``.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from typing import Optional

from ..core.extraction_models import ExtractionDiagnostics
from .contract import (
    PRODUCER,
    SCHEMA_VERSION,
    schema_capabilities,
    schema_identity_payload,
)


def diagnostics_payload(diagnostics: Optional[ExtractionDiagnostics]):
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


def base_payload(structure_kind, extraction, *, type_name=None, variable_name=None):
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
        "diagnostics": diagnostics_payload(getattr(extraction, "diagnostics", None)),
        "metadata": {},
        "views": [],
    }


def annotate_plugin(payload):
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


__all__ = ["annotate_plugin", "base_payload", "diagnostics_payload"]
