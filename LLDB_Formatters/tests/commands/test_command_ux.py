# ============================================================================ #
"""
Unit tests for command-line UX around Pretty LLDB debugger commands.

This module verifies usage strings, shared error handling, traversal and mode
validation, quoted variable support, and registry and configuration behavior
exposed through debugger-facing commands.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import tempfile
import unittest
from unittest.mock import Mock, patch
import json

import LLDB_Formatters as formatter_package
from LLDB_Formatters.plugins import registry as registry_module
from LLDB_Formatters.commands.config_command import formatter_config_command
from LLDB_Formatters.core.config import g_config
from LLDB_Formatters.commands.diagnostics import formatter_explain_command
from LLDB_Formatters.core.extraction import (
    ExtractedGraphStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    TreeEdge,
    TreeNode,
)
from LLDB_Formatters.formatters.graph import export_graph_command
from LLDB_Formatters.commands.json_export import formatter_export_json_command
from LLDB_Formatters.plugins.api import register_plugin, register_structure_extractor
from LLDB_Formatters.schema.snapshot import (
    SchemaSnapshotResult,
    UnsupportedSchemaModelError,
)
from LLDB_Formatters.core.structure_models import StructureModel
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from LLDB_Formatters.formatters.tree import (
    _render_pptree,
    export_tree_command,
    pptree_command,
    pptree_preorder_command,
)
from LLDB_Formatters.rendering.web_visualizer import (
    HtmlGenerationError,
    export_graph_web_command,
    export_list_web_command,
    export_tree_web_command,
)


class MockResult:
    """Collect command output messages and errors for debugger command tests."""

    def __init__(self):
        """Initialize an empty command result collector."""

        self.messages = []
        self.error = None

    def AppendMessage(self, message):
        """Record one emitted command message."""

        self.messages.append(message)

    def SetError(self, error):
        """Record the terminal error reported by the command."""

        self.error = error


def _make_debugger(
    frame_valid=True,
    values=None,
    value_paths=None,
    target_valid=True,
    process_valid=True,
    thread_valid=True,
):
    """Build a debugger mock with configurable execution-context validity."""

    if values is None:
        values = {}
    if value_paths is None:
        value_paths = {}

    frame = Mock()
    frame.IsValid.return_value = frame_valid
    frame.FindVariable.side_effect = lambda variable_name: values.get(variable_name)
    frame.GetValueForVariablePath.side_effect = lambda variable_name: value_paths.get(
        variable_name
    )

    thread = Mock()
    thread.IsValid.return_value = thread_valid
    thread.GetSelectedFrame.return_value = frame

    process = Mock()
    process.IsValid.return_value = process_valid
    process.GetSelectedThread.return_value = thread

    target = Mock()
    target.IsValid.return_value = target_valid
    target.GetProcess.return_value = process

    debugger = Mock()
    debugger.GetSelectedTarget.return_value = target
    return debugger


def _make_right_skewed_tree(depth):
    """Build a right-skewed mock tree used by deep traversal tests."""

    current = None
    for value in range(depth, 0, -1):
        current = MockSBValue(
            value,
            {"left": None, "right": current, "value": MockSBValue(value)},
        )
    return current


def _make_plugin_tree_extraction():
    """Build a normalized binary tree model without live LLDB node pointers."""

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


class TestCommandUX(unittest.TestCase):
    """Verify debugger command usage, validation, and shared UX behavior."""

    def test_formatter_registry_load_order_shows_synthetics_before_summaries(self):
        """Ensure formatter registration loads synthetics before summaries."""

        ordered_items = formatter_package._iter_formatter_registry_in_load_order()

        self.assertTrue(any(item["type"] == "synthetic" for item in ordered_items))
        self.assertTrue(any(item["type"] == "summary" for item in ordered_items))

        seen_summary = False
        for item in ordered_items:
            if item["type"] == "summary":
                seen_summary = True
            if item["type"] == "synthetic":
                self.assertFalse(seen_summary)

    def test_formatter_registry_ignores_duplicate_entries(self):
        """Ensure duplicate registry entries are ignored after first registration."""

        original_size = len(registry_module.FORMATTER_REGISTRY)
        entry = {
            "type": "summary",
            "regex": "^DuplicateType$",
            "function_path": "LLDB_Formatters.fake.duplicate",
            "description": "Duplicate test entry",
        }
        try:
            registry_module._register_formatter(entry)
            registry_module._register_formatter(dict(entry))
            self.assertEqual(len(registry_module.FORMATTER_REGISTRY), original_size + 1)
        finally:
            del registry_module.FORMATTER_REGISTRY[original_size:]

    def test_plugin_command_registry_is_attached_with_aliases(self):
        """Ensure plugin command entries are installed during LLDB initialization."""

        original_size = len(registry_module.COMMAND_REGISTRY)
        try:
            registry_module.register_command_binding(
                "unit_plugin_command",
                "LLDB_Formatters.tests.support.fixtures.fake_plugin.unit_command",
                aliases=("upcmd",),
                source_plugin="UnitPlugin",
            )
            debugger = Mock()

            formatter_package._register_plugin_commands(debugger)

            debugger.HandleCommand.assert_any_call(
                "command script add -f "
                "LLDB_Formatters.tests.support.fixtures.fake_plugin.unit_command "
                "unit_plugin_command"
            )
            debugger.HandleCommand.assert_any_call(
                "command alias upcmd unit_plugin_command"
            )
        finally:
            del registry_module.COMMAND_REGISTRY[original_size:]

    def test_formatter_explain_usage_is_specific(self):
        """Ensure formatter_explain reports a precise usage string."""

        result = MockResult()

        formatter_explain_command(_make_debugger(), "", result, {})

        self.assertEqual(result.error, "Usage: formatter_explain <variable>")

    def test_export_graph_usage_is_specific(self):
        """Ensure export_graph reports a precise usage string."""

        result = MockResult()

        export_graph_command(_make_debugger(), "", result, {})

        self.assertEqual(
            result.error,
            "Usage: export_graph <variable> [file.dot] [directed|undirected]",
        )

    def test_webgraph_usage_is_specific(self):
        """Ensure webgraph reports a precise usage string."""

        result = MockResult()

        export_graph_web_command(_make_debugger(), "", result, {})

        self.assertEqual(
            result.error, "Usage: webgraph <variable> [directed|undirected]"
        )

    def test_webtree_usage_is_specific(self):
        """Ensure webtree reports a precise usage string."""

        result = MockResult()

        export_tree_web_command(_make_debugger(), "", result, {})

        self.assertEqual(
            result.error, "Usage: webtree <variable> [preorder|inorder|postorder]"
        )

    def test_pptree_usage_is_specific(self):
        """Ensure pptree reports a precise usage string."""

        result = MockResult()

        pptree_command(_make_debugger(), "", result, {})

        self.assertEqual(
            result.error, "Usage: pptree <variable> [preorder|inorder|postorder]"
        )

    def test_graph_commands_validate_mode_argument(self):
        """Ensure graph commands reject unsupported rendering modes."""

        graph_value = MockSBValue(
            children={
                "nodes": MockSBValueContainer([]),
                "num_nodes": MockSBValue(0),
                "num_edges": MockSBValue(0),
            },
            name="my_graph",
            type_name="MyGraph<int>",
        )
        debugger = _make_debugger(values={"my_graph": graph_value})

        for command_fn, command_text in [
            (export_graph_command, "my_graph graph.dot sideways"),
            (export_graph_web_command, "my_graph sideways"),
        ]:
            with self.subTest(command=command_fn.__name__):
                result = MockResult()
                command_fn(debugger, command_text, result, {})
                self.assertIn("Invalid graph mode 'sideways'.", result.error)

    def test_webtree_validates_traversal_argument(self):
        """Ensure webtree rejects unsupported traversal names."""

        tree_value = MockSBValue(
            children={"root": MockSBValue(0, is_pointer=True), "size": MockSBValue(0)},
            name="my_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"my_tree": tree_value})
        result = MockResult()

        export_tree_web_command(debugger, "my_tree sideways", result, {})

        self.assertIn("Invalid tree traversal 'sideways'.", result.error)

    def test_export_tree_validates_traversal_argument(self):
        """Ensure export_tree rejects unsupported traversal names."""

        tree_value = MockSBValue(
            children={"root": MockSBValue(0, is_pointer=True), "size": MockSBValue(0)},
            name="my_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"my_tree": tree_value})
        result = MockResult()

        export_tree_command(debugger, "my_tree tree.dot sideways", result, {})

        self.assertIn("Invalid tree traversal 'sideways'.", result.error)

    def test_pptree_accepts_optional_traversal_argument(self):
        """Ensure pptree forwards a valid optional traversal argument."""

        tree_value = MockSBValue(
            children={"root": MockSBValue(0, is_pointer=True), "size": MockSBValue(0)},
            name="my_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"my_tree": tree_value})
        result = MockResult()

        with patch("LLDB_Formatters.formatters.tree._render_pptree") as render_mock:
            pptree_command(debugger, "my_tree inorder", result, {})

        self.assertIsNone(result.error)
        render_mock.assert_called_once_with(tree_value, result, "inorder")

    def test_pptree_validates_optional_traversal_argument(self):
        """Ensure pptree rejects unsupported optional traversal names."""

        tree_value = MockSBValue(
            children={"root": MockSBValue(0, is_pointer=True), "size": MockSBValue(0)},
            name="my_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"my_tree": tree_value})
        result = MockResult()

        pptree_command(debugger, "my_tree sideways", result, {})

        self.assertIn("Invalid tree traversal 'sideways'.", result.error)

    def test_pptree_preorder_handles_very_deep_trees_without_recursion_errors(self):
        """Ensure preorder pretty-printing handles very deep trees iteratively."""

        depth = 1100
        original_depth_limit = g_config.tree_max_depth
        g_config.tree_max_depth = depth + 2
        try:
            tree_value = MockSBValue(
                children={
                    "root": _make_right_skewed_tree(depth),
                    "size": MockSBValue(depth),
                },
                name="deep_tree",
                type_name="MyBinaryTree<int>",
            )
            debugger = _make_debugger(values={"deep_tree": tree_value})
            result = MockResult()

            pptree_preorder_command(debugger, "deep_tree", result, {})
        finally:
            g_config.tree_max_depth = original_depth_limit

        self.assertIsNone(result.error)
        self.assertTrue(result.messages)
        self.assertIn("MyBinaryTree<int>", result.messages[0])
        self.assertIn("1100", result.messages[-1])

    def test_pptree_preorder_respects_no_color(self):
        """Ensure preorder pretty-printing omits ANSI codes when NO_COLOR is set."""

        leaf = MockSBValue(
            1,
            {
                "left": MockSBValue(0, is_pointer=True),
                "right": MockSBValue(0, is_pointer=True),
                "value": MockSBValue(1),
            },
        )
        tree_value = MockSBValue(
            children={
                "root": MockSBValue(
                    2,
                    {
                        "left": leaf,
                        "right": MockSBValue(0, is_pointer=True),
                        "value": MockSBValue(2),
                    },
                ),
                "size": MockSBValue(2),
            },
            name="my_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"my_tree": tree_value})
        result = MockResult()

        with patch.dict(
            "os.environ",
            {"TERM_PROGRAM": "vscode", "NO_COLOR": "1"},
            clear=False,
        ):
            pptree_preorder_command(debugger, "my_tree", result, {})

        rendered = "\n".join(result.messages)
        self.assertIsNone(result.error)
        self.assertNotIn("\x1b[", rendered)

    def test_pptree_preorder_supports_custom_extractor_models(self):
        """Ensure pptree can draw plugin-provided tree models."""

        extraction = _make_plugin_tree_extraction()
        tree_value = MockSBValue(name="plugin_tree", type_name="PluginTree<int>")
        result = MockResult()

        with patch(
            "LLDB_Formatters.formatters.tree.extract_structure_model",
            return_value=StructureModel("unit_test_tree", "tree", extraction),
        ):
            _render_pptree(tree_value, result, "preorder")

        rendered = "\n".join(result.messages)
        self.assertIsNone(result.error)
        self.assertIn("PluginTree<int>", result.messages[0])
        self.assertIn("2", rendered)
        self.assertIn("1", rendered)
        self.assertIn("3", rendered)

    def test_pptree_inorder_supports_custom_extractor_models(self):
        """Ensure pptree can linearize plugin-provided tree models."""

        extraction = _make_plugin_tree_extraction()
        tree_value = MockSBValue(name="plugin_tree", type_name="PluginTree<int>")
        result = MockResult()

        with patch(
            "LLDB_Formatters.formatters.tree.extract_structure_model",
            return_value=StructureModel("unit_test_tree", "tree", extraction),
        ):
            _render_pptree(tree_value, result, "inorder")

        self.assertIsNone(result.error)
        self.assertEqual(result.messages[-1], "[1 -> 2 -> 3]")

    def test_formatter_config_usage_is_normalized(self):
        """Ensure formatter_config reports a normalized usage string."""

        result = MockResult()

        formatter_config_command(None, "summary_max_items 10 extra", result, {})

        self.assertEqual(
            result.error, "Usage: formatter_config [<setting_name> [<value>]]"
        )

    def test_formatter_config_can_inspect_single_setting(self):
        """Ensure formatter_config can inspect one setting with metadata."""

        result = MockResult()

        formatter_config_command(None, "summary_max_items", result, {})

        rendered = "\n".join(result.messages)
        self.assertIn("summary_max_items = 30", rendered)
        self.assertIn("Type: integer", rendered)
        self.assertIn("Usage: formatter_config summary_max_items <integer>", rendered)

    def test_formatter_config_can_reset_defaults(self):
        """Ensure formatter_config can reset settings back to defaults."""

        set_result = MockResult()
        formatter_config_command(None, "summary_max_items 12", set_result, {})

        reset_result = MockResult()
        formatter_config_command(None, "reset", reset_result, {})

        inspect_result = MockResult()
        formatter_config_command(None, "summary_max_items", inspect_result, {})

        self.assertEqual(set_result.messages, ["Set summary_max_items -> 12"])
        self.assertEqual(
            reset_result.messages, ["Reset formatter settings to defaults."]
        )
        self.assertIn("summary_max_items = 30", "\n".join(inspect_result.messages))

    def test_invalid_execution_context_is_shared_across_commands(self):
        """Ensure commands share the same invalid-context error message."""

        debugger = _make_debugger(target_valid=False)
        commands = [
            (formatter_explain_command, "formatter_explain my_tree"),
            (formatter_export_json_command, "my_tree"),
            (pptree_command, "my_tree"),
            (pptree_preorder_command, "my_tree"),
            (export_tree_command, "my_tree tree.dot"),
            (export_graph_command, "my_graph graph.dot"),
            (export_tree_web_command, "my_tree"),
        ]

        for command_fn, command_text in commands:
            with self.subTest(command=command_fn.__name__):
                result = MockResult()
                command_fn(debugger, command_text, result, {})
                self.assertEqual(
                    result.error, "Cannot execute command: no selected frame."
                )

    def test_missing_variable_message_is_shared_across_commands(self):
        """Ensure commands share the same missing-variable error message."""

        debugger = _make_debugger(values={})
        commands = [
            (formatter_explain_command, "missing"),
            (formatter_export_json_command, "missing"),
            (pptree_command, "missing"),
            (pptree_preorder_command, "missing"),
            (export_tree_command, "missing out.dot"),
            (export_graph_command, "missing out.dot"),
            (export_list_web_command, "missing"),
        ]

        for command_fn, command_text in commands:
            with self.subTest(command=command_fn.__name__):
                result = MockResult()
                command_fn(debugger, command_text, result, {})
                self.assertEqual(result.error, "Could not find variable 'missing'.")

    def test_commands_support_quoted_variable_names(self):
        """Ensure commands can resolve variables referenced with quoted names."""

        tree_value = MockSBValue(
            children={"root": MockSBValue(0, is_pointer=True), "size": MockSBValue(0)},
            name="quoted tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"quoted tree": tree_value})
        result = MockResult()

        formatter_explain_command(debugger, '"quoted tree"', result, {})

        self.assertIsNone(result.error)
        self.assertTrue(result.messages)
        self.assertIn("Formatter explanation for 'quoted tree'", result.messages[0])

    def test_commands_support_value_paths_when_plain_lookup_misses(self):
        """Ensure commands can resolve dotted and indexed LLDB value paths."""

        node = MockSBValue(
            children={"value": MockSBValue(10), "next": None},
            type_name="MyListNode<int>",
            address=0x10,
        )
        list_value = MockSBValue(
            children={"head": node, "size": MockSBValue(1)},
            name="member",
            type_name="MyLinkedList<int>",
        )
        debugger = _make_debugger(value_paths={"owner.member": list_value})
        result = MockResult()

        formatter_export_json_command(debugger, "owner.member", result, {})

        self.assertIsNone(result.error)
        payload = json.loads(result.messages[0])
        self.assertEqual(payload["display_name"], "owner.member")
        self.assertEqual([item["value"] for item in payload["items"]], ["10"])

    def test_web_commands_report_template_generation_errors(self):
        """Ensure broken visualizer templates fail as command errors."""

        node = MockSBValue(
            children={"value": MockSBValue(10), "next": None},
            type_name="MyListNode<int>",
            address=0x10,
        )
        list_value = MockSBValue(
            children={"head": node, "size": MockSBValue(1)},
            name="my_list",
            type_name="MyLinkedList<int>",
        )
        debugger = _make_debugger(values={"my_list": list_value})
        result = MockResult()

        with patch(
            "LLDB_Formatters.rendering.render_bundles._generate_html",
            side_effect=HtmlGenerationError("template boom"),
        ):
            export_list_web_command(debugger, "my_list", result, {})

        self.assertEqual(result.error, "template boom")
        self.assertEqual(result.messages, [])

    def test_formatter_export_json_reports_usage_for_extra_arguments(self):
        """Ensure formatter_export_json rejects unexpected extra arguments."""

        result = MockResult()

        formatter_export_json_command(
            _make_debugger(), "my_list out.json extra", result, {}
        )

        self.assertEqual(
            result.error, "Usage: formatter_export_json <variable> [file.json]"
        )

    def test_formatter_export_json_uses_snapshot_result_errors(self):
        """Ensure JSON export keeps UX stable over the snapshot bridge."""

        value = MockSBValue(name="broken_graph", type_name="BrokenGraph<int>")
        debugger = _make_debugger(values={"broken_graph": value})
        result = MockResult()

        with patch(
            "LLDB_Formatters.commands.json_export.build_schema_snapshot_result",
            return_value=SchemaSnapshotResult(
                error=UnsupportedSchemaModelError("no graph", structure_kind="graph")
            ),
        ):
            formatter_export_json_command(debugger, "broken_graph", result, {})

        self.assertEqual(result.error, "Graph layout is unsupported.")

    def test_formatter_export_json_prints_schema_payload(self):
        """Ensure formatter_export_json can emit JSON directly to the command result."""

        node2 = MockSBValue(
            children={"value": MockSBValue(20), "next": None},
            type_name="MyListNode<int>",
            address=0x20,
        )
        node1 = MockSBValue(
            children={"value": MockSBValue(10), "next": node2},
            type_name="MyListNode<int>",
            address=0x10,
        )
        list_value = MockSBValue(
            children={"head": node1, "size": MockSBValue(2)},
            name="my_list",
            type_name="MyLinkedList<int>",
        )
        debugger = _make_debugger(values={"my_list": list_value})
        result = MockResult()

        formatter_export_json_command(debugger, "my_list", result, {})

        self.assertIsNone(result.error)
        payload = json.loads(result.messages[0])
        self.assertEqual(payload["schema_version"], "0.1.0")
        self.assertEqual(payload["structure_kind"], "linear")
        self.assertEqual(payload["display_name"], "my_list")
        self.assertEqual(payload["identity"]["display_name"], "my_list")
        self.assertIn("snapshot-diff", payload["capabilities"])
        self.assertEqual([item["value"] for item in payload["items"]], ["10", "20"])
        self.assertEqual(payload["items"][0]["id"], "linear:0x10")
        self.assertEqual(payload["items"][0]["id_stability"], "address")

    def test_formatter_export_json_writes_schema_payload_to_file(self):
        """Ensure formatter_export_json writes JSON when an output path is provided."""

        tree_value = MockSBValue(
            children={"root": MockSBValue(0, is_pointer=True), "size": MockSBValue(0)},
            name="empty_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"empty_tree": tree_value})
        result = MockResult()

        with tempfile.NamedTemporaryFile(suffix=".json") as tmp_file:
            formatter_export_json_command(
                debugger, f"empty_tree {tmp_file.name}", result, {}
            )
            tmp_file.seek(0)
            payload = json.loads(tmp_file.read().decode("utf-8"))

        self.assertIsNone(result.error)
        self.assertIn("Successfully exported JSON", result.messages[0])
        self.assertEqual(payload["structure_kind"], "tree")
        self.assertTrue(payload["metadata"]["is_empty"])

    def test_tree_commands_report_empty_tree_consistently(self):
        tree_value = MockSBValue(
            children={"root": MockSBValue(0, is_pointer=True), "size": MockSBValue(0)},
            name="empty_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"empty_tree": tree_value})

        for command_fn, command_text in [
            (pptree_preorder_command, "empty_tree"),
            (export_tree_command, "empty_tree tree.dot"),
        ]:
            with self.subTest(command=command_fn.__name__):
                result = MockResult()
                command_fn(debugger, command_text, result, {})
                self.assertEqual(result.messages, ["Tree is empty."])
                self.assertIsNone(result.error)

    def test_tree_commands_report_unsupported_layout_consistently(self):
        tree_value = MockSBValue(
            children={"size": MockSBValue(0)},
            name="broken_tree",
            type_name="MyBinaryTree<int>",
        )
        debugger = _make_debugger(values={"broken_tree": tree_value})

        for command_fn, command_text in [
            (pptree_preorder_command, "broken_tree"),
            (export_tree_command, "broken_tree tree.dot"),
            (export_tree_web_command, "broken_tree"),
        ]:
            with self.subTest(command=command_fn.__name__):
                result = MockResult()
                command_fn(debugger, command_text, result, {})
                self.assertEqual(result.error, "Tree layout is unsupported.")

    def test_formatter_help_respects_no_color(self):
        result = MockResult()

        with patch.dict(
            "os.environ",
            {"TERM_PROGRAM": "vscode", "NO_COLOR": "1"},
            clear=False,
        ):
            formatter_package.formatter_help_command(None, "", result, {})

        rendered = "\n".join(result.messages)
        self.assertNotIn("\x1b[", rendered)
        self.assertIn("formatter_plugins", rendered)

    def test_formatter_types_lists_registrations_without_color(self):
        result = MockResult()

        with patch.dict(
            "os.environ",
            {"TERM_PROGRAM": "vscode", "NO_COLOR": "1"},
            clear=False,
        ):
            formatter_package.formatter_types_command(None, "", result, {})

        rendered = "\n".join(result.messages)
        self.assertNotIn("\x1b[", rendered)
        self.assertIn("Synthetic providers:", rendered)
        self.assertIn("Summary providers:", rendered)
        self.assertIn("Registered type formatters", rendered)

    def test_export_graph_reports_empty_graph_consistently(self):
        graph_value = MockSBValue(
            children={
                "nodes": MockSBValueContainer([]),
                "num_nodes": MockSBValue(0),
                "num_edges": MockSBValue(0),
            },
            name="empty_graph",
            type_name="MyGraph<int>",
        )
        debugger = _make_debugger(values={"empty_graph": graph_value})
        result = MockResult()

        export_graph_command(debugger, "empty_graph graph.dot", result, {})

        self.assertEqual(result.messages, ["Graph is empty."])
        self.assertIsNone(result.error)

    def test_graph_commands_report_unsupported_layout_consistently(self):
        graph_value = MockSBValue(
            children={"num_nodes": MockSBValue(0)},
            name="broken_graph",
            type_name="MyGraph<int>",
        )
        debugger = _make_debugger(values={"broken_graph": graph_value})

        for command_fn, command_text in [
            (export_graph_command, "broken_graph graph.dot"),
            (export_graph_web_command, "broken_graph"),
        ]:
            with self.subTest(command=command_fn.__name__):
                result = MockResult()
                command_fn(debugger, command_text, result, {})
                self.assertEqual(result.error, "Graph layout is unsupported.")

    def test_export_tree_supports_custom_extractor_models(self):
        """Ensure export_tree can annotate plugin-provided tree models."""

        plugin = register_plugin("unit_test_export_tree_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginExportTree<int>"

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
            "unit_test_export_tree",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        tree_value = MockSBValue(name="plugin_tree", type_name="PluginExportTree<int>")
        debugger = _make_debugger(values={"plugin_tree": tree_value})

        with tempfile.TemporaryDirectory(dir=".") as tmpdir:
            output_path = f"{tmpdir}/tree.dot"
            result = MockResult()
            export_tree_command(
                debugger, f"plugin_tree {output_path} inorder", result, {}
            )
            with open(output_path, "r", encoding="utf-8") as dot_file:
                dot_content = dot_file.read()

        self.assertIsNone(result.error)
        self.assertIn("Successfully exported tree", "\n".join(result.messages))
        self.assertIn('Node_0x10 [label="1: 1"];', dot_content)
        self.assertIn('Node_0x20 [label="2: 2"];', dot_content)
        self.assertIn('Node_0x30 [label="3: 3"];', dot_content)
        self.assertIn("Node_0x20:sw -> Node_0x10:n;", dot_content)
        self.assertIn("Node_0x20:se -> Node_0x30:n;", dot_content)

    def test_export_graph_supports_custom_extractor_models(self):
        """Ensure export_graph can render plugin-provided graph models."""

        plugin = register_plugin("unit_test_export_graph_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginExportGraph<int>"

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
            "unit_test_export_graph",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        graph_value = MockSBValue(
            name="plugin_graph", type_name="PluginExportGraph<int>"
        )
        debugger = _make_debugger(values={"plugin_graph": graph_value})

        with tempfile.TemporaryDirectory(dir=".") as tmpdir:
            output_path = f"{tmpdir}/graph.dot"
            result = MockResult()
            export_graph_command(debugger, f"plugin_graph {output_path}", result, {})
            with open(output_path, "r", encoding="utf-8") as dot_file:
                dot_content = dot_file.read()

        self.assertIsNone(result.error)
        self.assertIn(
            "Successfully exported directed graph", "\n".join(result.messages)
        )
        self.assertIn('Node_0x10 [label="10"];', dot_content)
        self.assertIn('Node_0x20 [label="20"];', dot_content)
        self.assertIn("Node_0x10 -> Node_0x20;", dot_content)


if __name__ == "__main__":
    unittest.main()
