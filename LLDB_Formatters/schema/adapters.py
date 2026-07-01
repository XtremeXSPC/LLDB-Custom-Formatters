# ============================================================================ #
"""
Adapter-driven schema resolution for Pretty LLDB structures.

This module defines the adapter catalog used to map user-defined container and
node layouts onto the semantic roles expected by the extraction layer. The
resulting schema objects provide a stable contract for summaries, traversal
strategies, renderers, and synthetic providers.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from ..core.abi_layouts import iter_container_values
from ..core.helpers import get_child_member_by_names, type_has_field
from ..core.pointers import get_nonsynthetic_value, get_raw_pointer
from ..core.probes import AdapterProbeResult, ProbeContext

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
    value_field: Optional[str] = None
    next_field: Optional[str] = None
    prev_field: Optional[str] = None


@dataclass
class TreeContainerSchema:
    """Capture the resolved storage fields for a supported tree container."""

    adapter_name: Optional[str] = None
    root_field: Optional[str] = None
    size_field: Optional[str] = None
    root_ptr: Optional[object] = None
    size_member: Optional[object] = None


@dataclass
class TreeNodeSchema:
    """Capture the resolved child/value fields for one tree node layout."""

    adapter_name: Optional[str] = None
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
    value_field: Optional[str] = None
    neighbors_field: Optional[str] = None


_COMPILED_TYPE_PATTERN_CACHE = {}
_UNRESOLVED = object()


def _has_lldb_method(value, method_name):
    """Return whether `value` exposes a concrete LLDB-style method."""

    method = getattr(value, method_name, None)
    if not callable(method):
        return False

    # unittest.mock.Mock manufactures arbitrary attributes on demand, which makes
    # hasattr/getattr too permissive for type-only mocks used in adapter tests.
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


def _adapter_with_source(adapter_definition, source_plugin):
    """Return an adapter carrying the requested plugin source metadata."""

    if source_plugin is not None:
        source_plugin = getattr(source_plugin, "name", str(source_plugin))
    if source_plugin is None or adapter_definition.source_plugin == source_plugin:
        return adapter_definition
    return AdapterDefinition(
        name=adapter_definition.name,
        roles=adapter_definition.roles,
        required_roles=adapter_definition.required_roles,
        type_name_patterns=adapter_definition.type_name_patterns,
        source_plugin=source_plugin,
    )


def _append_adapter(adapter_registry, adapter_definition, source_plugin=None):
    """Append one adapter to a registry unless the exact definition exists."""

    adapter = _adapter_with_source(adapter_definition, source_plugin)
    for existing in adapter_registry:
        if existing == adapter:
            return adapter, adapter_registry
    return adapter, adapter_registry + (adapter,)


def register_linear_container_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided linear container adapter."""

    global LINEAR_CONTAINER_ADAPTERS
    adapter, LINEAR_CONTAINER_ADAPTERS = _append_adapter(
        LINEAR_CONTAINER_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_linear_node_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided linear node adapter."""

    global LINEAR_NODE_ADAPTERS
    adapter, LINEAR_NODE_ADAPTERS = _append_adapter(
        LINEAR_NODE_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_tree_container_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided tree container adapter."""

    global TREE_CONTAINER_ADAPTERS
    adapter, TREE_CONTAINER_ADAPTERS = _append_adapter(
        TREE_CONTAINER_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_tree_node_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided tree node adapter."""

    global TREE_NODE_ADAPTERS
    adapter, TREE_NODE_ADAPTERS = _append_adapter(
        TREE_NODE_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_graph_container_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided graph container adapter."""

    global GRAPH_CONTAINER_ADAPTERS
    adapter, GRAPH_CONTAINER_ADAPTERS = _append_adapter(
        GRAPH_CONTAINER_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


def register_graph_node_adapter(adapter_definition, source_plugin=None):
    """Register a plugin-provided graph node adapter."""

    global GRAPH_NODE_ADAPTERS
    adapter, GRAPH_NODE_ADAPTERS = _append_adapter(
        GRAPH_NODE_ADAPTERS,
        adapter_definition,
        source_plugin,
    )
    return adapter


LINEAR_CONTAINER_ADAPTERS = (
    AdapterDefinition(
        name="linear_standard_container",
        roles={
            "head": ("head", "m_head", "_head", "top"),
            "tail": ("tail", "m_tail", "_tail", "rear", "back"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("head",),
        type_name_patterns=(r"list", r"stack", r"queue"),
    ),
    AdapterDefinition(
        name="linear_first_container",
        roles={
            "head": ("first", "front", "begin", "begin_", "first_node"),
            "tail": ("last", "back", "end", "end_", "tail", "rear"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("head",),
        type_name_patterns=(r"list", r"queue"),
    ),
)

LINEAR_NODE_ADAPTERS = (
    AdapterDefinition(
        name="linear_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "next": ("next", "m_next", "_next", "pNext"),
            "prev": ("prev", "m_prev", "_prev", "pPrev", "previous"),
        },
        required_roles=("value", "next"),
        type_name_patterns=(r"list", r"node", r"stack", r"queue"),
    ),
    AdapterDefinition(
        name="linear_link_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "next": ("link", "m_link", "_link", "node_next", "next_node", "next_"),
            "prev": ("back", "prev", "previous", "prev_link", "previous_link"),
        },
        required_roles=("value", "next"),
        type_name_patterns=(r"list", r"node"),
    ),
)

TREE_CONTAINER_ADAPTERS = (
    AdapterDefinition(
        name="tree_standard_container",
        roles={
            "root": ("root", "m_root", "_root"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("root",),
        type_name_patterns=(r"tree",),
    ),
    AdapterDefinition(
        name="tree_alt_container",
        roles={
            "root": ("root_node", "origin", "entry"),
            "size": COMMON_SIZE_FIELDS,
        },
        required_roles=("root",),
        type_name_patterns=(r"tree",),
    ),
)

TREE_NODE_ADAPTERS = (
    AdapterDefinition(
        name="tree_binary_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "left": ("left", "m_left", "_left"),
            "right": ("right", "m_right", "_right"),
        },
        required_roles=("value",),
        type_name_patterns=(r"tree", r"node"),
    ),
    AdapterDefinition(
        name="tree_binary_alt_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "left": ("lhs", "left_child", "child_left"),
            "right": ("rhs", "right_child", "child_right"),
        },
        required_roles=("value",),
        type_name_patterns=(r"tree", r"node"),
    ),
    AdapterDefinition(
        name="tree_nary_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "children": ("children", "m_children", "_children"),
        },
        required_roles=("value", "children"),
        type_name_patterns=(r"tree", r"node"),
    ),
    AdapterDefinition(
        name="tree_nary_alt_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "children": ("kids", "child_nodes", "nodes", "descendants"),
        },
        required_roles=("value", "children"),
        type_name_patterns=(r"tree", r"node"),
    ),
)

GRAPH_CONTAINER_ADAPTERS = (
    AdapterDefinition(
        name="graph_standard_container",
        roles={
            "nodes": ("nodes", "m_nodes", "adj", "adjacency_list"),
            "node_count": ("num_nodes", "V", "node_count"),
            "edge_count": ("num_edges", "E", "edge_count"),
        },
        required_roles=("nodes",),
        type_name_patterns=(r"graph",),
    ),
    AdapterDefinition(
        name="graph_alt_container",
        roles={
            "nodes": ("vertices", "vertex_list", "graph_nodes"),
            "node_count": ("vertex_count", "vertices_count", "num_vertices"),
            "edge_count": ("edge_total", "edges_count", "num_edges"),
        },
        required_roles=("nodes",),
        type_name_patterns=(r"graph",),
    ),
)

GRAPH_NODE_ADAPTERS = (
    AdapterDefinition(
        name="graph_standard_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "neighbors": ("neighbors", "adj", "edges", "adjacency"),
        },
        required_roles=("value", "neighbors"),
        type_name_patterns=(r"graph", r"vertex", r"node"),
    ),
    AdapterDefinition(
        name="graph_alt_node",
        roles={
            "value": COMMON_VALUE_FIELDS,
            "neighbors": ("connections", "links", "adjacent", "neighbors_"),
        },
        required_roles=("value", "neighbors"),
        type_name_patterns=(r"graph", r"vertex", r"node"),
    ),
)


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
    """
    Resolve the first matching child or declared field among `candidates`.

    The helper returns both the matched field name and the concrete child when
    the value currently exposes one. When only type metadata is available, the
    second tuple entry remains `None`.
    """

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
    """
    Choose the best adapter for a concrete LLDB value instance.

    Adapters are scored by required-role coverage, type-name affinity, and the
    total number of semantic roles they can satisfy from the current value.
    """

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
    """
    Choose the best adapter using type metadata only.

    This path is used for node schemas, where the formatter often needs field
    names before it has a stable concrete child value for every semantic role.
    """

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
    """
    Resolve a node adapter using type metadata first, then concrete children.

    Some LLDB/toolchain combinations expose node children reliably on concrete
    `SBValue` instances while providing incomplete `SBType` field metadata. The
    fallback preserves the fast type-based path for healthy runtimes without
    abandoning otherwise readable node layouts.
    """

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


def _record_resolutions(diagnostics, adapter, matched_fields, role_names, probe_result=None):
    """Forward adapter field matches to the shared diagnostics collector."""

    if diagnostics is None or adapter is None:
        return

    if adapter.source_plugin and hasattr(diagnostics, "note"):
        diagnostics.note(
            "plugin_adapter",
            f"Matched adapter '{adapter.name}' from plugin '{adapter.source_plugin}'.",
            source_plugin=adapter.source_plugin,
            adapter=adapter.name,
        )

    if probe_result is not None and hasattr(diagnostics, "note"):
        diagnostics.note(
            "adapter_confidence",
            f"Matched adapter '{adapter.name}' with {probe_result.confidence.value} confidence.",
        )

    for role, candidates in adapter.roles.items():
        diagnostics.record_resolution(
            role_names[role],
            list(candidates),
            matched_fields.get(role),
        )


def resolve_linear_container_schema(value, diagnostics=None) -> LinearContainerSchema:
    """Resolve the storage schema for a supported linear container value."""

    match = _select_value_adapter(value, LINEAR_CONTAINER_ADAPTERS) or _empty_adapter_match()
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {
            "head": "container_head",
            "tail": "container_tail",
            "size": "container_size",
        },
        match.get("probe_result"),
    )
    return LinearContainerSchema(
        adapter_name=adapter.name if adapter else None,
        head_field=match["matched_fields"].get("head"),
        tail_field=match["matched_fields"].get("tail"),
        size_field=match["matched_fields"].get("size"),
        head_ptr=match["matched_children"].get("head"),
        tail_ptr=match["matched_children"].get("tail"),
        size_member=match["matched_children"].get("size"),
    )


def resolve_linear_node_schema(value_or_type, diagnostics=None) -> LinearNodeSchema:
    """Resolve the node schema for a supported linear structure layout."""

    match = _select_node_adapter(value_or_type, LINEAR_NODE_ADAPTERS) or _empty_adapter_match()
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {"value": "node_value", "next": "node_next", "prev": "node_prev"},
        match.get("probe_result"),
    )
    return LinearNodeSchema(
        adapter_name=adapter.name if adapter else None,
        value_field=match["matched_fields"].get("value"),
        next_field=match["matched_fields"].get("next"),
        prev_field=match["matched_fields"].get("prev"),
    )


