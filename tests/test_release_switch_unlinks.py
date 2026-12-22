"""Nothing the pipeline writes to an album takes its files out of Lidarr.

Lidarr (AlbumEditedService, read 22 Dec 2026): when an album's monitored
release changes, or anyReleaseOk goes from off to on, the tracks of the release
now monitored lose their files and the artist is rescanned -- for files without
a track only. A file belongs to a track of ONE release and is not carried over.
On 22 Dec the audit's anyReleaseOk emptied 'Gladiator' (22 files) and
Hildegard Knef's box (94), which Lidarr then deleted as an empty album."""
import ast
import os
import sys
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lidarr import LidarrClient  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402

ALBUM, ONE, TWO = 17, 180, 191


class _Lidarr(LidarrClient):
    """The real client over an album with two releases of the same recordings;
    `held` of the three tracks of the monitored one have their file."""

    def __init__(self, held, monitored=ONE, any_ok=False, count=None):
        self.failure_generation = 0
        self.monitored, self.any_ok, self.count = monitored, any_ok, count
        self.rows = {rid: [{"id": rid * 10 + i, "title": "Song %d" % i,
                            "foreignRecordingId": "rec-%d" % i,
                            "hasFile": rid == monitored and i < held}
                           for i in range(3)] for rid in (ONE, TWO)}
        self.puts, self.posted, self.readable = [], [], True

    def held(self):
        return sum(t["hasFile"] for t in self.rows[self.monitored])

    def get_album(self, album_id):
        return {"id": ALBUM, "artistId": 4, "title": "Album",
                "anyReleaseOk": self.any_ok,
                "statistics": {"trackFileCount": self.held() if self.count is None
                               else self.count, "totalTrackCount": 3},
                "releases": [{"id": r, "trackCount": 3,
                              "monitored": r == self.monitored}
                             for r in (ONE, TWO)]}

    def list_tracks_for_album(self, album_id):
        if not self.readable:
            self.failure_generation += 1
            return []
        return [dict(t) for t in self.rows[self.monitored]]

    def list_tracks_for_release(self, album_id, release_id):
        return [dict(t) for t in self.rows[release_id]]

    def _refresh_running(self, *a):
        return False

    def _put(self, path, body):
        new = next(r["id"] for r in body["releases"] if r["monitored"])
        if new != self.monitored or (body["anyReleaseOk"] and not self.any_ok):
            for t in self.rows[new]:
                t["hasFile"] = False
        self.monitored, self.any_ok = new, body["anyReleaseOk"]
        self.puts.append(path)

    def _post(self, path, payload):
        self.posted.append(payload)
        return {"id": 99}


def _orch(lid):
    o = Orchestrator.__new__(Orchestrator)
    o.lidarr = lid
    return o


class AnyReleaseOk(unittest.TestCase):

    def test_an_album_with_files_is_left_alone(self):
        lid = _Lidarr(3)
        self.assertFalse(lid.set_album_auto_switch(ALBUM, True))
        self.assertEqual((lid.puts, lid.held()), ([], 3))

    def test_nor_when_its_statistics_say_it_is_empty(self):
        lid = _Lidarr(3, count=0)
        self.assertFalse(lid.set_album_auto_switch(ALBUM, True))
        self.assertEqual(lid.held(), 3)

    def test_nor_when_lidarr_cannot_say(self):
        lid = _Lidarr(3)
        lid.readable = False
        self.assertFalse(lid.set_album_auto_switch(ALBUM, True))
        self.assertEqual(lid.puts, [])

    def test_an_empty_album_is_switched(self):
        lid = _Lidarr(0)
        self.assertTrue(lid.set_album_auto_switch(ALBUM, True))
        self.assertTrue(lid.any_ok)

    def test_turning_it_off_unlinks_nothing(self):
        lid = _Lidarr(3, any_ok=True)
        self.assertTrue(lid.set_album_auto_switch(ALBUM, False))
        self.assertEqual((lid.any_ok, lid.held()), (False, 3))


