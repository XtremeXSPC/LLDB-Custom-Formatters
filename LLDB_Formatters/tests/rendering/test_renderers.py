# ============================================================================ #
"""
Unit tests for renderer payload builders and DOT export helpers.

This module verifies that extracted list, tree, and graph structures are
converted into deterministic web payloads and DOT output with stable ordering,
escaping, and structural annotations.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import importlib
import unittest

from LLDB_Formatters.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
    GraphEdge,
    GraphNode,
    LinearNode,
    TreeEdge,
    TreeNode,
)
from LLDB_Formatters.renderers import (
    build_graph_renderer_payload,
    build_list_renderer_payload,
    build_sequence_renderer_payload,
    build_tree_renderer_payload,
    render_graph_dot,
    render_tree_dot,
)


class TestRenderers(unittest.TestCase):
    """Verify stable payload generation and DOT serialization helpers."""

    def test_legacy_rendering_module_paths_alias_canonical_package(self):
        """Ensure rendering package split preserves public import paths."""

        module_pairs = (
            ("LLDB_Formatters.renderers", "LLDB_Formatters.rendering.renderers"),
            ("LLDB_Formatters.web_visualizer", "LLDB_Formatters.rendering.web_visualizer"),
            ("LLDB_Formatters.webview_session", "LLDB_Formatters.rendering.webview_session"),
            ("LLDB_Formatters.live_refresh", "LLDB_Formatters.rendering.live_refresh"),
            ("LLDB_Formatters.visualization_options", "LLDB_Formatters.rendering.options"),
        )

        for legacy_name, canonical_name in module_pairs:
            with self.subTest(legacy_name=legacy_name):
                self.assertIs(
                    importlib.import_module(legacy_name),
                    importlib.import_module(canonical_name),
                )

    def test_build_list_renderer_payload_marks_cycle_edges(self):
        """Ensure cyclic list payloads mark the back edge explicitly."""

        extracted_list = ExtractedLinearStructure(
            size=3,
            is_doubly_linked=False,
            cycle_detected=True,
            nodes=[
                LinearNode(address=0x10, value="10", next_address=0x20),
                LinearNode(address=0x20, value="20", next_address=0x30),
                LinearNode(address=0x30, value="30", next_address=0x20),
            ],
        )

        payload = build_list_renderer_payload(extracted_list)

        self.assertEqual(payload["traversal_order"], ["0x10", "0x20", "0x30"])
        self.assertEqual(
            [edge["is_cycle_edge"] for edge in payload["edges_data"]],
            [False, False, True],
        )
        self.assertEqual(
            [edge["kind"] for edge in payload["edges_data"]],
            ["next", "next", "cycle"],
        )

    def test_build_list_renderer_payload_adds_backward_edges_for_doubly_linked_lists(
        self,
    ):
        """Ensure doubly linked lists expose backward edges in the payload."""

        extracted_list = ExtractedLinearStructure(
            size=3,
            is_doubly_linked=True,
            nodes=[
                LinearNode(address=0x10, value="10", next_address=0x20, prev_address=0),
                LinearNode(
                    address=0x20, value="20", next_address=0x30, prev_address=0x10
                ),
                LinearNode(address=0x30, value="30", next_address=0, prev_address=0x20),
            ],
        )

        payload = build_list_renderer_payload(extracted_list)

        self.assertEqual(
            [edge["kind"] for edge in payload["edges_data"]],
            ["next", "next", "prev", "prev"],
        )
        self.assertEqual(
            payload["edges_data"][-1],
            {
                "from": "0x30",
                "to": "0x20",
                "arrows": "to",
                "kind": "prev",
                "is_cycle_edge": False,
            },
        )

    def test_build_sequence_renderer_payload_caps_free_capacity_cells(self):
        """Ensure huge reserved capacity does not explode web payload size."""

        extracted_list = ExtractedLinearStructure(
            size=2,
            capacity=1000,
            is_contiguous=True,
            sequence_kind="ring",
            nodes=[
                LinearNode(address=0x10, value="10"),
                LinearNode(address=0x20, value="20"),
            ],
        )

        payload = build_sequence_renderer_payload(extracted_list)

        self.assertEqual(payload["capacity"], 1000)
        self.assertEqual(payload["rendered_capacity"], 256)
        self.assertTrue(payload["capacity_truncated"])
        self.assertEqual(len(payload["cells"]), 256)
        self.assertEqual(payload["cells"][0]["state"], "filled")
        self.assertEqual(payload["cells"][-1]["state"], "free")

    def test_build_tree_renderer_payload_is_deterministic(self):
        """Ensure tree payloads keep deterministic ordering and layout."""

        extracted_tree = ExtractedTreeStructure(
            size=3,
            root_address=0x20,
            child_mode="binary",
            nodes=[
                TreeNode(
                    address=0x20,
                    value="root",
                    children=[0x10, 0x30],
                    left_child=0x10,
                    right_child=0x30,
                ),
                TreeNode(address=0x30, value="right"),
                TreeNode(address=0x10, value="left"),
            ],
            edges=[
                TreeEdge(source=0x20, target=0x30),
                TreeEdge(source=0x20, target=0x10),
            ],
        )

        payload = build_tree_renderer_payload(
            extracted_tree, traversal_order=[0x20, 0x10, 0x30]
        )

        self.assertEqual(
            [node["address"] for node in payload["nodes_data"]],
            ["0x10", "0x20", "0x30"],
        )
        self.assertEqual(
            [node["label"] for node in payload["nodes_data"]],
            ["2: left", "1: root", "3: right"],
        )
        self.assertEqual(
            payload["edges_data"],
            [
                {"from": "0x20", "to": "0x10", "slot": "left"},
                {"from": "0x20", "to": "0x30", "slot": "right"},
            ],
        )
        root_node = next(
            node for node in payload["nodes_data"] if node["address"] == "0x20"
        )
        left_node = next(
            node for node in payload["nodes_data"] if node["address"] == "0x10"
        )
        right_node = next(
            node for node in payload["nodes_data"] if node["address"] == "0x30"
        )
        self.assertLess(left_node["x"], root_node["x"])
        self.assertLess(root_node["x"], right_node["x"])

    def test_build_tree_renderer_payload_uses_binary_slots_instead_of_address_sorting(
        self,
    ):
        """Ensure binary tree payloads honor left and right slots over address order."""

        extracted_tree = ExtractedTreeStructure(
            size=3,
            root_address=0x20,
            child_mode="binary",
            nodes=[
                TreeNode(
                    address=0x20,
                    value="root",
                    children=[0x30, 0x10],
                    left_child=0x30,
                    right_child=0x10,
                ),
                TreeNode(address=0x30, value="left"),
                TreeNode(address=0x10, value="right"),
            ],
            edges=[
                TreeEdge(source=0x20, target=0x10),
                TreeEdge(source=0x20, target=0x30),
            ],
        )

        payload = build_tree_renderer_payload(
            extracted_tree, traversal_order=[0x20, 0x30, 0x10]
        )

        self.assertEqual(
            payload["edges_data"],
            [
                {"from": "0x20", "to": "0x30", "slot": "left"},
                {"from": "0x20", "to": "0x10", "slot": "right"},
            ],
        )
        left_node = next(
            node for node in payload["nodes_data"] if node["address"] == "0x30"
        )
        right_node = next(
            node for node in payload["nodes_data"] if node["address"] == "0x10"
        )
        self.assertLess(left_node["x"], right_node["x"])

    def test_build_graph_renderer_payload_can_be_undirected(self):
        """Ensure undirected graph payloads collapse mirrored directed edges."""

        extracted_graph = ExtractedGraphStructure(
            num_nodes=2,
            num_edges=2,
            nodes=[
                GraphNode(address=0x20, value="b"),
                GraphNode(address=0x10, value="a"),
            ],
            edges=[
                GraphEdge(source=0x20, target=0x10),
                GraphEdge(source=0x10, target=0x20),
            ],
        )

        payload = build_graph_renderer_payload(extracted_graph, directed=False)

        self.assertFalse(payload["directed"])
        self.assertEqual(
            [node["address"] for node in payload["nodes_data"]],
            ["0x10", "0x20"],
        )
        self.assertEqual(payload["num_edges"], 1)
        self.assertEqual(len(payload["edges_data"]), 1)
        self.assertNotIn("arrows", payload["edges_data"][0])

    def test_render_graph_dot_escapes_labels_and_sorts_output(self):
        """Ensure graph DOT output escapes labels and sorts nodes deterministically."""

        extracted_graph = ExtractedGraphStructure(
            num_nodes=2,
            num_edges=1,
            nodes=[
                GraphNode(address=0x20, value='b "quoted"'),
                GraphNode(address=0x10, value="a\\path\nline"),
            ],
            edges=[GraphEdge(source=0x20, target=0x10)],
        )

        dot = render_graph_dot(extracted_graph, directed=True)

        self.assertIn("digraph Graph {", dot)
        self.assertIn('Node_0x10 [label="a\\\\path\\nline"];', dot)
        self.assertIn('Node_0x20 [label="b \\"quoted\\""];', dot)
        self.assertLess(
            dot.index('Node_0x10 [label="a\\\\path\\nline"];'),
            dot.index('Node_0x20 [label="b \\"quoted\\""];'),
        )
        self.assertIn("Node_0x20 -> Node_0x10;", dot)

    def test_render_graph_dot_uses_undirected_edges_when_requested(self):
        """Ensure graph DOT output uses undirected edges when requested."""

        extracted_graph = ExtractedGraphStructure(
            num_nodes=2,
            num_edges=2,
            nodes=[
                GraphNode(address=0x20, value="b"),
                GraphNode(address=0x10, value="a"),
            ],
            edges=[
                GraphEdge(source=0x20, target=0x10),
                GraphEdge(source=0x10, target=0x20),
            ],
        )

        dot = render_graph_dot(extracted_graph, directed=False)

        self.assertIn("graph Graph {", dot)
        self.assertIn("Node_0x10 -- Node_0x20;", dot)
        self.assertNotIn("->", dot)

    def test_render_tree_dot_annotates_traversal_order(self):
        """Ensure tree DOT output annotates traversal order in node labels."""

        extracted_tree = ExtractedTreeStructure(
            size=3,
            root_address=0x20,
            child_mode="binary",
            nodes=[
                TreeNode(
                    address=0x20,
                    value="root",
                    children=[0x10, 0x30],
                    left_child=0x10,
                    right_child=0x30,
                ),
                TreeNode(address=0x10, value="left"),
                TreeNode(address=0x30, value="right"),
            ],
            edges=[
                TreeEdge(source=0x20, target=0x30),
                TreeEdge(source=0x20, target=0x10),
            ],
        )

        dot = render_tree_dot(extracted_tree, traversal_order=[0x20, 0x10, 0x30])

        self.assertIn('Node_0x20 [label="1: root"];', dot)
        self.assertIn('Node_0x10 [label="2: left"];', dot)
        self.assertIn('Node_0x30 [label="3: right"];', dot)
        self.assertIn(
            'graph [rankdir="TD", ordering="out", nodesep="0.35", ranksep="0.55"];', dot
        )
        self.assertIn("Node_0x20:sw -> Node_0x10:n;", dot)
        self.assertIn("Node_0x20:se -> Node_0x30:n;", dot)
        self.assertIn('Node_0x10 -> Node_0x30 [style="invis", weight=100];', dot)
        self.assertLess(
            dot.index("Node_0x20:sw -> Node_0x10:n;"),
            dot.index("Node_0x20:se -> Node_0x30:n;"),
        )

    def test_render_tree_dot_reserves_missing_binary_slots_with_placeholders(self):
        """Ensure tree DOT output reserves missing binary slots with placeholders."""

        extracted_tree = ExtractedTreeStructure(
            size=2,
            root_address=0x20,
            child_mode="binary",
            nodes=[
                TreeNode(address=0x20, value="root", children=[0x30], right_child=0x30),
                TreeNode(address=0x30, value="right"),
            ],
            edges=[TreeEdge(source=0x20, target=0x30)],
        )

        dot = render_tree_dot(extracted_tree, traversal_order=[0x20, 0x30])

        self.assertIn("Node_0x20:se -> Node_0x30:n;", dot)
        self.assertIn(
            'Null_0x20_L [shape=point, label="", width=0.01, style=invis];', dot
        )
        self.assertIn('Node_0x20:sw -> Null_0x20_L:n [style="invis"];', dot)
        self.assertIn("{ rank=same; Null_0x20_L; Node_0x30; }", dot)

    def test_build_tree_renderer_payload_strips_ansi_sequences(self):
        """Ensure tree payload labels strip ANSI escape sequences."""

        extracted_tree = ExtractedTreeStructure(
            size=1,
            root_address=0x20,
            child_mode="binary",
            nodes=[TreeNode(address=0x20, value="\x1b[31m[invalid]\x1b[0m")],
        )

        payload = build_tree_renderer_payload(extracted_tree, traversal_order=[0x20])

        self.assertEqual(payload["nodes_data"][0]["label"], "1: [invalid]")
        self.assertEqual(payload["nodes_data"][0]["value"], "[invalid]")
        self.assertEqual(
            payload["nodes_data"][0]["title"], "Value: [invalid]\nAddress: 0x20"
        )


if __name__ == "__main__":
    unittest.main()