def resolve_tree_container_schema(value, diagnostics=None) -> TreeContainerSchema:
    """Resolve the storage schema for a supported tree container value."""

    match = _select_value_adapter(value, TREE_CONTAINER_ADAPTERS) or _empty_adapter_match()
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {"root": "container_root", "size": "container_size"},
        match.get("probe_result"),
    )
    return TreeContainerSchema(
        adapter_name=adapter.name if adapter else None,
        root_field=match["matched_fields"].get("root"),
        size_field=match["matched_fields"].get("size"),
        root_ptr=match["matched_children"].get("root"),
        size_member=match["matched_children"].get("size"),
    )


def resolve_tree_node_schema(value_or_type, diagnostics=None) -> TreeNodeSchema:
    """Resolve the node schema for a supported binary or n-ary tree layout."""

    match = _select_node_adapter(value_or_type, TREE_NODE_ADAPTERS) or _empty_adapter_match()
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {
            "value": "node_value",
            "left": "node_left",
            "right": "node_right",
            "children": "node_children",
        },
        match.get("probe_result"),
    )
    return TreeNodeSchema(
        adapter_name=adapter.name if adapter else None,
        value_field=match["matched_fields"].get("value"),
        left_field=match["matched_fields"].get("left"),
        right_field=match["matched_fields"].get("right"),
        children_field=match["matched_fields"].get("children"),
    )


