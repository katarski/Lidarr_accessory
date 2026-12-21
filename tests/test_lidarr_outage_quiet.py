"""One Lidarr outage, one warning -- not one per artist a walk asks about.

Live, 2026-12-20 01:33 and 05:07: while Lidarr's breaker was open the library
audit asked for every artist's albums and list_albums_for_artist logged
"failed: Lidarr is not answering (breaker open)" each time -- 1,302 lines
from the audit, 358 from the harvest, 49 from the held curator in one
morning -- burying every real warning in the WebUI log. The outage is logged
once when the breaker opens (_went_down); calls refused by the open breaker
now log at debug. A real failure (Lidarr answered with an error, or the
connection dropped) still warns."""
import logging
import os
import sys
import unittest
from types import SimpleNamespace

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lidarr as L  # noqa: E402


class Refusing:
    headers: dict = {}

    def __init__(self):
        self.calls = 0

    def request(self, method, url, **kw):
        self.calls += 1
        raise requests.ConnectionError("connection refused")


def client(session):
    cfg = SimpleNamespace(base_url="http://lidarr", api_key="k",
                          path_mapping_from="", path_mapping_to="",
                          library_root_lidarr="/music",
                          library_root_windows="/music",
                          manualimport_timeout=60)
    return L.LidarrClient(cfg, session=session)


class OutageQuiet(unittest.TestCase):
    def test_one_outage_warns_once_not_per_artist(self):
        sess = Refusing()
        c = client(sess)
        with self.assertLogs("lidarr", "DEBUG") as cm:
            for aid in range(1, 41):
                self.assertEqual(c.list_albums_for_artist(aid), [])
            self.assertEqual(c.list_all_albums(), [])
            self.assertEqual(c.queue_list(), [])
        warnings = [r.getMessage() for r in cm.records
                    if r.levelno >= logging.WARNING]
        self.assertEqual(sess.calls, 1)          # the breaker opened at once
        self.assertTrue(any("Lidarr is not answering (" in w
                            for w in warnings), warnings)
        self.assertLessEqual(len(warnings), 2, warnings)
        self.assertFalse(any("breaker open" in w for w in warnings), warnings)
        # Still counted: callers that judge "unknown, not empty" by the
        # failure counters see every refused call.
        self.assertEqual(c.failure_generation, 42)   # one per call

    def test_a_real_failure_still_warns(self):
        c = client(Refusing())
        with self.assertLogs("lidarr", "WARNING") as cm:
            c.list_albums_for_artist(7)
        self.assertTrue(any("list_albums_for_artist(7) failed" in ln
                            for ln in cm.output), cm.output)


if __name__ == "__main__":
    unittest.main()
