"""The song-title rescue files a download as the album it is, says so when
nothing went in, and never takes a radio recording for the studio album.

19-21 Dec 2026: Alanis Morissette's 1995 album (30/30) resolved to the 2019 cast
recording of the same songs; a BBC radio folder filled a studio single; `Safri
Duo / Episode II` was "imported" five times with every file still there."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402

SONGS = ["All I Really Want", "You Oughta Know", "Perfect", "Forgiven",
         "Ironic", "Wake Up"]


def _album(i, title, have, total, kinds=()):
    return {"id": i, "title": title, "secondaryTypes": list(kinds),
            "statistics": {"trackFileCount": have, "totalTrackCount": total}}


class _Case(unittest.TestCase):

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.albums, self.tracks, self.recorded, self.next = [], {}, [], []
        self.status, self.takes = "completed", 99
        self.o = o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(watch_root=self.root,
                                manual_import_timeout_seconds=1)
        o.lidarr = SimpleNamespace(
            failure_generation=0,
            find_artist=lambda n: {"id": 9},
            list_albums_for_artist=lambda aid: self.albums,
            list_tracks_for_album=lambda i: [
                {"id": n, "title": t} for n, t in enumerate(self.tracks[i], i * 100)],
            get_album=lambda i: next(a for a in self.albums if a["id"] == i),
            wait_for_command=lambda c, timeout_seconds=0: {"status": self.status})
        o._tag_title = lambda p: p.stem.split(" - ", 1)[-1]
        o._read_audio_tags = lambda p: ("", "")
        o._align_release_to_disk = lambda *a, **k: None
        o._rename_album_to_convention = lambda *a: self.next.append("rename")
        o._trigger_artist_refresh = lambda *a, **k: None
        o._record = lambda *a, **k: self.recorded.append(k["outcome"])

        def imp(rec, aid, audios, *a, **k):
            self.into = rec["id"]
            for p in audios[:self.takes]:
                p.unlink()
            return 77
        o._import_library_folder_by_tracknumber = imp

    def _folder(self, name, songs=SONGS):
        d = self.root / name
        d.mkdir(parents=True)
        self.files = []
        for i, t in enumerate(songs, 1):
            p = d / ("%02d - %s.mp3" % (i, t))
            p.write_bytes(b"x")
            self.files.append(p)
        return d

    def _rescue(self, d):
        self.into = None
        return self.o._rescue_by_song_titles(d, d, self.files, "Alanis Morissette",
                                             "x", "test")


class TheAlbumItIs(_Case):

    def setUp(self):
        super().setUp()
        self.albums = [_album(37, "Jagged Little Pill", 6, 6),
                       _album(13328, "Jagged Little Pill (Original Broadway Cast "
                                     "Recording)", 3, 8, ["Soundtrack"])]
        self.tracks = {37: SONGS, 13328: ["Overture", "Smiling"] + SONGS}

    def test_a_copy_of_an_album_held_complete_is_not_another_gap(self):
        d = self._folder("Alanis Morissette - Jagged Little Pill (2025 MFSL)")
        self.assertFalse(self._rescue(d))
        self.assertIsNone(self.into)
        self.assertTrue(all(p.exists() for p in self.files))

    def test_the_folders_name_can_say_the_gap(self):
        d = self._folder("Jagged Little Pill - Original Broadway Cast Recording")
        self.assertTrue(self._rescue(d))
        self.assertEqual((self.into, self.recorded), (13328, ["imported_via_manual"]))

    def test_an_owned_album_lacking_a_song_is_no_rival(self):
        self.tracks[37] = SONGS[:5]
        d = self._folder("Alanis Morissette - Broadway")
        self.assertTrue(self._rescue(d))
        self.assertEqual(self.into, 13328)

    def test_an_owned_best_of_is_no_rival(self):
        self.albums[0] = _album(37, "The Collection", 6, 6, ["Compilation"])
        d = self._folder("Alanis Morissette - Broadway")
        self.assertTrue(self._rescue(d))

    def test_a_box_that_holds_both_still_fills_the_gap(self):
        # 2001. Rosso relativo (Anniversary Edition): the Italian album, held
        # complete, and the Spanish one Lidarr misses, in one folder.
        spanish = ["Las cosas que no dices", "Perdona", "Alucinado", "El confin"]
        self.albums = [_album(1, "Rosso relativo", 6, 6),
                       _album(2, "Rojo Relativo", 0, 4)]
        self.tracks = {1: SONGS, 2: spanish}
        d = self._folder("2001. Rosso relativo (Anniversary Edition)",
                         SONGS + spanish)
        self.assertTrue(self._rescue(d))
        self.assertEqual(self.into, 2)


class WhatWentIn(_Case):

    def setUp(self):
        super().setUp()
        self.albums = [_album(5, "Episode II", 2, 8)]
        self.tracks = {5: SONGS + ["Crazy Benny", "Snakefood"]}

    def test_an_import_that_took_nothing_is_a_failure(self):
        d = self._folder("Safri Duo/Episode II (2001)")
        self.takes = 0
        self.assertTrue(self._rescue(d))         # judged: no other step takes it
        self.assertEqual((self.recorded, self.next), (["failed"], []))

    def test_a_command_still_running_is_not_judged(self):
        d = self._folder("Safri Duo/Episode II (2001)")
        self.takes, self.status = 0, "started"
        self.assertTrue(self._rescue(d))
        self.assertEqual(self.recorded, ["imported_via_manual"])

    def test_one_song_taken_is_an_import(self):
        d = self._folder("Safri Duo/Episode II (2001)")
        self.takes = 1
        self.assertTrue(self._rescue(d))
        self.assertEqual(self.recorded, ["imported_via_manual"])


class AnotherRecording(_Case):

    def setUp(self):
        super().setUp()
        self.albums = [_album(5, "You Don't Have to Say You Love Me", 0, 6)]
        self.tracks = {5: SONGS}

    def test_a_folder_under_live_recordings_is_not_the_studio_album(self):
        d = self._folder("DUSTY - Complete/02-Live Recordings/1966/02. BBC 12-4-66")
        self.assertFalse(self._rescue(d))
        self.assertIsNone(self.into)

    def test_a_live_album_takes_a_live_folder(self):
        self.albums[0]["title"] = "Live at the BBC"
        d = self._folder("DUSTY - Complete/02-Live Recordings/1966/02. BBC 12-4-66")
        self.assertTrue(self._rescue(d))

    def test_the_torrents_own_name_marks_nothing(self):
        d = self._folder("DUSTY - Studio, Live and Demos/1966 - The album")
        self.assertTrue(self._rescue(d))


if __name__ == "__main__":
    unittest.main()
