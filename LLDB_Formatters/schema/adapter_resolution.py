# ============================================================================ #
"""
Adapter selection internals for Pretty LLDB schema resolution.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import re
from typing import Optional, Tuple

from ..core.helpers import type_has_field
from ..core.pointers import get_nonsynthetic_value
from ..core.probes import AdapterProbeResult, ProbeContext

_COMPILED_TYPE_PATTERN_CACHE = {}
_UNRESOLVED = object()


def _has_lldb_method(value, method_name):
    """Return whether `value` exposes a concrete LLDB-style method."""

    method = getattr(value, method_name, None)
    if not callable(method):
        return False

    if type(value).__module__ == "unittest.mock":
        return method_name in getattr(value, "__dict__", {})
    return True


class _AdapterResolutionContext:
    """Cache one adapter-selection pass over an LLDB value or type."""

    def __init__(self, value_or_type):
        self.value = value_or_type
        self.base_value = (
            get_nonsynthetic_value(value_or_type)
            if _has_lldb_method(value_or_type, "GetNonSyntheticValue")
            else value_or_type
        )
        self.type_name = ""
        if _has_lldb_method(self.base_value, "GetTypeName"):
            self.type_name = self.base_value.GetTypeName() or ""

        self._type_obj = _UNRESOLVED
        self._children = {}
        self._fields = {}

    def is_valid_value(self):
        """Return whether the cached base value can be probed for children."""

        if not self.base_value or not _has_lldb_method(self.base_value, "IsValid"):
            return False
        return self.base_value.IsValid()

    @property
    def type_obj(self):
        """Return the cached type object for this selection context."""

        if self._type_obj is not _UNRESOLVED:
            return self._type_obj

        if _has_lldb_method(self.value, "GetType"):
            self._type_obj = self.value.GetType()
        elif _has_lldb_method(self.base_value, "GetType"):
            self._type_obj = self.base_value.GetType()
        else:
            self._type_obj = self.value
        return self._type_obj

    def child_for(self, candidate):
        """Return and cache one concrete child lookup by candidate name."""

        if candidate in self._children:
            return self._children[candidate]

        child = None
        if self.is_valid_value():
            child = self.base_value.GetChildMemberWithName(candidate)
            if not (child and child.IsValid()):
                child = None
        self._children[candidate] = child
        return child

    def type_has_field(self, candidate):
        """Return and cache whether the current type exposes one field."""

        if candidate not in self._fields:
            self._fields[candidate] = type_has_field(self.type_obj, candidate)
        return self._fields[candidate]

    def resolve_child_or_field(self, candidates: Tuple[str, ...]):
        """Resolve the first matching child or declared field."""

        if not self.is_valid_value():
            return None, None

        for candidate in candidates:
            child = self.child_for(candidate)
            if child is not None:
                return candidate, child

        for candidate in candidates:
            if self.type_has_field(candidate):
                return candidate, None

        return None, None


def _type_name_matches(type_name: str, patterns: Tuple[str, ...]) -> bool:
    """Return whether a type name matches at least one adapter pattern."""

    if not patterns:
        return False
    compiled_patterns = _COMPILED_TYPE_PATTERN_CACHE.get(patterns)
    if compiled_patterns is None:
        compiled_patterns = tuple(
            re.compile(pattern, flags=re.IGNORECASE) for pattern in patterns
        )
        _COMPILED_TYPE_PATTERN_CACHE[patterns] = compiled_patterns
    return any(pattern.search(type_name) for pattern in compiled_patterns)


def _resolve_child_or_field(value, candidates: Tuple[str, ...]):
    """Resolve the first matching child or declared field among `candidates`."""

    return _AdapterResolutionContext(value).resolve_child_or_field(candidates)


def _resolve_type_field(type_obj, candidates: Tuple[str, ...]) -> Optional[str]:
    """Return the first candidate field that exists on `type_obj`."""

    if not type_obj:
        return None

    for candidate in candidates:
        if type_has_field(type_obj, candidate):
            return candidate
    return None


def _select_value_adapter(value, adapters, probe_context=None):
    """Choose the best adapter for a concrete LLDB value instance."""

    probe_context = probe_context or ProbeContext()
    resolution_context = _AdapterResolutionContext(value)
    if not resolution_context.is_valid_value():
        return None

    for adapter in adapters:
        matched_fields = {}
        matched_children = {}
        for role, candidates in adapter.roles.items():
            matched_field, matched_child = resolution_context.resolve_child_or_field(
                candidates
            )
            matched_fields[role] = matched_field
            matched_children[role] = matched_child
        result = AdapterProbeResult.from_adapter(
            adapter,
            matched_fields,
            matched_children,
            _type_name_matches(
                resolution_context.type_name,
                adapter.type_name_patterns,
            ),
        )
        probe_context.record_adapter_result(result)

    best = probe_context.best_adapter_result()
    if not best or not best.is_accepted:
        return None
    return best.to_adapter_match()


def _select_type_adapter(value_or_type, adapters, probe_context=None):
    """Choose the best adapter using type metadata only."""

    probe_context = probe_context or ProbeContext()
    resolution_context = _AdapterResolutionContext(value_or_type)

    for adapter in adapters:
        matched_fields = {}
        for role, candidates in adapter.roles.items():
            matched_field = None
            for candidate in candidates:
                if resolution_context.type_has_field(candidate):
                    matched_field = candidate
                    break
            matched_fields[role] = matched_field
        result = AdapterProbeResult.from_adapter(
            adapter,
            matched_fields,
            {},
            _type_name_matches(
                resolution_context.type_name,
                adapter.type_name_patterns,
            ),
        )
        probe_context.record_adapter_result(result)

    best = probe_context.best_adapter_result()
    if not best or not best.is_accepted:
        return None
    return best.to_adapter_match()


def _select_node_adapter(value_or_type, adapters):
    """Resolve a node adapter using type metadata first, then concrete children."""

    match = _select_type_adapter(value_or_type, adapters)
    if match is not None:
        return match

    if hasattr(value_or_type, "GetChildMemberWithName"):
        return _select_value_adapter(value_or_type, adapters)
    return None


def _empty_adapter_match():
    """Return the neutral adapter-match payload used when no schema matches."""

    return {
        "adapter": None,
        "matched_fields": {},
        "matched_children": {},
        "score": (0, 0, 0, 0),
        "confidence": "none",
        "facts": (),
        "probe_result": None,
    }


__all__ = [
    "_AdapterResolutionContext",
    "_empty_adapter_match",
    "_resolve_child_or_field",
    "_resolve_type_field",
    "_select_node_adapter",
    "_select_type_adapter",
    "_select_value_adapter",
    "_type_name_matches",
]
