# ============================================================================ #
"""
Unit tests for the stateful CodeLLDB webview session manager.

These tests validate the lifecycle behavior that motivated the move away from
the deprecated ``display_html`` API: recreating a panel after the user closes
the tab, and pushing incremental updates through ``post_message`` while a panel
stays open. A fake ``debugger`` module stands in for the CodeLLDB runtime so the
logic is testable without a live debug session.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import sys
import unittest

from LLDB_Formatters.rendering.webview_session import (
    WebviewSession,
    codelldb_webview_available,
)


class _FakeEvent:
    """Minimal CodeLLDB-style event with an ``add`` subscription method."""

    def __init__(self):
        self.listeners = []

    def add(self, callback):
        self.listeners.append(callback)

    def fire(self, *args):
        for callback in list(self.listeners):
            callback(*args)


class _FakeWebview:
    """Record interactions a real CodeLLDB ``Webview`` would receive."""

    def __init__(self, html=None, **kwargs):
        self.html = html
        self.kwargs = kwargs
        self.messages = []
        self.set_html_calls = []
        self.reveal_count = 0
        self.on_did_dispose = _FakeEvent()
        self.on_did_receive_message = _FakeEvent()

    def set_html(self, html):
        self.set_html_calls.append(html)
        self.html = html

    def reveal(self, *args, **kwargs):
        self.reveal_count += 1

    def post_message(self, message):
        self.messages.append(message)


class _FakeDebuggerModule:
    """Stand-in for CodeLLDB's importable ``debugger`` module."""

    def __init__(self):
        self.created = []

    def create_webview(self, html=None, title=None, **kwargs):
        webview = _FakeWebview(html=html, title=title, **kwargs)
        self.created.append(webview)
        return webview


class TestWebviewSession(unittest.TestCase):
    """Verify panel creation, in-place refresh, and closed-tab recovery."""

    def setUp(self):
        """Install a fake ``debugger`` module for the duration of each test."""

        self._saved_module = sys.modules.get("debugger")
        self.fake = _FakeDebuggerModule()
        sys.modules["debugger"] = self.fake

    def tearDown(self):
        """Restore the original module table entry."""

        if self._saved_module is not None:
            sys.modules["debugger"] = self._saved_module
        else:
            sys.modules.pop("debugger", None)

    def test_codelldb_available_reflects_module_presence(self):
        """Ensure availability tracks whether the CodeLLDB API can be imported."""

        self.assertTrue(codelldb_webview_available())
        sys.modules["debugger"] = None
        self.assertFalse(codelldb_webview_available())

    def test_first_show_creates_panel_with_scripts_enabled(self):
        """Ensure the first command opens one scriptable, retained panel."""

        session = WebviewSession("tree", "Pretty LLDB - Tree Visualizer")
        handled = session.show_or_update("<html>one</html>")

        self.assertTrue(handled)
        self.assertTrue(session.is_open)
        self.assertEqual(len(self.fake.created), 1)
        created = self.fake.created[0]
        self.assertEqual(created.html, "<html>one</html>")
        self.assertTrue(created.kwargs.get("enable_scripts"))
        self.assertTrue(created.kwargs.get("retain_context_when_hidden"))

    def test_update_reuses_panel_through_post_message(self):
        """Ensure an open panel refreshes in place instead of being rebuilt."""

        session = WebviewSession("tree", "Tree")
        session.show_or_update("<html>one</html>")
        message = {"type": "pretty-lldb/update", "view": "tree", "nodes": [1]}

        handled = session.show_or_update("<html>two</html>", message=message)

        self.assertTrue(handled)
        self.assertEqual(len(self.fake.created), 1, "panel must not be recreated")
        webview = self.fake.created[0]
        self.assertEqual(webview.messages, [message])
        self.assertEqual(webview.reveal_count, 1)
        self.assertEqual(webview.set_html_calls, [], "open panel must not reload html")

    def test_closed_tab_is_recreated_on_next_command(self):
        """Ensure disposing the panel makes the next command open a fresh one."""

        session = WebviewSession("tree", "Tree")
        session.show_or_update("<html>one</html>")
        first = self.fake.created[0]

        # Simulate the user closing the webview tab.
        first.on_did_dispose.fire()
        self.assertFalse(session.is_open)

        handled = session.show_or_update(
            "<html>two</html>",
            message={"type": "pretty-lldb/update", "view": "tree"},
        )

        self.assertTrue(handled)
        self.assertEqual(len(self.fake.created), 2, "a new panel must be created")
        self.assertTrue(session.is_open)
        self.assertEqual(self.fake.created[1].html, "<html>two</html>")

    def test_stale_handle_recovers_by_recreating(self):
        """Ensure a post_message failure on a stale handle rebuilds the panel."""

        session = WebviewSession("tree", "Tree")
        session.show_or_update("<html>one</html>")

        def _raise(_message):
            raise RuntimeError("panel disposed")

        self.fake.created[0].post_message = _raise

        handled = session.show_or_update(
            "<html>two</html>",
            message={"type": "pretty-lldb/update", "view": "tree"},
        )

        self.assertTrue(handled)
        self.assertEqual(len(self.fake.created), 2)
        self.assertTrue(session.is_open)

    def test_returns_false_when_codelldb_unavailable(self):
        """Ensure callers can fall back when the CodeLLDB API is absent."""

        sys.modules["debugger"] = None
        session = WebviewSession("tree", "Tree")

        handled = session.show_or_update("<html>one</html>")

        self.assertFalse(handled)
        self.assertFalse(session.is_open)


if __name__ == "__main__":
    unittest.main()
