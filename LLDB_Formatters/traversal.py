# ============================================================================ #
"""
Bounded traversal helpers for Pretty LLDB structure walks.

Extraction, summaries, and visualizers all need the same safety properties:
explicit item limits, deterministic truncation flags, and repeat-address
detection. This module provides a small shared primitive for those concerns.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from dataclasses import dataclass, field
from typing import Optional, Set


@dataclass(frozen=True)
class AddressVisit:
    """Describe the result of attempting to visit one address."""

    address: int
    repeated: bool = False
    zero: bool = False

    @property
    def accepted(self):
        """Return whether this address is a new non-null visit."""

        return not self.repeated and not self.zero


@dataclass
class BoundedTraversal:
    """Track traversal capacity, truncation state, and visited addresses."""

    limit: Optional[int] = None
    visited_count: int = 0
    truncated: bool = False
    _seen_addresses: Set[int] = field(default_factory=set)

    def has_capacity(self):
        """Return whether another item can be emitted or extracted."""

        return self.limit is None or self.visited_count < self.limit

    def mark_truncated(self):
        """Mark the traversal as truncated and return `False` for guard clauses."""

        self.truncated = True
        return False

    def require_capacity(self):
        """Return capacity state, marking truncation when the limit is exhausted."""

        if self.has_capacity():
            return True
        return self.mark_truncated()

    def consume(self, amount=1):
        """Record that one or more items were emitted or extracted."""

        if amount <= 0:
            return self.visited_count
        self.visited_count += amount
        return self.visited_count

    def visit_address(self, address):
        """Record a non-null address and report whether it was already visited."""

        if not address:
            return AddressVisit(address=0, zero=True)
        if address in self._seen_addresses:
            return AddressVisit(address=address, repeated=True)
        self._seen_addresses.add(address)
        return AddressVisit(address=address)

    def has_seen(self, address):
        """Return whether an address has already been visited."""

        return address in self._seen_addresses


__all__ = ["AddressVisit", "BoundedTraversal"]
