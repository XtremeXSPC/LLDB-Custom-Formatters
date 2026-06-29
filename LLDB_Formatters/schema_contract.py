# ============================================================================ #
"""
Shared schema contract helpers for Pretty LLDB JSON payloads.

The exporter, LLDB commands, renderers, and future editor integrations should
agree on schema identity, capabilities, and version support through this module
instead of duplicating ad hoc payload rules.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from dataclasses import dataclass
from collections.abc import Iterable as IterableABC
from collections.abc import Mapping
from typing import Optional

SCHEMA_VERSION = "0.1.0"
PRODUCER = "Pretty_LLDB"
SUPPORTED_SCHEMA_VERSIONS = (SCHEMA_VERSION,)

COMMON_SCHEMA_CAPABILITIES = (
    "json-schema",
    "diagnostics",
    "node-identities",
    "snapshot-diff",
)

STRUCTURE_SCHEMA_CAPABILITIES = {
    "linear": ("sequence", "linked-list"),
    "tree": ("tree", "traversal"),
    "graph": ("graph", "directed-edges"),
    "table": ("table", "hash-table", "buckets"),
    "matrix": ("matrix", "coordinate-cells"),
}
SUPPORTED_STRUCTURE_KINDS = tuple(STRUCTURE_SCHEMA_CAPABILITIES)


class SchemaValidationError(ValueError):
    """Raised when a schema payload violates the shared contract."""


@dataclass(frozen=True)
class SchemaIdentity:
    """Describe the debugger value represented by one schema snapshot."""

    structure_kind: str
    type_name: Optional[str] = None
    display_name: Optional[str] = None

    def as_payload(self):
        """Return this identity as a JSON-compatible mapping."""

        return {
            "structure_kind": self.structure_kind,
            "type_name": self.type_name,
            "display_name": self.display_name,
        }


def is_supported_schema_version(version):
    """Return whether `version` is understood by this core package."""

    return version in SUPPORTED_SCHEMA_VERSIONS


def _require_mapping(value, description):
    """Return `value` as a mapping or raise a schema contract error."""

    if isinstance(value, Mapping):
        return value
    raise SchemaValidationError(f"Expected {description} to be a mapping.")


def _require_sequence(value, description):
    """Return `value` as a list-like sequence or raise a schema contract error."""

    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, IterableABC):
        raise SchemaValidationError(f"Expected {description} to be a sequence.")
    return list(value)


def _require_field(payload, field_name):
    """Return a required field from `payload` or raise a contract error."""

    if field_name not in payload:
        raise SchemaValidationError(f"Missing required schema field {field_name!r}.")
    return payload[field_name]


def address_string(address):
    """Return a stable display address for schema payloads."""

    if not address:
        return None
    return f"0x{address:x}"


def schema_capabilities(structure_kind):
    """Return extension-facing capabilities for one normalized structure family."""

    return list(
        COMMON_SCHEMA_CAPABILITIES
        + STRUCTURE_SCHEMA_CAPABILITIES.get(structure_kind, ())
    )


def schema_identity_payload(structure_kind, *, type_name=None, display_name=None):
    """Return the top-level schema identity payload for one debugger value."""

    return SchemaIdentity(
        structure_kind=structure_kind,
        type_name=type_name,
        display_name=display_name,
    ).as_payload()


def schema_node_id(structure_kind, address, fallback_index=None):
    """Return a snapshot node identifier from an address or index fallback."""

    address_text = address_string(address)
    if address_text:
        return f"{structure_kind}:{address_text}"
    if fallback_index is not None:
        return f"{structure_kind}:index:{fallback_index}"
    return None


def schema_node_identity_payload(structure_kind, address, fallback_index=None):
    """Return node identity plus its stability class for diff consumers."""

    address_text = address_string(address)
    if address_text:
        return {
            "id": f"{structure_kind}:{address_text}",
            "id_stability": "address",
        }
    if fallback_index is not None:
        return {
            "id": f"{structure_kind}:index:{fallback_index}",
            "id_stability": "index",
        }
    return {
        "id": None,
        "id_stability": "none",
    }


def validate_schema_payload(
    payload,
    *,
    expected_kind=None,
    required_capabilities=(),
):
    """
    Validate a schema payload at the public contract boundary.

    The function returns `payload` unchanged when validation succeeds so callers
    can use it inline before adapting or rendering the payload.
    """

    payload = _require_mapping(payload, "schema payload")

    version = _require_field(payload, "schema_version")
    if not is_supported_schema_version(version):
        raise SchemaValidationError(
            f"Unsupported schema version {version!r}; supported versions: {SUPPORTED_SCHEMA_VERSIONS!r}."
        )

    producer = _require_field(payload, "producer")
    if producer != PRODUCER:
        raise SchemaValidationError(
            f"Unsupported schema producer {producer!r}; expected {PRODUCER!r}."
        )

    structure_kind = _require_field(payload, "structure_kind")
    if structure_kind not in SUPPORTED_STRUCTURE_KINDS:
        raise SchemaValidationError(f"Unsupported schema structure kind {structure_kind!r}.")
    if expected_kind is not None and structure_kind != expected_kind:
        raise SchemaValidationError(
            f"Expected {expected_kind!r} schema payload, got {structure_kind!r}."
        )

    identity = _require_mapping(_require_field(payload, "identity"), "schema identity")
    identity_kind = identity.get("structure_kind")
    if identity_kind != structure_kind:
        raise SchemaValidationError(
            f"Schema identity kind {identity_kind!r} does not match payload kind {structure_kind!r}."
        )

    capabilities = _require_sequence(
        _require_field(payload, "capabilities"),
        "schema capabilities",
    )
    missing_capabilities = [
        capability
        for capability in ("json-schema", *required_capabilities)
        if capability not in capabilities
    ]
    if missing_capabilities:
        raise SchemaValidationError(
            f"Schema payload is missing required capabilities: {', '.join(missing_capabilities)}."
        )

    _require_mapping(_require_field(payload, "limits"), "schema limits")
    _require_mapping(_require_field(payload, "diagnostics"), "schema diagnostics")
    _require_mapping(_require_field(payload, "metadata"), "schema metadata")
    _require_sequence(_require_field(payload, "views"), "schema views")
    return payload


__all__ = [
    "COMMON_SCHEMA_CAPABILITIES",
    "PRODUCER",
    "SCHEMA_VERSION",
    "STRUCTURE_SCHEMA_CAPABILITIES",
    "SUPPORTED_STRUCTURE_KINDS",
    "SUPPORTED_SCHEMA_VERSIONS",
    "SchemaIdentity",
    "SchemaValidationError",
    "address_string",
    "is_supported_schema_version",
    "schema_capabilities",
    "schema_identity_payload",
    "schema_node_id",
    "schema_node_identity_payload",
    "validate_schema_payload",
]
