# ============================================================================ #
"""
Shared LLDB mock objects used across the Pretty LLDB test suite.

This module provides reusable mock implementations for the LLDB value and
container APIs so formatter, extraction, strategy, and command tests can run
against a consistent simulation of debugger behavior.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from unittest.mock import Mock


class MockSBValue:
    """Simulate the subset of `lldb.SBValue` used by the Pretty LLDB tests."""

    def __init__(
        self,
        value=None,
        children=None,
        is_pointer=False,
        name="value",
        type_name="MockType",
        pointee=None,
        address=None,
        address_map=None,
        valid=True,
    ):
        """Initialize one mock LLDB value with configurable children and pointer state."""

        self._value = value
        self._children = children if children else {}
        self._is_pointer = is_pointer or pointee is not None
        self._name = name
        self._type_name = type_name
        self._pointee = pointee
        self._address = address if address is not None else id(self)
        self._address_map = address_map or {}
        self._valid = valid
        self._type_mock = Mock()
        self._type_mock.IsPointerType.return_value = self._is_pointer
        field_signature = ",".join(sorted(self._children.keys()))
        self._type_mock.GetName.return_value = f"{self._type_name}|{field_signature}"

        mock_fields = []
        for name in self._children.keys():
            mock_field = Mock()
            mock_field.GetName.return_value = name
            mock_fields.append(mock_field)

        self._type_mock.GetNumberOfFields.return_value = len(mock_fields)
        self._type_mock.GetFieldAtIndex.side_effect = lambda i: mock_fields[i]
        self._addr_mock = Mock()
        self._addr_mock.GetFileAddress.return_value = self._address
        self._id = address if address is not None else id(self)

    def GetChildMemberWithName(self, name):
        """Return one named child value when present."""

        return self._children.get(name)

    def GetValueAsUnsigned(self):
        """Return an integer address suitable for raw-pointer style access."""

        if isinstance(self._value, int):
            return self._value
        if self._pointee is not None:
            return id(self._pointee)
        return id(self)

    def GetSummary(self):
        """Return the summary text associated with this mock value."""

        return str(self._value) if self._value is not None else ""

    def Dereference(self):
        """Return the pointee when present, otherwise return the value itself."""

        if self._pointee is not None:
            return self._pointee
        return self

    def GetValue(self):
        """Return the scalar value as text when available."""

        if self._value is None:
            return None
        return str(self._value)

    def IsValid(self):
        """Report whether the mock value should behave as valid."""

        return self._valid

    def GetType(self):
        """Return the mock type descriptor associated with this value."""

        return self._type_mock

    def GetAddress(self):
        """Return the mock address object for this value."""

        return self._addr_mock

    def GetLoadAddress(self):
        """Return the runtime load address, mirroring real `SBValue` behavior."""

        return self._address

    def GetID(self):
        """Return a stable LLDB-like identifier for this value."""

        return self._id

    def GetNonSyntheticValue(self):
        """Return the underlying non-synthetic representation of this value."""

        return self

    def GetName(self):
        """Return the debugger-visible name of this value."""

        return self._name

    def GetTypeName(self):
        """Return the debugger-visible type name of this value."""

        return self._type_name

    def GetNumChildren(self):
        """Return the number of named child values exposed by this mock."""

        return len(self._children)

    def GetChildAtIndex(self, index):
        """Return the child at one positional index when it exists."""

        try:
            return list(self._children.values())[index]
        except IndexError:
            return None

    def MightHaveChildren(self):
        """Report whether this mock exposes any children."""

        return bool(self._children)

    def CreateValueFromAddress(self, name, address, type_obj):
        """Create a named mock value by resolving one address in the address map."""

        target = self._address_map.get(address)
        if not target:
            return None
        return MockSBValue(
            value=target._value,
            children=target._children,
            is_pointer=target._is_pointer,
            name=name,
            type_name=target._type_name,
            pointee=target._pointee,
            address=address,
            address_map=getattr(target, "_address_map", None),
            valid=target._valid,
        )


class MockSBValueContainer(MockSBValue):
    """Simulate LLDB container values that expose indexed child access."""

    def __init__(self, items):
        """Initialize a mock container from an ordered item sequence."""

        super().__init__()
        self._items = items

    def GetNumChildren(self):
        """Return the number of indexed items held by the container."""

        return len(self._items)

    def GetChildAtIndex(self, index):
        """Return the item stored at one container index."""

        return self._items[index]

    def MightHaveChildren(self):
        """Report whether the container currently holds any items."""

        return len(self._items) > 0
