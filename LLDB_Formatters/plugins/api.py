# ============================================================================ #
"""
Provisional plugin extension API for Pretty LLDB.

This module collects the public hooks third-party packages can use to extend
Pretty LLDB without mutating private module globals directly. The API is
provisional for the `0.5.x` development line and is expected to stabilize after
at least one real external plugin validates it.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import re
from dataclasses import dataclass
from typing import Optional

from ..core.extraction import register_structure_extractor
from ..core.extraction_models import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    LinearNode,
    MatrixCell,
    TableBucket,
    TableEntry,
    TreeEdge,
    TreeNode,
)
from ..core.helpers import debug_print, g_config, get_child_member_by_names
from ..core.pointers import dereference_pointer_like, get_raw_pointer
from ..core.value_rendering import get_value_summary
from .registry import (
    register_command_binding,
    register_summary_binding,
    register_synthetic_binding,
)
from ..schema.adapters import (
    AdapterDefinition,
    register_graph_container_adapter,
    register_graph_node_adapter,
    register_linear_container_adapter,
    register_linear_node_adapter,
    register_tree_container_adapter,
    register_tree_node_adapter,
)
from ..schema.contract import (
    PRODUCER,
    SCHEMA_VERSION,
    SUPPORTED_SCHEMA_VERSIONS,
    SUPPORTED_STRUCTURE_KINDS,
    SchemaValidationError,
    schema_capabilities,
    validate_schema_payload,
)
from ..schema.export import schema_payload_to_json
from ..schema.snapshot import (
    SchemaSnapshot,
    SchemaSnapshotError,
    SchemaSnapshotResult,
    SchemaSnapshotValidationError,
    UnsupportedSchemaModelError,
    build_schema_payload,
    build_schema_payload_from_extraction,
    build_schema_snapshot,
    build_schema_snapshot_result,
)
from ..schema.renderers import (
    SchemaRendererError,
    build_graph_renderer_payload_from_schema,
    build_list_renderer_payload_from_schema,
    build_matrix_renderer_payload_from_schema,
    build_table_renderer_payload_from_schema,
    build_tree_renderer_payload_from_schema,
)
from ..core.structure_models import (
    ExtractionType,
    StructureModel,
    SupportedExtraction,
    extract_structure_model,
    format_summary_from_model,
    matches_expected_model,
    model_kind_for_extraction,
)
from ..rendering.webview_session import (
    WebviewSession,
    codelldb_webview_available,
    get_webview_session,
)

CORE_VERSION = "0.5.0.dev0"


@dataclass(frozen=True)
class PluginMetadata:
    """Describe one plugin that has registered with the core package."""

    name: str
    version: str
    minimum_core_version: Optional[str] = None


PLUGIN_REGISTRY = {}


def _version_parts(version):
    """Convert a version string into numeric parts for a lightweight comparison."""

    return tuple(int(part) for part in re.findall(r"\d+", version))


def _core_version_satisfies(minimum_core_version):
    """Return whether the current core version satisfies a minimum version."""

    if not minimum_core_version:
        return True
    return _version_parts(CORE_VERSION) >= _version_parts(minimum_core_version)


def register_plugin(name, version, minimum_core_version=None):
    """
    Register plugin metadata and validate the declared core-version floor.

    The returned metadata object can be reused as the `source_plugin` value for
    adapter, formatter-binding, and custom-extractor registration calls.
    """

    if not name:
        raise ValueError("Plugins must declare a non-empty name.")
    if not version:
        raise ValueError("Plugins must declare a non-empty version.")
    if not _core_version_satisfies(minimum_core_version):
        raise RuntimeError(
            f"Plugin '{name}' requires Pretty LLDB >= {minimum_core_version}; "
            f"current version is {CORE_VERSION}."
        )

    metadata = PluginMetadata(
        name=name,
        version=version,
        minimum_core_version=minimum_core_version,
    )
    PLUGIN_REGISTRY[name] = metadata
    return metadata


def get_registered_plugins():
    """Return registered plugin metadata in deterministic name order."""

    return tuple(PLUGIN_REGISTRY[name] for name in sorted(PLUGIN_REGISTRY))


def structure_summary_provider(valobj, internal_dict):
    """
    Generic summary provider for plugin-backed normalized extraction models.

    Plugins can bind this provider to type regexes when a custom extractor or
    plugin adapter returns one of the core extracted structure models.
    """

    try:
        model = extract_structure_model(
            valobj,
            max_items=g_config.summary_max_items,
        )
        return format_summary_from_model(model)
    except Exception as exc:
        debug_print(f"structure_summary_provider() failed: {exc}")
        return f"<formatter error: {exc}>"


__all__ = [
    "AdapterDefinition",
    "CORE_VERSION",
    "ExtractedGraphStructure",
    "ExtractedLinearStructure",
    "ExtractedMatrixStructure",
    "ExtractedTableStructure",
    "ExtractedTreeStructure",
    "ExtractionDiagnostics",
    "ExtractionType",
    "GraphEdge",
    "GraphNode",
    "LinearNode",
    "MatrixCell",
    "PRODUCER",
    "PluginMetadata",
    "SCHEMA_VERSION",
    "SchemaRendererError",
    "SchemaSnapshot",
    "SchemaSnapshotError",
    "SchemaSnapshotResult",
    "SchemaSnapshotValidationError",
    "SchemaValidationError",
    "StructureModel",
    "SupportedExtraction",
    "SUPPORTED_SCHEMA_VERSIONS",
    "SUPPORTED_STRUCTURE_KINDS",
    "TableBucket",
    "TableEntry",
    "TreeEdge",
    "TreeNode",
    "UnsupportedSchemaModelError",
    "WebviewSession",
    "build_graph_renderer_payload_from_schema",
    "build_list_renderer_payload_from_schema",
    "build_matrix_renderer_payload_from_schema",
    "build_schema_payload",
    "build_schema_payload_from_extraction",
    "build_schema_snapshot",
    "build_schema_snapshot_result",
    "build_table_renderer_payload_from_schema",
    "build_tree_renderer_payload_from_schema",
    "dereference_pointer_like",
    "extract_structure_model",
    "format_summary_from_model",
    "get_child_member_by_names",
    "get_raw_pointer",
    "get_registered_plugins",
    "get_value_summary",
    "matches_expected_model",
    "model_kind_for_extraction",
    "register_graph_container_adapter",
    "register_graph_node_adapter",
    "register_linear_container_adapter",
    "register_linear_node_adapter",
    "register_command_binding",
    "register_plugin",
    "register_structure_extractor",
    "register_summary_binding",
    "register_synthetic_binding",
    "register_tree_container_adapter",
    "register_tree_node_adapter",
    "schema_capabilities",
    "schema_payload_to_json",
    "structure_summary_provider",
    "validate_schema_payload",
    "codelldb_webview_available",
    "get_webview_session",
]
