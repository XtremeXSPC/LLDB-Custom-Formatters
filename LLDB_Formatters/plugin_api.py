# ============================================================================ #
"""
Compatibility facade for the public Pretty LLDB plugin extension API.

Third-party plugins and the extension API documentation import from
``LLDB_Formatters.plugin_api``. The implementation lives in
``LLDB_Formatters.plugins.api`` after the package split; keep this module as
the stable public entrypoint.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from .plugins.api import *  # noqa: F403
from .plugins.api import __all__ as __all__

