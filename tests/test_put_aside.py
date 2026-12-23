"""A lossy file put aside for its lossless twin is no song's file, and lies
where Lidarr does not look.

393 songs in 40 albums played a file the pipeline had put aside (22 Dec 2026).
Its folder '_superseded_by_lossless' was scanned by Lidarr, and the scan leaves
out every file Lidarr knows (3.1.6, MediaFileService.FilterUnchangedFiles): the
lossless twin was known, the moved file was new, so that one got the song back.
FakeLidarr below is modelled after that source: a scan, an import of a file in
the artist's own folder, a rename."""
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

import orchestrator  # noqa: E402
from lidarr import LidarrClient  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402

NEW, OLD = Orchestrator.QUARANTINE_DIR, Orchestrator.OLD_QUARANTINE_DIR
Q = {"quality": {"id": 6, "name": "FLAC"}}


def secs_of(p):
    return float(Path(p).read_text().split("|")[0] or 0) or None


class FakeLidarr(LidarrClient):
    """Albums {id: {release id: [tracks]}}; the first release is monitored."""

    def __init__(self, home):
        self.home, self.failure_generation = str(home), 0
        self.albums, self.files, self.sent, self.renamed = {}, {}, [], []
        self.open = self.dead = False
        self.takes = self.lands = True
        self.monitored = {}
        self.scans = []

    # -- its data
    def _tracks(self):
        return [t for a in self.albums.values() for ts in a.values() for t in ts]

    def _record(self, path):
        return next((i for i, f in self.files.items() if f["path"] == str(path)), 0)

    def _drop(self, i):
        self.files.pop(i, None)
        for t in self._tracks():
            if t["trackFileId"] == i:
                t["trackFileId"] = 0

    def link(self, path, track=None, album=0):
        """ImportApprovedTracks, an existing file: old record of the path out,
        new one in, the track points at it. No file is touched."""
        self._drop(self._record(path))
        n = self.n = getattr(self, "n", 100) + 1
        self.files[n] = {"id": n, "path": str(path), "albumId": album, "quality": Q}
        if track:
            track["trackFileId"] = n

    def of(self, title, album=1):
        t = next(t for t in self.list_tracks_for_album(album) if t["title"] == title)
        f = self.files.get(t["trackFileId"])
        return f and str(Path(f["path"]).relative_to(self.home)).replace("\\", "/")

    def filed(self, album=1):
        return sum(bool(t["trackFileId"]) for t in self.list_tracks_for_album(album))

    # -- what the pipeline asks
    def windows_to_lidarr(self, p):
        return str(p)

    lidarr_to_windows = windows_to_lidarr

    def _shown(self, album=None):
        ids = {t["trackFileId"] for a, rs in self.albums.items()
               for r, ts in rs.items() if r in self._mon(a) for t in ts}
        return [dict(f) for i, f in self.files.items()
                if i in ids and album in (None, f["albumId"])]

    def _mon(self, a):
        return self.monitored.get(a) or [next(iter(self.albums[a]))]

    def list_trackfiles_for_artist(self, _):
        return None if self.dead else self._shown()

    def list_trackfiles_for_album(self, a):
        return self._shown(a)

    def list_tracks_for_album(self, a):
        return [dict(t) for t in self.albums[a][self._mon(a)[0]]]

    def list_tracks_for_release(self, a, r):
        return [dict(t) for t in self.albums[a][r]]

    def unmapped_files(self):
        ids = {t["trackFileId"] for t in self._tracks()}
        return None if self.dead else {f["path"]: f["quality"] for i, f in
                                       self.files.items() if i not in ids}

    def _get(self, path, **k):
        return [dict(self.files[i]) for i in k["trackFileIds"]]

    def get_album(self, a):
        return {"id": a, "title": "Album %d" % a, "artist": {"path": self.home},
                "releases": [{"id": r, "monitored": r in self._mon(a)}
                             for r in self.albums[a]]}

    def import_open(self, *a):
        return self.open

    def wait_for_command(self, *a, **k):
        return {"status": "completed"}

    # -- what it does
    def manual_import_apply_files(self, files, import_mode="move"):
        if not self.takes:
            return None
        self.sent.append(files)
        for f in files if self.lands else []:
            t = next(t for t in self.albums[f["albumId"]][f["albumReleaseId"]]
                     if t["id"] == f["trackIds"][0])
            old = self.files.get(t["trackFileId"])
            if old and (f["replaceExistingFiles"]
                        or not f["path"].startswith(self.home + "/")):
                Path(old["path"]).unlink()
            self.link(f["path"], t, f["albumId"])
        return 7

    def rename_files(self, artist_id, ids):
        self.renamed.append(ids)
        for i in ids:
            p = Path(self.files[i]["path"])
            to = p.parent.parent / p.name
            if not to.exists():
                p.rename(to)
                self.files[i]["path"] = str(to)
        return 8

    def rescan_folder(self, folder):
        """DiskScanService.Scan with the filter Known."""
        self.scans.append(folder)
        disk = [p for p in sorted(Path(folder).rglob("*"))
                if p.suffix in (".mp3", ".flac")
                and not any(x.startswith(".") for x in p.relative_to(folder).parts[:-1])]
        for i, f in list(self.files.items()):
            if f["path"].startswith(str(folder)) and Path(f["path"]) not in disk:
                self._drop(i)
        for p in disk:
            if self._record(p):
                continue                    # known: not judged again
            title = p.stem.split(" - ")[-1]
            a = min(self.albums)
            t = next((t for t in self.albums[a][self._mon(a)[0]]
                      if t["title"] == title and not t["trackFileId"]), None)
            self.link(p, t, a if t else 0)
        return 9


