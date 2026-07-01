# ============================================================================ #
"""
Cached LLDB value probes for AlgoDataStruct array storage inspection.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from LLDB_Formatters.plugins.api import get_child_member_by_names

_MISSING = object()


def safe_is_valid(value):
    """Return whether a value behaves like a valid LLDB value."""

    try:
        return bool(value and value.IsValid())
    except Exception:
        return False


def safe_unsigned(value, default=0):
    """Read an unsigned integer from a value with a defensive fallback."""

    if not safe_is_valid(value):
        return default
    try:
        return value.GetValueAsUnsigned()
    except Exception:
        pass
    for reader_name in ("GetValue", "GetSummary"):
        try:
            text = getattr(value, reader_name)()
        except Exception:
            text = None
        if text is None:
            continue
        try:
            return int(str(text).strip().strip('"'), 0)
        except ValueError:
            continue
    return default


def safe_child_count(value):
    """Return the visible child count exposed by LLDB or zero."""

    try:
        return value.GetNumChildren()
    except Exception:
        return 0


def safe_type(value):
    """Return the LLDB type for a value when available."""

    try:
        return value.GetType()
    except Exception:
        return None


def safe_type_byte_size(type_obj):
    """Return the byte size for an LLDB type when it is a positive integer."""

    if type_obj is None:
        return None
    try:
        byte_size = type_obj.GetByteSize()
    except Exception:
        return None
    return byte_size if isinstance(byte_size, int) and byte_size > 0 else None


def safe_value_address(value):
    """Return a value's load/file address when LLDB exposes one."""

    if not safe_is_valid(value):
        return 0
    try:
        address = value.GetAddress()
        file_address = address.GetFileAddress()
    except Exception:
        return 0
    return file_address if isinstance(file_address, int) and file_address >= 0 else 0


class ArrayProbeContext:
    """Cache one ADS storage-probe pass over an LLDB value."""

    def __init__(self, value):
        self.value = value
        self._children = {}
        self._unsigned_fields = {}
        self._types = {}
        self._type_sizes = {}
        self._child_counts = {}
        self._addresses = {}
        self._template_element_type = _MISSING

    def child(self, field_name):
        """Return one named child from the root value, caching misses too."""

        if not field_name:
            return None
        if field_name not in self._children:
            self._children[field_name] = get_child_member_by_names(
                self.value,
                (field_name,),
            )
        return self._children[field_name]

    def child_match(self, candidates):
        """Return the first matching root child among candidate field names."""

        for candidate in candidates:
            child = self.child(candidate)
            if child is not None:
                return candidate, child
        return None, None

    def unsigned_field(self, field_name, default=None):
        """Read and cache one unsigned root field."""

        if not field_name:
            return default
        key = (field_name, default)
        if key not in self._unsigned_fields:
            child = self.child(field_name)
            self._unsigned_fields[key] = (
                safe_unsigned(child, default=default) if child else default
            )
        return self._unsigned_fields[key]

    def type_of(self, value):
        """Return and cache the LLDB type object for a value."""

        key = id(value)
        if key not in self._types:
            self._types[key] = safe_type(value)
        return self._types[key]

    def type_byte_size(self, type_obj):
        """Return and cache the positive byte size for a type object."""

        key = id(type_obj)
        if key not in self._type_sizes:
            self._type_sizes[key] = safe_type_byte_size(type_obj)
        return self._type_sizes[key]

    def child_count(self, value):
        """Return and cache the visible child count for a value."""

        key = id(value)
        if key not in self._child_counts:
            self._child_counts[key] = safe_child_count(value)
        return self._child_counts[key]

    def value_address(self, value):
        """Return and cache the address for a value."""

        key = id(value)
        if key not in self._addresses:
            self._addresses[key] = safe_value_address(value)
        return self._addresses[key]

    def template_element_type(self):
        """Return and cache the first usable template argument type."""

        if self._template_element_type is _MISSING:
            type_obj = self.type_of(self.value)
            element_type = None
            if type_obj is not None:
                try:
                    candidate = type_obj.GetTemplateArgumentType(0)
                except Exception:
                    candidate = None
                if self.type_byte_size(candidate):
                    element_type = candidate
            self._template_element_type = element_type
        return self._template_element_type

    def inline_storage_capacity(self, storage_value, element_type, fallback_size=None):
        """Infer inline storage capacity with cached type/count lookups."""

        storage_byte_size = self.type_byte_size(self.type_of(storage_value))
        element_size = self.type_byte_size(element_type)
        if storage_byte_size and element_size:
            return max(fallback_size or 0, storage_byte_size // element_size)

        child_count = self.child_count(storage_value)
        if child_count:
            return max(fallback_size or 0, child_count)
        return fallback_size


__all__ = [
    "ArrayProbeContext",
    "safe_child_count",
    "safe_is_valid",
    "safe_type",
    "safe_type_byte_size",
    "safe_unsigned",
    "safe_value_address",
]
