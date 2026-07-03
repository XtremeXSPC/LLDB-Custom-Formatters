# ============================================================================ #
"""
Unit tests for HTML generation used by the web visualizers.

This module verifies generated HTML for list, tree, and graph visualizations,
including traversal annotations, structural metadata, placeholder validation,
escaping, and reuse of pre-extracted structures.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.core.config import g_config
from LLDB_Formatters.core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    LinearNode,
    TreeEdge,
    TreeNode,
    extract_linear_structure,
)
from LLDB_Formatters.plugins.api import register_plugin, register_structure_extractor
from LLDB_Formatters.rendering import web_visualizer as web_visualizer_module
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from LLDB_Formatters.rendering.web_visualizer import (
    HtmlGenerationError,
    _generate_html,
    generate_graph_visualization_html,
    generate_list_visualization_html,
    generate_tree_visualization_html,
)


def _null_pointer(name):
    """Build a null pointer mock with a stable synthetic name."""

    return MockSBValue(0, is_pointer=True, name=name, address=0)


def _make_list_with_cycle_and_prev():
    """Build a doubly linked list fixture containing a cycle."""

    node3 = MockSBValue(
        children={"value": MockSBValue(30), "next": None, "prev": None},
        name="node3",
        address=0x3000,
        type_name="Node<int>",
    )
    node2 = MockSBValue(
        children={"value": MockSBValue(20), "next": node3, "prev": None},
        name="node2",
        address=0x2000,
        type_name="Node<int>",
    )
    node1 = MockSBValue(
        children={"value": MockSBValue(10), "next": node2, "prev": None},
        name="node1",
        address=0x1000,
        type_name="Node<int>",
    )
    node3._children["next"] = node2
    node2._children["prev"] = node1
    node3._children["prev"] = node2
    return MockSBValue(
        children={"head": node1, "size": MockSBValue(3)},
        name="cycle_list",
        type_name="MyList<int>",
    )


def _make_tree():
    """Build a small balanced binary-tree fixture."""

    left = MockSBValue(
        children={
            "left": _null_pointer("left"),
            "right": _null_pointer("right"),
            "value": MockSBValue(1),
        },
        name="left",
        address=0x1100,
        type_name="TreeNode<int>",
    )
    right = MockSBValue(
        children={
            "left": _null_pointer("left"),
            "right": _null_pointer("right"),
            "value": MockSBValue(3),
        },
        name="right",
        address=0x1300,
        type_name="TreeNode<int>",
    )
    root = MockSBValue(
        children={"left": left, "right": right, "value": MockSBValue(2)},
        name="root",
        address=0x1200,
        type_name="TreeNode<int>",
    )
    return MockSBValue(
        children={"root": root, "size": MockSBValue(3)},
        name="my_tree",
        type_name="MyBinaryTree<int>",
    )


def _make_complex_tree():
    """Build a larger binary-tree fixture spanning multiple traversal cases."""

    def _leaf(value, address):
        """Build one leaf node for the complex tree fixture."""

        return MockSBValue(
            children={
                "left": _null_pointer("left"),
                "right": _null_pointer("right"),
                "value": MockSBValue(value),
            },
            name=f"node_{value}",
            address=address,
            type_name="TreeNode<int>",
        )

    node0 = _leaf(0, 0x1000)
    node2 = _leaf(2, 0x1200)
    node5 = _leaf(5, 0x1500)
    node7 = _leaf(7, 0x1700)
    node9 = _leaf(9, 0x1900)

    node4 = MockSBValue(
        children={
            "left": _null_pointer("left"),
            "right": node5,
            "value": MockSBValue(4),
        },
        name="node_4",
        address=0x1400,
        type_name="TreeNode<int>",
    )
    node6 = MockSBValue(
        children={"left": node4, "right": node7, "value": MockSBValue(6)},
        name="node_6",
        address=0x1600,
        type_name="TreeNode<int>",
    )
    node1 = MockSBValue(
        children={"left": node0, "right": node2, "value": MockSBValue(1)},
        name="node_1",
        address=0x1100,
        type_name="TreeNode<int>",
    )
    node3 = MockSBValue(
        children={"left": node1, "right": node6, "value": MockSBValue(3)},
        name="node_3",
        address=0x1300,
        type_name="TreeNode<int>",
    )
    node10 = MockSBValue(
        children={
            "left": node9,
            "right": _null_pointer("right"),
            "value": MockSBValue(10),
        },
        name="node_10",
        address=0x1A00,
        type_name="TreeNode<int>",
    )
    root = MockSBValue(
        children={"left": node3, "right": node10, "value": MockSBValue(8)},
        name="root",
        address=0x1800,
        type_name="TreeNode<int>",
    )
    return MockSBValue(
        children={"root": root, "size": MockSBValue(11)},
        name="complex_tree",
        type_name="MyBinaryTree<int>",
    )


def _make_graph():
    """Build a two-node cyclic graph fixture for visualization tests."""

    node_b = MockSBValue(
        20,
        {"value": MockSBValue(20), "neighbors": MockSBValueContainer([])},
        address=0x2200,
        name="node_b",
        type_name="MyGraphNode<int>",
    )
    node_a = MockSBValue(
        10,
        {"value": MockSBValue(10), "neighbors": MockSBValueContainer([node_b])},
        address=0x2100,
        name="node_a",
        type_name="MyGraphNode<int>",
    )
    node_b._children["neighbors"] = MockSBValueContainer([node_a])
    return MockSBValue(
        children={
            "nodes": MockSBValueContainer([node_a, node_b]),
            "num_nodes": MockSBValue(2),
            "num_edges": MockSBValue(2),
        },
        name="my_graph",
        type_name="MyGraph<int>",
    )


class TestWebVisualizer(unittest.TestCase):
    """Verify generated HTML for the list, tree, and graph visualizers."""

    def test_list_visualization_html_contains_cycle_and_backward_edge_metadata(self):
        """Ensure list HTML embeds cycle and backward-edge metadata."""

        html = generate_list_visualization_html(_make_list_with_cycle_and_prev())

        self.assertIsNotNone(html)
        self.assertIn('"kind": "cycle"', html)
        self.assertIn('"kind": "prev"', html)
        # The SVG list template embeds the structured render payload.
        self.assertIn('"isDoublyLinked": true', html)
        self.assertIn("createListView", html)

    def test_tree_visualization_html_can_annotate_inorder_traversal(self):
        """Ensure tree HTML annotates inorder traversal labels and metadata."""

        html = generate_tree_visualization_html(_make_tree(), traversal_name="inorder")

        self.assertIsNotNone(html)
        self.assertIn('"value": "1", "order": 1', html)
        self.assertIn('"value": "2", "order": 2', html)
        self.assertIn('"value": "3", "order": 3', html)
        self.assertIn("<th>Traversal</th><td>inorder</td>", html)

    def test_tree_visualization_html_uses_configured_default_traversal(self):
        """Ensure tree HTML uses the configured default traversal when omitted."""

        original_strategy = g_config.tree_traversal_strategy
        g_config.tree_traversal_strategy = "postorder"
        try:
            html = generate_tree_visualization_html(_make_tree())
        finally:
            g_config.tree_traversal_strategy = original_strategy

        self.assertIsNotNone(html)
        self.assertIn("<th>Traversal</th><td>postorder</td>", html)
        self.assertIn('"value": "1", "order": 1', html)

    def test_tree_visualization_html_can_annotate_postorder_traversal(self):
        """Ensure tree HTML annotates postorder traversal labels correctly."""

        html = generate_tree_visualization_html(
            _make_tree(), traversal_name="postorder"
        )

        self.assertIsNotNone(html)
        self.assertIn('"value": "1", "order": 1', html)
        self.assertIn('"value": "3", "order": 2', html)
        self.assertIn('"value": "2", "order": 3', html)

    def test_tree_visualization_html_handles_larger_tree_across_all_orders(self):
        """Ensure tree HTML stays correct across traversal orders on larger trees."""

        tree_value = _make_complex_tree()

        preorder_html = generate_tree_visualization_html(
            tree_value, traversal_name="preorder"
        )
        inorder_html = generate_tree_visualization_html(
            tree_value, traversal_name="inorder"
        )
        postorder_html = generate_tree_visualization_html(
            tree_value, traversal_name="postorder"
        )

        self.assertIsNotNone(preorder_html)
        self.assertIsNotNone(inorder_html)
        self.assertIsNotNone(postorder_html)

        self.assertIn('"value": "8", "order": 1', preorder_html)
        self.assertIn('"value": "0", "order": 4', preorder_html)
        self.assertIn('"value": "10", "order": 10', preorder_html)
        self.assertNotIn("[invalid]", preorder_html)

        self.assertIn('"value": "0", "order": 1', inorder_html)
        self.assertIn('"value": "8", "order": 9', inorder_html)
        self.assertIn('"value": "10", "order": 11', inorder_html)
        self.assertNotIn("[invalid]", inorder_html)

        self.assertIn('"value": "0", "order": 1', postorder_html)
        self.assertIn('"value": "5", "order": 4', postorder_html)
        self.assertIn('"value": "8", "order": 11', postorder_html)
        self.assertNotIn("[invalid]", postorder_html)

    def test_live_refresh_bundle_skips_html_materialization(self):
        """Ensure message-only bundles never touch the HTML template path."""

        from LLDB_Formatters.rendering import render_bundles

        with patch.object(
            render_bundles,
            "_generate_html",
            side_effect=AssertionError("HTML must not be generated on live refresh"),
        ):
            bundle = render_bundles._compute_list_render(
                _make_list_with_cycle_and_prev(), include_html=False
            )

        self.assertIsNotNone(bundle)
        self.assertIsNone(bundle.html)
        self.assertEqual(bundle.message["view"], "list")
        self.assertTrue(bundle.message["nodes"])

    def test_tree_visualization_bounds_live_traversal_re_walk(self):
        """Ensure the traversal-order re-walk is capped at the extraction limit."""

        from LLDB_Formatters.rendering import render_bundles

        captured = {}
        real_factory = render_bundles.create_tree_traversal_strategy

        class _CapturingStrategy:
            def ordered_addresses(self, root_ptr, max_items=None):
                captured["max_items"] = max_items
                return []

        def fake_factory(name, default_mode=None):
            _, resolved_name = real_factory(name, default_mode=default_mode)
            return _CapturingStrategy(), resolved_name

        with patch.object(
            render_bundles,
            "create_tree_traversal_strategy",
            side_effect=fake_factory,
        ):
            html = generate_tree_visualization_html(
                _make_tree(), traversal_name="preorder"
            )

        self.assertIsNotNone(html)
        self.assertEqual(captured["max_items"], g_config.visualization_max_nodes)

    def test_tree_visualization_html_embeds_structural_layout_metadata(self):
        """Ensure tree HTML embeds edge slots and layout coordinates."""

        html = generate_tree_visualization_html(
            _make_complex_tree(), traversal_name="preorder"
        )

        self.assertIsNotNone(html)
        self.assertIn('"slot": "left"', html)
        self.assertIn('"slot": "right"', html)
        self.assertIn('"x": 0', html)
        self.assertIn('"y": 0', html)

    def test_graph_visualization_html_marks_undirected_mode(self):
        """Ensure graph HTML reports undirected mode explicitly."""

        html = generate_graph_visualization_html(_make_graph(), directed=False)

        self.assertIsNotNone(html)
        self.assertIn('"directed": false', html)
        self.assertIn("initGraphVisualizer", html)
        self.assertIn("<th>Mode</th><td>Undirected</td>", html)

    def test_tree_visualization_html_escapes_variable_and_type_names(self):
        """Ensure tree HTML escapes variable and type names before rendering."""

        tree_value = _make_tree()
        tree_value._name = 'tree<script>alert("x")</script>'
        tree_value._type_name = 'MyBinaryTree<Foo<int> & "quoted">'

        html = generate_tree_visualization_html(tree_value)

        self.assertIsNotNone(html)
        self.assertIn("tree&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", html)
        self.assertIn(
            "MyBinaryTree&lt;Foo&lt;int&gt; &amp; &quot;quoted&quot;&gt;", html
        )
        self.assertNotIn('tree<script>alert("x")</script>', html)

    def test_list_visualization_html_escapes_script_breakout_sequences_in_json(self):
        """Ensure JSON payloads cannot terminate the surrounding script tag."""

        node = MockSBValue(
            children={
                "value": MockSBValue("</script><div>boom</div>"),
                "next": _null_pointer("next"),
            },
            name="node1",
            address=0x4100,
            type_name="Node<string>",
        )
        list_value = MockSBValue(
            children={"head": node, "size": MockSBValue(1)},
            name="dangerous_list",
            type_name="MyList<std::string>",
        )

        html = generate_list_visualization_html(list_value)

        self.assertIsNotNone(html)
        self.assertIn(
            "\\u003c/script\\u003e\\u003cdiv\\u003eboom\\u003c/div\\u003e", html
        )
        self.assertNotIn("</script><div>boom</div>", html)

    def test_generate_html_rejects_template_paths_outside_template_directory(self):
        """Ensure template rendering rejects attempts to escape the template base directory."""

        with self.assertRaisesRegex(HtmlGenerationError, "escaped base directory"):
            _generate_html("../escape_attempt.html", {})

    def test_list_visualization_html_respects_visualization_node_limit(self):
        """Ensure list visualization extraction honors the dedicated node cap."""

        original_limit = g_config.visualization_max_nodes
        g_config.visualization_max_nodes = 1
        try:
            html = generate_list_visualization_html(_make_list_with_cycle_and_prev())
        finally:
            g_config.visualization_max_nodes = original_limit

        self.assertIsNotNone(html)
        self.assertIn("<th>Truncated</th><td>Yes</td>", html)
        self.assertEqual(html.count('"index":'), 1)

    def test_generate_html_reports_unreplaced_placeholders(self):
        """Ensure raw template generation reports unreplaced placeholders."""

        with self.assertRaisesRegex(
            HtmlGenerationError,
            r"unreplaced placeholders: __TYPE_INFO_HTML__",
        ):
            _generate_html("tree_visualizer_svg.html", {"__TREE_PAYLOAD__": "[]"})

    def test_template_loading_uses_mtime_cache(self):
        """Ensure visualizer templates are cached between render passes."""

        web_visualizer_module._TEMPLATE_FILE_CACHE.clear()
        try:
            with patch("builtins.open", wraps=open) as open_mock:
                first = web_visualizer_module._load_template_file(
                    "list_visualizer_svg.html"
                )
                second = web_visualizer_module._load_template_file(
                    "list_visualizer_svg.html"
                )

            self.assertEqual(first, second)
            self.assertEqual(open_mock.call_count, 1)
        finally:
            web_visualizer_module._TEMPLATE_FILE_CACHE.clear()

    def test_generate_list_visualization_html_can_reuse_pre_extracted_data(self):
        """Ensure list HTML generation can reuse a pre-extracted structure."""

        list_value = _make_list_with_cycle_and_prev()
        extraction = extract_linear_structure(list_value)

        with patch(
            "LLDB_Formatters.rendering.render_bundles.extract_structure_model",
            side_effect=AssertionError("unexpected second extraction"),
        ):
            html = generate_list_visualization_html(
                list_value, extracted_list=extraction
            )

        self.assertIsNotNone(html)
        self.assertIn('"kind": "cycle"', html)

    def test_list_visualization_html_routes_through_schema_renderer(self):
        """Ensure list HTML generation consumes a serialized schema payload."""

        list_value = _make_list_with_cycle_and_prev()
        extraction = extract_linear_structure(list_value)
        renderer_payload = {
            "nodes_data": [
                {
                    "id": "0x10",
                    "label": "schema-list-node",
                    "value": "schema-list-node",
                    "address": "0x10",
                    "index": 0,
                }
            ],
            "edges_data": [],
            "traversal_order": ["0x10"],
            "list_size": 1,
            "is_doubly_linked": False,
            "cycle_detected": False,
            "truncated": False,
        }

        with patch(
            "LLDB_Formatters.rendering.render_bundles.build_list_renderer_payload_from_schema",
            return_value=renderer_payload,
        ) as bridge:
            html = generate_list_visualization_html(
                list_value, extracted_list=extraction
            )

        self.assertIsNotNone(html)
        schema_payload = bridge.call_args.args[0]
        self.assertEqual(schema_payload["structure_kind"], "linear")
        self.assertEqual(schema_payload["display_name"], "cycle_list")
        self.assertIn("schema-list-node", html)

    def test_tree_visualization_html_routes_through_schema_renderer(self):
        """Ensure tree HTML generation consumes a serialized schema payload."""

        renderer_payload = {
            "nodes_data": [
                {
                    "id": "0x1200",
                    "label": "schema-tree-node",
                    "value": "schema-tree-node",
                    "title": "schema-tree-node",
                    "address": "0x1200",
                    "depth": 0,
                    "x": 0,
                    "y": 0,
                }
            ],
            "edges_data": [],
            "root_address": "0x1200",
            "tree_size": 1,
            "child_mode": "binary",
        }

        with patch(
            "LLDB_Formatters.rendering.render_bundles.build_tree_renderer_payload_from_schema",
            return_value=renderer_payload,
        ) as bridge:
            html = generate_tree_visualization_html(
                _make_tree(), traversal_name="inorder"
            )

        self.assertIsNotNone(html)
        schema_payload = bridge.call_args.args[0]
        self.assertEqual(schema_payload["structure_kind"], "tree")
        self.assertEqual(schema_payload["metadata"]["root_address"], "0x1200")
        self.assertIn(0x1200, bridge.call_args.kwargs["traversal_order"])
        self.assertIn("schema-tree-node", html)

    def test_graph_visualization_html_routes_through_schema_renderer(self):
        """Ensure graph HTML generation consumes a serialized schema payload."""

        renderer_payload = {
            "nodes_data": [
                {
                    "id": "0x2100",
                    "label": "schema-graph-node",
                    "title": "schema-graph-node",
                    "address": "0x2100",
                }
            ],
            "edges_data": [],
            "num_nodes": 1,
            "num_edges": 0,
            "directed": False,
        }

        with patch(
            "LLDB_Formatters.rendering.render_bundles.build_graph_renderer_payload_from_schema",
            return_value=renderer_payload,
        ) as bridge:
            html = generate_graph_visualization_html(_make_graph(), directed=False)

        self.assertIsNotNone(html)
        schema_payload = bridge.call_args.args[0]
        self.assertEqual(schema_payload["structure_kind"], "graph")
        self.assertEqual(schema_payload["metadata"]["num_nodes"], 2)
        self.assertFalse(bridge.call_args.kwargs["directed"])
        self.assertIn("schema-graph-node", html)

    def test_list_visualization_html_supports_custom_extractor_models(self):
        """Ensure list HTML generation can consume plugin custom extractors."""

        plugin = register_plugin("unit_test_web_list_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginWebList<int>"

        def extractor(value):
            return ExtractedLinearStructure(
                diagnostics=ExtractionDiagnostics("linear"),
                size=2,
                nodes=[
                    LinearNode(address=0x10, value="10", next_address=0x20),
                    LinearNode(address=0x20, value="20", next_address=0),
                ],
            )

        register_structure_extractor(
            "unit_test_web_list",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )

        html = generate_list_visualization_html(
            MockSBValue(name="plugin_list", type_name="PluginWebList<int>")
        )

        self.assertIsNotNone(html)
        self.assertIn('"label": "10"', html)
        self.assertIn('"label": "20"', html)

    def test_tree_visualization_html_supports_custom_extractor_models(self):
        """Ensure tree HTML generation can consume plugin custom extractors."""

        plugin = register_plugin("unit_test_web_tree_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginWebTree<int>"

        def extractor(value):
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

        register_structure_extractor(
            "unit_test_web_tree",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )

        html = generate_tree_visualization_html(
            MockSBValue(name="plugin_tree", type_name="PluginWebTree<int>"),
            traversal_name="inorder",
        )

        self.assertIsNotNone(html)
        self.assertIn("<th>Root Address</th><td>0x20</td>", html)
        self.assertIn('"value": "1", "order": 1', html)
        self.assertIn('"value": "2", "order": 2', html)
        self.assertIn('"value": "3", "order": 3', html)
        self.assertIn('"slot": "left"', html)
        self.assertIn("<th>Traversal</th><td>inorder</td>", html)

    def test_graph_visualization_html_supports_custom_extractor_models(self):
        """Ensure graph HTML generation can consume plugin custom extractors."""

        plugin = register_plugin("unit_test_web_graph_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginWebGraph<int>"

        def extractor(value):
            return ExtractedGraphStructure(
                diagnostics=ExtractionDiagnostics("graph"),
                num_nodes=2,
                num_edges=1,
                nodes=[
                    GraphNode(address=0x10, value="10", neighbors=[0x20]),
                    GraphNode(address=0x20, value="20"),
                ],
                edges=[GraphEdge(source=0x10, target=0x20)],
            )

        register_structure_extractor(
            "unit_test_web_graph",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )

        html = generate_graph_visualization_html(
            MockSBValue(name="plugin_graph", type_name="PluginWebGraph<int>")
        )

        self.assertIsNotNone(html)
        self.assertIn('"from": "0x10"', html)
        self.assertIn('"to": "0x20"', html)


if __name__ == "__main__":
    unittest.main()
