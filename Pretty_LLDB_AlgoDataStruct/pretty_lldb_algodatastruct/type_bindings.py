# ============================================================================ #
"""
LLDB type bindings for AlgoDataStruct containers.

The bindings associate known AlgoDataStruct container names with Pretty LLDB's
core summary and synthetic providers through the public plugin API.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from LLDB_Formatters.plugins.api import (
    register_summary_binding,
    register_synthetic_binding,
)

# LLDB matches these with llvm::Regex (POSIX extended syntax), so only plain
# capturing groups are allowed here; Perl constructs such as "(?:" register
# without error but never match.
LINEAR_CONTAINER_REGEX = (
    r"^((ads|AlgoDataStruct)::(lists::)?)?"
    r"(SinglyLinkedList|DoublyLinkedList)<.*>$"
)

CIRCULAR_LINKED_LIST_REGEX = (
    r"^((ads|AlgoDataStruct)::(lists::)?)?"
    r"CircularLinkedList<.*>$"
)

LINKED_ADT_REGEX = (
    r"^((ads|AlgoDataStruct)::((stacks|queues)::)?)?"
    r"(LinkedStack|LinkedQueue)<.*>$"
)

TREE_CONTAINER_REGEX = (
    r"^((ads|AlgoDataStruct)::(trees::)?)?"
    r"(BinarySearchTree|AVLTree|RedBlackTree|CompleteBinaryTree|NaryTree)<.*>$"
)

GRAPH_CONTAINER_REGEX = (
    r"^((ads|AlgoDataStruct)::(graphs::)?)?"
    r"(GraphAdjacencyList|GraphAdjacencyMatrix)<.*>$"
)

ARRAY_SEQUENCE_REGEX = (
    r"^((ads|AlgoDataStruct)::(arrays::)?)?"
    r"(ArrayView|CircularArray|DynamicArray|GapBuffer|StaticArray|StaticVector)<.*>$"
)

STORAGE_SEQUENCE_REGEX = (
    r"^((ads|AlgoDataStruct)::((stacks|queues|heaps)::)?)?"
    r"(ArrayStack|StaticStack|CircularArrayQueue|StaticQueue|CircularArrayDeque|"
    r"PriorityQueue|MaxHeap|MinHeap|DAryHeap|MaxDAryHeap|MinDAryHeap)<.*>$"
)

LEFTIST_HEAP_REGEX = (
    r"^((ads|AlgoDataStruct)::(heaps::)?)?"
    r"(LeftistHeap|MaxLeftistHeap|MinLeftistHeap)<.*>$"
)


def register_type_bindings(plugin):
    """Register AlgoDataStruct formatter bindings and return their entries."""

    return (
        register_summary_binding(
            LINEAR_CONTAINER_REGEX,
            "LLDB_Formatters.formatters.linear.linear_container_summary_provider",
            source_plugin=plugin,
        ),
        register_synthetic_binding(
            LINEAR_CONTAINER_REGEX,
            "LLDB_Formatters.formatters.linear.LinearProvider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            CIRCULAR_LINKED_LIST_REGEX,
            "LLDB_Formatters.plugins.api.structure_summary_provider",
            source_plugin=plugin,
        ),
        register_synthetic_binding(
            CIRCULAR_LINKED_LIST_REGEX,
            "LLDB_Formatters.formatters.linear.LinearProvider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            LINKED_ADT_REGEX,
            "LLDB_Formatters.formatters.linear.linear_container_summary_provider",
            source_plugin=plugin,
        ),
        register_synthetic_binding(
            LINKED_ADT_REGEX,
            "LLDB_Formatters.formatters.linear.LinearProvider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            TREE_CONTAINER_REGEX,
            "LLDB_Formatters.formatters.tree.tree_summary_provider",
            source_plugin=plugin,
        ),
        register_synthetic_binding(
            TREE_CONTAINER_REGEX,
            "LLDB_Formatters.formatters.tree.TreeProvider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            GRAPH_CONTAINER_REGEX,
            "LLDB_Formatters.plugins.api.structure_summary_provider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            ARRAY_SEQUENCE_REGEX,
            "LLDB_Formatters.plugins.api.structure_summary_provider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            STORAGE_SEQUENCE_REGEX,
            "LLDB_Formatters.plugins.api.structure_summary_provider",
            source_plugin=plugin,
        ),
        register_summary_binding(
            LEFTIST_HEAP_REGEX,
            "LLDB_Formatters.plugins.api.structure_summary_provider",
            source_plugin=plugin,
        ),
    )
