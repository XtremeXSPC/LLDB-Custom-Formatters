# ============================================================================ #
"""
AlgoDataStruct plugin entry point for Pretty LLDB.

This package is intentionally shaped like an external plugin: it imports only
Pretty LLDB's public plugin API and exposes a single registration function.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

from .plugin import register

__all__ = ["register"]