def resolve_graph_container_schema(value, diagnostics=None) -> GraphContainerSchema:
    """Resolve the storage schema for a supported graph container value."""

    match = _select_value_adapter(value, GRAPH_CONTAINER_ADAPTERS) or _empty_adapter_match()
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {
            "nodes": "container_nodes",
            "node_count": "container_node_count",
            "edge_count": "container_edge_count",
        },
        match.get("probe_result"),
    )
    return GraphContainerSchema(
        adapter_name=adapter.name if adapter else None,
        nodes_field=match["matched_fields"].get("nodes"),
        node_count_field=match["matched_fields"].get("node_count"),
        edge_count_field=match["matched_fields"].get("edge_count"),
        nodes_container=match["matched_children"].get("nodes"),
        node_count_member=match["matched_children"].get("node_count"),
        edge_count_member=match["matched_children"].get("edge_count"),
    )


def resolve_graph_node_schema(value_or_type, diagnostics=None) -> GraphNodeSchema:
    """Resolve the node schema for a supported graph node layout."""

    match = _select_node_adapter(value_or_type, GRAPH_NODE_ADAPTERS) or _empty_adapter_match()
    adapter = match["adapter"]
    _record_resolutions(
        diagnostics,
        adapter,
        match["matched_fields"],
        {"value": "node_value", "neighbors": "node_neighbors"},
        match.get("probe_result"),
    )
    return GraphNodeSchema(
        adapter_name=adapter.name if adapter else None,
        value_field=match["matched_fields"].get("value"),
        neighbors_field=match["matched_fields"].get("neighbors"),
    )


def get_resolved_child(value, field_name):
    """Return the concrete child for one previously resolved field name."""

    if not field_name:
        return None
    return get_child_member_by_names(value, [field_name])


def get_tree_children(node_struct, schema: Optional[TreeNodeSchema] = None):
    """
    Return the non-null children for a tree node using the resolved schema.

    The helper supports both n-ary container fields and classic binary
    left/right layouts, always filtering out null pointer entries.
    """

    if schema is None:
        schema = resolve_tree_node_schema(node_struct)

    children = []
    if schema.children_field:
        children_container = get_resolved_child(node_struct, schema.children_field)
        if (
            children_container
            and children_container.IsValid()
            and children_container.MightHaveChildren()
        ):
            for child in iter_container_values(children_container):
                if child and get_raw_pointer(child) != 0:
                    children.append(child)
            return children

    for field_name in (schema.left_field, schema.right_field):
        child = get_resolved_child(node_struct, field_name)
        if child and get_raw_pointer(child) != 0:
            children.append(child)

    return children
