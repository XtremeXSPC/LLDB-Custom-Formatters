# ============================================================================ #
"""
Unit tests for AlgoDataStruct graph plugin extractors.

These tests validate Phase 3 graph support through custom plugin extractors
that normalize vertex-index-based ADS graph layouts into core graph models.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.commands.diagnostics import format_extraction_report
from LLDB_Formatters.core.extraction import extract_supported_structure
from LLDB_Formatters.plugins.api import structure_summary_provider
from LLDB_Formatters.rendering.renderers import render_graph_dot
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct import (
    register as register_algodatastruct_plugin,
)
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct.metadata import PLUGIN_NAME


def _edge(destination):
    """Build one ADS adjacency-list edge mock."""

    return MockSBValue(
        children={
            "destination": MockSBValue(destination),
            "weight": MockSBValue(1.0),
        },
        type_name="ads::graphs::GraphAdjacencyList<int, double>::Edge",
    )


def _vertex(value, destinations, address):
    """Build one ADS graph vertex mock."""

    return MockSBValue(
        children={
            "data": MockSBValue(value),
            "adjacency": MockSBValueContainer([_edge(destination) for destination in destinations]),
        },
        address=address,
        type_name="ads::graphs::GraphAdjacencyList<int, double>::Vertex",
    )


def _optional_cell(engaged):
    """Build a libc++-style optional edge-weight mock."""

    children = {"__engaged_": MockSBValue(1 if engaged else 0)}
    if engaged:
        children["__val_"] = MockSBValue(1.0)
    return MockSBValue(
        children=children,
        type_name="std::__1::optional<double>",
    )


def _matrix_row(flags):
    """Build one ADS matrix row from boolean edge flags."""

    return MockSBValueContainer([_optional_cell(flag) for flag in flags])


class TestAlgoDataStructGraphPlugin(unittest.TestCase):
    """Verify ADS graph custom extraction and core renderer reuse."""

    @classmethod
    def setUpClass(cls):
        """Register the AlgoDataStruct plugin once for graph tests."""

        cls.plugin = register_algodatastruct_plugin()

    def test_extracts_adjacency_list_graph(self):
        """Ensure adjacency-list graph storage normalizes through a custom extractor."""

        graph_value = MockSBValue(
            children={
                "vertices_": MockSBValueContainer(
                    [
                        _vertex(10, [1, 2], 0x1000),
                        _vertex(20, [2], 0x2000),
                        _vertex(30, [], 0x3000),
                    ]
                ),
                "is_directed_": MockSBValue(1),
                "num_edges_": MockSBValue(3),
            },
            name="ads_graph",
            type_name="ads::graphs::GraphAdjacencyList<int, double>",
        )

        kind, extraction = extract_supported_structure(graph_value)
        report = format_extraction_report("ads_graph", graph_value, kind, extraction)
        summary = structure_summary_provider(graph_value, {})
        dot = render_graph_dot(extraction, directed=True)

        self.assertEqual(kind, "custom:algodatastruct_adjacency_list_graph")
        self.assertEqual([node.value for node in extraction.nodes], ["10", "20", "30"])
        self.assertEqual(extraction.num_nodes, 3)
        self.assertEqual(extraction.num_edges, 3)
        self.assertEqual(
            [(edge.source, edge.target) for edge in extraction.edges],
            [(0x1000, 0x2000), (0x1000, 0x3000), (0x2000, 0x3000)],
        )
        self.assertEqual(summary, "Graph | V = 3 | E = 3")
        self.assertIn('Node_0x1000 [label="10"];', dot)
        self.assertIn("Node_0x1000 -> Node_0x2000;", dot)
        self.assertIn("plugin_extractor", report)
        self.assertIn(PLUGIN_NAME, report)

    def test_adjacency_list_reports_invalid_indices_and_edge_count_mismatch(self):
        """Ensure malformed ADS adjacency lists produce actionable diagnostics."""

        graph_value = MockSBValue(
            children={
                "vertices_": MockSBValueContainer(
                    [
                        _vertex(10, [1, -1, 9], 0x1000),
                        _vertex(20, [], 0x2000),
                    ]
                ),
                "is_directed_": MockSBValue(1),
                "num_edges_": MockSBValue(3),
            },
            name="broken_ads_graph",
            type_name="ads::graphs::GraphAdjacencyList<int, double>",
        )

        _, extraction = extract_supported_structure(graph_value)
        warning_codes = {warning.code for warning in extraction.diagnostics.warnings}

        self.assertEqual(len(extraction.edges), 1)
        self.assertIn("invalid_vertex_index", warning_codes)
        self.assertIn("edge_count_mismatch", warning_codes)

    def test_extracts_adjacency_matrix_graph(self):
        """Ensure adjacency-matrix graph storage normalizes through a custom extractor."""

        graph_value = MockSBValue(
            children={
                "vertices_": MockSBValueContainer(
                    [
                        MockSBValue(
                            children={"data": MockSBValue(10)},
                            address=0x1000,
                        ),
                        MockSBValue(
                            children={"data": MockSBValue(20)},
                            address=0x2000,
                        ),
                        MockSBValue(
                            children={"data": MockSBValue(30)},
                            address=0x3000,
                        ),
                    ]
                ),
                "matrix_": MockSBValueContainer(
                    [
                        _matrix_row([False, True, True]),
                        _matrix_row([False, False, False]),
                        _matrix_row([False, False, False]),
                    ]
                ),
                "is_directed_": MockSBValue(1),
                "num_edges_": MockSBValue(2),
            },
            name="ads_matrix_graph",
            type_name="ads::graphs::GraphAdjacencyMatrix<int, double>",
        )

        kind, extraction = extract_supported_structure(graph_value)
        summary = structure_summary_provider(graph_value, {})

        self.assertEqual(kind, "custom:algodatastruct_adjacency_matrix_graph")
        self.assertEqual([node.value for node in extraction.nodes], ["10", "20", "30"])
        self.assertEqual(extraction.num_nodes, 3)
        self.assertEqual(extraction.num_edges, 2)
        self.assertEqual(
            [(edge.source, edge.target) for edge in extraction.edges],
            [(0x1000, 0x2000), (0x1000, 0x3000)],
        )
        self.assertEqual(summary, "Graph | V = 3 | E = 2")

    def test_custom_graph_extractor_respects_max_items_limit(self):
        """Ensure bounded custom extraction can truncate large plugin graphs."""

        graph_value = MockSBValue(
            children={
                "vertices_": MockSBValueContainer(
                    [
                        _vertex(10, [1], 0x1000),
                        _vertex(20, [2], 0x2000),
                        _vertex(30, [], 0x3000),
                    ]
                ),
                "is_directed_": MockSBValue(1),
                "num_edges_": MockSBValue(2),
            },
            name="limited_ads_graph",
            type_name="ads::graphs::GraphAdjacencyList<int, double>",
        )

        _, extraction = extract_supported_structure(graph_value, max_items=2)
        warning_codes = {warning.code for warning in extraction.diagnostics.warnings}

        self.assertEqual(extraction.num_nodes, 2)
        self.assertTrue(extraction.truncated)
        self.assertIn("truncated", warning_codes)
        self.assertIn("invalid_vertex_index", warning_codes)


if __name__ == "__main__":
    unittest.main()
