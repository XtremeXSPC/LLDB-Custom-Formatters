# ============================================================================ #
"""
Minimal test plugin that exercises Pretty LLDB's public plugin API.

The module intentionally imports extension hooks and normalized model classes
from `LLDB_Formatters.plugins.api` only. Tests use it as a smoke fixture for the
third-party plugin authoring flow targeted by Sprint 6 Phase 1.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from LLDB_Formatters.plugins.api import (
    AdapterDefinition,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    TreeEdge,
    TreeNode,
    register_linear_container_adapter,
    register_linear_node_adapter,
    register_plugin,
    register_structure_extractor,
    register_summary_binding,
    register_synthetic_binding,
)

PLUGIN_NAME = "Pretty_LLDB_Test_Fake_Plugin"
PLUGIN_VERSION = "0.1.0"
ADAPTER_LIST_TYPE = "FakePluginList<int>"
CUSTOM_TREE_TYPE = "FakePluginTree<int>"

_REGISTERED = False


def _detect_fake_tree(valobj):
    """Return whether `valobj` should use the fake custom tree extractor."""

    return valobj.GetTypeName() == CUSTOM_TREE_TYPE


def _extract_fake_tree(valobj):
    """Return a small normalized tree model without inspecting private globals."""

    return ExtractedTreeStructure(
        diagnostics=ExtractionDiagnostics("tree"),
        size=3,
        root_address=0x20,
        child_mode="binary",
        nodes=[
            TreeNode(
                address=0x20,
                value="2",
                children=[0x10, 0x30],
                left_child=0x10,
                right_child=0x30,
            ),
            TreeNode(address=0x10, value="1"),
            TreeNode(address=0x30, value="3"),
        ],
        edges=[
            TreeEdge(source=0x20, target=0x10),
            TreeEdge(source=0x20, target=0x30),
        ],
    )


def register():
    """Register the fake plugin once and return its metadata object."""

    global _REGISTERED

    plugin = register_plugin(PLUGIN_NAME, PLUGIN_VERSION, minimum_core_version="0.5.0")
    if _REGISTERED:
        return plugin

    register_summary_binding(
        r"^FakePluginList<.*>$",
        "LLDB_Formatters.formatters.linear.linear_container_summary_provider",
        source_plugin=plugin,
    )
    register_synthetic_binding(
        r"^FakePluginList<.*>$",
        "LLDB_Formatters.formatters.linear.LinearProvider",
        source_plugin=plugin,
    )
    register_summary_binding(
        r"^FakePluginTree<.*>$",
        "LLDB_Formatters.plugins.api.structure_summary_provider",
        source_plugin=plugin,
    )
    register_linear_container_adapter(
        AdapterDefinition(
            name="fake_plugin_linear_container",
            roles={
                "head": ("fake_head",),
                "size": ("fake_size",),
            },
            required_roles=("head",),
            type_name_patterns=(r"FakePluginList",),
        ),
        source_plugin=plugin,
    )
    register_linear_node_adapter(
        AdapterDefinition(
            name="fake_plugin_linear_node",
            roles={
                "value": ("fake_value",),
                "next": ("fake_next",),
            },
            required_roles=("value", "next"),
            type_name_patterns=(r"FakePluginNode",),
        ),
        source_plugin=plugin,
    )
    register_structure_extractor(
        "fake_plugin_tree",
        priority=100,
        detector=_detect_fake_tree,
        extractor=_extract_fake_tree,
        source_plugin=plugin,
    )

    _REGISTERED = True
    return plugin
