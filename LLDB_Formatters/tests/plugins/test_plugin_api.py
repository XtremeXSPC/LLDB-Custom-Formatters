# ============================================================================ #
"""
Unit tests for the provisional Pretty LLDB plugin extension API.

This module exercises the Sprint 6 extension seams for formatter bindings,
schema adapter contribution, plugin metadata, and custom extractor selection.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.commands.diagnostics import format_extraction_report
from LLDB_Formatters.core import custom_extractors as custom_extractors_module
from LLDB_Formatters.core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    GraphNode,
    LinearNode,
    MatrixCell,
    TableBucket,
    TableEntry,
    TreeEdge,
    TreeNode,
    detect_structure_kind,
    extract_linear_structure,
    extract_supported_structure,
)
from LLDB_Formatters.formatters.linear import (
    LinearProvider,
    linear_container_summary_provider,
)
from LLDB_Formatters.plugins.api import (
    AdapterDefinition,
    ExtractionType as PluginAPIExtractionType,
    ExtractedMatrixStructure as PluginAPIExtractedMatrixStructure,
    ExtractedTableStructure as PluginAPIExtractedTableStructure,
    MatrixCell as PluginAPIMatrixCell,
    PRODUCER as PLUGIN_API_PRODUCER,
    PluginMetadata,
    SCHEMA_VERSION as PLUGIN_API_SCHEMA_VERSION,
    SUPPORTED_SCHEMA_VERSIONS as PLUGIN_API_SUPPORTED_SCHEMA_VERSIONS,
    SUPPORTED_STRUCTURE_KINDS as PLUGIN_API_SUPPORTED_STRUCTURE_KINDS,
    SchemaRendererError as PluginAPISchemaRendererError,
    SchemaSnapshot as PluginAPISchemaSnapshot,
    SchemaSnapshotResult as PluginAPISchemaSnapshotResult,
    SchemaValidationError as PluginAPISchemaValidationError,
    StructureModel as PluginAPIStructureModel,
    SupportedExtraction as PluginAPISupportedExtraction,
    TableEntry as PluginAPITableEntry,
    WebviewSession as PluginAPIWebviewSession,
    build_graph_renderer_payload_from_schema as plugin_api_build_graph_renderer_payload,
    build_list_renderer_payload_from_schema as plugin_api_build_list_renderer_payload,
    build_matrix_renderer_payload_from_schema as plugin_api_build_matrix_renderer_payload,
    build_schema_snapshot_result as plugin_api_build_schema_snapshot_result,
    build_table_renderer_payload_from_schema as plugin_api_build_table_renderer_payload,
    build_tree_renderer_payload_from_schema as plugin_api_build_tree_renderer_payload,
    extract_structure_model as plugin_api_extract_structure_model,
    format_summary_from_model as plugin_api_format_summary_from_model,
    get_registered_plugins,
    matches_expected_model as plugin_api_matches_expected_model,
    model_kind_for_extraction as plugin_api_model_kind_for_extraction,
    codelldb_webview_available as plugin_api_codelldb_webview_available,
    get_webview_session as plugin_api_get_webview_session,
    register_command_binding,
    register_linear_container_adapter,
    register_linear_node_adapter,
    register_plugin,
    register_structure_extractor,
    register_summary_binding,
    register_synthetic_binding,
    schema_capabilities as plugin_api_schema_capabilities,
    schema_payload_to_json as plugin_api_schema_payload_to_json,
    structure_summary_provider,
    validate_schema_payload as plugin_api_validate_schema_payload,
)
import LLDB_Formatters.plugin_api as compatibility_plugin_api
from LLDB_Formatters.plugins.registry import COMMAND_REGISTRY, FORMATTER_REGISTRY
from LLDB_Formatters.tests.support.fixtures import fake_plugin
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


def _strip_ansi(text):
    """Remove ANSI color sequences from formatter summaries."""

    return (
        text.replace("\x1b[33m", "")
        .replace("\x1b[32m", "")
        .replace("\x1b[31m", "")
        .replace("\x1b[1;36m", "")
        .replace("\x1b[0m", "")
    )


class TestPluginAPI(unittest.TestCase):
    """Verify public plugin extension points without private registry mutation."""

    def test_register_plugin_records_metadata_and_checks_core_version(self):
        """Ensure plugin metadata is tracked and version floors are enforced."""

        plugin = register_plugin(
            "unit_test_metadata_plugin",
            "0.1.0",
            minimum_core_version="0.5.0",
        )

        self.assertIn(plugin, get_registered_plugins())
        with self.assertRaises(RuntimeError):
            register_plugin(
                "unit_test_future_plugin",
                "0.1.0",
                minimum_core_version="999.0.0",
            )

    def test_formatter_binding_helpers_record_plugin_source(self):
        """Ensure plugins can bind regexes to existing summary and synthetic providers."""

        plugin = register_plugin("unit_test_binding_plugin", "0.1.0")
        summary_regex = r"^UnitTestPluginList<.*>$"
        synthetic_regex = r"^UnitTestPluginTree<.*>$"

        summary_entry = register_summary_binding(
            summary_regex,
            linear_container_summary_provider,
            source_plugin=plugin,
        )
        synthetic_entry = register_synthetic_binding(
            synthetic_regex,
            LinearProvider,
            source_plugin=plugin,
        )

        self.assertIn(summary_entry, FORMATTER_REGISTRY)
        self.assertEqual(
            summary_entry["function_path"],
            "LLDB_Formatters.formatters.linear.linear_container_summary_provider",
        )
        self.assertEqual(summary_entry["source_plugin"], plugin.name)
        self.assertIn(synthetic_entry, FORMATTER_REGISTRY)
        self.assertEqual(
            synthetic_entry["class_path"],
            "LLDB_Formatters.formatters.linear.LinearProvider",
        )
        self.assertEqual(synthetic_entry["source_plugin"], plugin.name)

    def test_formatter_bindings_reject_lldb_incompatible_regexes(self):
        """Ensure Perl-only regex syntax fails registration instead of silently never matching."""

        plugin = register_plugin("unit_test_regex_guard_plugin", "0.1.0")

        for bad_regex in (
            r"^(?:ads::)?GuardList<.*>$",
            r"^Guard\w+List<.*>$",
            "",
            r"^GuardList<.*>($",
        ):
            with self.assertRaises(ValueError, msg=bad_regex):
                register_summary_binding(
                    bad_regex,
                    linear_container_summary_provider,
                    source_plugin=plugin,
                )
            with self.assertRaises(ValueError, msg=bad_regex):
                register_synthetic_binding(
                    bad_regex,
                    LinearProvider,
                    source_plugin=plugin,
                )

    def test_registered_formatter_regexes_stay_lldb_compatible(self):
        """Ensure every collected binding uses syntax LLDB's POSIX engine supports."""

        from LLDB_Formatters.plugins.registry import _validate_lldb_type_regex

        import LLDB_Formatters.formatters.graph  # noqa: F401
        import LLDB_Formatters.formatters.linear  # noqa: F401
        import LLDB_Formatters.formatters.tree  # noqa: F401
        from Pretty_LLDB_AlgoDataStruct import pretty_lldb_algodatastruct

        pretty_lldb_algodatastruct.register()
        for entry in FORMATTER_REGISTRY:
            _validate_lldb_type_regex(entry["regex"])

    def test_command_binding_helper_records_plugin_source_and_aliases(self):
        """Ensure plugins can contribute LLDB commands without private mutation."""

        original_size = len(COMMAND_REGISTRY)
        plugin = register_plugin("unit_test_command_plugin", "0.1.0")
        try:
            entry = register_command_binding(
                "unit_plugin_command",
                "LLDB_Formatters.tests.support.fixtures.fake_plugin.unit_command",
                aliases=("upcmd",),
                source_plugin=plugin,
                description="Unit plugin command",
            )
            duplicate = register_command_binding(
                "unit_plugin_command",
                "LLDB_Formatters.tests.support.fixtures.fake_plugin.unit_command",
                aliases=("upcmd",),
                source_plugin=plugin,
                description="Unit plugin command",
            )

            self.assertIs(duplicate, entry)
            self.assertIn(entry, COMMAND_REGISTRY)
            self.assertEqual(entry["type"], "command")
            self.assertEqual(entry["command"], "unit_plugin_command")
            self.assertEqual(
                entry["function_path"],
                "LLDB_Formatters.tests.support.fixtures.fake_plugin.unit_command",
            )
            self.assertEqual(entry["aliases"], ("upcmd",))
            self.assertEqual(entry["source_plugin"], plugin.name)
            with self.assertRaises(ValueError):
                register_command_binding(
                    "unit_plugin_command",
                    "LLDB_Formatters.tests.support.fixtures.fake_plugin.other_command",
                    source_plugin=plugin,
                )
            with self.assertRaises(ValueError):
                register_command_binding(
                    "invalid command",
                    "LLDB_Formatters.tests.support.fixtures.fake_plugin.other_command",
                    source_plugin=plugin,
                )
            with self.assertRaises(ValueError):
                register_command_binding(
                    "bad_unit_plugin_command",
                    "LLDB_Formatters.tests.support.fixtures.fake_plugin.unit_command;evil",
                    source_plugin=plugin,
                )
        finally:
            del COMMAND_REGISTRY[original_size:]

    def test_plugin_adapters_participate_in_schema_resolution(self):
        """Ensure plugin adapters can normalize a custom list layout."""

        plugin = register_plugin("unit_test_adapter_plugin", "0.1.0")
        register_linear_container_adapter(
            AdapterDefinition(
                name="unit_test_plugin_linear_container",
                roles={
                    "head": ("plugin_head",),
                    "size": ("plugin_size",),
                },
                required_roles=("head",),
                type_name_patterns=(r"PluginList",),
            ),
            source_plugin=plugin,
        )
        register_linear_node_adapter(
            AdapterDefinition(
                name="unit_test_plugin_linear_node",
                roles={
                    "value": ("plugin_value",),
                    "next": ("plugin_next",),
                },
                required_roles=("value", "next"),
                type_name_patterns=(r"PluginNode",),
            ),
            source_plugin=plugin,
        )

        node2 = MockSBValue(
            children={
                "plugin_value": MockSBValue(20),
                "plugin_next": None,
            },
            type_name="PluginNode<int>",
        )
        node1 = MockSBValue(
            children={
                "plugin_value": MockSBValue(10),
                "plugin_next": node2,
            },
            type_name="PluginNode<int>",
        )
        list_value = MockSBValue(
            children={
                "plugin_head": node1,
                "plugin_size": MockSBValue(2),
            },
            name="plugin_list",
            type_name="PluginList<int>",
        )

        extraction = extract_linear_structure(list_value, max_items=10)
        report = format_extraction_report(
            "plugin_list", list_value, "linear", extraction
        )

        self.assertEqual([node.value for node in extraction.nodes], ["10", "20"])
        self.assertEqual(extraction.head_field, "plugin_head")
        self.assertEqual(extraction.next_field, "plugin_next")
        self.assertIn("plugin_adapter", report)
        self.assertIn(plugin.name, report)

    def test_custom_extractors_preempt_builtin_detection(self):
        """Ensure custom extractors can be detected and reported by origin."""

        plugin = register_plugin("unit_test_extractor_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginCustomLinear<int>"

        def extractor(value):
            return ExtractedLinearStructure(
                diagnostics=ExtractionDiagnostics("linear"),
                size=99,
            )

        register_structure_extractor(
            "unit_test_custom_linear",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        value = MockSBValue(name="custom_value", type_name="PluginCustomLinear<int>")

        detected_kind = detect_structure_kind(value)
        extracted_kind, extraction = extract_supported_structure(value)
        report = format_extraction_report(
            "custom_value", value, extracted_kind, extraction
        )

        self.assertEqual(detected_kind, "custom:unit_test_custom_linear")
        self.assertEqual(extracted_kind, "custom:unit_test_custom_linear")
        self.assertEqual(extraction.size, 99)
        self.assertIn("plugin_extractor", report)
        self.assertIn(plugin.name, report)

    def test_custom_extractor_signature_is_cached_at_registration(self):
        """Ensure custom extractor invocation does not repeatedly introspect."""

        plugin = register_plugin("unit_test_extractor_signature_cache_plugin", "0.1.0")
        signature_calls = []
        original_signature = custom_extractors_module.inspect.signature

        def detector(value):
            return value.GetTypeName() == "PluginSignatureCache<int>"

        def extractor(value, *, max_items=None):
            return ExtractedLinearStructure(
                diagnostics=ExtractionDiagnostics("linear"),
                size=max_items,
            )

        def counting_signature(callable_obj):
            signature_calls.append(callable_obj)
            return original_signature(callable_obj)

        try:
            custom_extractors_module.inspect.signature = counting_signature
            register_structure_extractor(
                "unit_test_signature_cache",
                priority=100,
                detector=detector,
                extractor=extractor,
                source_plugin=plugin,
            )
            value = MockSBValue(
                name="signature_cache",
                type_name="PluginSignatureCache<int>",
            )

            extracted_kind, extraction = extract_supported_structure(
                value,
                max_items=7,
            )
            _, second_extraction = extract_supported_structure(
                value,
                max_items=9,
            )
        finally:
            custom_extractors_module.inspect.signature = original_signature

        self.assertEqual(signature_calls, [extractor])
        self.assertEqual(extracted_kind, "custom:unit_test_signature_cache")
        self.assertEqual(extraction.size, 7)
        self.assertEqual(second_extraction.size, 9)

    def test_generic_summary_provider_formats_custom_linear_extraction(self):
        """Ensure custom linear extractors can reuse the core summary provider."""

        plugin = register_plugin("unit_test_linear_summary_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginLinearSummary<int>"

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
            "unit_test_linear_summary",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        value = MockSBValue(name="plugin_linear", type_name="PluginLinearSummary<int>")

        summary = _strip_ansi(structure_summary_provider(value, {}))

        self.assertEqual(summary, "size = 2, [10 -> 20]")

    def test_generic_summary_provider_formats_custom_tree_extraction(self):
        """Ensure custom tree extractors can summarize model-only trees."""

        plugin = register_plugin("unit_test_tree_summary_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginTreeSummary<int>"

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
            "unit_test_tree_summary",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        value = MockSBValue(name="plugin_tree", type_name="PluginTreeSummary<int>")

        summary = _strip_ansi(structure_summary_provider(value, {}))

        self.assertEqual(summary, "size = 3, [2 -> 1 -> 3] (preorder)")

    def test_generic_summary_provider_formats_custom_graph_extraction(self):
        """Ensure custom graph extractors can reuse the core graph summary."""

        plugin = register_plugin("unit_test_graph_summary_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginGraphSummary<int>"

        def extractor(value):
            return ExtractedGraphStructure(
                diagnostics=ExtractionDiagnostics("graph"),
                num_nodes=2,
                num_edges=1,
                nodes=[
                    GraphNode(address=0x10, value="10", neighbors=[0x20]),
                    GraphNode(address=0x20, value="20"),
                ],
            )

        register_structure_extractor(
            "unit_test_graph_summary",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        value = MockSBValue(name="plugin_graph", type_name="PluginGraphSummary<int>")

        summary = structure_summary_provider(value, {})

        self.assertEqual(summary, "Graph | V = 2 | E = 1")

    def test_generic_summary_provider_formats_custom_table_extraction(self):
        """Ensure custom table extractors can reuse the core table summary."""

        plugin = register_plugin("unit_test_table_summary_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginTableSummary<int>"

        def extractor(value):
            return ExtractedTableStructure(
                diagnostics=ExtractionDiagnostics("table"),
                size=1,
                capacity=4,
                bucket_mode="open-addressing",
                buckets=[TableBucket(index=0, entry_count=1)],
                entries=[
                    TableEntry(address=0x10, key="key", value="value", bucket_index=0),
                ],
            )

        register_structure_extractor(
            "unit_test_table_summary",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        value = MockSBValue(name="plugin_table", type_name="PluginTableSummary<int>")

        summary = structure_summary_provider(value, {})

        self.assertEqual(
            summary,
            "Table | size = 1 | capacity = 4 | mode = open-addressing",
        )

    def test_generic_summary_provider_formats_custom_matrix_extraction(self):
        """Ensure custom matrix extractors can reuse the core matrix summary."""

        plugin = register_plugin("unit_test_matrix_summary_plugin", "0.1.0")

        def detector(value):
            return value.GetTypeName() == "PluginMatrixSummary<int>"

        def extractor(value):
            return ExtractedMatrixStructure(
                diagnostics=ExtractionDiagnostics("matrix"),
                row_count=2,
                column_count=3,
                non_zero_count=1,
                storage_mode="csr",
                cells=[MatrixCell(row=1, column=2, value="42")],
            )

        register_structure_extractor(
            "unit_test_matrix_summary",
            priority=100,
            detector=detector,
            extractor=extractor,
            source_plugin=plugin,
        )
        value = MockSBValue(name="plugin_matrix", type_name="PluginMatrixSummary<int>")

        summary = structure_summary_provider(value, {})

        self.assertEqual(summary, "Matrix | shape = 2x3 | stored = 1 | mode = csr")

    def test_plugin_api_exports_table_model_types(self):
        """Ensure plugins can import the normalized table model from the API."""

        self.assertIs(PluginAPIExtractedTableStructure, ExtractedTableStructure)
        self.assertIs(PluginAPITableEntry, TableEntry)
        self.assertIs(PluginAPIExtractedMatrixStructure, ExtractedMatrixStructure)
        self.assertIs(PluginAPIMatrixCell, MatrixCell)

    def test_documented_plugin_api_path_remains_compatible(self):
        """Ensure the documented root plugin_api module remains stable."""

        self.assertIs(compatibility_plugin_api.PluginMetadata, PluginMetadata)
        self.assertIs(
            compatibility_plugin_api.ExtractedLinearStructure, ExtractedLinearStructure
        )
        self.assertIs(
            compatibility_plugin_api.register_structure_extractor,
            register_structure_extractor,
        )
        self.assertIn("register_structure_extractor", compatibility_plugin_api.__all__)

    def test_plugin_api_exports_schema_snapshot_bridge(self):
        """Ensure plugins can import the extension-facing snapshot bridge."""

        import LLDB_Formatters.schema.snapshot as schema_snapshot

        self.assertIs(PluginAPISchemaSnapshot, schema_snapshot.SchemaSnapshot)
        self.assertIs(
            PluginAPISchemaSnapshotResult, schema_snapshot.SchemaSnapshotResult
        )
        self.assertIs(
            plugin_api_build_schema_snapshot_result,
            schema_snapshot.build_schema_snapshot_result,
        )

    def test_plugin_api_exports_schema_contract_helpers(self):
        """Ensure plugins can validate and serialize schema payloads publicly."""

        import LLDB_Formatters.schema.contract as schema_contract
        import LLDB_Formatters.schema.export as schema_export

        self.assertEqual(PLUGIN_API_PRODUCER, schema_contract.PRODUCER)
        self.assertEqual(PLUGIN_API_SCHEMA_VERSION, schema_contract.SCHEMA_VERSION)
        self.assertIs(
            PLUGIN_API_SUPPORTED_SCHEMA_VERSIONS,
            schema_contract.SUPPORTED_SCHEMA_VERSIONS,
        )
        self.assertIs(
            PLUGIN_API_SUPPORTED_STRUCTURE_KINDS,
            schema_contract.SUPPORTED_STRUCTURE_KINDS,
        )
        self.assertIs(
            PluginAPISchemaValidationError,
            schema_contract.SchemaValidationError,
        )
        self.assertIs(
            plugin_api_schema_capabilities,
            schema_contract.schema_capabilities,
        )
        self.assertIs(
            plugin_api_validate_schema_payload,
            schema_contract.validate_schema_payload,
        )
        self.assertIs(
            plugin_api_schema_payload_to_json,
            schema_export.schema_payload_to_json,
        )

    def test_plugin_api_exports_structure_model_helpers(self):
        """Ensure plugins can consume the normalized model facade publicly."""

        import LLDB_Formatters.core.structure_models as structure_models

        self.assertIs(PluginAPIStructureModel, structure_models.StructureModel)
        self.assertIs(
            PluginAPISupportedExtraction, structure_models.SupportedExtraction
        )
        self.assertIs(PluginAPIExtractionType, structure_models.ExtractionType)
        self.assertIs(
            plugin_api_extract_structure_model,
            structure_models.extract_structure_model,
        )
        self.assertIs(
            plugin_api_format_summary_from_model,
            structure_models.format_summary_from_model,
        )
        self.assertIs(
            plugin_api_matches_expected_model,
            structure_models.matches_expected_model,
        )
        self.assertIs(
            plugin_api_model_kind_for_extraction,
            structure_models.model_kind_for_extraction,
        )

    def test_plugin_api_exports_schema_renderer_helpers(self):
        """Ensure plugins can adapt schema snapshots without private imports."""

        import LLDB_Formatters.schema.renderers as schema_renderers

        self.assertIs(
            PluginAPISchemaRendererError, schema_renderers.SchemaRendererError
        )
        self.assertIs(
            plugin_api_build_list_renderer_payload,
            schema_renderers.build_list_renderer_payload_from_schema,
        )
        self.assertIs(
            plugin_api_build_tree_renderer_payload,
            schema_renderers.build_tree_renderer_payload_from_schema,
        )
        self.assertIs(
            plugin_api_build_graph_renderer_payload,
            schema_renderers.build_graph_renderer_payload_from_schema,
        )
        self.assertIs(
            plugin_api_build_table_renderer_payload,
            schema_renderers.build_table_renderer_payload_from_schema,
        )
        self.assertIs(
            plugin_api_build_matrix_renderer_payload,
            schema_renderers.build_matrix_renderer_payload_from_schema,
        )

    def test_plugin_api_exports_webview_session_helpers(self):
        """Ensure interactive clients can share the stateful webview bridge."""

        import LLDB_Formatters.rendering.webview_session as webview_session

        self.assertIs(PluginAPIWebviewSession, webview_session.WebviewSession)
        self.assertIs(
            plugin_api_codelldb_webview_available,
            webview_session.codelldb_webview_available,
        )
        self.assertIs(
            plugin_api_get_webview_session,
            webview_session.get_webview_session,
        )

    def test_fake_plugin_fixture_uses_public_api_for_bindings_and_adapters(self):
        """Ensure a plugin module can register bindings and adapters publicly."""

        plugin = fake_plugin.register()

        summary_entries = [
            entry
            for entry in FORMATTER_REGISTRY
            if entry.get("source_plugin") == plugin.name and entry["type"] == "summary"
        ]
        synthetic_entries = [
            entry
            for entry in FORMATTER_REGISTRY
            if entry.get("source_plugin") == plugin.name
            and entry["type"] == "synthetic"
        ]

        self.assertIn(plugin, get_registered_plugins())
        self.assertTrue(
            any(entry["regex"] == r"^FakePluginList<.*>$" for entry in summary_entries)
        )
        self.assertTrue(
            any(entry["regex"] == r"^FakePluginTree<.*>$" for entry in summary_entries)
        )
        self.assertTrue(
            any(
                entry["regex"] == r"^FakePluginList<.*>$" for entry in synthetic_entries
            )
        )

        node2 = MockSBValue(
            children={
                "fake_value": MockSBValue(20),
                "fake_next": None,
            },
            type_name="FakePluginNode<int>",
        )
        node1 = MockSBValue(
            children={
                "fake_value": MockSBValue(10),
                "fake_next": node2,
            },
            type_name="FakePluginNode<int>",
        )
        list_value = MockSBValue(
            children={
                "fake_head": node1,
                "fake_size": MockSBValue(2),
            },
            name="fake_list",
            type_name=fake_plugin.ADAPTER_LIST_TYPE,
        )

        extraction = extract_linear_structure(list_value, max_items=10)
        report = format_extraction_report("fake_list", list_value, "linear", extraction)

        self.assertEqual([node.value for node in extraction.nodes], ["10", "20"])
        self.assertEqual(extraction.head_field, "fake_head")
        self.assertEqual(extraction.next_field, "fake_next")
        self.assertIn("fake_plugin_linear_container", report)
        self.assertIn(plugin.name, report)

    def test_fake_plugin_fixture_uses_public_api_for_custom_extractors(self):
        """Ensure a plugin module can provide custom extractors publicly."""

        plugin = fake_plugin.register()
        value = MockSBValue(name="fake_tree", type_name=fake_plugin.CUSTOM_TREE_TYPE)

        detected_kind = detect_structure_kind(value)
        summary = _strip_ansi(structure_summary_provider(value, {}))
        _, extraction = extract_supported_structure(value)
        report = format_extraction_report("fake_tree", value, detected_kind, extraction)

        self.assertEqual(detected_kind, "custom:fake_plugin_tree")
        self.assertEqual(summary, "size = 3, [2 -> 1 -> 3] (preorder)")
        self.assertIn("plugin_extractor", report)
        self.assertIn(plugin.name, report)


if __name__ == "__main__":
    unittest.main()
