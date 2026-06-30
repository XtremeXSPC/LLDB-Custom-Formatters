# ============================================================================ #
"""
Stateful CodeLLDB webview sessions for Pretty LLDB visualizers.

This module owns the lifecycle of CodeLLDB webview panels so the interactive
visualizers stop relying on the deprecated fire-and-forget ``display_html``
API. A retained ``Webview`` handle lets Pretty LLDB:

- recreate the panel after the user closes the tab (the old API silently
  no-opped on the second invocation);
- push fresh snapshots into an open panel through ``post_message`` instead of
  regenerating the whole HTML document;
- observe webview-to-Python messages for future interactive controls.

The session manager degrades gracefully: when the CodeLLDB ``debugger`` module
is unavailable (for example under a plain terminal LLDB), callers fall back to
their existing browser/file workflow.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from ..core.helpers import debug_print

# Module-level registry. LLDB command callbacks run fresh on every invocation,
# but this module stays imported for the whole debug session, so the registry
# preserves open panels between commands.
_SESSIONS = {}


def _import_create_webview():
    """Return CodeLLDB's ``create_webview`` callable, or ``None`` if absent."""

    try:
        from debugger import create_webview  # type: ignore
    except ImportError:
        return None
    return create_webview


def codelldb_webview_available():
    """Report whether the stateful CodeLLDB webview API can be used."""

    return _import_create_webview() is not None


class WebviewSession:
    """Own one CodeLLDB webview panel and its update lifecycle."""

    def __init__(self, key, title):
        """Store the registry key and panel title without creating a panel."""

        self._key = key
        self._title = title
        self._webview = None

    @property
    def is_open(self):
        """Report whether a live panel is currently retained."""

        return self._webview is not None

    def show_or_update(self, html, message=None, on_message=None):
        """
        Reveal current state in the panel, creating it on first use.

        On the first call (or after the user closed the tab) the panel is
        created with the full ``html`` document. While a panel stays open and a
        ``message`` is provided, the update is pushed through ``post_message``
        so the page refreshes in place instead of reloading. Returns ``True``
        when the CodeLLDB webview path handled the request, ``False`` when the
        caller should fall back to its own display workflow.
        """

        create_webview = _import_create_webview()
        if create_webview is None:
            return False

        if self._webview is None:
            return self._create(create_webview, html, on_message)

        if message is not None:
            try:
                self._webview.post_message(message)
                self._webview.reveal()
                return True
            except Exception as error:
                # A stale handle (panel disposed without firing our listener)
                # should not strand the user: drop it and rebuild below.
                debug_print(f"Webview post_message failed, recreating panel: {error}")
                self._forget()

        # No incremental payload, or the retained handle was stale: rebuild.
        if self._webview is not None:
            try:
                self._webview.set_html(html)
                self._webview.reveal()
                return True
            except Exception as error:
                debug_print(f"Webview set_html failed, recreating panel: {error}")
                self._forget()

        return self._create(create_webview, html, on_message)

    def post_update(self, message):
        """
        Push an incremental update into an already-open panel only.

        Unlike :meth:`show_or_update`, this never creates or reveals a panel:
        it is the live-refresh path that follows the debugger while stepping, so
        it must not steal focus or reopen a tab the user deliberately closed.
        Returns ``True`` when the update was delivered, ``False`` otherwise.
        """

        if self._webview is None:
            return False
        try:
            self._webview.post_message(message)
            return True
        except Exception as error:
            debug_print(f"Webview post_update failed, dropping handle: {error}")
            self._forget()
            return False

    def _create(self, create_webview, html, on_message):
        """Create a fresh panel and wire its lifecycle listeners."""

        try:
            self._webview = create_webview(
                html=html,
                title=self._title,
                enable_scripts=True,
                retain_context_when_hidden=True,
                enable_find_widget=True,
            )
        except Exception as error:
            debug_print(f"create_webview failed for '{self._key}': {error}")
            self._webview = None
            return False

        self._wire_lifecycle(on_message)
        return True

    def _wire_lifecycle(self, on_message):
        """Subscribe to dispose and inbound-message events defensively."""

        webview = self._webview
        # CodeLLDB exposes events as objects with an ``add`` subscription
        # method. Guard the wiring so an API shape mismatch cannot break the
        # primary render path; the dispose handler is what fixes the closed-tab
        # bug, so its absence is logged rather than silently ignored.
        try:
            webview.on_did_dispose.add(self._handle_dispose)
        except Exception as error:
            debug_print(
                f"Could not subscribe to on_did_dispose for '{self._key}': {error}"
            )

        if on_message is not None:
            try:
                webview.on_did_receive_message.add(on_message)
            except Exception as error:
                debug_print(
                    f"Could not subscribe to on_did_receive_message for '{self._key}': {error}"
                )

    def _handle_dispose(self, *args):
        """Drop the retained handle when the user closes the panel."""

        debug_print(
            f"Webview panel '{self._key}' disposed; will recreate on next command."
        )
        self._webview = None

    def _forget(self):
        """Forget the current handle without touching the panel."""

        self._webview = None


def get_webview_session(key, title):
    """Return the retained session for ``key``, creating the wrapper if needed."""

    session = _SESSIONS.get(key)
    if session is None:
        session = WebviewSession(key, title)
        _SESSIONS[key] = session
    return session


__all__ = [
    "WebviewSession",
    "codelldb_webview_available",
    "get_webview_session",
]
