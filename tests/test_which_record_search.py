"""Which record a release is: the search asks it before it grabs.

From all grabs of 2026 (Lidarr's history, replayed 23 Dec): 1248 of the 12,219
grabs of a single album were named after an album that was complete or was not
the one searched for. The rule of 22 Dec (test_owned_album_named) stops most of
them; what still came through is here."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_release_memory import _Lidarr, _Qbt, _orch, _rel  # noqa: E402


class WhichRecord(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.li = _Lidarr()
        self.albums = []
        self.li.list_albums_for_artist = lambda aid: [
            {"id": i, "title": t, "releaseDate": f"{y}-01-01T00:00:00Z",
             "statistics": {"trackFileCount": n, "totalTrackCount": of}}
            for i, t, y, n, of in self.albums]
        self.o = _orch(tmp.name, self.li, _Qbt())

    def _both(self, artist, gap, title):
        """How many candidates each of the two searches makes of `title` for
        the first album of `self.albums` named `gap` that has a gap."""
        gid = next(i for i, t, _y, n, of in self.albums if t == gap and n < of)
        self.o._isearch_albums = None
        r = [_rel(title, "g1", artistName=artist)]
        one = self.o._rank_releases(r, artist, gap, [], album_rec={
            "id": gid, "title": gap, "artistId": 27})
        floor = self.o.cfg.interactive_search_min_title_ratio
        return (len([c for c in one if c["_title_ratio"] >= floor]),
                len(self.o._rank_artist_releases(
                    r, artist, [(gap, 14, gid)], [], artist_id=27)))

    # -- the artist's name does not speak for the gap

    def test_the_artists_name_in_the_gaps_title_says_nothing_for_it(self):
        for artist, gap, owned, title in (
                ("Candi Staton", "Candi / Music Speaks Louder Than Words",
                 "His Hands", "Candi Staton - His Hands (2006) [FLAC]"),
                ("Eric Whitacre", "The Music of Eric Whitacre", "Water Night",
                 "Eric Whitacre - Water Night (2012) [FLAC]"),
                ("Vanessa Williams", "Christmas With Vanessa Williams",
                 "The Real Thing", "Vanessa Williams - The Real Thing"),
                ("Chuck Berry", "CHUCK BERRY - Rock 'N' Roll Great", "Chuck",
                 "Chuck Berry - Chuck - 2017, FLAC")):
            with self.subTest(title):
                self.albums = [(1, owned, 2006, 11, 11), (2, gap, 1996, 0, 14)]
                self.assertEqual(self._both(artist, gap, title), (0, 0))

    def test_a_word_of_the_gap_beside_the_artists_name_does(self):
        self.albums = [(1, "Candi", 1974, 11, 11), (
            2, "Candi / Music Speaks Louder Than Words", 2005, 0, 14)]
        self.assertEqual(self._both(
            "Candi Staton", "Candi / Music Speaks Louder Than Words",
            "Candi Staton - Candi + Music Speaks Louder (1974/1977) [FLAC]"), (1, 1))

    # -- two records of one title: the year says which

    def test_the_year_of_the_complete_one(self):
        self.albums = [(29639, "Da Bomb", 1996, 12, 12), (29664, "Da Bomb", 2011, 0, 14)]
        for title in ("(Reggae) [CD] Inner Circle - Da Bomb - 1996, FLAC (tracks+.cue), lossless",
                      "Inner Circle - Da Bomb (1996) [FLAC]"):
            with self.subTest(title):
                self.assertEqual(self._both("Inner Circle", "Da Bomb", title), (0, 0))

    def test_the_year_of_the_gap_no_year_or_a_third_one(self):
        self.albums = [(29639, "Da Bomb", 1996, 12, 12), (29664, "Da Bomb", 2011, 0, 14)]
        for title in ("Inner Circle - Da Bomb (2011) [FLAC]", "Inner Circle - Da Bomb [FLAC]",
                      "Inner Circle - Da Bomb (1996/2011) [FLAC]",
                      "Inner Circle - Da Bomb (2003) [FLAC]"):
            with self.subTest(title):
                self.assertEqual(self._both("Inner Circle", "Da Bomb", title), (1, 1))

    def test_the_other_one_has_a_gap_too_or_the_gaps_year_is_unknown(self):
        title = "Inner Circle - Da Bomb (1996) [FLAC]"
        self.albums = [(29639, "Da Bomb", 1996, 11, 12), (29664, "Da Bomb", 2011, 0, 14)]
        self.assertEqual(self._both("Inner Circle", "Da Bomb", title), (1, 1))
        self.albums = [(29639, "Da Bomb", 1996, 12, 12), (29664, "Da Bomb", "0001", 0, 14)]
        self.o._isearch_albums = None
        self.assertEqual(self.o._says_the_other_year(27, 29664, title), "")

    def test_another_title_of_that_year_is_no_reason(self):
        self.albums = [(1, "Reggae Dancer", 1996, 12, 12), (2, "Da Bomb", 2011, 0, 14)]
        self.assertEqual(self._both("Inner Circle", "Da Bomb",
                                    "Inner Circle - Da Bomb (1996) [FLAC]"), (1, 1))

    # -- likeness needs a word of the album's own

    def test_the_artists_name_alone_is_no_likeness(self):
        self.albums = [(1, "Nat King Cole 40 Hits, Volume 1", 1996, 15, 20)]
        for title in ("Nat King Cole - Greatest Love Songs (1987) [FLAC]",
                      "Nat King Cole - The One And Only - (2003)-[FLAC]-[TFM]"):
            with self.subTest(title):
                self.assertEqual(self._both(
                    "Nat King Cole", "Nat King Cole 40 Hits, Volume 1", title), (0, 0))

    def test_an_edition_word_is_no_word_of_the_album(self):
        self.albums = [(1, "Yellow Submarine (Remastered 2009)", 1969, 0, 13)]
        for title, n in (("The Beatles - Hey Jude (2014 Remastered Stereo FLAC) 88", 0),
                         ("The Beatles - Past Masters, Vol. 1 & 2 (Remastered) [FLAC] 88", 0),
                         ("The Beatles - Yellow Submarine Songtrack (1999) [FLAC]", 1)):
            with self.subTest(title):
                self.assertEqual(self._both(
                    "The Beatles", "Yellow Submarine (Remastered 2009)", title)[1], n)
                self.assertLessEqual(self._both(
                    "The Beatles", "Yellow Submarine (Remastered 2009)", title)[0], n)

    def test_the_album_in_another_spelling_stays(self):
        for artist, gap, title in (
                ("Édith Piaf", "La Vie en rose", "Edith Piaf - Le Vie en Rose [Flac][TntVillage]"),
                ("Queen", "Hungarian Rhapsody: Live in Budapest",
                 "Queen   Queen Budapest (2026 Rock) [FLAC 24-96]"),
                ("Maroon 5", "It Won't Be Soon Before Long",
                 "Maroon 5 - It Wont Be Soon Before Longs (2007), ALAC"),
                ("Betty Boo", "Boomerang", "Betty Boo - Boomerangs (2022) FLAC")):
            with self.subTest(title):
                self.assertFalse(self.o._says_no_word_of(gap, artist, title))

    def test_a_discography_is_not_asked_for_the_name(self):
        for t in ("BLACK LAB - DISCOGRAPHY (1997-12) [CHANNEL NEO]",
                  "Black Lab - 10 CD-Set (2005) [FLAC]"):
            self.assertFalse(self.o._says_no_word_of("Your Body Above Me", "Black Lab", t), t)

    def test_a_title_of_signs_is_no_common_title(self):
        self.albums = [(1, "×", 2014, 12, 12), (2, "−", 2023, 0, 14)]
        self.assertEqual(self.o._says_the_other_year(
            27, 2, "Ed Sheeran - X (2014) (Deluxe Edition) [FLAC]"), "")

    def test_an_album_without_a_word_of_its_own_is_not_asked(self):
        for artist, gap in (("Ash", "1977"), ("ABBA", "ABBA"), ("David Guetta", "7")):
            self.assertFalse(self.o._says_no_word_of(gap, artist, f"{artist} - Other [FLAC]"))

    # -- video

    def test_a_video_rip_is_no_music(self):
        for t in ("Chuck Berry - AVO Session, Basel [13.11.2007, Rock'n'Roll, SATRip]",
                  "Chuck Berry - \"Don Kirshner's Rock Concert\" [1977, Rock, VHSRip]",
                  "Natalie Cole - Miss you like crazy [1989, Jazz - Blues, TV-Rip]"):
            self.assertTrue(self.o._release_is_non_audio(t), t)
        for t in ("Chuck Berry - Chuck (2017) [WEB-Rip] FLAC", "TV Trip - Sat Rip It Up [FLAC]",
                  "Pistol Annies - Hell On Heels (2011) (PBTHAL LP rip) [FLAC]"):
            self.assertFalse(self.o._release_is_non_audio(t), t)


if __name__ == "__main__":
    unittest.main()
