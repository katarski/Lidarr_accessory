"""An album folder that holds only another album's songs is set aside, so that
the album is searched for; nothing is deleted and nothing else is touched.

The cast recording of Alanis Morissette's 'Jagged Little Pill' stood at 18 of
23 with 31 files, every one a song of the 1995 album under a cast song's name."""
import json
import os
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import acoustid_client  # noqa: E402
from acoustid_client import same_recording  # noqa: E402
from lidarr import LidarrClient  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402

_R = random.Random(1)
SOUNDS = {n: [_R.getrandbits(32) for _ in range(900)] for n in "abcdefgh"}


class SetAside(unittest.TestCase):
    """Album 1 (the cast recording, 4 of 6) is in 'Cast (2019)', album 2 (the
    1995 one, 5 of 5) in 'Pill (1995)'. A file's content is the sound it has;
    `secs` gives the length of a sound."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Music"
        self.report = Path(tmp.name) / "r.csv"
        self.secs = dict(a=284, b=249, c=188, d=222, e=176, f=72, g=90, h=60)
        self.cast = self._folder("Cast (2019)", "abcde")
        self.pill = self._folder("Pill (1995)", "abcde")
        self.albums = [
            {"id": 1, "title": "Pill (Cast)", "releaseDate": "2019-01-01",
             "foreignAlbumId": "mb-1", "albumType": "Album",
             "secondaryTypes": ["Soundtrack"], "artist": {"metadataProfileId": 7},
             "releases": [{"status": "Promotion"}, {"status": "Official"}],
             "statistics": {"trackFileCount": 4, "totalTrackCount": 6}},
            {"id": 2, "title": "Pill", "releaseDate": "1995-01-01",
             "statistics": {"trackFileCount": 5, "totalTrackCount": 5}}]
        # the cast's songs: every length is another one's; the fifth file is
        # not filed
        self.tracks = {
            1: [self._track(1, n, d) for n, d in
                enumerate((72, 54, 298, 182, 253, 234), 1)],
            2: [self._track(2, n, self.secs[c]) for n, c in enumerate("abcde", 1)]}
        for t in self.tracks[1][4:]:
            t["trackFileId"] = 0
        self.rows, self.rescans, self.compared, self.asked = [], [], [], []
        # the owner's profile "Standard", as Lidarr answers it
        self.lidarr_says = {
            "/api/v1/metadataprofile/7": {
                "primaryAlbumTypes": self._rows(
                    "albumType", ("Album",), ("Single", "EP")),
                "secondaryAlbumTypes": self._rows(
                    "albumType", ("Studio", "Soundtrack"), ("Compilation", "Live")),
                "releaseStatuses": self._rows(
                    "releaseStatus", ("Official",), ("Promotion", "Bootleg"))},
            "/api/v1/importlistexclusion": [{"foreignId": "mb-9"}]}

    @staticmethod
    def _rows(what, allowed, left_out):
        return [{what: {"name": n}, "allowed": n in allowed}
                for n in allowed + left_out]

    def _folder(self, name, sounds):
        d = self.root / "Artist" / name
        d.mkdir(parents=True)
        for n, c in enumerate(sounds, 1):
            (d / f"0{n} - x.flac").write_text(c)
            (d / f"0{n} - x.xml").write_text("sidecar")
        return d

    @staticmethod
    def _track(album, n, secs):
        return {"id": album * 100 + n, "trackFileId": album * 100 + n,
                "duration": secs * 1000, "title": f"t{album}{n}",
                "foreignRecordingId": f"rec-{album}-{n}"}

    def _files(self):
        return [{"id": t["trackFileId"], "albumId": a,
                 "path": str(d / f"0{t['trackFileId'] % 100} - x.flac")}
                for a, d in ((1, self.cast), (2, self.pill))
                for t in self.tracks[a] if t["trackFileId"]]

    def _audit(self, rescan=77):
        o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(library_root_windows=self.root,
                                library_audit_report_file=self.report)
        o.lidarr = SimpleNamespace(
            failure_generation=0,
            list_albums_for_artist=lambda aid: self.albums,
            list_trackfiles_for_artist=lambda aid: self._files(),
            list_tracks_for_album=lambda i: self.tracks[i],
            get_album=lambda i: self.albums[i - 1],
            refresh_artist=lambda aid: None,
            set_album_auto_switch=lambda i, v: None,
            manual_import_candidates=lambda p, **k: [],
            rescan_folder=lambda p: self.rescans.append(p) or rescan,
            windows_to_lidarr=str, lidarr_to_windows=str,
            _get=self._get)
        o.lidarr.refresh_keeps_empty = (
            lambda a: LidarrClient.refresh_keeps_empty(o.lidarr, a))
        o._audit_load_report = lambda p: (True, set())
        o._build_lidarr_artist_index = lambda: {"artist": {"id": 5}}
        o._lidarr_lookup_artist = lambda name, idx: {"id": 5}
        o._audit_append_rows = lambda f, r: self.rows.extend(r)
        o._prefer_lossless_in_album = lambda *a: None
        o._align_release_to_disk = lambda *a, **k: None
        o._import_library_folder_by_tracknumber = lambda *a, **k: None
        o._album_from_tags = lambda a: ""
        o._audio_duration_seconds = lambda p: self.secs.get(Path(p).read_text())
        o._switch_to_fitting_release = lambda *a, **k: "-"

        def sound(path, fpcalc="fpcalc"):
            self.compared.append(path)
            return SOUNDS.get(Path(path).read_text())
        with mock.patch.object(acoustid_client, "raw_fingerprint", sound):
            return o.audit_library_vs_lidarr()

    def _get(self, path):
        self.asked.append(path)
        return self.lidarr_says[path]        # KeyError: Lidarr did not answer

    def _untouched(self):
        self.assertEqual(len(list(self.cast.glob("*.flac"))), 5)
        self.assertEqual(self.rescans, [])
        self.assertFalse((self.root / ".set_aside").exists())

    def test_the_whole_folder_goes_and_lidarr_is_told(self):
        before = sorted(p.name for p in self.cast.iterdir())
        _, complete = self._audit()
        aside = self.root / ".set_aside" / "Artist" / "Cast (2019)"
        self.assertTrue(complete)
        self.assertFalse(self.cast.exists())
        self.assertEqual(sorted(p.name for p in aside.iterdir()), before)
        self.assertEqual(self.rescans, [str(self.cast)])
        self.assertIn("set aside: all 5 file(s) are songs of 'Pill'",
                      self.rows[-1][-1])
        self.assertEqual(len(list(self.pill.glob("*.flac"))), 5)
        self.rows.clear()
        self._audit()                        # and is not seen again
        self.assertEqual([r for r in self.rows if ".set_aside" in r[2]], [])

    def test_a_second_one_does_not_overwrite_the_first(self):
        first = self.root / ".set_aside" / "Artist" / "Cast (2019)"
        first.mkdir(parents=True)
        (first / "old.flac").write_text("h")
        self._audit()
        self.assertEqual([p.name for p in first.iterdir()], ["old.flac"])
        self.assertTrue((first.parent / "Cast (2019) (1)" / "01 - x.flac").exists())

    def test_one_song_the_other_album_has_not_keeps_the_folder(self):
        (self.cast / "05 - x.flac").write_text("h")          # 60 s: no such song
        self._audit()
        self._untouched()

    def test_one_song_that_sounds_different_keeps_the_folder(self):
        self.secs["h"] = 176                  # as long as a song, another take
        (self.cast / "05 - x.flac").write_text("h")
        self._audit()
        self._untouched()

    def test_files_as_long_as_their_songs_stay(self):
        # a compilation: the same recordings, rightly on both albums
        for t, c in zip(self.tracks[1], "abcd"):
            t["duration"] = self.secs[c] * 1000 + 3000
        self._audit()
        self._untouched()
        self.assertEqual(self.compared, [])

    def _three_files(self):
        for n in (4, 5):
            (self.cast / f"0{n} - x.flac").unlink()
        self.tracks[1][3]["trackFileId"] = 0
        self.albums[0]["statistics"]["trackFileCount"] = 3

    def test_three_songs_of_another_album_go_too(self):
        # 22 Dec: 'Ironic', 'Forgiven' and 'You Learn' of 1995 in the cast
        # recording, 3 of 23, were "its own" because they were fewer than four
        self._three_files()
        self._audit()
        self.assertFalse(self.cast.exists())
        self.assertIn("set aside: all 3 file(s) are songs of 'Pill'",
                      self.rows[-1][-1])

    def test_what_was_said_of_three_songs_unasked_does_not_count(self):
        self._three_files()
        files = sorted(self.cast.glob("*.flac"))
        self.report.with_suffix(".seen.json").write_text(json.dumps({
            "songs:" + str(self.cast): [
                Orchestrator._names_signature(self.cast, files), 3,
                time.time(), "its own"]}))
        self._audit()
        self.assertFalse(self.cast.exists())

    def test_of_three_songs_every_one_must_be_off(self):
        self._three_files()
        self.tracks[1][2]["duration"] = self.secs["c"] * 1000
        self._audit()
        self.assertEqual(self.rescans, [])
        self.assertEqual(self.compared, [])

    def test_of_four_songs_most_are_enough(self):
        self.tracks[1][2]["duration"] = self.secs["c"] * 1000
        self._audit()
        self.assertFalse(self.cast.exists())

    def test_songs_of_unknown_length_are_no_reason(self):
        self._three_files()
        for t in self.tracks[1]:
            t["duration"] = 0
        self._audit()
        self.assertEqual(self.rescans, [])
        self.assertEqual(self.compared, [])

    def test_a_recording_both_albums_list_stays(self):
        self.tracks[1][2]["foreignRecordingId"] = "rec-2-3"
        self._audit()
        self._untouched()

    def test_an_incomplete_other_album_is_no_reason(self):
        self.albums[1]["statistics"]["trackFileCount"] = 4
        self._audit()
        self._untouched()

    def test_a_file_lidarr_holds_for_another_album_keeps_the_folder(self):
        self.tracks[2][4]["trackFileId"] = 0
        real = self._files

        self._files = lambda: real() + [{"id": 205, "albumId": 2,
                                         "path": str(self.cast / "05 - x.flac")}]
        self._audit()
        self._untouched()

    def test_an_album_of_a_kept_type_goes(self):
        # 'Christmas With You' is a plain album; Lidarr keeps an album of which
        # one secondary type is allowed
        for types in ([], ["Compilation", "Soundtrack"]):
            with self.subTest(types):
                self.setUp()
                self.albums[0]["secondaryTypes"] = types
                self._audit()
                self.assertFalse(self.cast.exists())

    def test_an_album_a_refresh_would_drop_without_files_keeps_its_folder(self):
        # RefreshAlbumService.ShouldDelete; the Knef box went so. An album
        # added by hand would stay, but the API never shows that mark
        for what in ({"secondaryTypes": ["Compilation"]},
                     {"secondaryTypes": ["Compilation"], "addOptions": None},
                     {"secondaryTypes": ["Live"]},
                     {"albumType": "EP", "secondaryTypes": []},
                     {"albumType": None},
                     {"releases": [{"status": "Bootleg"}]},
                     {"releases": []},
                     {"foreignAlbumId": "mb-9"}):            # on the exclusion list
            with self.subTest(what):
                self.setUp()
                self.albums[0].update(what)
                self._audit()
                self._untouched()
                self.compared.clear()
                self._audit()                    # and is not looked into again
                self.assertEqual(self.compared, [])

    def test_what_lidarr_cannot_say_keeps_the_folder_for_now(self):
        for gone in ("/api/v1/metadataprofile/7", "/api/v1/importlistexclusion"):
            with self.subTest(gone):
                self.setUp()
                answer = self.lidarr_says.pop(gone)
                self._audit()
                self.assertIn(gone, self.asked)
                self._untouched()
                self.lidarr_says[gone] = answer
                self._audit()                    # not remembered: tried again
                self.assertFalse(self.cast.exists())
        self.setUp()
        del self.albums[0]["artist"]             # no profile named
        self._audit()
        self._untouched()

    def test_an_album_nobody_searches_for_keeps_its_folder(self):
        self.albums[0]["monitored"] = False
        self._audit()
        self._untouched()

    def test_what_cannot_be_read_is_not_judged(self):
        for broken in (dict(self.secs, e=None), self.secs):
            self.secs = broken
            sounds = SOUNDS if broken["e"] is None else dict(SOUNDS, e=None)
            with mock.patch.dict(SOUNDS, sounds):
                self._audit()
            self._untouched()

    def test_a_deaf_lidarr_gets_the_folder_back(self):
        _, complete = self._audit(rescan=None)
        self.assertEqual(len(list(self.cast.glob("*.flac"))), 5)
        self.assertTrue(self.rows[0][-1].startswith("deferred"), self.rows[0])
        self._audit()                        # not remembered: tried again
        self.assertFalse(self.cast.exists())

    def test_a_folder_is_looked_into_once_per_state(self):
        (self.cast / "05 - x.flac").write_text("h")
        self.secs["h"] = 176
        self._audit()
        self.assertTrue(self.compared)
        self.compared.clear()
        self._audit()                                    # after a restart
        self.assertEqual(self.compared, [])
        (self.cast / "05 - x.flac").rename(self.cast / "06 - x.flac")
        self._audit()
        self.assertTrue(self.compared)

    def test_an_album_whose_files_are_all_filed_is_looked_into_too(self):
        # Natalie Cole's 'Christmas With You' (10 of 12): ten files, all filed,
        # by position, all of them songs of 'The Magic of Christmas'
        (self.cast / "05 - x.flac").unlink()
        self._audit()
        self.assertFalse(self.cast.exists())
        self.assertIn("songs of 'Pill'", self.rows[-1][-1])

    def test_a_repair_that_is_remembered_does_not_hide_the_step(self):
        (self.cast / "05 - x.flac").write_text("h")
        self._audit()                                    # remembered as acted on
        (self.cast / "05 - x.flac").write_text("e")
        seen = Path(self.report).with_suffix(".seen.json")
        d = json.loads(seen.read_text())
        seen.write_text(json.dumps({k: v for k, v in d.items()
                                    if not k.startswith("songs2:")}))
        self.rows.clear()
        self._audit()
        self.assertFalse(self.cast.exists())
        self.assertIn("set aside", self.rows[-1][-1])

    def test_a_complete_album_is_not_looked_into(self):
        self.albums[0]["statistics"]["totalTrackCount"] = 4
        self._audit()
        self._untouched()
        self.assertEqual(self.compared, [])


class SameRecording(unittest.TestCase):

    @staticmethod
    def _noisy(fp, share):
        r = random.Random(2)
        return [x ^ sum(1 << b for b in range(32) if r.random() < share) for x in fp]

    def test_another_mastering_is_the_same_another_song_is_not(self):
        a = SOUNDS["a"]
        self.assertTrue(same_recording(a, self._noisy(a, 0.08)))
        self.assertTrue(same_recording(a, self._noisy(a, 0.08)[30:]))
        self.assertTrue(same_recording(self._noisy(a, 0.08)[30:], a))
        self.assertFalse(same_recording(a, self._noisy(a, 0.27)))      # a remix
        self.assertFalse(same_recording(a, SOUNDS["b"]))
        self.assertFalse(same_recording(a, a[:150]))
        self.assertFalse(same_recording(a, None))


if __name__ == "__main__":
    unittest.main()
