# ============================================================================ #
"""
Unit tests for pointer-like resolution across raw and wrapped pointer layouts.

This module verifies pointer extraction for raw pointers, smart pointers, and
nested pointer storage, together with structure extraction paths that depend on
pointer-like child resolution.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.extraction import (
    extract_linear_structure,
    extract_tree_structure,
)
from LLDB_Formatters.core.helpers import _safe_get_node_from_pointer, get_raw_pointer
from LLDB_Formatters.core.pointers import resolve_pointer_like
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


def make_raw_pointer(pointee, name="ptr"):
    """Build a mock raw pointer that optionally targets one mock value."""

    if pointee is None:
        return MockSBValue(value=0, is_pointer=True, name=name)
    return MockSBValue(value=id(pointee), is_pointer=True, name=name, pointee=pointee)


def make_libstdcxx_shared_ptr(pointee, name="shared_ptr"):
    """Build a mock libstdc++ shared_ptr exposing its raw pointer field."""

    return MockSBValue(
        children={"_M_ptr": make_raw_pointer(pointee, name="_M_ptr")},
        name=name,
        type_name="std::shared_ptr<int>",
    )


def make_libcxx_unique_ptr(pointee, name="unique_ptr"):
    """Build a mock libc++ unique_ptr exposing nested pointer storage."""

    return MockSBValue(
        children={
            "__ptr_": MockSBValue(
                children={"__value_": make_raw_pointer(pointee, name="__value_")},
                name="__ptr_",
            )
        },
        name=name,
        type_name="std::__1::unique_ptr<int>",
    )


def make_libstdcxx_unique_ptr(pointee, name="unique_ptr"):
    """Build a mock libstdc++ unique_ptr exposing tuple-based pointer storage."""

    raw_ptr = make_raw_pointer(pointee, name="_M_head_impl")
    head_base = MockSBValue(
        children={"_M_head_impl": raw_ptr},
        name="std::_Head_base<0, int *, false>",
        type_name="std::_Head_base<0, int *, false>",
    )
    tuple_impl = MockSBValue(
        children={"std::_Head_base<0, int *, false>": head_base},
        name="std::_Tuple_impl<0, int *, std::default_delete<int> >",
        type_name="std::_Tuple_impl<0, int *, std::default_delete<int> >",
    )
    uniq_impl = MockSBValue(
        children={"_M_t": tuple_impl},
        name="_M_t",
        type_name="std::__uniq_ptr_impl<int, std::default_delete<int> >",
    )
    return MockSBValue(
        children={"_M_t": uniq_impl},
        name=name,
        type_name="std::unique_ptr<int, std::default_delete<int> >",
    )


class TestPointerResolution(unittest.TestCase):
    """Verify raw and wrapped pointer resolution across supported layouts."""

    def test_resolve_raw_pointer(self):
        """Ensure raw pointers resolve directly to the pointed mock value."""

        node = MockSBValue(42, {"value": MockSBValue(42)}, name="node")
        ptr = make_raw_pointer(node)

        resolution = resolve_pointer_like(ptr)

        self.assertEqual(resolution.kind, "raw_pointer")
        self.assertEqual(resolution.address, id(node))
        self.assertIs(resolution.pointee, node)

    def test_resolve_libstdcxx_shared_ptr_storage(self):
        """Ensure libstdc++ shared_ptr storage resolves through _M_ptr."""

        node = MockSBValue(42, {"value": MockSBValue(42)}, name="node")
        shared_ptr = make_libstdcxx_shared_ptr(node)

        resolution = resolve_pointer_like(shared_ptr)

        self.assertEqual(resolution.kind, "wrapped_pointer")
        self.assertEqual(resolution.address, id(node))
        self.assertEqual(resolution.matched_path, ("_M_ptr",))
        self.assertIs(_safe_get_node_from_pointer(shared_ptr), node)

    def test_resolve_libcxx_unique_ptr_nested_storage(self):
        """Ensure libc++ unique_ptr storage resolves through nested __value_ fields."""

        node = MockSBValue(99, {"value": MockSBValue(99)}, name="node")
        unique_ptr = make_libcxx_unique_ptr(node)

        resolution = resolve_pointer_like(unique_ptr)

        self.assertEqual(resolution.kind, "wrapped_pointer")
        self.assertEqual(resolution.address, id(node))
        self.assertEqual(resolution.matched_path, ("__ptr_", "__value_"))
        self.assertIs(_safe_get_node_from_pointer(unique_ptr), node)

    def test_resolve_libstdcxx_unique_ptr_tuple_storage(self):
        """Ensure libstdc++ unique_ptr storage resolves through tuple internals."""

        node = MockSBValue(77, {"value": MockSBValue(77)}, name="node")
        unique_ptr = make_libstdcxx_unique_ptr(node)

        resolution = resolve_pointer_like(unique_ptr)

        self.assertEqual(resolution.kind, "wrapped_pointer")
        self.assertEqual(resolution.address, id(node))
        self.assertEqual(
            resolution.matched_path,
            ("_M_t", "_M_t", "std::_Head_base<0, int *, false>", "_M_head_impl"),
        )
        self.assertIs(_safe_get_node_from_pointer(unique_ptr), node)

    def test_extract_linear_structure_with_unique_ptr_head_and_next(self):
        """Ensure linear extraction follows libc++ unique_ptr head and next links."""

        node3 = MockSBValue(
            30,
            {
                "value": MockSBValue(30),
                "next": make_libcxx_unique_ptr(None, name="next"),
            },
            name="node3",
        )
        node2 = MockSBValue(
            20,
            {
                "value": MockSBValue(20),
                "next": make_libcxx_unique_ptr(node3, name="next"),
            },
            name="node2",
        )
        linear = MockSBValue(
            children={
                "head": make_libcxx_unique_ptr(node2, name="head"),
                "size": MockSBValue(2),
            },
            type_name="MyLinkedList<int>",
        )

        extraction = extract_linear_structure(linear, max_items=10)

        self.assertEqual([node.value for node in extraction.nodes], ["20", "30"])
        self.assertEqual(extraction.size, 2)
        self.assertFalse(extraction.is_empty)

    def test_extract_tree_structure_with_unique_ptr_root_and_children(self):
        """Ensure tree extraction follows libc++ unique_ptr root and child links."""

        left = MockSBValue(
            1,
            {
                "value": MockSBValue(1),
                "left": make_libcxx_unique_ptr(None, name="left"),
                "right": make_libcxx_unique_ptr(None, name="right"),
            },
            name="left",
        )
        right = MockSBValue(
            3,
            {
                "value": MockSBValue(3),
                "left": make_libcxx_unique_ptr(None, name="left"),
                "right": make_libcxx_unique_ptr(None, name="right"),
            },
            name="right",
        )
        root = MockSBValue(
            2,
            {
                "value": MockSBValue(2),
                "left": make_libcxx_unique_ptr(left, name="left"),
                "right": make_libcxx_unique_ptr(right, name="right"),
            },
            name="root",
        )
        tree = MockSBValue(
            children={
                "root": make_libcxx_unique_ptr(root, name="root"),
                "size": MockSBValue(3),
            },
            type_name="MyTree<int>",
        )

        extraction = extract_tree_structure(tree)

        self.assertEqual(
            sorted(node.value for node in extraction.nodes), ["1", "2", "3"]
        )
        self.assertEqual(len(extraction.edges), 2)
        self.assertEqual(extraction.child_mode, "binary")

    def test_extract_linear_structure_with_libstdcxx_unique_ptr_head_and_next(self):
        """Ensure linear extraction follows libstdc++ unique_ptr head and next links."""

        node3 = MockSBValue(
            30,
            {
                "value": MockSBValue(30),
                "next": make_libstdcxx_unique_ptr(None, name="next"),
            },
            name="node3",
        )
        node2 = MockSBValue(
            20,
            {
                "value": MockSBValue(20),
                "next": make_libstdcxx_unique_ptr(node3, name="next"),
            },
            name="node2",
        )
        linear = MockSBValue(
            children={
                "head": make_libstdcxx_unique_ptr(node2, name="head"),
                "size": MockSBValue(2),
            },
            type_name="MyLinkedList<int>",
        )

        extraction = extract_linear_structure(linear, max_items=10)

        self.assertEqual([node.value for node in extraction.nodes], ["20", "30"])
        self.assertEqual(extraction.size, 2)
        self.assertFalse(extraction.is_empty)

    def test_extract_tree_structure_with_libstdcxx_unique_ptr_root_and_children(self):
        """Ensure tree extraction follows libstdc++ unique_ptr root and child links."""

        left = MockSBValue(
            1,
            {
                "value": MockSBValue(1),
                "left": make_libstdcxx_unique_ptr(None, name="left"),
                "right": make_libstdcxx_unique_ptr(None, name="right"),
            },
            name="left",
        )
        right = MockSBValue(
            3,
            {
                "value": MockSBValue(3),
                "left": make_libstdcxx_unique_ptr(None, name="left"),
                "right": make_libstdcxx_unique_ptr(None, name="right"),
            },
            name="right",
        )
        root = MockSBValue(
            2,
            {
                "value": MockSBValue(2),
                "left": make_libstdcxx_unique_ptr(left, name="left"),
                "right": make_libstdcxx_unique_ptr(right, name="right"),
            },
            name="root",
        )
        tree = MockSBValue(
            children={
                "root": make_libstdcxx_unique_ptr(root, name="root"),
                "size": MockSBValue(3),
            },
            type_name="MyTree<int>",
        )

        extraction = extract_tree_structure(tree)

        self.assertEqual(
            sorted(node.value for node in extraction.nodes), ["1", "2", "3"]
        )
        self.assertEqual(len(extraction.edges), 2)
        self.assertEqual(extraction.child_mode, "binary")

    def test_vector_capacity_can_read_nested_pointer_storage(self):
        """Ensure nested pointer storage can still expose the raw file address."""

        pointee = MockSBValue(7, name="buffer")
        end_cap = MockSBValue(
            children={"__value_": make_raw_pointer(pointee, name="__value_")},
            name="__end_cap_",
        )

        self.assertEqual(get_raw_pointer(end_cap), id(pointee))

    def test_object_address_fallback_prefers_load_address(self):
        """Ensure value-type nodes are keyed by load address, not file address.

        Under ASLR/PIE the file address of module-backed storage differs from
        the load address that neighbor pointers carry; keying nodes by file
        address silently breaks node identity.
        """

        value = MockSBValue(children={"data": MockSBValue(1)}, address=0x5000)
        value.GetAddress().GetFileAddress.return_value = 0x1000

        resolution = resolve_pointer_like(value)

        self.assertEqual(resolution.kind, "object_address_fallback")
        self.assertEqual(resolution.address, 0x5000)

    def test_object_address_fallback_uses_file_address_without_process(self):
        """Ensure static contexts (no load address) still resolve an address."""

        value = MockSBValue(children={"data": MockSBValue(1)}, address=0x2000)
        value.GetLoadAddress = lambda: 0xFFFFFFFFFFFFFFFF
        value.GetAddress().GetFileAddress.return_value = 0x2000

        resolution = resolve_pointer_like(value)

        self.assertEqual(resolution.kind, "object_address_fallback")
        self.assertEqual(resolution.address, 0x2000)


if __name__ == "__main__":
    unittest.main()
