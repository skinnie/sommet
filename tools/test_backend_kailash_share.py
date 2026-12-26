"""Desktop USB sharing endpoint. Refuse stale watch selections before opening a link."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop" / "backend"))
import server
import no_live_bluetooth
no_live_bluetooth.cut_off(server)


class Endpoint(unittest.TestCase):
    def setUp(self):
        self.handler = server.Handler.__new__(server.Handler)
        self.handler._send_json = lambda code, payload: setattr(self, "response", (code, payload))
        for name, value in [("SELECTED_SERIAL", "A"), ("SELECTED_PRODUCT_ID", 42)]:
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_refuse_unconfirmed_and_stale(self):
        with patch.object(server, "run_tool") as run:
            for body in [None, {}, {"serial": "B"}, {"serial": "A", "home": [1, 2]},
                         {"serial": "A", "home": [1, 2], "confirm": "false"}]:
                self.handler._handle_kailash_share(body)
                self.assertGreaterEqual(self.response[0], 400)
            with patch.object(server, "SELECTED_PRODUCT_ID", 27):
                self.handler._handle_kailash_share({"serial": "A"})
            run.assert_not_called()

    def test_usb_pin_and_demo_guard(self):
        self.assertIn("/api/kailash/share", server.DEMO_REFUSED_POSTS)
        self.assertTrue(self.handler._post_mutates_watch("/api/kailash/share"))
        request = {"serial": "A", "home": [10, 20], "confirm": True}
        with patch.object(server, "run_tool", return_value=(0, 'watch\n{"ok": true}', '')) as run:
            self.handler._handle_kailash_share(request)
            run.assert_called_once_with("kailash_share.py", [], stdin=json.dumps(request),
                                        product_id=42, serial="A")
            self.assertEqual(self.response, (200, {"ok": True}))


if __name__ == "__main__":
    unittest.main()
