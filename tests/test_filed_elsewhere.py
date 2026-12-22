"""A library folder matched by name to an album that is filed in another folder
is another record of that name: Lidarr is given the record its songs are.

22 Dec 2026: Hildegard Knef's 2005 box 'Ich bin den weiten Weg gegangen' (96
files) went from Lidarr. Its folder was matched to her album of the same name
of 1974, whose titles refused it, and the record step was never asked."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_audit_seen import _orch  # noqa: E402

ALBUM = {"id": 9, "title": "Album", "artistId": 5,
         "statistics": {"trackFileCount": 1, "totalTrackCount": 5}}


class FiledElsewhere(unittest.TestCase):

    def _audit(self, held_in, passes=1, first=None):
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as state:
            root = Path(tmp) / "Music"
            box = root / "Artist" / "Album (2005)"
            box.mkdir(parents=True)
            for n in ("01.flac", "02.flac", "03.flac"):
                (box / n).write_bytes(b"x")
            asked, rows = [], []
            for i in range(passes):
                o = _orch(root, state, [], rows)
                o._find_album_in_index = lambda *a, **k: ALBUM
                o._set_aside_wrong_songs = lambda *a: ""
                o.lidarr.list_trackfiles_for_artist = lambda aid: [
                    {"albumId": 9, "path": str(root / "Artist" / held_in / "01.flac")}]
                o._give_lidarr_the_record = lambda aid, art, audios, names: (
                    asked.append(len(audios)) or "record: no record fits")
                if first and i == 0:
                    o._filed_elsewhere = lambda *a: False
                o.audit_library_vs_lidarr()
            return asked, rows

    def test_a_folder_of_another_record_is_given_to_lidarr(self):
        asked, rows = self._audit("Album (1974)")
        self.assertEqual(asked, [3])
        self.assertIn("record: no record fits", rows[-1][-1])

    def test_the_albums_own_folder_is_not(self):
        self.assertEqual(self._audit("Album (2005)")[0], [])

    def test_it_is_asked_once(self):
        self.assertEqual(self._audit("Album (1974)", passes=3)[0], [3])

    def test_a_folder_judged_before_the_record_step_was_asked_is_judged_again(self):
        self.assertEqual(
            self._audit("Album (1974)", passes=3, first=True)[0], [3])


if __name__ == "__main__":
    unittest.main()
