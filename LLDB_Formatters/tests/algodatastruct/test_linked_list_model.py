# ============================================================================ #
"""
Unit tests for the enriched linked-list representation contract.

These tests pin the honest linked-list vocabulary added in the rendering
refactor: real backward pointers, head/tail entry anchors, and explicit
circular semantics. They build extraction models directly so they require no
live LLDB session.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.extraction import (
    ExtractedLinearStructure,
    ExtractionDiagnostics,
    LinearNode,
    extract_linear_structure,
    extract_supported_structure,
)
from LLDB_Formatters.rendering.renderers import build_list_renderer_payload
from LLDB_Formatters.schema.export import serialize_linear_structure
from LLDB_Formatters.schema.renderers import build_list_renderer_payload_from_schema
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct import (
    register as register_algodatastruct_plugin,
)


def _doubly_linked_structure():
    """Return a three-node doubly linked list with real prev pointers."""

    a, b, c = 0x10, 0x20, 0x30
    return ExtractedLinearStructure(
        diagnostics=ExtractionDiagnostics("linear"),
        size=3,
        next_field="next_",
        prev_field="prev_",
        value_field="data_",
        head_address=a,
        tail_address=c,
        is_doubly_linked=True,
        nodes=[
            LinearNode(address=a, value="10", next_address=b, prev_address=0),
            LinearNode(address=b, value="20", next_address=c, prev_address=a),
            LinearNode(address=c, value="30", next_address=0, prev_address=b),
        ],
    )


def _circular_singly_structure():
    """Return a three-node circular singly linked list."""

    a, b, c = 0x10, 0x20, 0x30
    return ExtractedLinearStructure(
        diagnostics=ExtractionDiagnostics("linear"),
        size=3,
        next_field="next_",
        value_field="data_",
        head_address=a,
        tail_address=c,
        cycle_detected=True,
        is_circular=True,
        nodes=[
            LinearNode(address=a, value="10", next_address=b),
            LinearNode(address=b, value="20", next_address=c),
            LinearNode(address=c, value="30", next_address=a),
        ],
    )


def _edge_kinds(payload):
    """Return the multiset of edge kinds in a renderer payload."""

    return sorted(edge["kind"] for edge in payload["edges_data"])


def _null_node_ptr(type_name="Node *"):
    """Return a null pointer-like mock matching ADS node storage."""

    return MockSBValue(value=0, is_pointer=True, type_name=type_name)


def _node_ptr(node, type_name="Node *"):
    """Return a pointer-like mock to one ADS node."""

    if node is None:
        return _null_node_ptr(type_name)
    address = node.GetAddress().GetFileAddress()
    return MockSBValue(
        value=address,
        pointee=node,
        is_pointer=True,
        type_name=type_name,
    )


def _singly_node(value, *, address, next_node=None):
    """Build an ADS singly/circular linked-list node mock."""

    return MockSBValue(
        children={
            "data": MockSBValue(value, name="data"),
            "next": _node_ptr(
                next_node,
                type_name=(
                    "std::unique_ptr<ads::lists::CircularLinkedList<int>::Node>"
                ),
            ),
        },
        address=address,
        type_name="ads::lists::CircularLinkedList<int>::Node",
    )


def _doubly_node(value, *, address, next_node=None, prev_node=None):
    """Build an ADS DoublyLinkedList node mock from the real header layout."""

    data_child = value if isinstance(value, MockSBValue) else MockSBValue(value, name="data")
    return MockSBValue(
        children={
            "data": data_child,
            "next": _node_ptr(
                next_node,
                type_name="std::unique_ptr<ads::lists::DoublyLinkedList<int>::Node>",
            ),
            "prev": _node_ptr(
                prev_node,
                type_name="ads::lists::DoublyLinkedList<int>::Node *",
            ),
        },
        address=address,
        type_name="ads::lists::DoublyLinkedList<int>::Node",
    )


def _person_value(name, age):
    """Build a struct payload fixture matching the user's Person example."""

    return MockSBValue(
        children={
            "name": MockSBValue(name, name="name", type_name="std::string"),
            "age": MockSBValue(age, name="age", type_name="int"),
        },
        name="data",
        type_name="Person",
    )


