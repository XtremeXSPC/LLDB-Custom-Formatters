# ============================================================================ #
"""
Adapter definitions for AlgoDataStruct container and node layouts.

Phase 2A keeps the integration adapter-only: AlgoDataStruct layouts are mapped
onto Pretty LLDB's normalized linear and tree extraction roles without custom
extractors or private core registry mutation.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from LLDB_Formatters.plugins.api import (
    AdapterDefinition,
    register_linear_container_adapter,
    register_linear_node_adapter,
    register_tree_container_adapter,
    register_tree_node_adapter,
)

LINEAR_TYPE_PATTERNS = (
    r"SinglyLinkedList",
    r"DoublyLinkedList",
    r"CircularLinkedList",
)

TREE_TYPE_PATTERNS = (
    r"BinarySearchTree",
    r"AVLTree",
    r"RedBlackTree",
    r"CompleteBinaryTree",
    r"NaryTree",
)

NODE_TYPE_PATTERNS = (
    r"Node",
    r"TreeNode",
    r"ListNode",
    r"SinglyLinkedListNode",
    r"DoublyLinkedListNode",
)

LINEAR_CONTAINER_ADAPTER = AdapterDefinition(
    name="algodatastruct_linear_container",
    roles={
        "head": ("head_", "head", "front_", "front"),
        "tail": ("tail_", "tail", "rear_", "rear", "back_", "back"),
        "size": ("size_", "size", "length_", "length", "count_", "count"),
    },
    required_roles=("head",),
    type_name_patterns=LINEAR_TYPE_PATTERNS,
)

LINEAR_NODE_ADAPTER = AdapterDefinition(
    name="algodatastruct_linear_node",
    roles={
        "value": ("data_", "data", "value_", "value", "item_", "item", "key_", "key"),
        "next": ("next_", "next"),
        "prev": ("prev_", "prev", "previous_", "previous"),
    },
    required_roles=("value", "next"),
    type_name_patterns=NODE_TYPE_PATTERNS,
)

TREE_CONTAINER_ADAPTER = AdapterDefinition(
    name="algodatastruct_tree_container",
    roles={
        "root": ("root_", "root"),
        "size": ("size_", "size", "node_count_", "node_count", "count_", "count"),
    },
    required_roles=("root",),
    type_name_patterns=TREE_TYPE_PATTERNS,
)

TREE_NODE_ADAPTER = AdapterDefinition(
    name="algodatastruct_tree_node",
    roles={
        "value": ("key_", "key", "data_", "data", "value_", "value"),
        "left": ("left_", "left"),
        "right": ("right_", "right"),
        "children": ("children_", "children"),
    },
    required_roles=("value",),
    type_name_patterns=NODE_TYPE_PATTERNS,
)


def register_adapters(plugin):
    """Register AlgoDataStruct adapters and return their normalized definitions."""

    return (
        register_linear_container_adapter(LINEAR_CONTAINER_ADAPTER, source_plugin=plugin),
        register_linear_node_adapter(LINEAR_NODE_ADAPTER, source_plugin=plugin),
        register_tree_container_adapter(TREE_CONTAINER_ADAPTER, source_plugin=plugin),
        register_tree_node_adapter(TREE_NODE_ADAPTER, source_plugin=plugin),
    )
