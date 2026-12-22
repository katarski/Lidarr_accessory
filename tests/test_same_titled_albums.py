"""Several albums of one title: the audit judges each folder as its own album.

Dec 2026: every `Weezer (YEAR)` was judged as the first 'Weezer' Lidarr lists.
`Inner Circle / Da Bomb (2011)` was judged as the complete 1996 'Da Bomb', so
its 13 files were "a second copy" while the 2011 album stood at 1 of 14 and was
searched for again and again."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402


def _album(i, title, year, have, total):
    return {"id": i, "title": title, "artistId": 5, "releaseDate": "%s-01-01" % year,
            "statistics": {"trackFileCount": have, "totalTrackCount": total}}


A1996 = _album(29639, "Da Bomb", 1996, 12, 12)
A2011 = _album(29664, "Da Bomb", 2011, 1, 14)


class SameTitledAlbums(unittest.TestCase):

    def setUp(self):
        for t in ("tmp", "state"):
            d = tempfile.TemporaryDirectory()
            self.addCleanup(d.cleanup)
            setattr(self, t, Path(d.name))
        self.root = self.tmp / "Music"
        self.albums = [A1996, A2011]
        self.files = []                 # what Lidarr has: (album id, folder)
        self.filed, self.rows, self.asked = [], [], []
        self.cands, self.by_place, self.sent = [], [], []

    def _folder(self, name, n):
        d = self.root / "Inner Circle" / name
        d.mkdir(parents=True)
        for i in range(n):
            (d / ("%02d.mp3" % (i + 1))).write_bytes(b"x")
        return d

    def _audit(self):
        o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(library_root_windows=self.root,
                                library_audit_report_file=self.state / "r.csv")

        def files(aid):
            self.asked.append(aid)
            return [{"albumId": i, "path": str(self.root / "Inner Circle" / f / n)}
                    for i, f, n in ((*x, "x.mp3")[:3] for x in self.files)]
        o.lidarr = SimpleNamespace(
            failure_generation=0,
            list_albums_for_artist=lambda aid: self.albums,
            list_trackfiles_for_artist=files,
            list_trackfiles_for_album=lambda i: [],
            get_album=lambda i: next(a for a in self.albums if a["id"] == i),
            refresh_artist=lambda aid: None,
            set_album_auto_switch=lambda i, v: None,
            manual_import_candidates=lambda p, **k: self.cands,
            manual_import_positional=lambda c, *a: self.by_place.append(c) or 1,
            windows_to_lidarr=str, lidarr_to_windows=str)
        o._audit_load_report = lambda p: (True, set())      # act mode
        o._build_lidarr_artist_index = lambda: {"inner circle": {"id": 5}}
        o._lidarr_lookup_artist = lambda name, idx: {"id": 5}
        o._library_album_dirs = lambda d: sorted(p for p in d.iterdir() if p.is_dir())
        o._audit_append_rows = lambda f, r: self.rows.extend(r)
        o._prefer_lossless_in_album = lambda *a: None
        o._align_release_to_disk = lambda *a, **k: None
        o._import_library_folder_by_tracknumber = (
            lambda rec, aid, audios, *a, **k: self.sent.extend(
                p.name for p in audios) or self.filed.append(
                (rec["id"], audios[0].parent.name)))
        o._positional_release = lambda i, cands, who: (
            (1, [{"id": 1}], 1) if cands else None)
        o._album_from_tags = lambda a: ""
        o.audit_library_vs_lidarr()

    def test_the_folder_lidarr_files_the_album_in_is_that_album(self):
        self._folder("Da Bomb (1996)", 12)
        self._folder("Da Bomb (2011)", 13)
        self.files = [(29639, "Da Bomb (1996)")] * 12 + [(29664, "Da Bomb (2011)")]
        self._audit()
        self.assertEqual(self.filed, [(29664, "Da Bomb (2011)")])
        self.assertEqual(len(self.rows), 1)
        self.assertIn("album under-registered: 13 file(s) on disk, Lidarr has 1 of 14",
                      str(self.rows[0]))
        self.assertEqual(self.asked, [5])          # once per artist and pass

    def test_a_folder_lidarr_knows_nothing_of_goes_by_its_year(self):
        self._folder("Da Bomb (2011)", 13)
        self._audit()
        self.assertEqual(self.filed, [(29664, "Da Bomb (2011)")])

    def test_another_albums_files_are_never_filed(self):
        # Both 'Dragon Age II' (12/12 and 2/4 here) lie in one folder.
        self.albums = [_album(1, "Da Bomb", 2011, 2, 2), _album(2, "Da Bomb", 2011, 3, 6)]
        d = self._folder("Da Bomb (2011)", 6)
        self.files = [(1, d.name, "01.mp3"), (1, d.name, "02.mp3"), (2, d.name, "03.mp3"),
                      (2, d.name, "04.mp3"), (2, d.name, "05.mp3")]
        self._audit()
        self.assertEqual(self.sent, ["03.mp3", "04.mp3", "05.mp3", "06.mp3"])

    def test_an_empty_album_does_not_take_its_instrumentals_files(self):
        # Circle of Dust / Machines of Our Disgrace (2016).
        self.albums = [_album(1, "Da Bomb (instrumentals)", 2017, 3, 3),
                       _album(2, "Da Bomb", 2016, 0, 3)]
        d = self._folder("Da Bomb (2016)", 3)
        self.files = [(1, d.name, "%02d.mp3" % i) for i in (1, 2, 3)]
        self.cands = [{"path": str(p)} for p in sorted(d.iterdir())]
        self._audit()
        self.assertEqual((self.by_place, self.sent), ([], []))
        self.assertIn("another album's", self.rows[0][7])
        self.files = []                             # nobody's: filed as before
        (self.state / "r.seen.json").unlink()
        self._audit()
        self.assertEqual(len(self.by_place), 1)

    def test_an_unread_file_list_still_leaves_the_year(self):
        self._folder("Da Bomb (2011)", 13)
        o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(library_root_windows=self.root)
        d = self.root / "Inner Circle" / "Da Bomb (2011)"
        self.assertEqual(o._album_of_folder([A1996, A2011], d, None), A2011)
        # Neither says: the first, as before.
        d = self.root / "Inner Circle" / "Da Bomb"
        self.assertEqual(o._album_of_folder([A1996, A2011], d, None), A1996)

    def test_an_album_outranks_another_ones_title_without_its_tag(self):
        o = Orchestrator.__new__(Orchestrator)
        acoustic = _album(2274, "Jagged Little Pill (acoustic)", 2005, 13, 13)
        album = _album(37, "Jagged Little Pill", 1995, 30, 30)
        idx = o._albums_by_title([acoustic, album])
        self.assertEqual(idx["jagged little pill"], [album])
        self.assertEqual(o._albums_by_title([acoustic])["jagged little pill"],
                         [acoustic])


if __name__ == "__main__":
    unittest.main()
