"""A release that names an album the library holds complete is not grabbed for
another one it only resembles.

Live, 20-22 Dec 2026: the gap was 'Jagged Little Pill (Original Broadway Cast
Recording)'. Releases of the album of 1995, complete at 30 of 30, are 0.48 to
0.66 like it, over the live floor of 0.45: 22 Dec 19:44 to 19:45 seven were
grabbed for it, and 28 of the 48 grabs of three days that did not name their gap
were of such an album. The harvest once filed three songs of one into the cast's album."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import orchestrator  # noqa: E402
from tests.test_release_memory import _Lidarr, _Qbt, _orch, _rel  # noqa: E402

A = "Alanis Morissette"
CAST = "Jagged Little Pill (Original Broadway Cast Recording)"
OWNED = (
    "Alanis Morissette - Jagged Little Pill [25th Anniversary Deluxe Edition] (2020)",
    "Alanis Morissette - Jagged Little Pill (1997) (2015 Remastered) [24-48 FLAC] 88",
    "[TR24][OF] Alanis Morissette - Jagged Little Pill (Remastered) - 1995/2015 (Rock)",
    "[DSD][SACD-R] Alanis Morissette - Jagged Little Pill (Mobile Fidelity Sound "
    "Lab, SACD, RM) - 1995 (2025) (Pop Rock)")


class OwnedAlbumNamed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.li = _Lidarr()
        self.albums = [(37, "Jagged Little Pill", 30, 30), (13328, CAST, 0, 23)]
        self.li.list_albums_for_artist = lambda aid: [
            {"id": i, "title": t, "statistics": {
                "trackFileCount": n, "totalTrackCount": of}}
            for i, t, n, of in self.albums]
        self.o = _orch(tmp.name, self.li, _Qbt())

    def _both(self, title, gap=CAST, gid=13328, artist=A):
        """How many candidates the two searches make of it."""
        self.o._isearch_albums = None
        r = [_rel(title, "g1", artistName=artist)]
        one = self.o._rank_releases(r, artist, gap, [], album_rec={
            "id": gid, "title": gap, "artistId": 27})
        floor = self.o.cfg.interactive_search_min_title_ratio
        return (len([c for c in one if c["_title_ratio"] >= floor]),
                len(self.o._rank_artist_releases(
                    r, artist, [(gap, 23, gid)], [], artist_id=27)))

    def test_a_release_of_the_complete_album_is_not_taken(self):
        for title in OWNED:
            with self.subTest(title):
                self.assertEqual(self._both(title), (0, 0))

    def test_it_is_as_long_as_that_album_has_a_gap_too(self):
        for n, of in ((29, 30), (0, 0)):
            self.albums[0] = (37, "Jagged Little Pill", n, of)
            self.assertEqual(self._both(OWNED[0]), (1, 1), (n, of))

    def test_a_release_of_the_gap_is(self):
        for title in ("Alanis Morissette - " + CAST + " 2019 FLAC",
                      "Alanis Morissette - Jagged Little Pill (Broadway Cast) - 2019, FLAC",
                      "Alanis Morissette - Jagged Little Pill Cast Recording [FLAC]"):
            with self.subTest(title):
                self.assertEqual(self._both(title), (1, 1))

    def test_what_both_editions_are_called_says_nothing_for_the_gap(self):
        self.albums = [(1, "Magical Mystery Tour", 11, 11),
                       (2, "Yellow Submarine (Remastered 2009)", 0, 13)]
        self.assertEqual(self._both(
            "The Beatles - Magical Mystery Tour (Remastered 2009) FLAC",
            "Yellow Submarine (Remastered 2009)", 2, "The Beatles"), (0, 0))

    def test_two_albums_of_one_title(self):
        self.albums = [(1, "Outland", 9, 9), (2, "Outland", 3, 18)]
        self.assertEqual(self._both("Gary Numan - Outland - 1991, FLAC",
                                    "Outland", 2, "Gary Numan"), (1, 1))

    def test_a_discography_is_judged_by_what_it_fills(self):
        got = self.o._rank_artist_releases(
            [_rel("Alanis Morissette - Discography (12 albums) - Jagged "
                  "Little Pill - 1995-2020 [FLAC]", "g2", artistName=A)],
            A, [(CAST, 23, 13328)], [], artist_id=27)
        self.assertEqual(len(got), 1)

    def test_every_title_of_the_artist_is_read_only_for_a_release_that_names_one(self):
        """0.5 s a release for an artist with 169 albums, if for each."""
        with mock.patch.object(orchestrator.titlematch, "more_specific_albums",
                               return_value=[]) as f:
            for title, n in ((OWNED[0], 1), ("Alanis Morissette - Jagged Pills", 0)):
                self.assertEqual(bool(self.o._names_owned_album(A, 27, title, CAST)), bool(n))
                self.assertEqual(f.call_count, n, title)
                f.reset_mock()

    def test_a_more_specific_complete_album_is_not_the_general_one(self):
        self.albums = [(1, "Dusty", 12, 12), (2, "Dusty in Memphis", 5, 11),
                       (3, "Ooooooweeee!!!", 0, 12)]
        self.assertEqual(self.o._names_owned_album(
            "Dusty Springfield", 27, "Dusty Springfield - Dusty - In Memphis", "Ooooooweeee!!!"), "")

    def test_a_lidarr_that_does_not_answer_drops_nothing(self):
        self.li.list_albums_for_artist = lambda aid: None
        self.assertEqual(self._both(OWNED[0]), (1, 1))


if __name__ == "__main__":
    unittest.main()
