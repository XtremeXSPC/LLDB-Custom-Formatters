# ============================================================================ #
"""
Registration entry point for the AlgoDataStruct Pretty LLDB plugin.

The entry point is idempotent and delegates all formatter contributions through
Pretty LLDB's public plugin API.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from LLDB_Formatters.plugins.api import register_plugin

from .adapters import register_adapters
from .graph_extractors import register_graph_extractors
from .linked_extractors import register_linked_extractors
from .metadata import MINIMUM_CORE_VERSION, PLUGIN_NAME, PLUGIN_VERSION
from .sequence_extractors import register_sequence_extractors
from .tree_extractors import register_tree_extractors
from .type_bindings import register_type_bindings

_REGISTERED = False


def register():
    """Register AlgoDataStruct bindings/adapters once and return plugin metadata."""

    global _REGISTERED

    plugin = register_plugin(
        PLUGIN_NAME,
        PLUGIN_VERSION,
        minimum_core_version=MINIMUM_CORE_VERSION,
    )
    if _REGISTERED:
        return plugin

    register_type_bindings(plugin)
    register_adapters(plugin)
    register_linked_extractors(plugin)
    register_sequence_extractors(plugin)
    register_graph_extractors(plugin)
    register_tree_extractors(plugin)
    _REGISTERED = True
    return plugin