class PutAside(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Music"
        self.home = self.root / "Artist"
        self.dir = self.home / "Album (1999)"
        self.dir.mkdir(parents=True)
        self.li = FakeLidarr(self.home)
        self.li.albums = {1: {11: [self._t(1, "Song", 200), self._t(2, "Other", 100)]}}
        self.o = Orchestrator.__new__(Orchestrator)
        self.o.cfg = SimpleNamespace(prefer_lossless_over_lossy=True)
        self.o.lidarr = self.li
        self.o._audio_duration_seconds = secs_of
        self.seen, self.songs, self.folders = {}, [3], [10]
        self.held = None
        self.prints, self.read = {}, []

    @staticmethod
    def _t(n, title, secs):
        return {"id": n, "title": title, "duration": secs * 1000, "trackFileId": 0}

    def _file(self, name, secs, folder=None, track=None, album=1, known=True):
        p = (folder or self.dir) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("%s|%s" % (secs, name))
        if known:
            self.li.link(p, track, album if track else 0)
        return p

    def _track(self, n, album=1, release=None):
        rs = self.li.albums[album]
        return next(t for t in rs[release or next(iter(rs))] if t["id"] == n)

    def _disk(self):
        return sorted(str(p.relative_to(self.dir)).replace("\\", "/")
                      for p in self.dir.rglob("*") if p.is_file())

    def _prefer(self):
        audios = [p for p in self.dir.rglob("*") if p.is_file()]
        return self.o._prefer_lossless_in_album({"id": 1}, 5, audios)

    def _empty(self):
        return self.o._empty_old_quarantine(
            5, self.dir, self.held or (lambda: self.li.list_trackfiles_for_artist(5)),
            self.seen, self.songs, self.folders)

    # -- the cause -----------------------------------------------------------

    def test_a_scanned_folder_gives_the_song_to_the_file_put_aside(self):
        """What was done until now: move, then rescan."""
        mp3 = self._file("01 - Song.mp3", 200, track=self._track(1))
        self._file("01 - Song.flac", 200)
        self.o._put_file_aside(mp3, self.dir / OLD)
        self.li.rescan_folder(str(self.dir))
        self.assertEqual(self.li.of("Song"), "Album (1999)/%s/01 - Song.mp3" % OLD)

    def test_a_dot_folder_alone_leaves_the_song_without_a_file(self):
        mp3 = self._file("01 - Song.mp3", 200, track=self._track(1))
        self._file("01 - Song.flac", 200)
        self.o._put_file_aside(mp3, self.dir / NEW)
        self.li.rescan_folder(str(self.dir))
        self.assertIsNone(self.li.of("Song"))

    # -- prefer-lossless -----------------------------------------------------

    def _twins(self, lossy=200, flac=200, linked=True):
        self.mp3 = self._file("01 - Song.mp3", lossy,
                              track=self._track(1) if linked else None)
        self.flac = self._file("01 - Song.flac", flac)

    def _both_stay(self):
        was = self.li.of("Song")
        self.assertEqual(self._prefer(), 0)
        self.assertEqual(self._disk(), ["01 - Song.flac", "01 - Song.mp3"])
        self.assertEqual(self.li.of("Song"), was)
        self.assertEqual(self.li.scans, [])

    def test_the_song_gets_the_lossless_file_then_the_lossy_one_goes(self):
        self._twins()
        self.assertEqual(self._prefer(), 1)
        self.assertEqual(self._disk(), [NEW + "/01 - Song.mp3", "01 - Song.flac"])
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")
        self.assertEqual(self.li.sent, [[{
            "path": str(self.flac), "artistId": 5, "albumId": 1,
            "albumReleaseId": 11, "trackIds": [1], "quality": Q,
            "disableReleaseSwitching": False, "additionalFile": False,
            "replaceExistingFiles": False}]])
        self.li.rescan_folder(str(self.root))         # the daily scan
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")
        self.assertEqual(self._prefer(), 0)

    def test_a_lossy_file_no_song_plays_goes_without_an_import(self):
        self._twins(linked=False)
        self.li.link(self.flac, self._track(1), 1)
        self.assertEqual(self._prefer(), 1)
        self.assertEqual(self.li.sent, [])
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")

    def test_the_lossless_file_is_linked_on_a_release_out_of_sight(self):
        self.li.albums[1][12] = [self._t(21, "Song", 200)]
        self._twins()
        self.li.link(self.flac, self._track(21, release=12), 1)
        self.assertNotIn(str(self.flac), self.li.unmapped_files())
        self.assertEqual(self._prefer(), 1)
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")

    def test_the_lossless_file_is_a_song_of_another_album(self):
        """Barbara Pravi's 'La Pieva' is in Lidarr twice, with one folder: the
        MP3s are the one's songs, the FLACs the other's."""
        self.li.albums[2] = {31: [self._t(41, "Song", 200)]}
        self._twins()
        self.li.link(self.flac, self._track(41, album=2), 2)
        self._both_stay()

    def test_nothing_moves_when_the_song_cannot_be_linked(self):
        for how in ("a download open", "import refused", "import without effect",
                    "two releases monitored", "Lidarr dead",
                    "other releases not told", "not in the artist's folder",
                    "of quality Unknown", "lossy file not known", "file of two songs"):
            with self.subTest(how):
                self.setUp()
                self._twins()
                li = self.li
                if how == "a download open":
                    li.open = True
                elif how == "import refused":
                    li.takes = False
                elif how == "import without effect":
                    li.lands = False
                elif how == "two releases monitored":
                    li.albums[1][12] = [self._t(21, "Song", 200)]
                    li.monitored[1] = [11, 12]
                elif how == "Lidarr dead":
                    li.dead = True
                elif how == "other releases not told":
                    li.files_on_other_releases = lambda a: None
                elif how == "not in the artist's folder":
                    li.home = str(self.root / "Artis")
                    li.of = lambda *a: None
                elif how == "of quality Unknown":
                    li.files[li._record(self.flac)]["quality"] = {"quality": {"id": 0}}
                elif how == "lossy file not known":
                    li._drop(li._record(self.mp3))
                elif how == "file of two songs":
                    self._track(2)["trackFileId"] = self._track(1)["trackFileId"]
                self._both_stay()

    def test_a_right_lossy_file_does_not_make_room_for_another_song(self):
        """Yma Sumac's 'Earthquake!' (197 s): the MP3 of 199.8 s is the song by
        its sound, the FLAC of that name and 193.3 s is 'Karibe taki'."""
        for flac, mp3, links in ((("Karibe taki", "r-9"), ("Song (Earthquake)", "r-1"), False),
                                 (("Song", "r-9"), ("Song", "r-1"), True),
                                 (("Karibe taki", "r-1"), ("Song", "r-1"), True),
                                 (("Karibe taki", "r-9"), ("Karibe taki", "r-9"), True),
                                 (("Karibe taki", "r-9"), None, True),
                                 (None, ("Song", "r-1"), True)):
            with self.subTest(flac=flac, mp3=mp3):
                self.setUp()
                self._track(1)["foreignRecordingId"] = "r-1"
                self._twins(lossy=203, flac=196)
                says = {self.flac.name: flac, self.mp3.name: mp3}
                self.o.acoustid = SimpleNamespace(enabled=True, identify_file=lambda p: (
                    says[Path(p).name] and {
                        "title": says[Path(p).name][0], "score": 0.98,
                        "recording_ids": [says[Path(p).name][1]]}))
                if links:
                    self.assertEqual(self._prefer(), 1)
                    self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")
                else:
                    self._both_stay()
                    self.o._put_file_aside(self.mp3, self.dir / OLD)
                    self.li.files[self.li._record(self.mp3)]["path"] = str(
                        self.dir / OLD / self.mp3.name)
                    self._empty()                       # back beside the others
                    self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.mp3")

    def test_a_song_lost_in_the_link_moves_nothing(self):
        self._twins()
        self._file("02 - Other.flac", 100, track=self._track(2))
        real = self.li.manual_import_apply_files

        def loses(files, **k):
            self._track(2)["trackFileId"] = 0
            return real(files)
        self.li.manual_import_apply_files = loses
        with self.assertLogs(orchestrator.logger, "ERROR"):
            self.assertRaises(RuntimeError, self._prefer)
        self.assertIn("01 - Song.mp3", self._disk())

    def test_a_file_gone_in_the_link_moves_nothing(self):
        self._twins()
        real = self.li.manual_import_apply_files
        self.li.manual_import_apply_files = lambda files, **k: (
            real(files), self.flac.unlink())[0]
        with self.assertLogs(orchestrator.logger, "ERROR"):
            self.assertRaises(RuntimeError, self._prefer)
        self.assertEqual(self._disk(), ["01 - Song.mp3"])

    # -- the old folder ------------------------------------------------------

    def _old(self, name="01 - Song.mp3", secs=200, track=1, folder=None):
        return self._file(name, secs, (folder or self.dir) / OLD,
                          self._track(track) if track else None)

    def test_the_song_leaves_the_old_folder(self):
        self._old()
        (self.dir / OLD / "01 - Song.xml").write_text("x")
        self._file("01 - Song.flac", 200)
        self.assertIn("1 song(s)", self._empty())
        self.assertEqual(self._disk(), [NEW + "/01 - Song.mp3",
                                        NEW + "/01 - Song.xml", "01 - Song.flac"])
        self.assertFalse((self.dir / OLD).exists())
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")
        self.assertEqual((self.songs, self.folders), ([2], [10]))
        self.li.rescan_folder(str(self.root))
        self.assertEqual(self.li.filed(), 1)
        self.assertEqual(self._empty(), "")

    def test_the_lossless_file_lies_in_another_disc_folder(self):
        """The Heist: 'Vinyl 02/_superseded_by_lossless/... - 08 - Bombom (1).m4a'
        and 'Vinyl 01/... - 08 - Bombom.flac'."""
        self._file("A - Album - 01 - Other.flac", 100, self.dir / "Vinyl 02", self._track(2))
        self._old("A - Album - 08 - Song (1).mp3", folder=self.dir / "Vinyl 02")
        self._file("A - Album - 03 - Song.flac", 200, self.dir / "Vinyl 01")
        self._empty()
        self.assertEqual(self.li.of("Song"),
                         "Album (1999)/Vinyl 01/A - Album - 03 - Song.flac")
        self.assertIn("Vinyl 02/%s/A - Album - 08 - Song (1).mp3" % NEW, self._disk())

    def test_a_folder_nested_in_itself_is_emptied_into_one(self):
        """It was once 71 levels deep."""
        self._file("01 - Song.flac", 200, track=self._track(1))
        self._old(track=0)
        self._file("01 - Song.mp3", 200, self.dir / OLD / OLD)
        self._empty()
        self.assertEqual(self._disk(), [NEW + "/01 - Song (1).mp3",
                                        NEW + "/01 - Song.mp3", "01 - Song.flac"])

    def test_a_lossy_copy_in_sight_when_there_is_no_lossless_one(self):
        self._old()
        self._file("01 - Song (1).mp3", 200)
        self._empty()
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song (1).mp3")
        self.assertEqual(self._disk(), [NEW + "/01 - Song.mp3", "01 - Song (1).mp3"])

    def test_the_lossless_file_comes_before_a_lossy_one_the_same_disc_before_another(self):
        self._old("01 - Song.mp3", folder=self.dir / "CD 02")
        self._file("01 - Song.ogg", 200, self.dir / "CD 02").write_text("200|" + "x" * 99)
        self._file("01 - Song.flac", 200, self.dir / "CD 01").write_text("200|" + "x" * 99)
        self._file("01 - Song.flac", 200, self.dir / "CD 02")
        self._empty()
        self.assertEqual(self.li.of("Song"), "Album (1999)/CD 02/01 - Song.flac")

    def test_one_lossless_file_is_not_given_to_two_songs(self):
        self._track(2).update(title="Song", duration=200000)
        self._old()
        self._old("02 - Song.mp3", track=2)
        self._file("01 - Song.flac", 200)
        self._empty()
        self.assertEqual(self.li.filed(), 2)
        self.assertEqual(self._disk(), [NEW + "/01 - Song.mp3", "01 - Song.flac",
                                        "02 - Song.mp3"])

    def test_the_song_wins_over_the_length_of_the_wrong_lossy_file(self):
        self._old(secs=150)
        self._file("01 - Song.flac", 151)
        self._file("A - Album - 01 - Song.flac", 199, self.dir / "CD 01")
        self._empty()
        self.assertEqual(self.li.of("Song"),
                         "Album (1999)/CD 01/A - Album - 01 - Song.flac")

    def test_the_same_recording_of_another_length_than_musicbrainz_says(self):
        self._old(secs=150)
        self._file("01 - Song.flac", 152)
        self._empty()
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")

    def test_without_a_lossless_song_lidarr_takes_the_file_back(self):
        """'Copacabana' lasts 347 s, its FLAC is a cut of 248 s."""
        self._old()
        self._file("01 - Song.flac", 120)
        self._empty()
        self.assertEqual(self.li.sent, [])
        self.assertEqual(self._disk(), ["01 - Song.flac", "01 - Song.mp3"])
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.mp3")
        self.assertEqual(self._prefer(), 0)            # and it stays there
        self.assertEqual(self._empty(), "")

    def test_two_albums_with_one_folder_keep_their_songs(self):
        self.li.albums[2] = {31: [self._t(41, "Song", 200)]}
        self._old()
        self._file("01 - Song.flac", 200, track=self._track(41, album=2), album=2)
        self._empty()
        self.assertEqual(self._disk(), ["01 - Song.flac", "01 - Song.mp3"])
        self.assertEqual(self._prefer(), 0)
        self.assertEqual((self.li.filed(1), self.li.filed(2)), (1, 1))

    def test_files_no_song_plays(self):
        """Hidden only when the album has the same song of the same length in
        sight, lossless or not; anything else stays, and is remembered."""
        self._file("01 - Song.flac", 200, track=self._track(1))
        self._file("02 - Other.mp3", 100, track=self._track(2))
        self._old(track=0)
        self._old("02 - Other.mp3", 101, track=0)
        self._old("01 - Song (1).mp3", 260, track=0)
        self._old("09 - Demo.mp3", 90, track=0)
        self.assertIn("2 stay", self._empty())
        self.assertEqual([p for p in self._disk() if "superseded" in p], [
            NEW + "/01 - Song.mp3", NEW + "/02 - Other.mp3",
            OLD + "/01 - Song (1).mp3", OLD + "/09 - Demo.mp3"])
        self.assertEqual((self.songs, self.folders), ([3], [9]))
        self.li.unmapped_files = lambda: self.fail("asked again")
        self.assertEqual(self._empty(), "")
        self.seen["aside:" + str(self.dir)][2] = time.time() - 8 * 86400
        self.assertRaises(self.failureException, self._empty)   # looked into again

    def test_a_file_lidarr_does_not_know_is_not_hidden(self):
        """It may be a song of another artist: Donny Hathaway's folder holds
        ten files of Roberta Flack's."""
        self._file("01 - Song.flac", 200, track=self._track(1))
        p = self._old(track=0)
        self.li._drop(self.li._record(p))
        self._empty()
        self.assertTrue(p.exists())

    def test_nothing_is_done_now(self):
        for how in ("a download open", "import refused", "Lidarr dead",
                    "no album left this pass", "switched off",
                    "the artist's files not told"):
            with self.subTest(how):
                self.setUp()
                self._old()
                self._old("02 - Other.mp3", 100, track=0)
                self._file("01 - Song.flac", 200)
                self._file("02 - Other.flac", 100, track=self._track(2))
                if how == "a download open":
                    self.li.open = True
                elif how == "import refused":
                    self.li.takes = False
                elif how == "Lidarr dead":
                    self.li.dead = True
                elif how == "no album left this pass":
                    self.songs = [0]
                elif how == "the artist's files not told":
                    self.held = lambda: None
                elif how == "switched off":
                    self.o.cfg.prefer_lossless_over_lossy = False
                before, budget = self._disk(), (list(self.songs), list(self.folders))
                self.assertEqual(self._empty(), "")
                self.assertEqual(self._disk(), before)
                self.assertEqual((self.songs, self.folders), budget)
                self.assertEqual(self.seen, {})        # asked again next pass

    def test_a_link_without_effect_leaves_the_file_and_is_not_repeated(self):
        p = self._old()
        self._file("01 - Song.flac", 200)
        self.li.lands = False
        self.assertIn("1 stay", self._empty())
        self.assertTrue(p.exists())
        self.assertEqual(self._empty(), "")
        self.assertEqual((len(self.li.sent), self.li.renamed), (1, []))

    def test_an_old_folder_that_cannot_go_is_not_emptied_every_pass(self):
        """Each time it costs one of the pass's folders, and a pass that came
        to that limit is followed by another."""
        (self.dir / OLD).mkdir()
        with mock.patch.object(Path, "rmdir", side_effect=OSError("busy")), \
                self.assertLogs(orchestrator.logger, "WARNING"):
            self._empty()
        self.assertEqual(self.folders, [9])
        self.assertEqual(self._empty(), "")
        self.assertEqual(self.folders, [9])

    def test_an_album_without_the_old_folder_costs_nothing(self):
        self._file("01 - Song.flac", 200, track=self._track(1))
        self.li.list_trackfiles_for_artist = lambda a: self.fail("asked")
        self.assertEqual(self._empty(), "")

    # -- the lossless one under another number -------------------------------

    def _tune(self, p, tune, noise=0.02):
        """What `p` sounds like: masterings of one tune differ in some bits."""
        bits, own = random.Random(tune), random.Random(str(p))
        self.prints[str(p)] = [
            bits.getrandbits(32) ^ sum((own.random() < noise) << i for i in range(32))
            for _ in range(400)]
        return p

    def _numbered(self, flac="07 - Song.flac", secs=200, tune="song", noise=0.02,
                  title="Song", **k):
        """ATB: the MP3s of 15 songs, the FLACs of an edition of 13."""
        self._track(1)["title"] = title
        self.mp3 = self._tune(self._file("A - Album - 08 - %s.mp3" % title, 200,
                                         track=self._track(1)), "song")
        self.flac = self._tune(self._file("A - Album - " + flac, secs, **k), tune, noise)

    def _number(self):
        with mock.patch("acoustid_client.raw_fingerprint",
                        lambda p, fpcalc: self.read.append(p) or self.prints.get(p)):
            return self.o._lossless_under_another_number(
                self.dir, 5, self.held or (
                    lambda: self.li.list_trackfiles_for_artist(5)),
                self.seen, self.songs)

    def _unmoved(self, msg=None):
        before, was = self._disk(), self.li.of(self._track(1)["title"])
        self.assertEqual(self._number(), "", msg)
        self.assertEqual((self._disk(), self.li.sent, self.li.scans), (before, [], []), msg)
        self.assertEqual(self.li.of(self._track(1)["title"]), was, msg)

    def test_the_song_gets_the_lossless_file_of_another_number(self):
        self._numbered()
        self.assertEqual(self._prefer(), 0)          # two names, two songs
        self.assertIn("1 of 1 song(s)", self._number())
        self.assertEqual(self.li.of("Song"), "Album (1999)/A - Album - 07 - Song.flac")
        self.assertEqual(self._disk(), [NEW + "/A - Album - 08 - Song.mp3",
                                        "A - Album - 07 - Song.flac"])
        self.assertEqual(self.songs, [2])
        self.assertEqual(self._number(), "")
        self.assertEqual(self.songs, [2])

    def test_the_lossless_file_of_another_disc_folder(self):
        """Moby's 'Wait for Me'; Nas's 'Illmatic' has both in 'CD 01', but the
        audit's list stops at the MP3s above it."""
        self._numbered("08 - Song.flac", folder=self.dir / "CD 01")
        self._number()
        self.assertEqual(self.li.of("Song"), "Album (1999)/CD 01/A - Album - 08 - Song.flac")
        self.assertIn(NEW + "/A - Album - 08 - Song.mp3", self._disk())

    def test_a_title_that_is_a_number_goes_by_the_whole_name(self):
        self._numbered("08 - 40.flac", title="40", folder=self.dir / "CD 01")
        self._number()
        self.assertEqual(self.li.of("40"), "Album (1999)/CD 01/A - Album - 08 - 40.flac")

    def test_the_same_number_alone_is_no_twin(self):
        self._numbered("08 - Other.flac")
        self._unmoved()

    def test_another_recording_of_the_title_and_length_is_not_the_song(self):
        """'Chuck Berry's Golden Hits' was recorded again in 1967."""
        for how, k in (("the original of 1957", dict(tune="1957")),
                       ("a remix", dict(noise=0.24)), ("the mono mix", dict(noise=0.11)),
                       ("unreadable", {})):
            with self.subTest(how):
                self.setUp()
                self._numbered(**k)
                if not k:
                    self.prints.clear()
                self._unmoved()
                self.assertEqual(len(self.read), 2)

    def test_another_version_or_length_is_not_the_song(self):
        for name, secs in (("07 - Song (live).flac", 200), ("07 - Song [remix].flac", 200),
                           ("07 - Song.flac", 206), ("07 - Song.flac", 194),
                           ("07 - Song.flac", 0)):
            with self.subTest(name, secs=secs):
                self.setUp()
                self._numbered(name, secs)
                self._unmoved()
                self.assertEqual(self.read, [])      # not even listened to

    def test_a_song_that_plays_a_wrong_file_is_not_made_lossless(self):
        """John Legend's 'Number One' (191 s) plays 'Money Blown' (280 s)."""
        self._numbered()
        for ms in (191000, 0):
            self._track(1)["duration"] = ms
            self._unmoved()
            self.seen.clear()

    def test_a_cut_of_the_recording_is_not_it(self):
        """Fingerprints hear two minutes: both begin alike, both are near the
        song's 200 s, and they are 8 s apart."""
        self._numbered(secs=204)
        self.mp3.write_text("196|x")
        self._unmoved()

    def test_a_song_twice_on_the_release_is_not_judged(self):
        self._numbered()
        self._track(2).update(title="Song (Live)", duration=200000)
        self.assertIn("1 of 1", self._number())
        self.setUp()
        self._numbered()
        self._track(2).update(title="Song", duration=200000)
        self._unmoved()

    def test_of_two_mixes_the_much_nearer_one_or_none(self):
        """'Citadel' lies there in stereo and in mono: 9 and 7 % off."""
        self._numbered("01 - Song.flac", noise=0.09)
        near = self._tune(self._file("A - Album - 09 - Song.flac", 203), "song")
        self._number()
        self.assertEqual(self.li.of("Song"), "Album (1999)/" + near.name)
        self.setUp()
        self._numbered("01 - Song.flac", noise=0.07)
        self._tune(self._file("A - Album - 09 - Song.flac", 203), "song", 0.05)
        self._unmoved()

    def test_a_lossless_file_some_song_has_stays_there(self):
        self._numbered()
        self.li.link(self.flac, self._track(2), 1)
        self._unmoved()
        self.setUp()
        self.li.albums[2] = {31: [self._t(41, "Song", 200)]}
        self._numbered()
        self.li.link(self.flac, self._track(41, album=2), 2)
        self.held = lambda: self.li.list_trackfiles_for_album(1)
        was = self._disk()
        self._number()
        self.assertEqual((self._disk(), self.li.sent), (was, []))

    def test_a_lossy_file_no_song_plays_is_left(self):
        self._numbered()
        self.li._drop(self.li._record(self.mp3))
        self._unmoved()

    def test_when_it_waits_it_is_asked_again(self):
        for how in ("a download open", "import refused", "Lidarr dead",
                    "no album left this pass", "switched off",
                    "the artist's files not told", "silent in between"):
            with self.subTest(how):
                self.setUp()
                self._numbered()
                if how == "a download open":
                    self.li.open = True
                elif how == "import refused":
                    self.li.takes = False
                elif how == "Lidarr dead":
                    self.li.dead = True
                    self.held = lambda: list(self.li._shown())
                elif how == "no album left this pass":
                    self.songs = [0]
                elif how == "the artist's files not told":
                    self.held = lambda: None
                elif how == "switched off":
                    self.o.cfg.prefer_lossless_over_lossy = False
                elif how == "silent in between":
                    self.li.list_tracks_for_album = lambda a: setattr(
                        self.li, "failure_generation", 1) or []
                before, budget = self._disk(), list(self.songs)
                self.assertEqual(self._number(), "")
                self.assertEqual((self._disk(), self.songs), (before, budget))
                self.assertEqual(self.seen, {})

    def test_what_did_not_fit_is_looked_at_again_after_a_week(self):
        self._numbered(tune="another")
        self._unmoved()
        self.assertEqual(len(self.read), 2)
        self._unmoved()
        self.assertEqual(len(self.read), 2)
        self.seen["lossless:" + str(self.dir)][2] = time.time() - 8 * 86400
        self._unmoved()
        self.assertEqual(len(self.read), 4)
        self._file("03 - Third.flac", 90)            # the folder changed
        self._unmoved()
        self.assertEqual(len(self.read), 6)

    def test_an_album_of_one_kind_costs_nothing(self):
        self._file("01 - Song.flac", 200, track=self._track(1))
        self.held = lambda: self.fail("asked")
        self.assertEqual(self._number(), "")

    def test_the_audit_does_it_one_album_a_pass(self):
        self._numbered()
        two = self.home / "Two (2001)"
        self.li.albums[2] = {31: [self._t(41, "Tune", 100)]}
        self._tune(self._file("08 - Tune.mp3", 100, two, self._track(41, album=2), 2), "two")
        self._tune(self._file("07 - Tune.flac", 100, two), "two")
        with mock.patch("acoustid_client.raw_fingerprint",
                        lambda p, fpcalc: self.prints.get(p)):
            self._audit()
            self.assertEqual(self.li.of("Song"), "Album (1999)/" + self.flac.name)
            self.assertEqual(self.li.of("Tune", 2), "Two (2001)/08 - Tune.mp3")
            self._audit()
        self.assertEqual(self.li.of("Tune", 2), "Two (2001)/07 - Tune.flac")

    def test_a_song_lost_ends_it_for_the_pass(self):
        self._numbered()
        self.li.manual_import_apply_files = lambda files, **k: (
            self.li._drop(self.li._record(self.mp3)), 7)[1]
        with self.assertLogs(orchestrator.logger, "ERROR"):
            self.assertRaises(RuntimeError, self._number)
        self.assertTrue(self.mp3.exists() and self.flac.exists())

    # -- the audit -----------------------------------------------------------

    def _audit(self):
        o = self.o
        o.cfg = SimpleNamespace(
            library_root_windows=self.root, prefer_lossless_over_lossy=True,
            library_audit_report_file=self.root.parent / "r.csv",
            library_audit_relink_albums=1)
        o._audit_load_report = lambda p: (True, set())
        o._audit_write_marker = lambda: None
        o._build_lidarr_artist_index = lambda: {"artist": {"id": 5}}
        o._lidarr_lookup_artist = lambda name, idx: {"id": 5}
        o._audit_append_rows = lambda f, r: None
        self.li.list_albums_for_artist = lambda a: [dict(
            self.li.get_album(i), title={2: "Two"}.get(i, "Album"),
            releaseDate="1999-01-01",
            statistics={"trackFileCount": self.li.filed(i), "totalTrackCount": 2})
            for i in self.li.albums]
        self.li.manual_import_candidates = lambda p, **k: []
        return o.audit_library_vs_lidarr()

    def test_the_audit_empties_the_old_folder_of_a_complete_album(self):
        """No discrepancy to be found: as many files in sight as songs."""
        self._old()
        self._file("01 - Song.flac", 200)
        self._file("02 - Other.flac", 100, track=self._track(2))
        self._audit()
        self.assertEqual(self.li.of("Song"), "Album (1999)/01 - Song.flac")
        self.assertEqual(self._disk(), [NEW + "/01 - Song.mp3", "01 - Song.flac",
                                        "02 - Other.flac"])

    def test_no_more_of_it_in_the_pass_after_a_loss(self):
        self._old()
        self._file("01 - Song.flac", 200)
        b = self.home / "Bootleg (2000)"
        self._file("05 - Tune.mp3", 50, b / OLD)
        self._file("05 - Tune.flac", 50, b)

        def lost(*a, **k):
            raise RuntimeError("one song fewer")
        self.o._link_songs = lost
        self._audit()
        self.assertTrue((self.dir / OLD / "01 - Song.mp3").exists())
        self.assertTrue((b / OLD / "05 - Tune.mp3").exists())

    def test_neither_folder_counts_as_part_of_the_album(self):
        for d in (OLD, NEW):
            self._file("01 - Song.mp3", 200, self.dir / "CD 01" / d)
        x = self._file("01 - Song.flac", 200, self.dir / "CD 01")
        self.assertEqual(self.o._album_audio_everywhere(self.dir), [x])


class Client(unittest.TestCase):

    def _li(self, get):
        li = LidarrClient.__new__(LidarrClient)
        li.failure_generation, li._get = 0, get
        return li

    ALBUM = {"id": 1, "releases": [{"id": 11, "monitored": True},
                                   {"id": 12, "monitored": False}]}

    def test_files_on_other_releases(self):
        asked = []

        def get(path, **k):
            asked.append((path, k))
            if path.endswith("/track"):
                return [{"trackFileId": n} for n in (0, 7, 8, 7)]
            return [{"path": "/a", "albumId": 1, "quality": Q},
                    {"path": "/b", "albumId": 2, "quality": Q}]
        self.assertEqual(self._li(get).files_on_other_releases(self.ALBUM), {"/a": Q})
        self.assertEqual([k for _, k in asked], [
            {"albumId": 1, "albumReleaseId": 12}, {"trackFileIds": [7, 8]}])

    def test_no_answer_is_not_no_file(self):
        def get(path, **k):
            if path.endswith("/track"):
                return [{"trackFileId": 7}]
            raise OSError("down")
        self.assertIsNone(self._li(get).files_on_other_releases(self.ALBUM))

        li = self._li(None)

        def fails(path, **k):
            li.failure_generation += 1
            raise OSError("down")
        li._get = fails
        self.assertIsNone(li.files_on_other_releases(self.ALBUM))

    def test_rename_files(self):
        li = self._li(None)
        li._post = lambda path, body: self.assertEqual(
            (path, body), ("/api/v1/command", {
                "name": "RenameFiles", "artistId": 5, "files": [7]})) or {"id": 3}
        self.assertEqual(li.rename_files(5, [7]), 3)


if __name__ == "__main__":
    unittest.main()