class ReleaseSwitch(unittest.TestCase):

    def test_the_same_recordings_on_the_new_release_do_not_keep_the_files(self):
        lid = _Lidarr(2)
        with self.assertLogs("lidarr", "WARNING"):
            self.assertFalse(lid.set_album_monitored_release(ALBUM, TWO))
        self.assertEqual((lid.monitored, lid.held()), (ONE, 2))

    def test_nor_when_the_statistics_still_say_empty(self):
        lid = _Lidarr(2, count=0)
        with self.assertLogs("lidarr", "WARNING"):
            self.assertFalse(lid.set_album_monitored_release(ALBUM, TWO))
        self.assertEqual(lid.held(), 2)

    def test_an_empty_album_is_switched(self):
        lid = _Lidarr(0)
        self.assertTrue(lid.set_album_monitored_release(ALBUM, TWO))
        self.assertEqual(lid.monitored, TWO)

    def test_an_aborted_force_import_keeps_what_was_filed(self):
        lid = _Lidarr(2, monitored=TWO)      # switched to TWO, 2 files landed
        with self.assertLogs("lidarr", "WARNING"):
            self.assertFalse(_orch(lid)._force_abort(ALBUM, ONE, True))
        self.assertEqual((lid.monitored, lid.held()), (TWO, 2))

    def test_an_aborted_force_import_that_filed_nothing_goes_back(self):
        lid = _Lidarr(0, monitored=TWO)
        self.assertFalse(_orch(lid)._force_abort(ALBUM, ONE, True))
        self.assertEqual(lid.monitored, ONE)

    def test_positional_import_nudge_and_audit_fallback(self):
        cands = [{"path": "/m/%d.flac" % i} for i in range(3)]
        for held, want in ((2, None), (0, TWO)):
            lid = _Lidarr(held)
            get = lid.get_album
            lid.get_album = lambda i: dict(get(i), releases=[
                {"id": ONE, "trackCount": 5, "monitored": True},
                {"id": TWO, "trackCount": 3, "monitored": False}])
            pick = _orch(lid)._positional_release(ALBUM, cands, "test")
            self.assertEqual(pick and pick[0], want)

    def test_the_release_is_not_aligned_to_the_disk_under_filed_songs(self):
        lid = _Lidarr(2, count=0)            # the caller's record is stale
        lid.find_release_matching_track_count = lambda a, n: TWO
        get = lid.get_album
        lid.get_album = lambda i: dict(get(i), releases=[
            {"id": ONE, "trackCount": 5, "monitored": lid.monitored == ONE},
            {"id": TWO, "trackCount": 3, "monitored": lid.monitored == TWO}])
        o = _orch(lid)
        files = [Path("%d.flac" % i) for i in range(3)]
        self.assertFalse(o._align_release_to_disk(4, "Artist", "Album", files,
                                                  album_rec=get(ALBUM)))
        self.assertEqual((lid.monitored, lid.held()), (ONE, 2))

    def test_only_the_bigger_edition_step_may_switch_a_filled_album(self):
        """It files the folder again, compares the counts and goes back."""
        found = set()
        for name in sorted(os.listdir(ROOT)):
            if not name.endswith(".py"):
                continue
            tree = ast.parse(Path(ROOT, name).read_text(encoding="utf-8"))
            for fn in ast.walk(tree):
                if isinstance(fn, ast.FunctionDef):
                    for c in ast.walk(fn):
                        if isinstance(c, ast.Call) and any(
                                k.arg in ("allow_orphaning", "allow_when_populated")
                                for k in c.keywords):
                            found.add(fn.name)
        self.assertEqual(found, {"_switch_to_fitting_release"})


class ManualImport(unittest.TestCase):

    def _file(self, rid):
        return {"path": "/downloads/x/01.flac", "artistId": 4, "albumId": ALBUM,
                "albumReleaseId": rid, "trackIds": [rid * 10 + 2]}

    def test_no_import_names_another_release_of_a_filled_album(self):
        lid = _Lidarr(2)
        with self.assertLogs("lidarr", "WARNING"):
            self.assertIsNone(lid.manual_import_apply_files([self._file(TWO)]))
        self.assertEqual(lid.posted, [])

    def test_its_own_release_and_an_empty_album_are_served(self):
        self.assertEqual(_Lidarr(2).manual_import_apply_files([self._file(ONE)]), 99)
        self.assertEqual(_Lidarr(0).manual_import_apply_files([self._file(TWO)]), 99)


if __name__ == "__main__":
    unittest.main()