def _ads_circular_list_value(*, physical_cycle=False):
    """Build an ADS CircularLinkedList fixture shaped like the real header."""

    first = _singly_node(10, address=0x110)
    second = _singly_node(20, address=0x120)
    third = _singly_node(30, address=0x130)
    first._children["next"] = _node_ptr(second)
    second._children["next"] = _node_ptr(third)
    third._children["next"] = _node_ptr(first if physical_cycle else None)
    return MockSBValue(
        children={
            "head_": _node_ptr(
                first,
                type_name=(
                    "std::unique_ptr<ads::lists::CircularLinkedList<int>::Node>"
                ),
            ),
            "tail_": _node_ptr(
                third,
                type_name="ads::lists::CircularLinkedList<int>::Node *",
            ),
            "size_": MockSBValue(3, name="size_"),
        },
        name="cycle",
        type_name="ads::lists::CircularLinkedList<int>",
    )


def _ads_doubly_list_value():
    """Build an ADS DoublyLinkedList fixture shaped like the real header."""

    first = _doubly_node(10, address=0x210)
    second = _doubly_node(20, address=0x220)
    third = _doubly_node(30, address=0x230)
    first._children["next"] = _node_ptr(second)
    first._children["prev"] = _node_ptr(None)
    second._children["next"] = _node_ptr(third)
    second._children["prev"] = _node_ptr(first)
    third._children["next"] = _node_ptr(None)
    third._children["prev"] = _node_ptr(second)
    return MockSBValue(
        children={
            "head_": _node_ptr(
                first,
                type_name=("std::unique_ptr<ads::lists::DoublyLinkedList<int>::Node>"),
            ),
            "tail_": _node_ptr(
                third,
                type_name="ads::lists::DoublyLinkedList<int>::Node *",
            ),
            "size_": MockSBValue(3, name="size_"),
        },
        name="doubly",
        type_name="ads::lists::DoublyLinkedList<int>",
    )


def _ads_doubly_person_list_value():
    """Build a DoublyLinkedList<Person> fixture shaped like the real header."""

    first = _doubly_node(_person_value("Alice", 30), address=0x310)
    second = _doubly_node(_person_value("Charlie", 35), address=0x320)
    third = _doubly_node(_person_value("Bob", 25), address=0x330)
    first._children["next"] = _node_ptr(second)
    first._children["prev"] = _node_ptr(None)
    second._children["next"] = _node_ptr(third)
    second._children["prev"] = _node_ptr(first)
    third._children["next"] = _node_ptr(None)
    third._children["prev"] = _node_ptr(second)
    return MockSBValue(
        children={
            "head_": _node_ptr(
                first,
                type_name=(
                    "std::unique_ptr<ads::lists::DoublyLinkedList<Person>::Node>"
                ),
            ),
            "tail_": _node_ptr(
                third,
                type_name="ads::lists::DoublyLinkedList<Person>::Node *",
            ),
            "size_": MockSBValue(3, name="size_"),
        },
        name="people",
        type_name="ads::lists::DoublyLinkedList<Person>",
    )


