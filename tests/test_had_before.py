"""A release taken for an album is not taken for it again 12 hours later.

'Machines of Our Disgrace (Single Edits)' was accepted on 19, 20, 20 and 21
Dec 2026 though it lay complete in the client, 'The Double Album' and 'Alone
in the Dark' the same: the best match again on every pass, "ACCEPTED" again,
and no other release was ever tried."""
import json
import os
import sys
import time
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import orchestrator as M  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402

DAY = 86400.0


def _alb(files=0, total=13):
    return {"id": 1, "artistId": 9, "title": "Machines",
            "artist": {"artistName": "Circle"},
            "statistics": {"trackFileCount": files, "trackCount": total}}


def _rel(n, title=None):
    return {"guid": "g%d" % n, "indexerId": 1, "_title_ratio": 1.0,
            "title": title or "Circle of Dust - Machines number %d" % n,
            "grab_url": "http://t/%d.torrent" % n}


class HadBefore(unittest.TestCase):

    def setUp(self):
        self.now = 1.8e9
        real, M.time.time = time.time, lambda: self.now
        self.addCleanup(setattr, M.time, "time", real)
        self.verdict = {}
        self.grabs = []
        o = self.o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(
            interactive_search_min_title_ratio=0.45, qbt_category="lidarr",
            interactive_search_dry_run=False,
            interactive_search_max_candidates=1000)
        self.lidarr_has, self.prowlarr_has = [], []
        o.lidarr = SimpleNamespace(
            failure_generation=0, available=lambda: True,
            release_search=lambda aid: list(self.lidarr_has),
            release_search_artist=lambda aid: list(self.lidarr_has),
            release_grab=lambda g, i, **k: self.grabs.append(g) or True)
        o._rank_releases = lambda rels, *a, **k: list(rels)
        o._rank_artist_releases = lambda rels, *a, **k: [
            dict(r, _is_disco=True) for r in rels]
        o._get_prowlarr = lambda: SimpleNamespace(
            search=lambda q, **k: list(self.prowlarr_has))
        o._artist_search_aliases = lambda a: []
        o._is_placeholder_artist = lambda a: False
        o._queue_download_ids = lambda: set()
        o._await_grab = lambda *a, **k: ("h-" + k["guid"], {})
        o.record_grab_target = o._note_grab = lambda *a, **k: None
        o._reject_grab = o._reject_by_hash = lambda *a, **k: None
        o._verify_torrent = lambda q, h, *a, **k: (
            self.verdict.get(h, "accept"), {})
        o._verify_discography = lambda q, h, *a, **k: (
            self.verdict.get(h, "accept"), 2)
        self.qbt = SimpleNamespace(
            ensure_started=lambda h: True,
            add_torrent_url=lambda u, **k: self.grabs.append(u) or "h-" + u)

    def _search(self, st, alb=None, days=0.5):
        """One pass's search, `days` after the last; the state goes to disk
        and back, as between passes. What was grabbed."""
        self.now += days * DAY
        self.grabs.clear()
        kept = json.loads(json.dumps(st))
        st.clear()
        st.update(kept)
        self.o._isearch_one_album(alb or _alb(), st, self.qbt)
        return list(self.grabs)

    def test_the_next_one_is_tried_and_then_none(self):
        self.lidarr_has = [_rel(1), _rel(2)]
        st = {}
        self.assertEqual(self._search(st), ["g1"])
        self.assertEqual(self._search(st), ["g2"])
        self.assertEqual(self._search(st), [])
        self.assertEqual(self._search(st, days=29.5), ["g1"])   # 30 days later

    def test_prowlarrs_copy_is_the_same_release(self):
        self.lidarr_has = [_rel(1, "Circle   Machines (2016) [MP3]")]
        self.prowlarr_has = [_rel(7, "Circle - Machines (2016) [MP3]")]
        st = {}
        self.assertEqual(self._search(st), ["g1"])
        self.assertEqual(self._search(st), [])

    def test_a_prowlarr_grab_is_noted_too(self):
        self.prowlarr_has = [_rel(3)]
        st = {}
        self.assertEqual(self._search(st), ["http://t/3.torrent"])
        self.assertEqual(self._search(st), [])

    def test_an_unsure_one_is_not_looked_into_twice(self):
        self.lidarr_has = self.prowlarr_has = [_rel(1)]
        self.verdict = {"h-g1": "unsure:songs-partly-match(3/12)"}
        st = {}
        self.assertEqual(self._search(st), ["g1"])      # nor by Prowlarr now
        self.assertEqual(self._search(st), [])

    def test_a_rejected_one_is_the_rejection_memorys(self):
        self.lidarr_has = [_rel(1)]
        self.verdict = {"h-g1": "reject:songs-dont-match(0/13)"}
        st = {}
        self._search(st)
        self.assertNotIn("had", st)
        self.assertEqual(st["blocklisted"], ["g1"])

    def test_it_is_taken_again_when_files_were_lost(self):
        self.lidarr_has = [_rel(1)]
        st = {}
        self.assertEqual(self._search(st, _alb(files=10)), ["g1"])
        self.assertEqual(self._search(st, _alb(files=12)), [])   # it brought 2
        self.assertEqual(self._search(st, _alb(files=9)), ["g1"])

    def test_a_grab_without_a_hash_is_noted(self):
        self.lidarr_has = [_rel(1)]
        self.o._await_grab = lambda *a, **k: (None, None)
        st = {}
        self.assertEqual(self._search(st), ["g1"])
        self.assertEqual(self._search(st), [])

    def test_a_discography_comes_again_for_a_new_gap_only(self):
        self.lidarr_has = [_rel(1)]
        st = {}

        def fill(*gaps):
            self.now += 0.5 * DAY
            self.grabs.clear()
            self.o._try_artist_fill(9, "Circle", [("t%d" % g, 10, g) for g in gaps],
                                    [], self.qbt, st)
            return list(self.grabs)
        self.assertEqual(fill(5, 6), ["g1"])
        self.assertEqual(fill(6, 5), [])
        self.assertEqual(fill(6), [])                   # it filled 5
        self.assertEqual(fill(6, 7), ["g1"])            # 7 is new


if __name__ == "__main__":
    unittest.main()
