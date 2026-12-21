"""The artist-scope search must find the ALBUM's name in a release title, not
a word of the tracker's genre tag in front of it.

Live, 19-21 Dec 2026: Lowell Fulson's one gap was 'San Francisco Blues'
(0 of 12). '(Blues) [CD] Lowell Fulson - Reconsider Baby - 1992' passed the
album-name guard -- {san, francisco, blues} met 'blues' from the '(Blues)'
tag -- with a title ratio of 0.50 over the live floor 0.45, and was grabbed
four times for an album it is not (Lidarr itself attached it to 'My Baby',
already 11 of 11)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_release_memory import FULSON, _Lidarr, _Qbt, _orch, _rel  # noqa: E402

MISSING = [("San Francisco Blues", 12, 45299)]


class GenreTagIsNotTheAlbumName(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.o = _orch(self.tmp.name, _Lidarr(), _Qbt())

    def rank(self, title, guid):
        return self.o._rank_artist_releases(
            [_rel(title, guid, artistName="Lowell Fulson")],
            "Lowell Fulson", MISSING, [], artist_id=745)

    def test_a_genre_tag_word_does_not_name_the_missing_album(self):
        self.assertEqual(self.rank(FULSON, "g1"), [])

    def test_the_album_really_named_behind_a_genre_tag_still_matches(self):
        got = self.rank("(Blues) [CD] Lowell Fulson - San Francisco Blues - "
                        "1969, FLAC (image+.cue), lossless", "g2")
        self.assertEqual(len(got), 1)

    def test_the_album_named_without_a_tag_still_matches(self):
        got = self.rank("Lowell Fulson - San Francisco Blues (1969) [FLAC]",
                        "g3")
        self.assertEqual(len(got), 1)

    def test_an_album_whose_whole_name_is_the_leading_bracket_matches(self):
        for album, title in (
                ("(Untitled)", "(Untitled) - Lowell Fulson [FLAC]"),
                ("[The Blue Album]",
                 "[The Blue Album] Lowell Fulson - 1994, FLAC")):
            with self.subTest(album=album):
                got = self.o._rank_artist_releases(
                    [_rel(title, "g4", artistName="Lowell Fulson")],
                    "Lowell Fulson", [(album, 12, 45300)], [], artist_id=745)
                self.assertEqual(len(got), 1)

    def test_a_genre_tag_does_not_name_an_unbracketed_genre_album(self):
        got = self.o._rank_artist_releases(
            [_rel(FULSON, "g5", artistName="Lowell Fulson")],
            "Lowell Fulson", [("Blues", 12, 45301)], [], artist_id=745)
        self.assertEqual(got, [])


if __name__ == "__main__":
    unittest.main()