class TestLinkedListRendererPayload(unittest.TestCase):
    """Verify the list renderer payload reflects honest linked-list data."""

    def test_doubly_linked_emits_real_prev_edges(self):
        """Ensure backward edges come from prev pointers, not mirrored next."""

        payload = build_list_renderer_payload(_doubly_linked_structure())

        self.assertEqual(_edge_kinds(payload), ["next", "next", "prev", "prev"])
        prev_edges = {
            (edge["from"], edge["to"])
            for edge in payload["edges_data"]
            if edge["kind"] == "prev"
        }
        self.assertEqual(prev_edges, {("0x20", "0x10"), ("0x30", "0x20")})

    def test_doubly_linked_exposes_head_and_tail_anchors(self):
        """Ensure both entry pointers are advertised for a doubly linked list."""

        payload = build_list_renderer_payload(_doubly_linked_structure())

        self.assertEqual(
            payload["anchors"],
            [
                {"label": "head", "to": "0x10"},
                {"label": "tail", "to": "0x30"},
            ],
        )
        self.assertEqual(payload["head_address"], "0x10")
        self.assertEqual(payload["tail_address"], "0x30")

    def test_circular_singly_marks_back_edge_and_head_anchor(self):
        """Ensure a circular list keeps a head anchor and a cycle back-edge."""

        payload = build_list_renderer_payload(_circular_singly_structure())

        self.assertTrue(payload["is_circular"])
        self.assertEqual(payload["anchors"], [{"label": "head", "to": "0x10"}])
        cycle_edges = [e for e in payload["edges_data"] if e["kind"] == "cycle"]
        self.assertEqual(len(cycle_edges), 1)
        self.assertEqual(
            (cycle_edges[0]["from"], cycle_edges[0]["to"]), ("0x30", "0x10")
        )

    def test_head_anchor_falls_back_to_first_node(self):
        """Ensure a head anchor appears even when head_address is unset."""

        structure = ExtractedLinearStructure(
            diagnostics=ExtractionDiagnostics("linear"),
            size=2,
            next_field="next_",
            value_field="data_",
            # head_address intentionally left at its 0 default (custom extractor).
            nodes=[
                LinearNode(address=0x40, value="1", next_address=0x50),
                LinearNode(address=0x50, value="2", next_address=0),
            ],
        )

        payload = build_list_renderer_payload(structure)

        self.assertEqual(payload["anchors"], [{"label": "head", "to": "0x40"}])
        self.assertEqual(payload["head_address"], "0x40")


class TestLinkedListSchemaContract(unittest.TestCase):
    """Verify the serialized schema carries the linked-list vocabulary."""

    def test_schema_serializes_prev_pointers_and_externals(self):
        """Ensure items carry prev addresses and externals expose head/tail."""

        payload = serialize_linear_structure(_doubly_linked_structure())

        self.assertEqual(payload["metadata"]["is_doubly_linked"], True)
        self.assertEqual(payload["metadata"]["head_address"], "0x10")
        self.assertEqual(payload["metadata"]["tail_address"], "0x30")
        self.assertEqual(
            payload["externals"],
            [
                {
                    "label": "head",
                    "to": "0x10",
                    "to_id": "linear:0x10",
                    "to_address_value": 0x10,
                },
                {
                    "label": "tail",
                    "to": "0x30",
                    "to_id": "linear:0x30",
                    "to_address_value": 0x30,
                },
            ],
        )
        prev_relationships = [
            r for r in payload["relationships"] if r["kind"] == "prev"
        ]
        self.assertEqual(len(prev_relationships), 2)

    def test_schema_round_trip_preserves_linked_metadata(self):
        """Ensure the schema renderer adapter rebuilds prev edges and anchors."""

        payload = serialize_linear_structure(_doubly_linked_structure())
        rebuilt = build_list_renderer_payload_from_schema(payload)

        self.assertEqual(_edge_kinds(rebuilt), ["next", "next", "prev", "prev"])
        self.assertEqual(
            rebuilt["anchors"],
            [
                {"label": "head", "to": "0x10"},
                {"label": "tail", "to": "0x30"},
            ],
        )

    def test_schema_marks_circular_back_edge(self):
        """Ensure a circular list serializes its back link as a cycle edge."""

        payload = serialize_linear_structure(_circular_singly_structure())

        self.assertTrue(payload["metadata"]["is_circular"])
        cycle_relationships = [
            r for r in payload["relationships"] if r["kind"] == "cycle"
        ]
        self.assertEqual(len(cycle_relationships), 1)
        self.assertEqual(cycle_relationships[0]["to"], "0x10")


