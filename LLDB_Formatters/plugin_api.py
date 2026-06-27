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

from .extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
    extract_supported_structure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    LinearNode,
    register_structure_extractor,
    TreeEdge,
    TreeNode,
)
from .helpers import debug_print, g_config, get_child_member_by_names, get_value_summary
from .pointers import dereference_pointer_like, get_raw_pointer
from .registry import register_summary_binding, register_synthetic_binding
from .schema_adapters import (
    AdapterDefinition,
    register_graph_container_adapter,
    register_graph_node_adapter,
    register_linear_container_adapter,
    register_linear_node_adapter,
    register_tree_container_adapter,
    register_tree_node_adapter,
)
from .summary_contract import unsupported_layout_summary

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
        structure_kind, extraction = extract_supported_structure(
            valobj,
            max_items=g_config.summary_max_items,
        )
        if extraction is None:
            return unsupported_layout_summary(structure_kind or "structure")

        if isinstance(extraction, ExtractedLinearStructure):
            from .linear import format_linear_summary_from_extraction

            return format_linear_summary_from_extraction(extraction)
        if isinstance(extraction, ExtractedTreeStructure):
            from .tree import format_tree_summary_from_extraction

            return format_tree_summary_from_extraction(extraction)
        if isinstance(extraction, ExtractedGraphStructure):
            from .graph import format_graph_container_summary_from_extraction

            return format_graph_container_summary_from_extraction(extraction)

        return unsupported_layout_summary(structure_kind or "structure")
    except Exception as exc:
        debug_print(f"structure_summary_provider() failed: {exc}")
        return f"<formatter error: {exc}>"


__all__ = [
    "AdapterDefinition",
    "CORE_VERSION",
    "ExtractedGraphStructure",
    "ExtractedLinearStructure",
    "ExtractedTreeStructure",
    "ExtractionDiagnostics",
    "GraphEdge",
    "GraphNode",
    "LinearNode",
    "PluginMetadata",
    "TreeEdge",
    "TreeNode",
    "dereference_pointer_like",
    "get_child_member_by_names",
    "get_raw_pointer",
    "get_registered_plugins",
    "get_value_summary",
    "register_graph_container_adapter",
    "register_graph_node_adapter",
    "register_linear_container_adapter",
    "register_linear_node_adapter",
    "register_plugin",
    "register_structure_extractor",
    "register_summary_binding",
    "register_synthetic_binding",
    "register_tree_container_adapter",
    "register_tree_node_adapter",
    "structure_summary_provider",
]
