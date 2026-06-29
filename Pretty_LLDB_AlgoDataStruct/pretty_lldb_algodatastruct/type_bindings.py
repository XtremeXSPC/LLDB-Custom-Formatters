# ============================================================================ #
"""
LLDB type bindings for AlgoDataStruct containers.

The bindings associate known AlgoDataStruct container names with Pretty LLDB's
core summary and synthetic providers through the public plugin API.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from LLDB_Formatters.plugin_api import register_summary_binding, register_synthetic_binding

LINEAR_CONTAINER_REGEX = (
    r"^(?:(?:ads|AlgoDataStruct)::(?:lists::)?)?"
    r"(?:SinglyLinkedList|DoublyLinkedList)<.*>$"
)

TREE_CONTAINER_REGEX = (
    r"^(?:(?:ads|AlgoDataStruct)::(?:trees::)?)?"
    r"(?:BinarySearchTree|AVLTree|RedBlackTree|CompleteBinaryTree)<.*>$"
)

GRAPH_CONTAINER_REGEX = (
    r"^(?:(?:ads|AlgoDataStruct)::(?:graphs::)?)?"
    r"(?:GraphAdjacencyList|GraphAdjacencyMatrix)<.*>$"
)

ARRAY_SEQUENCE_REGEX = (
    r"^(?:(?:ads|AlgoDataStruct)::(?:arrays::)?)?"
    r"(?:ArrayView|CircularArray|DynamicArray|GapBuffer|StaticArray|StaticVector)<.*>$"
)


def register_type_bindings(plugin):
    """Register AlgoDataStruct formatter bindings and return their entries."""

    return (
        register_summary_binding(
            LINEAR_CONTAINER_REGEX,
            "LLDB_Formatters.linear.linear_container_summary_provider",
            source_plugin=plugin,
        ),
        register_synthetic_binding(
            LINEAR_CONTAINER_REGEX,
            "LLDB_Formatters.linear.LinearProvider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            TREE_CONTAINER_REGEX,
            "LLDB_Formatters.tree.tree_summary_provider",
            source_plugin=plugin,
        ),
        register_synthetic_binding(
            TREE_CONTAINER_REGEX,
            "LLDB_Formatters.tree.TreeProvider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            GRAPH_CONTAINER_REGEX,
            "LLDB_Formatters.plugin_api.structure_summary_provider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            ARRAY_SEQUENCE_REGEX,
            "LLDB_Formatters.plugin_api.structure_summary_provider",
            source_plugin=plugin,
        ),
    )
