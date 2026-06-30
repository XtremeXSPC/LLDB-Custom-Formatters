# ============================================================================ #
"""
Unit tests for the live webview refresh pin registry and stop-hook driver.

These tests validate how pinned views are refreshed on each debugger stop:
posting recomputed snapshots only into open panels, unpinning closed panels,
skipping out-of-scope variables without error, isolating a single view's
recompute failure, and replacing a binding when a view is re-pinned. Fake
sessions, frames, and values stand in for the CodeLLDB runtime so the logic is
testable without a live debug session.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.rendering import live_refresh


class _FakeSession:
    """Minimal stand-in for a WebviewSession used by the refresh driver."""

    def __init__(self, is_open=True):
        self.is_open = is_open
        self.posted = []

    def post_update(self, message):
        self.posted.append(message)
        return True


class _FakeValue:
    def __init__(self, valid=True):
        self._valid = valid

    def IsValid(self):
        return self._valid

    def __bool__(self):
        return self._valid


class _FakeFrame:
    """Resolve variables like an SBFrame, by name lookup table."""

    def __init__(self, variables):
        self._variables = variables

    def FindVariable(self, name):
        return self._variables.get(name, _FakeValue(valid=False))

    def GetValueForVariablePath(self, name):
        return self._variables.get(name, _FakeValue(valid=False))


class _Bundle:
    def __init__(self, message):
        self.message = message


class LiveRefreshTests(unittest.TestCase):
    def setUp(self):
        # Each test starts from a clean registry.
        for key in list(live_refresh._PINS.keys()):
            live_refresh.unpin_view(key)

    def test_pin_then_refresh_posts_recomputed_message(self):
        session = _FakeSession(is_open=True)
        value = _FakeValue()
        calls = []

        def recompute(fresh):
            calls.append(fresh)
            return _Bundle({"type": "pretty-lldb/update", "view": "list"})

        live_refresh.pin_view("list", "head", session, recompute)
        live_refresh.refresh_pinned_views(_FakeFrame({"head": value}))

        self.assertEqual(calls, [value])
        self.assertEqual(
            session.posted, [{"type": "pretty-lldb/update", "view": "list"}]
        )

    def test_closed_panel_is_unpinned_and_not_posted(self):
        session = _FakeSession(is_open=False)
        live_refresh.pin_view("list", "head", session, lambda fresh: _Bundle({}))

        live_refresh.refresh_pinned_views(_FakeFrame({"head": _FakeValue()}))

        self.assertEqual(session.posted, [])
        self.assertNotIn("list", live_refresh._PINS)

    def test_out_of_scope_variable_is_skipped_without_unpinning(self):
        session = _FakeSession(is_open=True)
        live_refresh.pin_view("list", "head", session, lambda fresh: _Bundle({}))

        # The variable is not in scope at this stop.
        live_refresh.refresh_pinned_views(_FakeFrame({}))

        self.assertEqual(session.posted, [])
        self.assertIn("list", live_refresh._PINS)

    def test_recompute_returning_none_posts_nothing(self):
        session = _FakeSession(is_open=True)
        live_refresh.pin_view("list", "head", session, lambda fresh: None)

        live_refresh.refresh_pinned_views(_FakeFrame({"head": _FakeValue()}))

        self.assertEqual(session.posted, [])

    def test_recompute_exception_is_isolated(self):
        bad = _FakeSession(is_open=True)
        good = _FakeSession(is_open=True)

        def boom(fresh):
            raise RuntimeError("extraction failed")

        live_refresh.pin_view("list", "a", bad, boom)
        live_refresh.pin_view("tree", "b", good, lambda fresh: _Bundle({"ok": True}))

        live_refresh.refresh_pinned_views(
            _FakeFrame({"a": _FakeValue(), "b": _FakeValue()})
        )

        self.assertEqual(bad.posted, [])
        self.assertEqual(good.posted, [{"ok": True}])

    def test_repinning_replaces_binding(self):
        first = _FakeSession(is_open=True)
        second = _FakeSession(is_open=True)
        live_refresh.pin_view("list", "head", first, lambda fresh: _Bundle({"n": 1}))
        live_refresh.pin_view("list", "head", second, lambda fresh: _Bundle({"n": 2}))

        live_refresh.refresh_pinned_views(_FakeFrame({"head": _FakeValue()}))

        self.assertEqual(first.posted, [])
        self.assertEqual(second.posted, [{"n": 2}])


if __name__ == "__main__":
    unittest.main()