class TestAlgoDataStructLinkedListExtraction(unittest.TestCase):
    """Verify real ADS linked-list layouts satisfy the enriched contract."""

    @classmethod
    def setUpClass(cls):
        """Register ADS plugin contributions once for linked-list fixtures."""

        register_algodatastruct_plugin()

    def test_ads_circular_list_marks_semantic_circularity_without_fabricated_cycle(
        self,
    ):
        """Ensure the real null-terminated ADS layout does not fake a back-edge."""

        kind, extraction = extract_supported_structure(_ads_circular_list_value())
        payload = serialize_linear_structure(extraction)

        self.assertEqual(kind, "custom:algodatastruct_circular_linked_list")
        self.assertTrue(extraction.is_circular)
        self.assertFalse(extraction.cycle_detected)
        self.assertEqual(extraction.head_address, 0x110)
        self.assertEqual(extraction.tail_address, 0x130)
        self.assertEqual(extraction.nodes[-1].next_address, 0)
        self.assertTrue(payload["metadata"]["is_circular"])
        self.assertIn(
            {
                "label": "head",
                "to": "0x110",
                "to_id": "linear:0x110",
                "to_address_value": 0x110,
            },
            payload["externals"],
        )
        self.assertFalse(
            any(edge["kind"] == "cycle" for edge in payload["relationships"])
        )

    def test_ads_circular_list_preserves_real_physical_back_edge(self):
        """Ensure a real tail-to-head next member serializes as a cycle edge."""

        kind, extraction = extract_supported_structure(
            _ads_circular_list_value(physical_cycle=True)
        )
        payload = serialize_linear_structure(extraction)

        self.assertEqual(kind, "custom:algodatastruct_circular_linked_list")
        self.assertTrue(extraction.is_circular)
        self.assertTrue(extraction.cycle_detected)
        self.assertEqual(extraction.nodes[-1].next_address, 0x110)
        cycle_relationships = [
            edge for edge in payload["relationships"] if edge["kind"] == "cycle"
        ]
        self.assertEqual(len(cycle_relationships), 1)
        self.assertEqual(cycle_relationships[0]["to"], "0x110")

    def test_ads_semantic_circular_list_draws_logical_wrap_edge(self):
        """A semantic circular list gets a distinct logical-wrap render edge,
        while a physical one keeps the real cycle edge instead."""

        _, semantic = extract_supported_structure(_ads_circular_list_value())
        semantic_payload = build_list_renderer_payload(semantic)
        semantic_kinds = [edge["kind"] for edge in semantic_payload["edges_data"]]
        self.assertIn("cycle_semantic", semantic_kinds)
        self.assertNotIn("cycle", semantic_kinds)
        wrap = next(
            edge
            for edge in semantic_payload["edges_data"]
            if edge["kind"] == "cycle_semantic"
        )
        self.assertEqual((wrap["from"], wrap["to"]), ("0x130", "0x110"))
        self.assertTrue(wrap["semantic"])

        _, physical = extract_supported_structure(
            _ads_circular_list_value(physical_cycle=True)
        )
        physical_kinds = [
            edge["kind"] for edge in build_list_renderer_payload(physical)["edges_data"]
        ]
        self.assertIn("cycle", physical_kinds)
        self.assertNotIn("cycle_semantic", physical_kinds)

    def test_ads_doubly_list_populates_real_prev_and_tail(self):
        """Ensure generic ADS doubly extraction uses prev and tail members."""

        extraction = extract_linear_structure(_ads_doubly_list_value())
        payload = serialize_linear_structure(extraction)

        self.assertEqual(extraction.head_address, 0x210)
        self.assertEqual(extraction.tail_address, 0x230)
        self.assertEqual(
            [node.prev_address for node in extraction.nodes],
            [0, 0x210, 0x220],
        )
        self.assertTrue(extraction.is_doubly_linked)
        self.assertEqual(payload["metadata"]["prev_field"], "prev")
        self.assertEqual(payload["metadata"]["tail_address"], "0x230")
        self.assertEqual(
            [edge["kind"] for edge in payload["relationships"]],
            ["next", "next", "prev", "prev"],
        )

    def test_ads_doubly_list_renders_struct_payload_fields(self):
        """Ensure DoublyLinkedList<Person> nodes do not render as unavailable."""

        extraction = extract_linear_structure(_ads_doubly_person_list_value())
        payload = build_list_renderer_payload(extraction)

        self.assertEqual(
            [node.value for node in extraction.nodes],
            [
                "{name: Alice, age: 30}",
                "{name: Charlie, age: 35}",
                "{name: Bob, age: 25}",
            ],
        )
        self.assertEqual(
            [node["value"] for node in payload["nodes_data"]],
            [
                "{name: Alice, age: 30}",
                "{name: Charlie, age: 35}",
                "{name: Bob, age: 25}",
            ],
        )


if __name__ == "__main__":
    unittest.main()
