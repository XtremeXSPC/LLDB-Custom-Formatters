# ============================================================================ #
"""
Unit tests for schema adapter resolution across supported data structures.

This module verifies that alternate container and node field names are resolved
correctly for list, tree, and graph structures, and that unmatched schemas do
not bind to arbitrary adapters.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.extraction import (
    ExtractionDiagnostics,
    extract_graph_structure,
    extract_linear_structure,
    extract_tree_structure,
)
from LLDB_Formatters.formatters.graph import GraphProvider, graph_node_summary_provider
from LLDB_Formatters.formatters.linear import linear_container_summary_provider
from LLDB_Formatters.schema.adapters import (
    resolve_linear_container_schema,
    resolve_tree_container_schema,
)
from LLDB_Formatters.core.strategies import (
    InOrderTreeStrategy,
    PostOrderTreeStrategy,
    PreOrderTreeStrategy,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from LLDB_Formatters.formatters.tree import tree_summary_provider


def strip_ansi(text):
    """Remove ANSI color sequences so assertions can compare plain text."""

    return (
        text.replace("\x1b[33m", "")
        .replace("\x1b[32m", "")
        .replace("\x1b[31m", "")
        .replace("\x1b[1;36m", "")
        .replace("\x1b[0m", "")
    )


class TestSchemaAdapters(unittest.TestCase):
    """Verify schema adapters across alternate container and node layouts."""

    def test_adapter_resolution_reuses_child_and_type_lookups(self):
        """Ensure one adapter selection does not repeat identical LLDB probes."""

        class CountingSBValue(MockSBValue):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.child_lookup_counts = {}
                self.type_lookup_count = 0

            def GetChildMemberWithName(self, name):
                self.child_lookup_counts[name] = (
                    self.child_lookup_counts.get(name, 0) + 1
                )
                return super().GetChildMemberWithName(name)

            def GetType(self):
                self.type_lookup_count += 1
                return super().GetType()

        list_value = CountingSBValue(
            children={
                "first": MockSBValue(1),
                "size": MockSBValue(1),
            },
            type_name="CountingLinkedList<int>",
        )

        schema = resolve_linear_container_schema(list_value)

        self.assertEqual(schema.head_field, "first")
        self.assertEqual(schema.size_field, "size")
        self.assertEqual(list_value.child_lookup_counts["size"], 1)
        self.assertEqual(list_value.type_lookup_count, 1)

    def test_linear_summary_supports_alternate_container_and_node_fields(self):
        """Ensure linear extraction resolves alternate container and node fields."""

        node3 = MockSBValue(
            30,
            {"payload": MockSBValue(30), "link": None, "previous": None},
            name="node3",
            type_name="AltListNode<int>",
        )
        node2 = MockSBValue(
            20,
            {"payload": MockSBValue(20), "link": node3, "previous": None},
            name="node2",
            type_name="AltListNode<int>",
        )
        list_value = MockSBValue(
            children={"first": node2, "length": MockSBValue(2)},
            type_name="MyLinkedList<int>",
        )

        extraction = extract_linear_structure(list_value, max_items=10)
        summary = strip_ansi(linear_container_summary_provider(list_value, {}))

        self.assertEqual([node.value for node in extraction.nodes], ["20", "30"])
        self.assertEqual(extraction.head_field, "first")
        self.assertEqual(extraction.size_field, "length")
        self.assertEqual(extraction.value_field, "payload")
        self.assertEqual(extraction.next_field, "link")
        self.assertTrue(extraction.is_doubly_linked)
        self.assertIn("size = 2", summary)
        self.assertIn("[20 <-> 30]", summary)

    def test_tree_summary_supports_alternate_binary_fields(self):
        """Ensure tree summaries support alternate binary child and value fields."""

        left = MockSBValue(
            1,
            {"payload": MockSBValue(1), "lhs": None, "rhs": None},
            type_name="AltTreeNode<int>",
        )
        right = MockSBValue(
            3,
            {"payload": MockSBValue(3), "lhs": None, "rhs": None},
            type_name="AltTreeNode<int>",
        )
        root = MockSBValue(
            2,
            {"payload": MockSBValue(2), "lhs": left, "rhs": right},
            type_name="AltTreeNode<int>",
        )
        tree_value = MockSBValue(
            children={"root_node": root, "node_count": MockSBValue(3)},
            type_name="MyTree<int>",
        )

        summary = strip_ansi(tree_summary_provider(tree_value, {}))
        preorder, _ = PreOrderTreeStrategy().traverse(root, max_items=100)
        inorder, _ = InOrderTreeStrategy().traverse(root, max_items=100)
        postorder, _ = PostOrderTreeStrategy().traverse(root, max_items=100)

        self.assertIn("size = 3", summary)
        self.assertIn("[2 -> 1 -> 3] (preorder)", summary)
        self.assertEqual(preorder, ["2", "1", "3"])
        self.assertEqual(inorder, ["1", "2", "3"])
        self.assertEqual(postorder, ["1", "3", "2"])

    def test_tree_strategies_support_alternate_nary_fields(self):
        """Ensure tree strategies traverse alternate n-ary child fields correctly."""

        child1 = MockSBValue(
            1, {"payload": MockSBValue(1)}, type_name="AltNaryNode<int>"
        )
        child2 = MockSBValue(
            2, {"payload": MockSBValue(2)}, type_name="AltNaryNode<int>"
        )
        root = MockSBValue(
            0,
            {
                "payload": MockSBValue(0),
                "kids": MockSBValueContainer([child1, child2]),
            },
            type_name="AltNaryNode<int>",
        )

        preorder, _ = PreOrderTreeStrategy().traverse(root, max_items=100)
        inorder, _ = InOrderTreeStrategy().traverse(root, max_items=100)
        postorder, _ = PostOrderTreeStrategy().traverse(root, max_items=100)

        self.assertEqual(preorder, ["0", "1", "2"])
        self.assertEqual(inorder, ["1", "0", "2"])
        self.assertEqual(postorder, ["1", "2", "0"])

    def test_graph_provider_supports_alternate_container_fields(self):
        """Ensure graph extraction resolves alternate container-level field names."""

        node_c = MockSBValue(
            30,
            {"payload": MockSBValue(30), "connections": MockSBValueContainer([])},
            type_name="AltGraphNode<int>",
        )
        node_b = MockSBValue(
            20,
            {"payload": MockSBValue(20), "connections": MockSBValueContainer([node_c])},
            type_name="AltGraphNode<int>",
        )
        node_a = MockSBValue(
            10,
            {
                "payload": MockSBValue(10),
                "connections": MockSBValueContainer([node_b, node_c]),
            },
            type_name="AltGraphNode<int>",
        )
        graph_value = MockSBValue(
            children={
                "vertices": MockSBValueContainer([node_a, node_b, node_c]),
                "vertex_count": MockSBValue(3),
                "edge_total": MockSBValue(3),
            },
            type_name="MyGraph<int>",
        )

        provider = GraphProvider(graph_value, {})
        extraction = extract_graph_structure(graph_value)

        self.assertEqual(provider.get_summary(), "Graph | V = 3 | E = 3")
        self.assertEqual(extraction.nodes_field, "vertices")
        self.assertEqual(extraction.size_field, "vertex_count")
        self.assertEqual(extraction.edge_count_field, "edge_total")
        self.assertEqual(extraction.value_field, "payload")
        self.assertEqual(extraction.neighbors_field, "connections")

    def test_graph_node_summary_supports_alternate_node_fields(self):
        """Ensure graph node summaries support alternate node field names."""

        node_c = MockSBValue(
            30,
            {"payload": MockSBValue(30), "connections": MockSBValueContainer([])},
            type_name="AltGraphNode<int>",
        )
        node_b = MockSBValue(
            20,
            {"payload": MockSBValue(20), "connections": MockSBValueContainer([node_c])},
            type_name="AltGraphNode<int>",
        )
        node_a = MockSBValue(
            10,
            {
                "payload": MockSBValue(10),
                "connections": MockSBValueContainer([node_b, node_c]),
            },
            type_name="AltGraphNode<int>",
        )

        summary = strip_ansi(graph_node_summary_provider(node_a, {}))

        self.assertEqual(summary, "10 -> [20, 30]")

    def test_tree_extraction_preserves_resolved_root_pointer(self):
        """Ensure tree extraction keeps the resolved root pointer and address."""

        root = MockSBValue(
            2,
            {"left": None, "right": None, "value": MockSBValue(2)},
            type_name="MyTreeNode<int>",
        )
        tree_value = MockSBValue(
            children={"root": root, "size": MockSBValue(1)},
            type_name="MyTree<int>",
        )

        extraction = extract_tree_structure(tree_value)

        self.assertIs(extraction.root_ptr, root)
        self.assertEqual(extraction.root_address, root.GetAddress().GetFileAddress())

    def test_resolved_schema_carries_probe_confidence(self):
        """Ensure resolvers expose the probe confidence for downstream gating."""

        type_affine = MockSBValue(
            children={"head": MockSBValue(1), "size": MockSBValue(1)},
            type_name="MyList<int>",
        )
        structural_only = MockSBValue(
            children={"head": MockSBValue(1), "size": MockSBValue(1)},
            type_name="UnrelatedThing<int>",
        )

        self.assertIn(
            resolve_linear_container_schema(type_affine).confidence,
            {"high", "exact"},
        )
        self.assertEqual(
            resolve_linear_container_schema(structural_only).confidence,
            "medium",
        )

    def test_structural_only_match_surfaces_diagnostic_warning(self):
        """Ensure a field-layout-only match is flagged as a warning, not a note."""

        structural_only = MockSBValue(
            children={"head": MockSBValue(1)},
            type_name="UnrelatedThing<int>",
        )
        diagnostics = ExtractionDiagnostics("linear")

        resolve_linear_container_schema(structural_only, diagnostics)

        warning_codes = [warning.code for warning in diagnostics.warnings]
        self.assertIn("adapter_structural_match_only", warning_codes)

    def test_builtin_adapters_reach_type_affine_confidence_on_canonical_layouts(self):
        """Drift canary: every builtin adapter must be type-affine for the
        canonical layout it documents, so a pattern/candidate rename cannot
        silently downgrade real matches to structural-only."""

        from LLDB_Formatters.schema import builtin_adapters
        from LLDB_Formatters.schema.adapter_resolution import _select_value_adapter

        catalog = {
            "list": builtin_adapters.LINEAR_CONTAINER_ADAPTERS,
            "node": builtin_adapters.LINEAR_NODE_ADAPTERS
            + builtin_adapters.TREE_NODE_ADAPTERS,
            "tree": builtin_adapters.TREE_CONTAINER_ADAPTERS,
            "graph": builtin_adapters.GRAPH_CONTAINER_ADAPTERS
            + builtin_adapters.GRAPH_NODE_ADAPTERS,
        }
        for family_token, adapters in catalog.items():
            for adapter in adapters:
                children = {
                    candidates[0]: MockSBValue(1, name=candidates[0])
                    for candidates in adapter.roles.values()
                }
                canonical = MockSBValue(
                    children=children,
                    type_name=f"My{family_token.capitalize()}<int>",
                )
                match = _select_value_adapter(canonical, (adapter,))
                self.assertIsNotNone(
                    match, msg=f"Adapter '{adapter.name}' rejected its own layout."
                )
                self.assertIn(
                    match["confidence"],
                    {"high", "exact"},
                    msg=(
                        f"Adapter '{adapter.name}' no longer matches type "
                        f"'My{family_token.capitalize()}<int>' by name; its "
                        "type_name_patterns drifted."
                    ),
                )

    def test_reset_registered_adapters_drops_plugin_registrations(self):
        """Ensure plugin-registered adapters can be dropped without a reimport."""

        from LLDB_Formatters.schema import adapters, builtin_adapters
        from LLDB_Formatters.schema.adapter_types import AdapterDefinition

        plugin_adapter = AdapterDefinition(
            name="test_only_linear_container",
            roles={"head": ("custom_head",)},
            required_roles=("head",),
            type_name_patterns=(r"testonly",),
        )
        try:
            adapters.register_linear_container_adapter(
                plugin_adapter, source_plugin="test-plugin"
            )
            self.assertIn(
                "test_only_linear_container",
                [a.name for a in adapters.LINEAR_CONTAINER_ADAPTERS],
            )
        finally:
            adapters.reset_registered_adapters()

        self.assertEqual(
            adapters.LINEAR_CONTAINER_ADAPTERS,
            builtin_adapters.LINEAR_CONTAINER_ADAPTERS,
        )

    def test_unmatched_tree_container_schema_does_not_select_arbitrary_adapter(self):
        """Ensure unknown tree layouts do not select an arbitrary schema adapter."""

        tree_value = MockSBValue(
            children={"mystery_root": MockSBValue(1)},
            type_name="MysteryTree<int>",
        )

        schema = resolve_tree_container_schema(tree_value)

        self.assertIsNone(schema.adapter_name)
        self.assertIsNone(schema.root_field)
        self.assertIsNone(schema.root_ptr)


if __name__ == "__main__":
    unittest.main()
