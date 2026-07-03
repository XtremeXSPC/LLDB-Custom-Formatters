# ============================================================================ #
"""
Adapter contract types for schema resolution.

These dataclasses define the stable adapter-facing contract used by core
schema resolution and plugin-provided layout bindings.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

COMMON_VALUE_FIELDS = (
    "value",
    "val",
    "data",
    "m_data",
    "key",
    "payload",
    "m_payload",
    "element",
    "item",
    "node_value",
)

COMMON_SIZE_FIELDS = (
    "size",
    "m_size",
    "_size",
    "count",
    "length",
    "len",
    "node_count",
)


@dataclass(frozen=True)
class AdapterDefinition:
    """Describe one adapter candidate and the semantic roles it can satisfy."""

    name: str
    roles: Dict[str, Tuple[str, ...]]
    required_roles: Tuple[str, ...] = ()
    type_name_patterns: Tuple[str, ...] = ()
    source_plugin: Optional[str] = None


@dataclass
class LinearContainerSchema:
    """Capture the resolved storage fields for a supported linear container."""

    adapter_name: Optional[str] = None
    confidence: str = "none"
    head_field: Optional[str] = None
    tail_field: Optional[str] = None
    size_field: Optional[str] = None
    head_ptr: Optional[object] = None
    tail_ptr: Optional[object] = None
    size_member: Optional[object] = None


@dataclass
class LinearNodeSchema:
    """Capture the resolved fields for one node in a linear structure."""

    adapter_name: Optional[str] = None
    confidence: str = "none"
    value_field: Optional[str] = None
    next_field: Optional[str] = None
    prev_field: Optional[str] = None


@dataclass
class TreeContainerSchema:
    """Capture the resolved storage fields for a supported tree container."""

    adapter_name: Optional[str] = None
    confidence: str = "none"
    root_field: Optional[str] = None
    size_field: Optional[str] = None
    root_ptr: Optional[object] = None
    size_member: Optional[object] = None


@dataclass
class TreeNodeSchema:
    """Capture the resolved child/value fields for one tree node layout."""

    adapter_name: Optional[str] = None
    confidence: str = "none"
    value_field: Optional[str] = None
    left_field: Optional[str] = None
    right_field: Optional[str] = None
    children_field: Optional[str] = None

    @property
    def child_mode(self) -> Optional[str]:
        """Describe whether the resolved node behaves like a binary or n-ary node."""

        if self.children_field:
            return "nary"
        if self.left_field or self.right_field:
            return "binary"
        return None


@dataclass
class GraphContainerSchema:
    """Capture the resolved storage fields for a supported graph container."""

    adapter_name: Optional[str] = None
    confidence: str = "none"
    nodes_field: Optional[str] = None
    node_count_field: Optional[str] = None
    edge_count_field: Optional[str] = None
    nodes_container: Optional[object] = None
    node_count_member: Optional[object] = None
    edge_count_member: Optional[object] = None


@dataclass
class GraphNodeSchema:
    """Capture the resolved payload and adjacency fields for one graph node."""

    adapter_name: Optional[str] = None
    confidence: str = "none"
    value_field: Optional[str] = None
    neighbors_field: Optional[str] = None


__all__ = [
    "COMMON_SIZE_FIELDS",
    "COMMON_VALUE_FIELDS",
    "AdapterDefinition",
    "GraphContainerSchema",
    "GraphNodeSchema",
    "LinearContainerSchema",
    "LinearNodeSchema",
    "TreeContainerSchema",
    "TreeNodeSchema",
]
