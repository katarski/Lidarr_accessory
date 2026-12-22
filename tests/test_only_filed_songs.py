"""A torrent that can only bring songs the album has is not downloaded.

Counting Crows' 'This Desert Life' (11 of 12, without its 'Hidden Track') and
Candi Staton's 'Life Happens' (14 of 15) were taken three and four times in three
days, every time with the songs that were filed."""
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402

DESERT = ["Hanginaround", "Mrs. Potter's Lullaby", "Amy Hit the Atmosphere",
          "Four Days", "All My Friends", "High Life", "Colorblind",
          "I Wish I Was a Girl", "Speedway", "St. Robinson in His Cadillac Dream",
          "Kid Things"]


class OnlyFiledSongs(unittest.TestCase):

    def setUp(self):
        self.filed, self.missing = list(DESERT), ["Hidden Track"]
        self.media, self.dead = [(2, "FLAC")], False

    def _verify(self, songs, ext=".flac", names="Counting Crows - %02d - %s"):
        o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace()
        rows = ([{"title": t, "trackFileId": i} for i, t in enumerate(self.filed, 1)]
                + [{"title": t, "trackFileId": 0} for t in self.missing])

        def tracks(aid, rid=None):
            if self.dead and rid is None:
                o.lidarr.failure_generation += 1
                return []
            return rows
        o.lidarr = SimpleNamespace(
            failure_generation=0, list_tracks_for_album=tracks,
            list_tracks_for_release=tracks,
            get_album=lambda aid: {"releases": [{"id": 1}]},
            album_trackfile_media=lambda aid: self.media)
        o._await_torrent_files = lambda q, h, label: [
            {"name": "x/" + names % (i, t) + ext} for i, t in enumerate(songs, 1)
        ] + [{"name": "x/cover.jpg"}]
        verdict, _info = o._verify_torrent(object(), "h", 12, "x", album_id=7)
        return o, verdict

    def test_the_same_songs_again_are_not_taken(self):
        o, verdict = self._verify(DESERT)
        self.assertEqual(verdict, "unsure:every-song-filed-already(11)")
        self.assertFalse(o._blocklists(verdict))      # good again when files go
        self.assertEqual(self._verify(DESERT[:10])[1],
                         "unsure:every-song-filed-already(10)")

    def test_a_release_with_the_missing_song_is_taken(self):
        for name in ("Hidden Track", "Hidden Track (Baby, I'm a Big Star Now)",
                     "hiden track"):
            with self.subTest(name):
                self.assertEqual(self._verify(DESERT + [name])[1], "accept")

    def test_a_file_that_is_no_filed_song_may_be_the_missing_one(self):
        self.assertEqual(self._verify(DESERT + ["Big Star"])[1], "accept")
        self.assertEqual(self._verify(DESERT[:9] + ["10", "11"])[1], "accept")
        # two files of one song: one of them is another song by its name
        self.assertEqual(self._verify(DESERT + ["Kid Things"])[1], "accept")

    def test_a_missing_version_of_a_filed_song_is_not_overlooked(self):
        self.missing = ["Colorblind (live)"]
        self.assertEqual(self._verify(DESERT + ["Colorblind (live)"])[1], "accept")
        self.assertEqual(self._verify(DESERT + ["Colorblind"])[1], "accept")
        self.assertEqual(self._verify(DESERT, names="%02d. %s")[1],
                         "unsure:every-song-filed-already(11)")

    def test_a_number_in_a_files_name_is_not_a_song(self):
        self.filed = DESERT[:10] + ["1"]
        self.assertEqual(self._verify(DESERT[:10] + ["Big Star"])[1], "accept")

    def test_a_better_copy_is_taken(self):
        self.media = [(2, "FLAC")] * 10 + [(2, "MP3-320")]
        self.assertEqual(self._verify(DESERT)[1], "accept")
        self.assertEqual(self._verify(DESERT, ".mp3")[1],
                         "unsure:every-song-filed-already(11)")

    def test_an_album_with_no_files_or_none_missing_is_as_before(self):
        self.missing, self.filed = DESERT, []
        self.assertEqual(self._verify(DESERT)[1], "accept")
        self.missing, self.filed = [], DESERT
        self.assertEqual(self._verify(DESERT)[1], "accept")

    def test_what_lidarr_cannot_say_is_no_reason(self):
        self.dead = True
        self.assertEqual(self._verify(DESERT)[1], "accept")
        self.dead, self.media = False, []
        self.assertEqual(self._verify(DESERT)[1], "accept")

    def test_a_missing_song_without_a_name_is_no_reason(self):
        self.missing = ["?"]
        self.assertEqual(self._verify(DESERT)[1], "accept")


if __name__ == "__main__":
    unittest.main()
