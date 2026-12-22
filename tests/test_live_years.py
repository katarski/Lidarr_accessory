"""One live record named by the years it was made in is not a discography.

Live, 22 Dec 2026: 'Prince - Live 1991-1993 (2023) FLAC' (one record, 14 songs)
was "grabbing discography ... (fills~1)" for the missing 'MPLSoUND'. The year
range made it one; the rule for live records knew "live at / in / from / on" and
"(live)" only, and so did the auto-deselect, which kept it as "not in library".
The owner, 8 Nov: "I dont want live!"."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import qbt_deselect  # noqa: E402
from tests.test_release_memory import _Lidarr, _Qbt, _orch, _rel  # noqa: E402

LIVE = "Prince - Live 1991-1993 (2023) FLAC [PMEDIA]"


class ALiveRecordOfSeveralYears(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.o = _orch(self.tmp.name, _Lidarr(), _Qbt())

    def rank(self, title, missing=("MPLSoUND", 9, 1), artist="Prince"):
        return self.o._rank_artist_releases(
            [_rel(title, "g", artistName=artist)], artist, [missing], [],
            artist_id=326)

    def test_it_is_not_grabbed_for_a_missing_album(self):
        self.assertEqual(self.rank(LIVE), [])
        self.assertEqual(self.rank("Prince - Live 1986 [FLAC]", ("1986", 9, 1)), [])

    def test_what_is_no_live_record_still_is(self):
        for title, artist in (
                ("Prince - 1978-1993 [FLAC]", "Prince"),
                ("Prince - Studio & Live 1978-1993 [FLAC]", "Prince"),
                ("Live - 1991-2006 [FLAC]", "Live"),            # the band
                ("Prince - MPLSoUND (Alive 2009) [FLAC]", "Prince")):
            with self.subTest(title):
                self.assertEqual(len(self.rank(title, artist=artist)), 1)

    def test_the_deselect_drops_it_inside_a_discography(self):
        u = qbt_deselect._album_looks_unofficial
        for album in ("Live 1991-1993", "Live 1991-1993 FLAC", "1994 - Live 1969"):
            self.assertTrue(u(album), album)
        for album in ("Live Through This", "Live and Let Die", "Alive 1997", "1999"):
            self.assertFalse(u(album), album)


if __name__ == "__main__":
    unittest.main()
