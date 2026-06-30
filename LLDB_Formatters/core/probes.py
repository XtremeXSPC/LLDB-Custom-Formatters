# ============================================================================ #
"""
Probe and inference primitives for Pretty LLDB layout discovery.

This module defines small, typed result objects for layout probes. It is the
first step toward keeping adapter selection, confidence scoring, and evidence
collection out of the extraction and presentation layers.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Tuple


class ProbeConfidence(str, Enum):
    """Describe how strongly a probe result is supported by observable facts."""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EXACT = "exact"


@dataclass(frozen=True)
class LayoutFact:
    """Record the evidence gathered for one semantic layout role."""

    role: str
    candidates: Tuple[str, ...]
    matched: Optional[str]
    required: bool = False

    @property
    def resolved(self):
        """Return whether this role was resolved to a concrete field."""

        return self.matched is not None


@dataclass(frozen=True)
class AdapterProbeResult:
    """Summarize how one adapter candidate matched a value or type."""

    adapter: object
    matched_fields: Dict[str, Optional[str]]
    matched_children: Dict[str, object] = field(default_factory=dict)
    type_name_matched: bool = False
    facts: Tuple[LayoutFact, ...] = ()

    @classmethod
    def from_adapter(
        cls,
        adapter,
        matched_fields,
        matched_children=None,
        type_name_matched=False,
    ):
        """Build a probe result from an adapter definition and resolved roles."""

        required_roles = set(getattr(adapter, "required_roles", ()))
        facts = tuple(
            LayoutFact(
                role=role,
                candidates=tuple(candidates),
                matched=matched_fields.get(role),
                required=role in required_roles,
            )
            for role, candidates in getattr(adapter, "roles", {}).items()
        )
        return cls(
            adapter=adapter,
            matched_fields=dict(matched_fields),
            matched_children=dict(matched_children or {}),
            type_name_matched=bool(type_name_matched),
            facts=facts,
        )

    @property
    def matched_roles(self):
        """Return the number of semantic roles that matched a field."""

        return sum(1 for fact in self.facts if fact.resolved)

    @property
    def required_total(self):
        """Return the number of roles this adapter requires."""

        return sum(1 for fact in self.facts if fact.required)

    @property
    def required_matches(self):
        """Return the number of required roles that matched a field."""

        return sum(1 for fact in self.facts if fact.required and fact.resolved)

    @property
    def required_ok(self):
        """Return whether all required adapter roles were satisfied."""

        return self.required_matches == self.required_total

    @property
    def is_accepted(self):
        """Return whether this result is usable for schema resolution."""

        return self.required_ok and self.matched_roles > 0

    @property
    def score(self):
        """Return the deterministic adapter ranking tuple used by selectors."""

        return (
            1 if self.required_ok else 0,
            1 if self.type_name_matched else 0,
            self.required_matches,
            self.matched_roles,
        )

    @property
    def confidence(self):
        """Return confidence inferred from required fields and type affinity."""

        if not self.is_accepted:
            return ProbeConfidence.NONE
        if self.type_name_matched and self.matched_roles == len(self.facts):
            return ProbeConfidence.EXACT
        if self.type_name_matched:
            return ProbeConfidence.HIGH
        if self.required_ok:
            return ProbeConfidence.MEDIUM
        return ProbeConfidence.LOW

    def to_adapter_match(self):
        """Return the legacy mapping shape consumed by existing resolvers."""

        return {
            "adapter": self.adapter,
            "matched_fields": dict(self.matched_fields),
            "matched_children": dict(self.matched_children),
            "score": self.score,
            "required_ok": self.required_ok,
            "matched_roles": self.matched_roles,
            "confidence": self.confidence.value,
            "facts": self.facts,
            "probe_result": self,
        }


@dataclass
class ProbeContext:
    """Collect probe candidates, limits, and optional diagnostic plumbing."""

    diagnostics: Optional[object] = None
    max_items: Optional[int] = None
    candidate_results: List[AdapterProbeResult] = field(default_factory=list)

    def record_adapter_result(self, result):
        """Record one adapter candidate considered by a probe."""

        self.candidate_results.append(result)
        return result

    def best_adapter_result(self):
        """Return the highest-scoring adapter result, if any."""

        best = None
        for result in self.candidate_results:
            if best is None or result.score > best.score:
                best = result
        return best

    def iter_facts(self):
        """Yield all layout facts collected from candidate adapter probes."""

        for result in self.candidate_results:
            for fact in result.facts:
                yield fact


def choose_best_adapter_result(results: Iterable[AdapterProbeResult]):
    """Choose the best adapter result from an iterable of candidates."""

    context = ProbeContext()
    for result in results:
        context.record_adapter_result(result)
    return context.best_adapter_result()


__all__ = [
    "AdapterProbeResult",
    "LayoutFact",
    "ProbeConfidence",
    "ProbeContext",
    "choose_best_adapter_result",
]
