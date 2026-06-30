# ============================================================================ #
"""
Live webview refresh while stepping the debugger for Pretty LLDB.

When an interactive visualizer (``weblist``, ``webtree``, ``webgraph``) opens a
CodeLLDB webview, the view is *pinned*: the
variable expression, the owning webview session, and a recompute closure are
recorded. A scripted ``target stop-hook`` then re-extracts the pinned variables
on every process stop, rebuilds each schema, and pushes the fresh snapshot into
the open panel through ``post_message`` so the visualization follows the
debugger in place.

Design constraints honored here:

- updates flow only into panels the user has left open; closing a tab unpins
  the view (re-run the command to pin it again);
- an auto-refresh never steals focus (no ``reveal``) and never recreates a
  closed panel;
- the hook runs only while the process is stopped and degrades to a no-op when
  no pinned variable is in scope, so stepping out of a function simply pauses
  updates instead of erroring.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from ..core.helpers import debug_print

# Pinned views keyed by view identity ("list"/"tree"/"graph"). Re-pinning a
# view replaces the previous entry, so re-running a command repoints the live
# refresh at the new variable.
_PINS = {}

# Targets that already carry the Pretty LLDB stop-hook. Keyed by ``id(target)``
# so a fresh target after a debugger restart re-installs the hook.
_INSTALLED_TARGETS = set()

_STOP_HOOK_CLASS = "LLDB_Formatters.rendering.live_refresh.PrettyLLDBStopHook"


class _Pin:
    """One live-refresh binding between a variable and its open webview."""

    def __init__(self, view_key, var_name, session, recompute):
        self.view_key = view_key
        self.var_name = var_name
        self.session = session
        self.recompute = recompute


def pin_view(view_key, var_name, session, recompute):
    """Record (or replace) the live-refresh binding for one view.

    ``recompute`` is a callable taking a freshly resolved ``SBValue`` and
    returning a ``RenderBundle`` (or ``None`` when nothing should be rendered).
    """

    _PINS[view_key] = _Pin(view_key, var_name, session, recompute)


def unpin_view(view_key):
    """Drop the live-refresh binding for one view, if present."""

    _PINS.pop(view_key, None)


def _resolve_variable(frame, var_name):
    """Re-resolve a pinned variable in ``frame`` across stops.

    ``FindVariable`` handles plain locals; ``GetValueForVariablePath`` covers
    dotted/indexed expressions. Returns ``None`` when the variable is not in
    scope at the current stop so the caller can skip the update.
    """

    valobj = frame.FindVariable(var_name)
    if valobj and valobj.IsValid():
        return valobj
    valobj = frame.GetValueForVariablePath(var_name)
    if valobj and valobj.IsValid():
        return valobj
    return None


def refresh_pinned_views(frame):
    """Re-render every pinned view into its open panel for the current stop.

    Closed panels are unpinned; out-of-scope variables are skipped without
    error. A failure to recompute or post one view never aborts the others.
    """

    if not _PINS:
        return

    for view_key in list(_PINS.keys()):
        pin = _PINS.get(view_key)
        if pin is None:
            continue
        if not pin.session.is_open:
            unpin_view(view_key)
            continue

        valobj = _resolve_variable(frame, pin.var_name)
        if valobj is None:
            continue

        try:
            bundle = pin.recompute(valobj)
        except Exception as error:
            debug_print(f"Live refresh recompute failed for '{view_key}': {error}")
            continue
        if bundle is None:
            continue

        pin.session.post_update(bundle.message)


def ensure_stop_hook_installed(debugger):
    """Install the scripted stop-hook on the selected target once per target."""

    if debugger is None:
        return

    try:
        import lldb  # type: ignore
    except ImportError:
        return

    target = debugger.GetSelectedTarget()
    if not target or not target.IsValid():
        return

    key = id(target)
    if key in _INSTALLED_TARGETS:
        return

    interpreter = debugger.GetCommandInterpreter()
    command_result = lldb.SBCommandReturnObject()
    interpreter.HandleCommand(
        f"target stop-hook add -P {_STOP_HOOK_CLASS}",
        command_result,
    )
    if command_result.Succeeded():
        _INSTALLED_TARGETS.add(key)
    else:
        debug_print(
            f"Failed to install live-refresh stop-hook: {command_result.GetError()}"
        )


class PrettyLLDBStopHook:
    """Scripted ``target stop-hook`` that drives the live webview refresh."""

    def __init__(self, target, extra_args, internal_dict):
        """Accept LLDB's scripted-hook constructor contract; no state needed."""

    def handle_stop(self, exec_ctx, stream):
        """Refresh pinned views on each stop, keeping the process stopped."""

        try:
            frame = exec_ctx.GetFrame()
            if frame and frame.IsValid():
                refresh_pinned_views(frame)
        except Exception as error:
            debug_print(f"Live-refresh stop-hook failed: {error}")
        # Returning True leaves the process stopped (the hook is observational).
        return True


__all__ = [
    "PrettyLLDBStopHook",
    "ensure_stop_hook_installed",
    "pin_view",
    "refresh_pinned_views",
    "unpin_view",
]
