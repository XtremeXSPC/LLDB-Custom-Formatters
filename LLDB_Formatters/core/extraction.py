# ============================================================================ #
"""
Shared extraction layer for Pretty LLDB structure formatters.

This module converts supported LLDB values into normalized linear, tree, and
graph extraction models. The resulting structures carry both the extracted data
used by summaries and renderers and the diagnostics needed to explain how field
resolution and traversal behaved.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import inspect
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .abi_layouts import iter_container_values
from .helpers import (
    _safe_get_node_from_pointer,
    debug_print,
    g_config,
    get_nonsynthetic_value,
    get_raw_pointer,
    get_value_summary,
    type_has_field,
)
from ..schema.adapters import (
    get_resolved_child,
    get_tree_children,
    resolve_graph_container_schema,
    resolve_graph_node_schema,
    resolve_linear_container_schema,
    resolve_linear_node_schema,
    resolve_tree_container_schema,
    resolve_tree_node_schema,
)
from .traversal import BoundedTraversal


@dataclass
class FieldResolution:
    """Record how one semantic field role was matched during extraction."""

    role: str
    candidates: Tuple[str, ...]
    matched: Optional[str]


@dataclass
class ExtractionWarning:
    """Represent one warning emitted while extracting a structure."""

    code: str
    message: str


@dataclass
class ExtractionNote:
    """Represent one non-warning diagnostic note from extraction."""

    code: str
    message: str
    metadata: Dict[str, object] = field(default_factory=dict)


@dataclass
class ExtractionDiagnostics:
    """Collect field-resolution traces and warnings for one extraction pass."""

    structure_kind: str
    field_resolutions: List[FieldResolution] = field(default_factory=list)
    warnings: List[ExtractionWarning] = field(default_factory=list)
    notes: List[ExtractionNote] = field(default_factory=list)

    def record_resolution(
        self, role: str, candidates: List[str], matched: Optional[str]
    ) -> None:
        """Record the candidate set and final match for one semantic role."""

        debug_print(
            f"[{self.structure_kind}] resolve {role}: matched={matched or '<unresolved>'}, candidates={candidates}"
        )
        self.field_resolutions.append(
            FieldResolution(role=role, candidates=tuple(candidates), matched=matched)
        )

    def warn(self, code: str, message: str) -> None:
        """Append one warning and mirror it to debug logging when enabled."""

        debug_print(f"[{self.structure_kind}] warning {code}: {message}")
        self.warnings.append(ExtractionWarning(code=code, message=message))

    def note(self, code: str, message: str, **metadata) -> None:
        """Append one informational note unless it is already present."""

        metadata_payload = {
            key: value for key, value in metadata.items() if value is not None
        }
        for existing in self.notes:
            if (
                existing.code == code
                and existing.message == message
                and existing.metadata == metadata_payload
            ):
                return
        debug_print(f"[{self.structure_kind}] note {code}: {message}")
        self.notes.append(
            ExtractionNote(code=code, message=message, metadata=metadata_payload)
        )

    def compact_summary(self) -> str:
        """Render diagnostics as a compact suffix suitable for formatter summaries."""

        parts = []

        matched_fields = [
            f"{resolution.role}={resolution.matched}"
            for resolution in self.field_resolutions
            if resolution.matched
        ]
        if matched_fields:
            parts.append(", ".join(matched_fields))

        if self.warnings:
            warning_codes = ", ".join(warning.code for warning in self.warnings)
            parts.append(f"warnings={warning_codes}")

        if not parts:
            return ""

        return f" {{diag: {'; '.join(parts)}}}"


@dataclass
class LinearNode:
    """Represent one extracted node in a linear structure traversal."""

    address: int
    value: str
    next_address: int = 0
    prev_address: int = 0


@dataclass
class ExtractedLinearStructure:
    """Normalized extraction result for lists, stacks, queues, and similar chains."""

    diagnostics: ExtractionDiagnostics = field(
        default_factory=lambda: ExtractionDiagnostics("linear")
    )
    size: Optional[int] = None
    head_field: Optional[str] = None
    size_field: Optional[str] = None
    next_field: Optional[str] = None
    prev_field: Optional[str] = None
    value_field: Optional[str] = None
    head_address: int = 0
    tail_address: int = 0
    is_empty: bool = False
    is_doubly_linked: bool = False
    cycle_detected: bool = False
    is_circular: bool = False
    truncated: bool = False
    error_message: Optional[str] = None
    nodes: List[LinearNode] = field(default_factory=list)

    # ----- Sequence-view metadata ----- #
    # Optional facts describing a contiguous container (array/vector/stack/
    # queue/deque/ring) rendered as a grid by the ``webseq`` view. They are
    # ignored by the linked-list view and stay ``None``/``False`` for genuine
    # pointer chains, so the same normalized model serves both views.
    capacity: Optional[int] = None
    capacity_field: Optional[str] = None
    sequence_kind: Optional[str] = None
    front_index: Optional[int] = None
    rear_index: Optional[int] = None
    is_contiguous: bool = False

    @property
    def traversal_order(self) -> List[str]:
        """Return the visited node addresses in display-friendly hex form."""

        return [f"0x{node.address:x}" for node in self.nodes]

    @property
    def resolved_head_address(self) -> int:
        """
        Return the entry-pointer address, falling back to the first node.

        The head is always the first node in logical order, so this stays
        correct even for custom extractors that do not set ``head_address``
        explicitly.
        """

        if self.head_address:
            return self.head_address
        return self.nodes[0].address if self.nodes else 0

    @property
    def resolved_tail_address(self) -> int:
        """Return the tail address, falling back to the last node in order."""

        if self.tail_address:
            return self.tail_address
        return self.nodes[-1].address if self.nodes else 0


@dataclass
class TreeNode:
    """Represent one extracted tree node and the addresses of its children."""

    address: int
    value: str
    children: List[int] = field(default_factory=list)
    left_child: int = 0
    right_child: int = 0


@dataclass
class TreeEdge:
    """Represent one directed parent-child edge in an extracted tree."""

    source: int
    target: int


@dataclass
class ExtractedTreeStructure:
    """Normalized extraction result for binary and n-ary tree structures."""

    diagnostics: ExtractionDiagnostics = field(
        default_factory=lambda: ExtractionDiagnostics("tree")
    )
    size: Optional[int] = None
    root_field: Optional[str] = None
    size_field: Optional[str] = None
    value_field: Optional[str] = None
    child_mode: Optional[str] = None
    root_ptr: Optional[object] = None
    root_address: int = 0
    is_empty: bool = False
    truncated: bool = False
    error_message: Optional[str] = None
    nodes: List[TreeNode] = field(default_factory=list)
    edges: List[TreeEdge] = field(default_factory=list)


@dataclass
class GraphEdge:
    """Represent one directed edge recorded during graph extraction."""

    source: int
    target: int


@dataclass
class GraphNode:
    """Represent one extracted graph node and its neighbor addresses."""

    address: int
    value: str
    neighbors: List[int] = field(default_factory=list)


@dataclass
class ExtractedGraphStructure:
    """Normalized extraction result for adjacency-list-style graph structures."""

    diagnostics: ExtractionDiagnostics = field(
        default_factory=lambda: ExtractionDiagnostics("graph")
    )
    size_field: Optional[str] = None
    edge_count_field: Optional[str] = None
    nodes_field: Optional[str] = None
    value_field: Optional[str] = None
    neighbors_field: Optional[str] = None
    num_nodes: Optional[int] = None
    num_edges: Optional[int] = None
    is_empty: bool = False
    truncated: bool = False
    error_message: Optional[str] = None
    nodes: List[GraphNode] = field(default_factory=list)
    edges: List[GraphEdge] = field(default_factory=list)


@dataclass
class TableBucket:
    """Represent one bucket or slot group in a table-like structure."""

    index: int
    address: int = 0
    state: str = "present"
    entry_count: Optional[int] = None


@dataclass
class TableEntry:
    """Represent one key/value entry in a table-like structure."""

    address: int
    key: str
    value: Optional[str] = None
    bucket_index: Optional[int] = None
    slot_index: Optional[int] = None
    state: str = "occupied"
    hash_value: Optional[str] = None


@dataclass
class ExtractedTableStructure:
    """Normalized extraction result for hash tables, maps, sets, and dictionaries."""

    diagnostics: ExtractionDiagnostics = field(
        default_factory=lambda: ExtractionDiagnostics("table")
    )
    size: Optional[int] = None
    capacity: Optional[int] = None
    bucket_count: Optional[int] = None
    occupied_count: Optional[int] = None
    deleted_count: Optional[int] = None
    load_factor: Optional[float] = None
    max_load_factor: Optional[float] = None
    buckets_field: Optional[str] = None
    entries_field: Optional[str] = None
    size_field: Optional[str] = None
    capacity_field: Optional[str] = None
    key_field: Optional[str] = None
    value_field: Optional[str] = None
    bucket_mode: Optional[str] = None
    is_empty: bool = False
    truncated: bool = False
    error_message: Optional[str] = None
    buckets: List[TableBucket] = field(default_factory=list)
    entries: List[TableEntry] = field(default_factory=list)


@dataclass
class MatrixCell:
    """Represent one materialized matrix cell."""

    row: int
    column: int
    value: str
    address: int = 0
    state: str = "stored"


@dataclass
class ExtractedMatrixStructure:
    """Normalized extraction result for dense and sparse matrix structures."""

    diagnostics: ExtractionDiagnostics = field(
        default_factory=lambda: ExtractionDiagnostics("matrix")
    )
    row_count: Optional[int] = None
    column_count: Optional[int] = None
    non_zero_count: Optional[int] = None
    stored_count: Optional[int] = None
    storage_mode: Optional[str] = None
    row_count_field: Optional[str] = None
    column_count_field: Optional[str] = None
    row_offsets_field: Optional[str] = None
    column_indices_field: Optional[str] = None
    values_field: Optional[str] = None
    entries_field: Optional[str] = None
    is_empty: bool = False
    truncated: bool = False
    error_message: Optional[str] = None
    cells: List[MatrixCell] = field(default_factory=list)


@dataclass(frozen=True)
class StructureExtractorRegistration:
    """Describe one plugin-provided custom structure extractor."""

    name: str
    priority: int
    detector: Callable[[object], bool]
    extractor: Callable[[object], object]
    source_plugin: Optional[str] = None
    supports_max_items: bool = False


CUSTOM_STRUCTURE_EXTRACTORS: List[StructureExtractorRegistration] = []
_SORTED_CUSTOM_STRUCTURE_EXTRACTORS: Optional[
    Tuple[StructureExtractorRegistration, ...]
] = None
_CUSTOM_STRUCTURE_KIND_PREFIX = "custom:"


def _extractor_supports_max_items(extractor):
    """Return whether a custom extractor accepts the bounded-extraction keyword."""

    try:
        signature = inspect.signature(extractor)
    except (TypeError, ValueError):
        return False

    return any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD or parameter.name == "max_items"
        for parameter in signature.parameters.values()
    )


def register_structure_extractor(
    name,
    priority,
    detector,
    extractor,
    source_plugin=None,
):
    """
    Register a plugin-provided detector/extractor pair.

    Higher-priority custom extractors are evaluated before lower-priority
    registrations and before the built-in structure-kind detection path.
    """

    if not name:
        raise ValueError("Custom structure extractors require a non-empty name.")
    if not callable(detector):
        raise TypeError("Custom structure extractor detectors must be callable.")
    if not callable(extractor):
        raise TypeError("Custom structure extractors must be callable.")
    if source_plugin is not None:
        source_plugin = getattr(source_plugin, "name", str(source_plugin))

    registration = StructureExtractorRegistration(
        name=name,
        priority=int(priority),
        detector=detector,
        extractor=extractor,
        source_plugin=source_plugin,
        supports_max_items=_extractor_supports_max_items(extractor),
    )
    for existing in CUSTOM_STRUCTURE_EXTRACTORS:
        if existing == registration:
            return existing
    global _SORTED_CUSTOM_STRUCTURE_EXTRACTORS
    CUSTOM_STRUCTURE_EXTRACTORS.append(registration)
    _SORTED_CUSTOM_STRUCTURE_EXTRACTORS = None
    return registration


def _iter_custom_structure_extractors():
    """Yield custom extractors in deterministic priority order."""

    global _SORTED_CUSTOM_STRUCTURE_EXTRACTORS
    if _SORTED_CUSTOM_STRUCTURE_EXTRACTORS is None:
        _SORTED_CUSTOM_STRUCTURE_EXTRACTORS = tuple(
            sorted(
                CUSTOM_STRUCTURE_EXTRACTORS,
                key=lambda registration: (-registration.priority, registration.name),
            )
        )
    return _SORTED_CUSTOM_STRUCTURE_EXTRACTORS


def _custom_structure_kind(name):
    """Return the public structure-kind token for a custom extractor."""

    return f"{_CUSTOM_STRUCTURE_KIND_PREFIX}{name}"


def _custom_name_from_kind(structure_kind):
    """Return the extractor name embedded in a custom structure-kind token."""

    if not structure_kind or not structure_kind.startswith(
        _CUSTOM_STRUCTURE_KIND_PREFIX
    ):
        return None
    return structure_kind[len(_CUSTOM_STRUCTURE_KIND_PREFIX) :]


def _find_custom_structure_extractor(name):
    """Find a registered custom extractor by name."""

    for registration in _iter_custom_structure_extractors():
        if registration.name == name:
            return registration
    return None


def _invoke_custom_structure_extractor(registration, valobj, max_items=None):
    """
    Invoke a plugin extractor while preserving the original one-argument API.

    Newer extractors can opt into bounded extraction by accepting a `max_items`
    keyword argument or arbitrary keyword arguments. Older extractors continue
    receiving only the value object.
    """

    extractor = registration.extractor
    if registration.supports_max_items:
        return extractor(valobj, max_items=max_items)
    return extractor(valobj)


def _match_custom_structure_extractor(valobj):
    """Return the highest-priority custom extractor whose detector accepts a value."""

    for registration in _iter_custom_structure_extractors():
        try:
            if registration.detector(valobj):
                return registration
        except Exception as exc:
            debug_print(f"Custom detector '{registration.name}' failed: {exc}")
    return None


def _annotate_custom_extraction(extraction, registration):
    """Record the custom extractor source in the returned extraction diagnostics."""

    diagnostics = getattr(extraction, "diagnostics", None)
    if not diagnostics or not hasattr(diagnostics, "note"):
        return extraction

    source = (
        f" from plugin '{registration.source_plugin}'"
        if registration.source_plugin
        else ""
    )
    diagnostics.note(
        "plugin_extractor",
        f"Matched custom extractor '{registration.name}'{source}.",
        source_plugin=registration.source_plugin,
        extractor=registration.name,
    )
    return extraction


def _resolve_child_field(value, role: str, candidates: List[str], diagnostics):
    """Resolve one child field by candidate names and record the diagnostic result."""

    matched_name = None
    matched_child = None

    base_value = get_nonsynthetic_value(value)
    if base_value and base_value.IsValid():
        for candidate in candidates:
            child = base_value.GetChildMemberWithName(candidate)
            if child and child.IsValid():
                matched_name = candidate
                matched_child = child
                break

    diagnostics.record_resolution(role, candidates, matched_name)
    return matched_name, matched_child


def _resolve_type_field_name(type_obj, role: str, candidates: List[str], diagnostics):
    """Resolve one field name directly from type metadata and record the outcome."""

    matched_name = None

    if type_obj:
        for candidate in candidates:
            if type_has_field(type_obj, candidate):
                matched_name = candidate
                break

    diagnostics.record_resolution(role, candidates, matched_name)
    return matched_name


def _resolve_existing_child_name(value, role: str, candidates: List[str], diagnostics):
    """Resolve the first existing child name from a candidate list."""

    matched_name = None

    base_value = get_nonsynthetic_value(value)
    if base_value and base_value.IsValid():
        for candidate in candidates:
            child = base_value.GetChildMemberWithName(candidate)
            if child and child.IsValid():
                matched_name = candidate
                break

    diagnostics.record_resolution(role, candidates, matched_name)
    return matched_name


def _safe_num_children(value) -> int:
    """Return the number of visible children for a value with a safe fallback."""

    base_value = get_nonsynthetic_value(value)
    if not base_value or not base_value.IsValid():
        return 0
    try:
        return base_value.GetNumChildren()
    except Exception:
        return 0


def _safe_child_at_index(value, index):
    """Return one visible child without filtering invalid entries ahead of extraction."""

    base_value = get_nonsynthetic_value(value)
    if not base_value or not base_value.IsValid():
        return None
    try:
        return base_value.GetChildAtIndex(index)
    except Exception:
        return None


def _iter_container_entries_for_extraction(value):
    """
    Return container entries while preserving invalid children when LLDB exposes them.

    The normalized ABI-aware iterator remains the primary path. When it yields
    no entries but the container still advertises visible children, we fall
    back to raw indexed access so extraction can emit diagnostics for invalid
    placeholders instead of silently dropping them.
    """

    entries = iter_container_values(value)
    if entries:
        return entries

    try:
        type_name = (value.GetTypeName() or "").lower()
    except Exception:
        type_name = ""
    if "vector<" in type_name:
        return []

    raw_entries = []
    for index in range(_safe_num_children(value)):
        child = _safe_child_at_index(value, index)
        if child is not None:
            raw_entries.append(child)
    return raw_entries


def _detect_builtin_structure_kind(valobj) -> Optional[str]:
    """Infer whether a value matches a built-in structure family."""

    if resolve_linear_container_schema(valobj).head_field:
        return "linear"
    if resolve_tree_container_schema(valobj).root_field:
        return "tree"
    if resolve_graph_container_schema(valobj).nodes_field:
        return "graph"
    return None


def detect_structure_kind(valobj) -> Optional[str]:
    """Infer whether a value looks like a supported or plugin-provided structure."""

    custom_registration = _match_custom_structure_extractor(valobj)
    if custom_registration:
        return _custom_structure_kind(custom_registration.name)
    return _detect_builtin_structure_kind(valobj)


def extract_supported_structure(
    valobj,
    max_items: Optional[int] = None,
    structure_kind: Optional[str] = None,
):
    """Detect or reuse a structure kind and run the matching extraction routine."""

    if structure_kind is None:
        custom_registration = _match_custom_structure_extractor(valobj)
        if custom_registration:
            extraction = _invoke_custom_structure_extractor(
                custom_registration,
                valobj,
                max_items=max_items,
            )
            return (
                _custom_structure_kind(custom_registration.name),
                _annotate_custom_extraction(extraction, custom_registration),
            )
        structure_kind = _detect_builtin_structure_kind(valobj)

    custom_name = _custom_name_from_kind(structure_kind)
    if custom_name:
        custom_registration = _find_custom_structure_extractor(custom_name)
        if custom_registration:
            extraction = _invoke_custom_structure_extractor(
                custom_registration,
                valobj,
                max_items=max_items,
            )
            return (
                _custom_structure_kind(custom_registration.name),
                _annotate_custom_extraction(extraction, custom_registration),
            )
        return structure_kind, None

    if structure_kind == "linear":
        return structure_kind, extract_linear_structure(valobj, max_items=max_items)
    if structure_kind == "tree":
        return structure_kind, extract_tree_structure(valobj, max_nodes=max_items)
    if structure_kind == "graph":
        return structure_kind, extract_graph_structure(valobj, max_nodes=max_items)
    return None, None


def extract_linear_structure(
    valobj, max_items: Optional[int] = None
) -> ExtractedLinearStructure:
    """Extract a normalized linear structure model from a list-like container."""

    diagnostics = ExtractionDiagnostics("linear")
    container_schema = resolve_linear_container_schema(valobj, diagnostics)

    extraction = ExtractedLinearStructure(
        diagnostics=diagnostics,
        head_field=container_schema.head_field,
        size_field=container_schema.size_field,
    )
    if container_schema.size_member:
        extraction.size = container_schema.size_member.GetValueAsUnsigned()

    if not container_schema.head_ptr and not extraction.head_field:
        extraction.error_message = (
            "Unsupported linear layout: missing head pointer member."
        )
        diagnostics.warn("missing_head", "Could not find a valid head/top member.")
        return extraction

    if not container_schema.head_ptr or get_raw_pointer(container_schema.head_ptr) == 0:
        extraction.is_empty = True
        if extraction.size is None:
            extraction.size = 0
        return extraction

    first_node = _safe_get_node_from_pointer(
        container_schema.head_ptr,
        diagnostics=diagnostics,
        context="linear head node",
    )
    if not first_node or not first_node.IsValid():
        extraction.error_message = "Could not dereference the resolved head pointer."
        diagnostics.warn(
            "invalid_head", "The resolved head pointer could not be dereferenced."
        )
        return extraction

    node_schema = resolve_linear_node_schema(first_node, diagnostics)
    extraction.next_field = node_schema.next_field
    extraction.prev_field = node_schema.prev_field
    extraction.value_field = node_schema.value_field
    extraction.is_doubly_linked = node_schema.prev_field is not None
    extraction.head_address = get_raw_pointer(container_schema.head_ptr)
    extraction.tail_address = get_raw_pointer(container_schema.tail_ptr)

    if not extraction.next_field or not extraction.value_field:
        extraction.error_message = (
            "Unsupported linear layout: missing node value/next fields."
        )
        diagnostics.warn(
            "missing_node_schema",
            "Could not determine the linear node value/next fields.",
        )
        return extraction

    current_ptr = container_schema.head_ptr
    traversal_limit = max_items if max_items is not None else 10000
    traversal = BoundedTraversal(limit=traversal_limit)

    while get_raw_pointer(current_ptr) != 0:
        if not traversal.require_capacity():
            extraction.truncated = True
            diagnostics.warn(
                "truncated",
                f"Traversal stopped after reaching the limit of {traversal_limit} items.",
            )
            break

        node_addr = get_raw_pointer(current_ptr)
        visit = traversal.visit_address(node_addr)
        if visit.repeated:
            extraction.cycle_detected = True
            # A cycle that returns to the head is the canonical circular list;
            # record it so the renderer can draw an honest back-edge instead of
            # a generic detected loop.
            if node_addr == extraction.head_address:
                extraction.is_circular = True
            diagnostics.warn(
                "cycle_detected",
                f"Detected a cycle at node address 0x{node_addr:x}.",
            )
            break

        node_struct = _safe_get_node_from_pointer(
            current_ptr,
            diagnostics=diagnostics,
            context="linear node",
        )
        if not node_struct or not node_struct.IsValid():
            diagnostics.warn(
                "invalid_node",
                f"Could not dereference node at address 0x{node_addr:x}.",
            )
            break

        value_child = get_resolved_child(node_struct, extraction.value_field)
        next_child = get_resolved_child(node_struct, extraction.next_field)
        prev_child = (
            get_resolved_child(node_struct, extraction.prev_field)
            if extraction.prev_field
            else None
        )
        extraction.nodes.append(
            LinearNode(
                address=node_addr,
                value=get_value_summary(value_child),
                next_address=get_raw_pointer(next_child),
                prev_address=get_raw_pointer(prev_child) if prev_child else 0,
            )
        )
        traversal.consume()

        if not next_child:
            diagnostics.warn(
                "missing_next_member",
                f"Node at address 0x{node_addr:x} is missing its resolved next field.",
            )
            break
        current_ptr = next_child

    if extraction.nodes and extraction.tail_address == 0:
        extraction.tail_address = extraction.nodes[-1].address

    if extraction.size is None:
        extraction.size = len(extraction.nodes)

    return extraction


def extract_tree_structure(
    valobj,
    max_nodes: Optional[int] = None,
) -> ExtractedTreeStructure:
    """Extract a normalized tree model while enforcing depth and cycle safeguards."""

    diagnostics = ExtractionDiagnostics("tree")
    container_schema = resolve_tree_container_schema(valobj, diagnostics)

    extraction = ExtractedTreeStructure(
        diagnostics=diagnostics,
        root_field=container_schema.root_field,
        size_field=container_schema.size_field,
        root_ptr=container_schema.root_ptr,
    )
    if container_schema.size_member:
        extraction.size = container_schema.size_member.GetValueAsUnsigned()

    if not container_schema.root_ptr and not extraction.root_field:
        extraction.error_message = "Unsupported tree layout: missing root member."
        diagnostics.warn("missing_root", "Could not find a valid root member.")
        return extraction

    extraction.root_address = get_raw_pointer(extraction.root_ptr)
    if extraction.root_address == 0:
        extraction.is_empty = True
        return extraction

    max_depth = g_config.tree_max_depth
    node_limit = max_nodes if max_nodes is not None else None
    traversal = BoundedTraversal(limit=node_limit)
    depth_limit_warned = False
    stack = [(extraction.root_ptr, 0)]

    while stack:
        if not traversal.require_capacity():
            extraction.truncated = True
            diagnostics.warn(
                "truncated",
                f"Stopped tree extraction after reaching the node limit of {node_limit}.",
            )
            break

        node_ptr, depth = stack.pop()
        node_addr = get_raw_pointer(node_ptr)
        if node_addr == 0:
            continue

        if depth > max_depth:
            if not depth_limit_warned:
                diagnostics.warn(
                    "depth_limit_reached",
                    f"Stopped tree extraction after reaching the configured depth limit of {max_depth}.",
                )
                depth_limit_warned = True
            continue

        visit = traversal.visit_address(node_addr)
        if visit.repeated:
            diagnostics.warn(
                "cycle_detected",
                f"Detected a cycle at tree node address 0x{node_addr:x}.",
            )
            continue

        node_struct = _safe_get_node_from_pointer(
            node_ptr,
            diagnostics=diagnostics,
            context="tree node",
        )
        if not node_struct or not node_struct.IsValid():
            diagnostics.warn(
                "invalid_node",
                f"Could not dereference tree node at address 0x{node_addr:x}.",
            )
            continue

        node_schema = resolve_tree_node_schema(node_struct, diagnostics)
        if extraction.value_field is None:
            extraction.value_field = node_schema.value_field
        if extraction.child_mode is None:
            extraction.child_mode = node_schema.child_mode

        value = get_resolved_child(node_struct, node_schema.value_field)
        left_child_addr = 0
        right_child_addr = 0
        if node_schema.child_mode == "binary":
            left_child = get_resolved_child(node_struct, node_schema.left_field)
            right_child = get_resolved_child(node_struct, node_schema.right_field)
            left_child_addr = get_raw_pointer(left_child)
            right_child_addr = get_raw_pointer(right_child)

        children_ptrs = get_tree_children(node_struct, node_schema)
        child_addresses = []
        next_children = []
        for child_ptr in children_ptrs:
            child_addr = get_raw_pointer(child_ptr)
            if child_addr == 0:
                continue

            if depth + 1 > max_depth:
                if not depth_limit_warned:
                    diagnostics.warn(
                        "depth_limit_reached",
                        f"Stopped tree extraction after reaching the configured depth limit of {max_depth}.",
                    )
                    depth_limit_warned = True
                continue

            child_addresses.append(child_addr)
            extraction.edges.append(TreeEdge(source=node_addr, target=child_addr))
            next_children.append((child_ptr, depth + 1))

        extraction.nodes.append(
            TreeNode(
                address=node_addr,
                value=get_value_summary(value),
                children=child_addresses,
                left_child=left_child_addr,
                right_child=right_child_addr,
            )
        )
        traversal.consume()

        for child_item in reversed(next_children):
            stack.append(child_item)

    if extraction.size is None and extraction.nodes:
        extraction.size = len(extraction.nodes)

    return extraction


def extract_graph_structure(
    valobj,
    max_nodes: Optional[int] = None,
) -> ExtractedGraphStructure:
    """Extract a normalized graph model from an adjacency-list-style container."""

    diagnostics = ExtractionDiagnostics("graph")
    container_schema = resolve_graph_container_schema(valobj, diagnostics)

    extraction = ExtractedGraphStructure(
        diagnostics=diagnostics,
        nodes_field=container_schema.nodes_field,
        size_field=container_schema.node_count_field,
        edge_count_field=container_schema.edge_count_field,
    )
    if container_schema.node_count_member:
        extraction.num_nodes = container_schema.node_count_member.GetValueAsUnsigned()
    if container_schema.edge_count_member:
        extraction.num_edges = container_schema.edge_count_member.GetValueAsUnsigned()

    if not container_schema.nodes_container and not extraction.nodes_field:
        extraction.error_message = "Unsupported graph layout: missing nodes container."
        diagnostics.warn(
            "missing_nodes", "Could not find a valid graph nodes container."
        )
        return extraction

    nodes_container = container_schema.nodes_container
    if not nodes_container or not nodes_container.IsValid():
        extraction.error_message = "Unsupported graph layout: missing nodes container."
        diagnostics.warn(
            "missing_nodes", "Could not resolve the graph nodes container value."
        )
        return extraction

    node_map: Dict[int, GraphNode] = {}
    edge_set = set()
    traversal = BoundedTraversal(limit=max_nodes)
    for index, node_entry in enumerate(
        _iter_container_entries_for_extraction(nodes_container)
    ):
        node = _safe_get_node_from_pointer(
            node_entry,
            diagnostics=diagnostics,
            context="graph node",
        )
        if not node or not node.IsValid():
            diagnostics.warn(
                "invalid_node",
                f"Encountered an invalid graph node entry at index {index}.",
            )
            continue

        node_addr = get_raw_pointer(node_entry)
        if node_addr == 0:
            node_addr = get_raw_pointer(node)
        if node_addr == 0:
            diagnostics.warn(
                "null_node",
                f"Encountered a null graph node entry at index {index}.",
            )
            continue

        if node_addr not in node_map and not traversal.require_capacity():
            extraction.truncated = True
            diagnostics.warn(
                "truncated",
                f"Stopped graph extraction after reaching the node limit of {max_nodes}.",
            )
            break

        node_schema = resolve_graph_node_schema(node, diagnostics)
        if extraction.value_field is None:
            extraction.value_field = node_schema.value_field
        if extraction.neighbors_field is None:
            extraction.neighbors_field = node_schema.neighbors_field

        if node_addr not in node_map:
            node_map[node_addr] = GraphNode(
                address=node_addr,
                value=get_value_summary(
                    get_resolved_child(node, node_schema.value_field)
                ),
            )
            traversal.consume()

        neighbors = get_resolved_child(node, node_schema.neighbors_field)
        if neighbors and neighbors.IsValid():
            for neighbor_index, neighbor_entry in enumerate(
                _iter_container_entries_for_extraction(neighbors)
            ):
                neighbor = _safe_get_node_from_pointer(
                    neighbor_entry,
                    diagnostics=diagnostics,
                    context="graph neighbor",
                )
                if not neighbor or not neighbor.IsValid():
                    diagnostics.warn(
                        "invalid_neighbor",
                        f"Node 0x{node_addr:x} has an invalid neighbor entry at index {neighbor_index}.",
                    )
                    continue

                neighbor_addr = get_raw_pointer(neighbor_entry)
                if neighbor_addr == 0:
                    neighbor_addr = get_raw_pointer(neighbor)
                if neighbor_addr == 0:
                    continue

                node_map[node_addr].neighbors.append(neighbor_addr)
                edge = (node_addr, neighbor_addr)
                if edge not in edge_set:
                    edge_set.add(edge)
                    extraction.edges.append(
                        GraphEdge(source=node_addr, target=neighbor_addr)
                    )

    extraction.nodes = list(node_map.values())

    if extraction.num_nodes is None:
        extraction.num_nodes = len(extraction.nodes)
    if extraction.num_edges is None:
        extraction.num_edges = len(extraction.edges)
    extraction.is_empty = len(extraction.nodes) == 0

    return extraction
