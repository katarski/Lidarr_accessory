"""anyReleaseOk is never turned on for an album that holds files: Lidarr's
AlbumEditedService then unlinks every file of the album. The audit emptied
'Gladiator' (22 files) and Hildegard Knef's box (94) that way on 22 Dec 2026."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lidarr import LidarrClient  # noqa: E402


class AutoSwitch(unittest.TestCase):

    def _put(self, album, tracks=(), enabled=True):
        c = LidarrClient.__new__(LidarrClient)
        puts = []
        c.get_album = lambda i: dict(album)
        c.list_tracks_for_album = lambda i: list(tracks)
        c._put = lambda path, body: puts.append((path, body["anyReleaseOk"]))
        return c.set_album_auto_switch(7, enabled), puts

    def test_an_album_with_files_is_left_alone(self):
        self.assertEqual(self._put({"anyReleaseOk": False, "statistics": {
            "trackFileCount": 22}}), (False, []))

    def test_an_empty_album_is_switched(self):
        self.assertEqual(self._put({"anyReleaseOk": False, "statistics": {
            "trackFileCount": 0}}), (True, [("/api/v1/album/7", True)]))

    def test_without_a_count_the_tracks_say(self):
        self.assertEqual(self._put({"anyReleaseOk": False},
                                   [{"hasFile": True}]), (False, []))
        self.assertEqual(self._put({"anyReleaseOk": False},
                                   [{"hasFile": False}])[0], True)

    def test_turning_it_off_unlinks_nothing(self):
        self.assertEqual(self._put({"anyReleaseOk": True, "statistics": {
            "trackFileCount": 22}}, enabled=False),
            (True, [("/api/v1/album/7", False)]))


if __name__ == "__main__":
    unittest.main()
