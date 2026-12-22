"""A lossy song goes aside for a lossless one of the same name only when that one
is the song: Enrique Iglesias's 'Oyeme' lasts 260 s, and the FLAC of 136 s had
taken the place of the MP3 of 261 s."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402


class PreferLosslessLength(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "Artist" / "Album (1999)"
        self.dir.mkdir(parents=True)
        self.lossy, self.flac = self.dir / "04 - Oyeme.mp3", self.dir / "04 - Oyeme.flac"
        for p in (self.lossy, self.flac):
            p.write_bytes(b"x")
        self.filed = self.lossy

    def _run(self, lossy, flac, song, dead=False):
        secs = {self.lossy.name: lossy, self.flac.name: flac}
        o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(prefer_lossless_over_lossy=True)
        o._audio_duration_seconds = lambda p: secs.get(p.name)
        self.asked = []

        def files(aid):
            self.asked.append(aid)
            if dead:
                raise OSError("no answer")
            return [{"id": 9, "path": str(self.filed)}, {"id": 8, "path": "/x"}]

        def link(files):
            self.assertEqual([(f["path"], f["trackIds"]) for f in files],
                             [(str(self.flac), [3])])
            self.filed = self.flac
            return 5
        quality = {"quality": {"id": 6}}
        o.lidarr = SimpleNamespace(
            list_trackfiles_for_artist=lambda a: [
                {"id": 9, "path": str(self.filed), "albumId": 7}],
            unmapped_files=lambda: {str(p): quality for p in (self.lossy, self.flac)
                                    if p != self.filed},
            get_album=lambda a: {"id": 7, "artist": {"path": str(self.dir.parent)},
                                 "releases": [{"id": 1, "monitored": True}]},
            files_on_other_releases=lambda a: {}, import_open=lambda *a: False,
            manual_import_apply_files=link, wait_for_command=lambda *a, **k: None,
            windows_to_lidarr=str, lidarr_to_windows=str,
            rescan_folder=lambda p: 1, list_trackfiles_for_album=files,
            list_tracks_for_album=lambda aid: [
                {"id": 1, "trackFileId": 8, "duration": 136000},
                {"id": 2, "trackFileId": 0, "duration": 136000},
                {"id": 3, "trackFileId": 9, "duration": song * 1000}])
        moved = o._prefer_lossless_in_album({"id": 7}, 1, [self.lossy, self.flac])
        self.assertTrue(self.flac.exists())
        self.assertEqual(self.lossy.exists(), not moved)
        return moved

    def test_a_lossless_file_of_another_version_supersedes_nothing(self):
        self.assertEqual(self._run(261, 136, 260), 0)

    def test_nor_when_it_has_the_songs_place_already(self):
        self.filed = self.flac
        self.assertEqual(self._run(261, 136, 260), 0)

    def test_nor_when_neither_is_as_long_as_the_song(self):
        self.assertEqual(self._run(179, 192, 208), 0)

    def test_the_lossless_song_supersedes_a_wrong_lossy_one(self):
        self.assertEqual(self._run(223, 304, 303), 1)

    def test_two_files_of_one_length_need_no_question(self):
        self.assertEqual(self._run(261, 257, 300), 1)
        self.assertEqual(self.asked, [7])       # only how the link went

    def test_an_unreadable_lossy_file_goes_for_the_song_only(self):
        self.assertEqual(self._run(None, 136, 260), 0)
        self.assertEqual(self._run(None, 258, 260), 1)

    def test_the_songs_length_unknown_both_stay(self):
        self.assertEqual(self._run(261, 136, 0), 0)
        self.assertEqual(self._run(261, 136, 260, dead=True), 0)
        self.filed = self.dir / "other.mp3"
        self.assertEqual(self._run(261, 136, 260), 0)


if __name__ == "__main__":
    unittest.main()
