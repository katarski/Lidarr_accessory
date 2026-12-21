"""A harvest import command Lidarr no longer holds is settled by its files,
not waited on for ever.

Live, Dec 2026: Lidarr answers 404 for import commands 520878, 550416 and
550417 (it keeps command records in memory; a restart or its housekeeping
drops them). command_status() read the 404 as "no answer", so
settle_pending_purges kept the three sources pending for good and asked about
them every pass (192 warnings in 72 h)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lidarr as L  # noqa: E402
import song_harvest as SH  # noqa: E402
from tests.test_deleters import _Lidarr, _Qbt  # noqa: E402


class Inner:
    def __init__(self, code, body=b"{}"):
        self.headers, self.code, self.body = {}, code, body

    def request(self, method, url, **kw):
        r = requests.Response()
        r.status_code, r._content, r.url = self.code, self.body, url
        r.reason = {200: "OK", 404: "Not Found", 503: "Unavailable"}[self.code]
        return r


def client(code, body=b"{}"):
    cfg = SimpleNamespace(base_url="http://lidarr", api_key="k",
                          path_mapping_from="", path_mapping_to="",
                          library_root_lidarr="/music",
                          library_root_windows="/music",
                          manualimport_timeout=60)
    return L.LidarrClient(cfg, session=Inner(code, body))


class CommandStatus(unittest.TestCase):
    def test_a_command_lidarr_no_longer_holds_is_gone(self):
        c = client(404, b'{"message":"NotFound"}')
        self.assertEqual(c.command_status(550416), "gone")
        self.assertEqual(c.failure_generation, 0)   # Lidarr answered

    def test_a_held_command_reports_its_status(self):
        self.assertEqual(client(200, b'{"status":"started"}')
                         .command_status(1), "started")

    def test_no_answer_is_still_none(self):
        self.assertIsNone(client(503, b"down").command_status(1))


class SettleGone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "Box")
        os.makedirs(self.src)
        self.song = os.path.join(self.src, "01.flac")
        Path(self.song).write_bytes(b"x")
        Path(self.src, "cover.jpg").write_bytes(b"x")
        self.led = SH.HarvestLedger(os.path.join(self.tmp.name, "led.json"))
        self.led.add_pending(self.src, {"cid": 550416, "mode": "copy",
                                        "paths": [self.song],
                                        "tracks": {"10": [100]}})
        self.q = _Qbt([{"hash": "box", "name": "Box", "category": "lidarr",
                        "content_path": "/data/Box"}])

    def tearDown(self):
        self.tmp.cleanup()

    def settle(self, lidarr):
        return SH.settle_pending_purges(lidarr, self.led, {}, qbt=self.q,
                                        category="lidarr")

    def test_gone_with_every_track_filed_purges(self):
        self.assertEqual(self.settle(_Lidarr("gone", True)), 1)
        self.assertFalse(os.path.exists(os.path.join(self.src, "cover.jpg")))
        self.assertEqual(self.q.removed, [("box", True)])
        self.assertEqual(SH.HarvestLedger(self.led.path).pending, {})

    def test_gone_with_a_track_unfiled_purges_nothing_and_stops_asking(self):
        self.assertEqual(self.settle(_Lidarr("gone", False)), 0)
        self.assertTrue(os.path.exists(os.path.join(self.src, "cover.jpg")))
        self.assertEqual(self.q.removed, [])
        self.assertEqual(SH.HarvestLedger(self.led.path).pending, {})

    def test_no_answer_still_waits(self):
        self.settle(_Lidarr(None, True))
        self.assertIn(self.src, SH.HarvestLedger(self.led.path).pending)


if __name__ == "__main__":
    unittest.main()
