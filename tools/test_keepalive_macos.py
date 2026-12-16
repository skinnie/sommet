"""The Mac helper never holds its own USB handle to the watch (GitHub #28, 2026-12-16).

The #28 Mac user's logs show the helper CRASHING (signal 5, once 11) a few seconds after each
watch pick, five times in a row. The only USB handle the helper itself holds is the keep-alive
(every watch tool runs in its own process). It is closed before every tool and opened again
after, every Home poll - on a Mac that churn runs inside Apple's USB framework in the helper's
own process, while the watch drops off and comes back on each close. The keep-alive exists for
the Windows connect chime, so on a Mac it is simply not used."""
import pathlib
import sys
import types
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "desktop" / "backend"))
sys.path.insert(0, str(HERE))
import server  # noqa: E402
import no_live_bluetooth  # noqa: E402
no_live_bluetooth.cut_off(server)


class FakeHid(types.ModuleType):
    def __init__(self):
        super().__init__("hid")
        self.calls = []

    def enumerate(self, vid, pid):
        self.calls.append("enumerate")
        return [{"serial_number": "X", "path": b"p"}]

    class Device:  # noqa: D106
        def __init__(self, path):
            FakeHid.opened.append(path)

        def close(self):
            pass


class KeepaliveOnMac(unittest.TestCase):
    def setUp(self):
        self.saved = (sys.platform, sys.modules.get("hid"))
        FakeHid.opened = []
        self.hid = FakeHid()
        sys.modules["hid"] = self.hid
        server._KEEPALIVE.clear()

    def tearDown(self):
        sys.platform = self.saved[0]
        if self.saved[1] is None:
            sys.modules.pop("hid", None)
        else:
            sys.modules["hid"] = self.saved[1]
        server._KEEPALIVE.clear()

    def test_mac_opens_nothing(self):
        sys.platform = "darwin"
        server.keepalive_sync()
        self.assertEqual(self.hid.calls, [])
        self.assertEqual(FakeHid.opened, [])
        self.assertEqual(server._KEEPALIVE, {})

    def test_windows_still_holds_one(self):
        sys.platform = "win32"
        server.keepalive_sync()
        self.assertEqual(FakeHid.opened, [b"p"])
        self.assertIn("X", server._KEEPALIVE)


if __name__ == "__main__":
    unittest.main()
