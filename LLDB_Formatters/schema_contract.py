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
}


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


__all__ = [
    "COMMON_SCHEMA_CAPABILITIES",
    "PRODUCER",
    "SCHEMA_VERSION",
    "STRUCTURE_SCHEMA_CAPABILITIES",
    "SUPPORTED_SCHEMA_VERSIONS",
    "SchemaIdentity",
    "address_string",
    "is_supported_schema_version",
    "schema_capabilities",
    "schema_identity_payload",
    "schema_node_id",
    "schema_node_identity_payload",
]
