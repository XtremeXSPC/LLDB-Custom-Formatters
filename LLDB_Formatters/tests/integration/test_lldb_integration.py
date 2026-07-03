# ============================================================================ #
"""
Integration tests that exercise Pretty LLDB against a real LLDB session.

This module verifies end-to-end formatter behavior with compiled C++ fixtures,
including summaries, synthetic children, configuration commands, diagnostics,
ABI-specific vector layouts, and DOT export commands.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from LLDB_Formatters.formatters.linear import linear_container_summary_provider
from LLDB_Formatters.formatters.tree import tree_summary_provider
from LLDB_Formatters.tests.support.lldb_integration import (
    EXPECT_REAL_LLDB_ENV,
    RUNTIME_ROOT,
    available_compiler_variants,
    build_fixture,
    classify_lldb_environment_failure,
    classify_vector_abi_from_output,
    require_lldb_batch_launch,
    run_lldb_batch,
    skip_or_fail_lldb_environment,
    strip_ansi,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue

ALGODATASTRUCT_ROOT = Path(
    os.environ.get("ALGODATASTRUCT_ROOT", "/Volumes/LCS.Data/AlgoDataStruct")
)
REQUIRED_VECTOR_ABIS_ENV = "PRETTY_LLDB_REQUIRED_VECTOR_ABIS"
_VECTOR_DATA_ADDRESS_RE = re.compile(r"data = 0x[0-9a-fA-F]+")


class TestLLDBIntegrationHelpers(unittest.TestCase):
    """Verify LLDB integration environment failure classification."""

    def test_classifies_blocked_process_launch_as_environment_skip(self):
        """Ensure sandbox launch failures are not treated as formatter failures."""

        skip_reason = classify_lldb_environment_failure(
            "error: process exited with status -1 (no such process)"
        )

        self.assertEqual(
            skip_reason,
            "LLDB process launch is blocked in the current execution environment.",
        )

    def test_classifies_missing_debugserver_as_environment_skip(self):
        """Ensure missing debugserver is reported as an environment limitation."""

        skip_reason = classify_lldb_environment_failure(
            "error: could not find 'debugserver'. Please ensure it is properly installed."
        )

        self.assertEqual(
            skip_reason,
            "LLDB debugserver is not available in the current execution environment.",
        )

    def test_unknown_lldb_failure_is_not_classified_as_environment_skip(self):
        """Ensure real LLDB failures still surface as test failures."""

        self.assertIsNone(classify_lldb_environment_failure("error: formatter failed"))

    def test_lldb_environment_failures_skip_when_real_lldb_is_not_required(self):
        """Ensure local sandbox limitations remain normal integration skips."""

        with patch.dict(os.environ, {EXPECT_REAL_LLDB_ENV: ""}, clear=False):
            with self.assertRaises(unittest.SkipTest):
                skip_or_fail_lldb_environment("debugserver unavailable")

    def test_lldb_environment_failures_fail_when_real_lldb_is_required(self):
        """Ensure canonical CI cannot pass when real LLDB checks disappear."""

        with patch.dict(os.environ, {EXPECT_REAL_LLDB_ENV: "1"}, clear=False):
            with self.assertRaises(AssertionError):
                skip_or_fail_lldb_environment("debugserver unavailable")

    def test_required_vector_abis_are_parsed_from_environment(self):
        """Ensure CI can declare the vector ABI families it expects to exercise."""

        with patch.dict(
            os.environ,
            {REQUIRED_VECTOR_ABIS_ENV: "libcxx, libstdcxx"},
            clear=False,
        ):
            self.assertEqual(_required_vector_abis(), {"libcxx", "libstdcxx"})

    def test_vector_summary_normalization_removes_process_addresses(self):
        """Ensure cross-ABI summary comparisons ignore process-specific addresses."""

        summary = "size = 4, capacity = 4, data = 0xabc123, [1, 2, 3, 4]"

        self.assertEqual(
            _normalize_vector_summary(summary),
            "size = 4, capacity = 4, data = <address>, [1, 2, 3, 4]",
        )


def _mock_list_canary_observations():
    """Return load-bearing observations for the mock LLDB list scenario."""

    null_next = MockSBValue(
        0,
        is_pointer=True,
        name="next",
        type_name="MyListNode<int> *",
    )
    node3 = MockSBValue(
        children={
            "value": MockSBValue(30, name="value", type_name="int"),
            "next": null_next,
        },
        name="node3",
        type_name="MyListNode<int>",
    )
    node2 = MockSBValue(
        children={
            "value": MockSBValue(20, name="value", type_name="int"),
            "next": MockSBValue(
                pointee=node3,
                name="next",
                type_name="MyListNode<int> *",
            ),
        },
        name="node2",
        type_name="MyListNode<int>",
    )
    node1 = MockSBValue(
        children={
            "value": MockSBValue(10, name="value", type_name="int"),
            "next": MockSBValue(
                pointee=node2,
                name="next",
                type_name="MyListNode<int> *",
            ),
        },
        name="node1",
        type_name="MyListNode<int>",
    )
    value = MockSBValue(
        children={
            "head": MockSBValue(
                pointee=node1,
                name="head",
                type_name="MyListNode<int> *",
            ),
            "size": MockSBValue(3, name="size", type_name="std::size_t"),
        },
        name="my_list",
        type_name="MyList<int>",
    )
    raw_value = value.GetNonSyntheticValue()
    head = raw_value.GetChildMemberWithName("head")
    head_node = head.Dereference()

    return {
        "child_count": raw_value.GetNumChildren(),
        "head_is_nonnull": head.GetValueAsUnsigned() != 0,
        # Anchors the address model: node identity is keyed on pointer values,
        # which must equal the pointee's load address (not its file address).
        "head_points_to_load_address": (
            head.GetValueAsUnsigned() == head_node.GetLoadAddress()
        ),
        "head_value": head_node.GetChildMemberWithName("value").GetValue(),
        "summary": linear_container_summary_provider(value, {}),
        "type_name": raw_value.GetTypeName(),
    }


def _mock_tree_canary_observations():
    """Return load-bearing observations for the mock LLDB binary-tree scenario."""

    def _null_child(name):
        return MockSBValue(0, is_pointer=True, name=name, type_name="MyTreeNode<int> *")

    left = MockSBValue(
        children={
            "value": MockSBValue(1, name="value", type_name="int"),
            "left": _null_child("left"),
            "right": _null_child("right"),
        },
        name="tree_node1",
        type_name="MyTreeNode<int>",
    )
    right = MockSBValue(
        children={
            "value": MockSBValue(3, name="value", type_name="int"),
            "left": _null_child("left"),
            "right": _null_child("right"),
        },
        name="tree_node3",
        type_name="MyTreeNode<int>",
    )
    root = MockSBValue(
        children={
            "value": MockSBValue(2, name="value", type_name="int"),
            "left": MockSBValue(
                pointee=left, name="left", type_name="MyTreeNode<int> *"
            ),
            "right": MockSBValue(
                pointee=right, name="right", type_name="MyTreeNode<int> *"
            ),
        },
        name="tree_root",
        type_name="MyTreeNode<int>",
    )
    value = MockSBValue(
        children={
            "root": MockSBValue(
                pointee=root, name="root", type_name="MyTreeNode<int> *"
            ),
            "size": MockSBValue(3, name="size", type_name="std::size_t"),
        },
        name="my_tree",
        type_name="MyBinaryTree<int>",
    )
    raw_value = value.GetNonSyntheticValue()
    root_ptr = raw_value.GetChildMemberWithName("root")
    root_node = root_ptr.Dereference()
    left_node = root_node.GetChildMemberWithName("left").Dereference()
    right_node = root_node.GetChildMemberWithName("right").Dereference()

    return {
        "child_count": raw_value.GetNumChildren(),
        "left_value": left_node.GetChildMemberWithName("value").GetValue(),
        "right_value": right_node.GetChildMemberWithName("value").GetValue(),
        "root_points_to_load_address": (
            root_ptr.GetValueAsUnsigned() == root_node.GetLoadAddress()
        ),
        "root_value": root_node.GetChildMemberWithName("value").GetValue(),
        "summary": tree_summary_provider(value, {}),
        "type_name": raw_value.GetTypeName(),
    }


def _required_vector_abis():
    """Return vector ABI families that must be observed in this test run."""

    return {
        abi.strip()
        for abi in os.environ.get(REQUIRED_VECTOR_ABIS_ENV, "").split(",")
        if abi.strip()
    }


def _extract_vector_summary(output):
    """Return the formatter summary fragment for `my_vector` from LLDB output."""

    for line in output.splitlines():
        if "my_vector =" in line and "size = 4" in line:
            return line.partition("my_vector =")[2].strip()
    raise AssertionError(f"Could not find my_vector summary in LLDB output:\n{output}")


def _normalize_vector_summary(summary):
    """Remove process-specific addresses from vector summaries for ABI parity."""

    return _VECTOR_DATA_ADDRESS_RE.sub("data = <address>", summary)


class TestLLDBIntegration(unittest.TestCase):
    """Verify end-to-end formatter behavior inside real LLDB sessions."""

    @classmethod
    def setUpClass(cls):
        """Build the shared LLDB smoke-test fixture or skip when unavailable."""

        try:
            cls.binary_path = build_fixture("lldb_smoke.cpp")
        except FileNotFoundError as error:
            skip_or_fail_lldb_environment(
                f"LLDB integration fixture setup failed: {error}"
            )
        except RuntimeError as error:
            skip_or_fail_lldb_environment(str(error))
        require_lldb_batch_launch(cls.binary_path)

    def _run_commands(self, commands):
        """Run one LLDB batch command sequence against the shared fixture."""

        return self._run_commands_for_binary(self.binary_path, commands)

    def _run_commands_for_binary(self, binary_path, commands):
        """Run LLDB commands for one binary and validate the session result."""

        result = run_lldb_batch(binary_path, commands)
        combined_output = strip_ansi(f"{result.stdout}\n{result.stderr}")
        if result.returncode != 0:
            skip_reason = classify_lldb_environment_failure(combined_output)
            if skip_reason:
                skip_or_fail_lldb_environment(skip_reason)
        self.assertEqual(
            result.returncode,
            0,
            msg=f"LLDB batch command failed.\nOutput:\n{combined_output}",
        )
        self.assertNotIn(
            "error: unable to find type",
            combined_output.lower(),
            msg=f"Formatter import or summary registration failed.\nOutput:\n{combined_output}",
        )
        return combined_output

    def test_lldb_embedded_python_satisfies_declared_floor(self):
        """Ensure LLDB's embedded Python meets the declared package floor.

        The compatibility gate is the interpreter LLDB embeds, not the CI
        interpreter that launches these tests. This turns an import failure on
        an old embedded Python into an explicit, versioned signal.
        """

        output = self._run_commands(
            [
                (
                    "script import sys; "
                    'print("LLDB_EMBEDDED_PYTHON", '
                    '".".join(str(part) for part in sys.version_info[:3]))'
                )
            ]
        )

        match = re.search(r"LLDB_EMBEDDED_PYTHON (\d+)\.(\d+)\.(\d+)", output)
        self.assertIsNotNone(
            match,
            msg=f"Could not read the embedded Python version.\nOutput:\n{output}",
        )
        version = tuple(int(group) for group in match.groups())
        self.assertGreaterEqual(
            version[:2],
            (3, 10),
            msg=(
                f"LLDB embeds Python {'.'.join(map(str, version))}, below the "
                "requires-python floor (3.10) declared in pyproject.toml."
            ),
        )

    def test_import_and_linear_summary(self):
        """Ensure formatter import succeeds and list summaries render in LLDB."""

        output = self._run_commands(["frame variable my_list"])

        self.assertIn("my_list = size = 3", output)
        self.assertIn("[10 -> 20 -> 30]", output)

    def test_tree_summary_uses_real_lldb_values(self):
        """Ensure tree summaries render correctly from real LLDB values."""

        output = self._run_commands(["frame variable my_tree"])

        self.assertIn("my_tree = size = 3", output)
        self.assertIn("[2 -> 1 -> 3] (preorder)", output)

    def test_linear_synthetic_children_are_available_in_real_lldb(self):
        """Ensure synthetic linear children are exposed inside real LLDB."""

        output = self._run_commands(
            [
                (
                    "script frame = lldb.debugger.GetSelectedTarget().GetProcess()."
                    "GetSelectedThread().GetSelectedFrame(); "
                    'value = frame.FindVariable("my_list").GetSyntheticValue(); '
                    "child0 = value.GetChildAtIndex(0); child1 = value.GetChildAtIndex(1); "
                    'print("SYN_LIST_CHILDREN", value.GetNumChildren()); '
                    'print("SYN_LIST_CHILD0", child0.GetName(), child0.GetChildMemberWithName("value").GetValue()); '
                    'print("SYN_LIST_CHILD1", child1.GetName(), child1.GetChildMemberWithName("value").GetValue())'
                )
            ]
        )

        self.assertIn("SYN_LIST_CHILDREN 3", output)
        self.assertIn("SYN_LIST_CHILD0 [0] 10", output)
        self.assertIn("SYN_LIST_CHILD1 [1] 20", output)

    def test_mock_lldb_canary_matches_real_lldb_observations(self):
        """Ensure the mock LLDB list model stays anchored to real LLDB behavior."""

        output = self._run_commands(
            [
                (
                    "script import json; "
                    "frame = lldb.debugger.GetSelectedTarget().GetProcess()."
                    "GetSelectedThread().GetSelectedFrame(); "
                    'value = frame.FindVariable("my_list"); '
                    "raw = value.GetNonSyntheticValue(); "
                    'head = raw.GetChildMemberWithName("head"); '
                    "head_node = head.Dereference(); "
                    "observations = {"
                    "'child_count': raw.GetNumChildren(), "
                    "'head_is_nonnull': head.GetValueAsUnsigned() != 0, "
                    "'head_points_to_load_address': head.GetValueAsUnsigned() == head_node.GetLoadAddress(), "
                    "'head_value': head_node.GetChildMemberWithName('value').GetValue(), "
                    "'summary': value.GetSummary() or '', "
                    "'type_name': raw.GetTypeName()"
                    "}; "
                    "print('LLDB_MOCK_CANARY ' + json.dumps(observations, sort_keys=True))"
                )
            ]
        )
        prefix = "LLDB_MOCK_CANARY "
        canary_lines = [
            line.removeprefix(prefix)
            for line in output.splitlines()
            if line.startswith(prefix)
        ]

        self.assertEqual(
            len(canary_lines),
            1,
            msg=f"Expected one LLDB canary observation line.\nOutput:\n{output}",
        )
        self.assertEqual(json.loads(canary_lines[0]), _mock_list_canary_observations())

    def test_mock_lldb_tree_canary_matches_real_lldb_observations(self):
        """Ensure the mock LLDB tree model stays anchored to real LLDB behavior."""

        output = self._run_commands(
            [
                (
                    "script import json; "
                    "frame = lldb.debugger.GetSelectedTarget().GetProcess()."
                    "GetSelectedThread().GetSelectedFrame(); "
                    'value = frame.FindVariable("my_tree"); '
                    "raw = value.GetNonSyntheticValue(); "
                    'root = raw.GetChildMemberWithName("root"); '
                    "root_node = root.Dereference(); "
                    "left_node = root_node.GetChildMemberWithName('left').Dereference(); "
                    "right_node = root_node.GetChildMemberWithName('right').Dereference(); "
                    "observations = {"
                    "'child_count': raw.GetNumChildren(), "
                    "'left_value': left_node.GetChildMemberWithName('value').GetValue(), "
                    "'right_value': right_node.GetChildMemberWithName('value').GetValue(), "
                    "'root_points_to_load_address': root.GetValueAsUnsigned() == root_node.GetLoadAddress(), "
                    "'root_value': root_node.GetChildMemberWithName('value').GetValue(), "
                    "'summary': value.GetSummary() or '', "
                    "'type_name': raw.GetTypeName()"
                    "}; "
                    "print('LLDB_TREE_CANARY ' + json.dumps(observations, sort_keys=True))"
                )
            ]
        )
        prefix = "LLDB_TREE_CANARY "
        canary_lines = [
            line.removeprefix(prefix)
            for line in output.splitlines()
            if line.startswith(prefix)
        ]

        self.assertEqual(
            len(canary_lines),
            1,
            msg=f"Expected one LLDB tree canary observation line.\nOutput:\n{output}",
        )
        self.assertEqual(json.loads(canary_lines[0]), _mock_tree_canary_observations())

    def test_tree_synthetic_children_follow_configured_traversal_in_real_lldb(self):
        """Ensure synthetic tree children follow the configured traversal in LLDB."""

        output = self._run_commands(
            [
                "formatter_config tree_traversal_strategy inorder",
                (
                    "script frame = lldb.debugger.GetSelectedTarget().GetProcess()."
                    "GetSelectedThread().GetSelectedFrame(); "
                    'value = frame.FindVariable("my_tree").GetSyntheticValue(); '
                    "child0 = value.GetChildAtIndex(0); child1 = value.GetChildAtIndex(1); child2 = value.GetChildAtIndex(2); "
                    'print("SYN_TREE_CHILDREN", value.GetNumChildren()); '
                    'print("SYN_TREE_VALUES", '
                    'child0.GetChildMemberWithName("value").GetValue(), '
                    'child1.GetChildMemberWithName("value").GetValue(), '
                    'child2.GetChildMemberWithName("value").GetValue())'
                ),
            ]
        )

        self.assertIn("Set tree_traversal_strategy -> 'inorder'", output)
        self.assertIn("SYN_TREE_CHILDREN 3", output)
        self.assertIn("SYN_TREE_VALUES 1 2 3", output)

    def test_string_payload_list_summary_uses_real_lldb_values(self):
        """Ensure string payload lists render correctly in real LLDB."""

        output = self._run_commands(["frame variable my_string_list"])

        self.assertIn("my_string_list = size = 3", output)
        self.assertIn("[alpha -> beta -> gamma]", output)

    def test_optional_payload_list_summary_uses_real_lldb_values(self):
        """Ensure optional payload lists render correctly in real LLDB."""

        output = self._run_commands(["frame variable my_optional_list"])

        self.assertIn("my_optional_list = size = 3", output)
        self.assertIn("[10 -> nullopt -> 30]", output)

    def test_pair_payload_tree_summary_uses_real_lldb_values(self):
        """Ensure pair payload trees render correctly in real LLDB."""

        output = self._run_commands(["frame variable my_pair_tree"])

        self.assertIn("my_pair_tree = size = 3", output)
        self.assertIn("(2, 20)", output)
        self.assertIn("(1, 10)", output)
        self.assertIn("(3, 30)", output)

    def test_vector_summary_uses_real_lldb_values(self):
        """Ensure vector summaries render correctly in real LLDB."""

        output = self._run_commands(["frame variable my_vector"])

        self.assertIn("my_vector = size = 4", output)
        self.assertIn("[1, 2, 3, 4]", output)

    def test_string_vector_summary_uses_real_lldb_values(self):
        """Ensure string vector summaries render correctly in real LLDB."""

        output = self._run_commands(["frame variable my_string_vector"])

        self.assertIn("my_string_vector = size = 3", output)
        self.assertIn("[red, green, blue]", output)

    def test_available_vector_abi_variants_report_supported_layouts(self):
        """Ensure available compiler variants exercise supported vector ABIs."""

        variants = available_compiler_variants()
        if not variants:
            raise unittest.SkipTest("No compiler variants available for ABI probing.")

        exercised = 0
        observed_abis = set()
        normalized_summaries_by_abi = {}
        for variant in variants:
            try:
                binary_path = build_fixture("lldb_smoke.cpp", compiler_variant=variant)
            except RuntimeError:
                continue

            with self.subTest(variant=variant.name):
                output = self._run_commands_for_binary(
                    binary_path,
                    ["frame variable my_vector", "frame variable --raw my_vector"],
                )
                self.assertIn("my_vector = size = 4", output)
                self.assertIn("[1, 2, 3, 4]", output)
                # `capacity = ?` means the capacity-pointer probe list rotted
                # for this standard-library release (e.g. a member rename).
                self.assertNotIn(
                    "capacity = ?",
                    output,
                    msg=f"Vector capacity probe failed for variant '{variant.name}'.",
                )

                abi_family = classify_vector_abi_from_output(output)
                self.assertIn(
                    abi_family,
                    {"libcxx", "libstdcxx"},
                    msg=f"Could not classify std::vector ABI for variant '{variant.name}'.",
                )
                if variant.expected_abi:
                    self.assertEqual(
                        abi_family,
                        variant.expected_abi,
                        msg=f"Expected ABI '{variant.expected_abi}' for variant '{variant.name}'.",
                    )

                observed_abis.add(abi_family)
                normalized_summary = _normalize_vector_summary(
                    _extract_vector_summary(output)
                )
                previous_summary = normalized_summaries_by_abi.setdefault(
                    abi_family,
                    normalized_summary,
                )
                self.assertEqual(
                    normalized_summary,
                    previous_summary,
                    msg=f"Vector summary drifted between variants for ABI '{abi_family}'.",
                )
                exercised += 1

        if exercised == 0:
            raise unittest.SkipTest("No ABI-specific compiler variants could be built.")

        self.assertTrue(observed_abis)
        required_abis = _required_vector_abis()
        missing_abis = required_abis - observed_abis
        self.assertFalse(
            missing_abis,
            msg=(
                "Required vector ABI families were not observed: "
                f"{sorted(missing_abis)}. Observed: {sorted(observed_abis)}."
            ),
        )

        if len(normalized_summaries_by_abi) > 1:
            baseline_abi, baseline_summary = next(
                iter(sorted(normalized_summaries_by_abi.items()))
            )
            for abi_family, summary in sorted(normalized_summaries_by_abi.items()):
                self.assertEqual(
                    summary,
                    baseline_summary,
                    msg=(
                        "Vector summary differs across ABI families: "
                        f"{baseline_abi}={baseline_summary!r}, "
                        f"{abi_family}={summary!r}."
                    ),
                )

    def test_smart_list_summary_uses_real_lldb_values(self):
        """Ensure smart-pointer-backed lists render correctly in real LLDB."""

        output = self._run_commands(["frame variable my_smart_list"])

        self.assertIn("my_smart_list = size = 3", output)
        self.assertIn("[10 -> 20 -> 30]", output)

    def test_smart_tree_summary_uses_real_lldb_values(self):
        """Ensure smart-pointer-backed trees render correctly in real LLDB."""

        output = self._run_commands(["frame variable my_smart_tree"])

        self.assertIn("my_smart_tree = size = 3", output)
        self.assertIn("[2 -> 1 -> 3] (preorder)", output)

    def test_formatter_config_can_enable_diagnostics(self):
        """Ensure diagnostics can be enabled through the real formatter command."""

        output = self._run_commands(
            [
                "formatter_config diagnostics_enabled true",
                "frame variable my_list",
            ]
        )

        self.assertIn("Set diagnostics_enabled -> True", output)
        self.assertIn("diag:", output)
        self.assertIn("container_head=head", output)
        self.assertIn("node_next=next", output)

    def test_formatter_explain_reports_real_tree_resolution(self):
        """Ensure formatter_explain reports tree resolution data in real LLDB."""

        output = self._run_commands(["formatter_explain my_tree"])

        self.assertIn("Detected kind: tree", output)
        self.assertIn("container_root -> root", output)
        self.assertIn("node_left -> left", output)
        self.assertIn("node_right -> right", output)
        self.assertIn("Extracted nodes: 3", output)

    def test_formatter_export_json_reports_real_linear_schema(self):
        """Ensure formatter_export_json emits versioned schema in real LLDB."""

        output = self._run_commands(["formatter_export_json my_list"])

        self.assertIn('"schema_version": "0.1.0"', output)
        self.assertIn('"structure_kind": "linear"', output)
        self.assertIn('"display_name": "my_list"', output)
        self.assertIn('"items"', output)

    def test_export_graph_command_creates_dot_output(self):
        """Ensure export_graph writes DOT output from a real LLDB session."""

        output_file = (
            Path(tempfile.mkdtemp(prefix="graph-export-", dir=RUNTIME_ROOT))
            / "graph.dot"
        )
        output = self._run_commands([f"export_graph my_graph {output_file}"])

        self.assertIn("Successfully exported directed graph", output)
        self.assertTrue(output_file.exists(), "Expected graph.dot to be created.")

        dot_content = output_file.read_text(encoding="utf-8")
        self.assertIn('label="10"', dot_content)
        self.assertIn('label="20"', dot_content)
        self.assertIn('label="30"', dot_content)
        self.assertIn("->", dot_content)

    def test_export_graph_command_supports_undirected_mode(self):
        """Ensure export_graph supports undirected DOT output in real LLDB."""

        output_file = (
            Path(tempfile.mkdtemp(prefix="graph-export-undirected-", dir=RUNTIME_ROOT))
            / "graph.dot"
        )
        output = self._run_commands([f"export_graph my_graph {output_file} undirected"])

        self.assertIn("Successfully exported undirected graph", output)
        self.assertTrue(output_file.exists(), "Expected graph.dot to be created.")

        dot_content = output_file.read_text(encoding="utf-8")
        self.assertIn("graph Graph {", dot_content)
        self.assertIn("--", dot_content)
        self.assertNotIn("->", dot_content)

    def test_export_tree_command_creates_dot_output(self):
        """Ensure export_tree writes DOT output from a real LLDB session."""

        output_file = (
            Path(tempfile.mkdtemp(prefix="tree-export-", dir=RUNTIME_ROOT)) / "tree.dot"
        )
        output = self._run_commands([f"export_tree my_tree {output_file} inorder"])

        self.assertIn("Successfully exported tree", output)
        self.assertTrue(output_file.exists(), "Expected tree.dot to be created.")

        dot_content = output_file.read_text(encoding="utf-8")
        self.assertIn('label="1: 1"', dot_content)
        self.assertIn('label="2: 2"', dot_content)
        self.assertIn('label="3: 3"', dot_content)
        self.assertIn("->", dot_content)

    def test_weblist_browser_fallback_exports_selfcontained_html(self):
        """Ensure the terminal fallback writes and opens a real HTML document."""

        capture_file = (
            Path(tempfile.mkdtemp(prefix="weblist-fallback-", dir=RUNTIME_ROOT))
            / "opened_url.txt"
        )
        browser_stub = (
            "script import webbrowser, pathlib; "
            "webbrowser.open = lambda url, *args, **kwargs: "
            f"bool(pathlib.Path({str(capture_file)!r}).write_text(url, encoding='utf-8'))"
        )
        output = self._run_commands([browser_stub, "weblist my_list"])

        self.assertIn("Falling back to a web browser", output)
        self.assertIn("Successfully exported visualizer to", output)
        self.assertTrue(
            capture_file.exists(),
            "Expected the fallback to hand a URL to webbrowser.open.",
        )

        opened_url = capture_file.read_text(encoding="utf-8")
        self.assertTrue(opened_url.startswith("file://"), opened_url)
        html_path = Path(opened_url[len("file://") :])
        self.assertTrue(html_path.exists(), f"Expected HTML file at {html_path}.")

        html_document = html_path.read_text(encoding="utf-8")
        for node_value in ("10", "20", "30"):
            self.assertIn(node_value, html_document)
        self.assertIn('<script type="text/javascript">', html_document)
        self.assertNotIn(
            "script src",
            html_document,
            "The fallback document must inline every asset.",
        )


class TestAlgoDataStructLLDBIntegration(unittest.TestCase):
    """Verify the AlgoDataStruct plugin against real LLDB values when available."""

    @classmethod
    def setUpClass(cls):
        """Build the AlgoDataStruct fixture or skip when the dependency is absent."""

        include_dir = ALGODATASTRUCT_ROOT / "include"
        if not include_dir.exists():
            raise unittest.SkipTest(
                f"AlgoDataStruct headers not available at {include_dir}."
            )

        try:
            cls.binary_path = build_fixture(
                "algodatastruct_smoke.cpp",
                standard="-std=c++20",
                include_dirs=(include_dir,),
            )
        except FileNotFoundError as error:
            raise unittest.SkipTest(f"AlgoDataStruct fixture setup failed: {error}")
        except RuntimeError as error:
            raise unittest.SkipTest(str(error))

        plugin_import = cls._plugin_import_command()
        require_lldb_batch_launch(cls.binary_path, pre_import_commands=(plugin_import,))

    @staticmethod
    def _plugin_import_command():
        """Return the LLDB command that registers the AlgoDataStruct plugin."""

        return (
            "script import sys; "
            f"sys.path.insert(0, {str(Path(__file__).resolve().parents[3])!r}); "
            "import Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct as algods; "
            "algods.register()"
        )

    def _run_commands(self, commands):
        """Run LLDB with the AlgoDataStruct plugin registered before core import."""

        plugin_import = self._plugin_import_command()
        result = run_lldb_batch(
            self.binary_path,
            commands,
            pre_import_commands=(plugin_import,),
        )
        combined_output = strip_ansi(f"{result.stdout}\n{result.stderr}")
        if result.returncode != 0:
            skip_reason = classify_lldb_environment_failure(combined_output)
            if skip_reason:
                skip_or_fail_lldb_environment(skip_reason)
        self.assertEqual(
            result.returncode,
            0,
            msg=f"LLDB batch command failed.\nOutput:\n{combined_output}",
        )
        return combined_output

    def test_algodatastruct_list_summaries_use_real_lldb_values(self):
        """Ensure ADS linked lists render summaries from the real headers."""

        output = self._run_commands(
            [
                "frame variable ads_singly",
                "frame variable ads_doubly",
            ]
        )

        self.assertIn("ads_singly = size = 3", output)
        self.assertIn("[10 -> 20 -> 30]", output)
        self.assertIn("ads_doubly = size = 3", output)
        self.assertIn("[40 <-> 50 <-> 60]", output)

    def test_algodatastruct_tree_summaries_use_real_lldb_values(self):
        """Ensure ADS tree families render summaries from real LLDB values."""

        output = self._run_commands(
            [
                "frame variable ads_bst",
                "frame variable ads_avl",
                "frame variable ads_red_black",
                "frame variable ads_complete",
            ]
        )

        for variable in ("ads_bst", "ads_avl", "ads_red_black", "ads_complete"):
            self.assertIn(f"{variable} = size = 3", output)
        self.assertGreaterEqual(output.count("[2 -> 1 -> 3] (preorder)"), 4)

    def test_algodatastruct_synthetic_children_use_real_lldb_values(self):
        """Ensure ADS list/tree synthetic children expose real node values."""

        output = self._run_commands(
            [
                (
                    "script frame = lldb.debugger.GetSelectedTarget().GetProcess()."
                    "GetSelectedThread().GetSelectedFrame(); "
                    'list_value = frame.FindVariable("ads_singly").GetSyntheticValue(); '
                    "list_child0 = list_value.GetChildAtIndex(0); "
                    "list_child1 = list_value.GetChildAtIndex(1); "
                    'tree_value = frame.FindVariable("ads_bst").GetSyntheticValue(); '
                    "tree_child0 = tree_value.GetChildAtIndex(0); "
                    "tree_child1 = tree_value.GetChildAtIndex(1); "
                    'print("ADS_SYN_LIST", list_value.GetNumChildren(), '
                    'list_child0.GetChildMemberWithName("data").GetValue(), '
                    'list_child1.GetChildMemberWithName("data").GetValue()); '
                    'print("ADS_SYN_TREE", tree_value.GetNumChildren(), '
                    'tree_child0.GetChildMemberWithName("data").GetValue(), '
                    'tree_child1.GetChildMemberWithName("data").GetValue())'
                )
            ]
        )

        self.assertIn("ADS_SYN_LIST 3 10 20", output)
        self.assertIn("ADS_SYN_TREE 3 2 1", output)

    def test_algodatastruct_formatter_explain_reports_plugin_adapter(self):
        """Ensure diagnostics identify plugin adapter matches in real LLDB."""

        output = self._run_commands(
            [
                "formatter_explain ads_singly",
                "formatter_explain ads_bst",
            ]
        )

        self.assertIn("Detected kind: linear", output)
        self.assertIn("Detected kind: tree", output)
        self.assertIn("plugin_adapter", output)
        self.assertIn("Pretty_LLDB_AlgoDataStruct", output)
        self.assertIn("container_head -> head_", output)
        self.assertIn("container_root -> root_", output)

    def test_algodatastruct_graph_summaries_use_real_lldb_values(self):
        """Ensure ADS graph summaries render through plugin extractors."""

        output = self._run_commands(
            [
                "frame variable ads_graph_list",
                "frame variable ads_graph_matrix",
            ]
        )

        self.assertIn("ads_graph_list = Graph | V = 3 | E = 2", output)
        self.assertIn("ads_graph_matrix = Graph | V = 3 | E = 2", output)

    def test_algodatastruct_graph_export_uses_plugin_extractor(self):
        """Ensure ADS graphs can reuse the core DOT exporter."""

        output_file = (
            Path(tempfile.mkdtemp(prefix="ads-graph-export-", dir=RUNTIME_ROOT))
            / "graph.dot"
        )
        output = self._run_commands([f"export_graph ads_graph_list {output_file}"])

        self.assertIn("Successfully exported directed graph", output)
        self.assertTrue(output_file.exists(), "Expected graph.dot to be created.")

        dot_content = output_file.read_text(encoding="utf-8")
        self.assertIn('label="10"', dot_content)
        self.assertIn('label="20"', dot_content)
        self.assertIn('label="30"', dot_content)
        self.assertIn("->", dot_content)

    def test_algodatastruct_formatter_explain_reports_graph_plugin_extractor(self):
        """Ensure graph diagnostics identify plugin custom extractors."""

        output = self._run_commands(
            [
                "formatter_explain ads_graph_list",
                "formatter_explain ads_graph_matrix",
            ]
        )

        self.assertIn(
            "Detected kind: custom:algodatastruct_adjacency_list_graph", output
        )
        self.assertIn(
            "Detected kind: custom:algodatastruct_adjacency_matrix_graph", output
        )
        self.assertIn("plugin_extractor", output)
        self.assertIn("Pretty_LLDB_AlgoDataStruct", output)


if __name__ == "__main__":
    unittest.main()
