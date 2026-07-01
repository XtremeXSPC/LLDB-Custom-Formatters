# ============================================================================ #
"""
Normalized extraction models shared by Pretty LLDB core and plugins.

These dataclasses are the stable in-memory contract between LLDB extraction,
schema export, summaries, renderers, and plugin-provided extractors.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .helpers import debug_print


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


__all__ = [
    "ExtractedGraphStructure",
    "ExtractedLinearStructure",
    "ExtractedMatrixStructure",
    "ExtractedTableStructure",
    "ExtractedTreeStructure",
    "ExtractionDiagnostics",
    "ExtractionNote",
    "ExtractionWarning",
    "FieldResolution",
    "GraphEdge",
    "GraphNode",
    "LinearNode",
    "MatrixCell",
    "TableBucket",
    "TableEntry",
    "TreeEdge",
    "TreeNode",
]
