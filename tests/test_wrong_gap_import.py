"""A download is filed as the album it is, or not at all.

19-21 Dec 2026: `Alanis Morissette - Jagged Little Pill (2025 MFSL SACD DSF)`,
the 1995 album (30/30 in the library), was taken for the one gap with the same
song titles, the 2019 Broadway cast recording (18/23). Lidarr was sent the
1995 album's track ids under the cast recording's album id; what landed carries
the wrong songs, and where a name was taken Lidarr filed nothing, answered
"Manually imported 12 files", and reconcile sent the folder again -- 41 times.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402

SONGS = ["All I Really Want", "You Oughta Know", "Perfect", "Hand in My Pocket",
         "Right Through You", "Forgiven"]
CAST_ONLY = ["Overture", "Smiling", "So Unsexy", "Predator"]
OWNED, CAST = 37, 13328
STD, REL = 563, 56998


def _rows(titles, first, prefix):
    return [{"id": first + i, "title": t, "mediumNumber": 1,
             "trackNumber": str(i + 1), "foreignRecordingId": prefix + t}
            for i, t in enumerate(titles)]


class _Lidarr:
    def __init__(self, folder):
        self.folder = folder
        self.cast_tracks = _rows(CAST_ONLY + SONGS, 900, "cast ")
        self.std_tracks = _rows(SONGS, 100, "studio ")
        self.cands = []
        self.lands = 99            # how many sent files Lidarr really moves
        self.sent = []
        self.switches = []
        self.owned_have = len(SONGS)

    def windows_to_lidarr(self, p):
        return str(p)

    lidarr_to_windows = windows_to_lidarr

    def find_artist(self, name):
        return {"id": 9, "artistName": name}

    def list_albums_for_artist(self, aid):
        return [
            {"id": OWNED, "title": "Jagged Little Pill", "monitored": True,
             "statistics": {"totalTrackCount": 6, "trackFileCount": self.owned_have}},
            {"id": CAST, "monitored": True,
             "title": "Jagged Little Pill (Original Broadway Cast Recording)",
             "statistics": {"totalTrackCount": 10, "trackFileCount": 0}}]

    def get_album(self, i):
        a = next(dict(x) for x in self.list_albums_for_artist(9) if x["id"] == i)
        a["releases"] = [{"id": REL if i == CAST else STD, "monitored": True,
                          "trackCount": 10 if i == CAST else 6}]
        return a

    def list_tracks_for_album(self, i):
        return self.cast_tracks if i == CAST else self.std_tracks

    def list_tracks_for_release(self, i, rid):
        return self.list_tracks_for_album(i)

    def refresh_artist(self, aid):
        return None

    def set_album_monitored_release(self, i, rid, **kw):
        self.switches.append((i, rid))
        return True

    def manual_import_candidates(self, path, artist_id=None, force=False):
        return self.cands

    def manual_import_apply(self, items):
        self.sent.append(items)
        for it in items[:self.lands]:
            Path(it["path"]).unlink()
        return 77


class _Case(unittest.TestCase):

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name) / (
            "Alanis Morissette - Jagged Little Pill (2025 MFSL SACD DSF)")
        self.folder.mkdir()
        self.audios = []
        for i, t in enumerate(SONGS, 1):
            p = self.folder / ("%02d.%s.flac" % (i, t))
            p.write_bytes(b"x")
            self.audios.append(p)
        self.lid = _Lidarr(self.folder)
        self.o = o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(
            force_import_max_missing_percent=10, force_import_partial=True,
            force_import_partial_min_percent=50, force_import_max_extra_percent=25,
            manual_import_timeout_seconds=1, cleanup_lidarr_queue=False,
            delete_source_folder_on_success=False,
            delete_originals_on_success=False, content_identify=True,
            content_identify_min_coverage=60, content_identify_llm=False)
        o.lidarr = self.lid
        o.ollama = None
        o._wait_for_manual_import = lambda *a, **k: True     # "successful"
        o._lidarr_name_too_long = lambda *a: False
        o._find_album = lambda aid, title: next(
            (a for a in self.lid.list_albums_for_artist(aid)
             if a["title"] == title), None)
        o._trigger_artist_refresh = lambda *a, **k: None
        self.recorded = []
        o._record = lambda *a, **k: self.recorded.append(k.get("outcome"))
        o._source_track_titles = lambda audios, artist: [
            a.stem.split(".", 1)[1] for a in audios]

    def _cands(self, album_id, rows, titles=SONGS):
        by = {r["title"]: r for r in rows}
        self.lid.cands = [
            {"path": str(p), "album": {"id": album_id},
             "tracks": [by[t]] if t in by else []}
            for p, t in zip(self.audios, titles)]

    def _force(self, title="Jagged Little Pill (Original Broadway Cast Recording)"):
        return self.o._try_positional_force_import(
            None, self.folder, self.folder, "Alanis Morissette", title,
            self.audios, "test")


class ForceImportSendsOnlyItsOwnSongs(_Case):

    def test_songs_lidarr_matched_to_another_album_are_not_sent(self):
        self._cands(OWNED, self.lid.std_tracks)
        self.assertFalse(self._force())
        self.assertEqual(self.lid.sent, [])
        self.assertTrue(all(p.exists() for p in self.audios))

    def test_songs_on_the_target_release_are_sent(self):
        self._cands(CAST, self.lid.cast_tracks)
        self.assertTrue(self._force())
        self.assertEqual([t["id"] for it in self.lid.sent[0] for t in it["tracks"]],
                         [904, 905, 906, 907, 908, 909])

    def test_a_match_on_another_release_of_the_album_is_carried_over(self):
        other = [dict(r, id=r["id"] + 5000) for r in self.lid.cast_tracks]
        other[4]["foreignRecordingId"] = "another take"         # by title then
        self._cands(CAST, other)
        self.assertTrue(self._force())
        self.assertEqual([t["id"] for it in self.lid.sent[0] for t in it["tracks"]],
                         [904, 905, 906, 907, 908, 909])


class AFilledAlbumKeepsItsRelease(_Case):

    def _on_another_release(self, held):
        """The cast album monitors a 12-track release; the one the force
        import wants carries every recording it holds."""
        for t in self.lid.cast_tracks[:held]:
            t["hasFile"] = True
        get = self.lid.get_album
        self.lid.get_album = lambda i: dict(
            get(i), statistics={"trackFileCount": held}, releases=[
                {"id": 7, "monitored": True, "trackCount": 12},
                {"id": REL, "monitored": False, "trackCount": 10}])
        self._cands(CAST, self.lid.cast_tracks)
        return self._force(), self.lid.switches

    def test_a_force_import_does_not_switch_it(self):
        self.assertEqual(self._on_another_release(4), (False, []))

    def test_an_empty_one_is_switched(self):
        self.assertEqual(self._on_another_release(0), (True, [(CAST, REL)]))


class NothingLandedIsNotAnImport(_Case):

    def test_a_carried_over_match_never_replaces_a_filed_song(self):
        # Candi Staton / Life Happens: 14 of 15 filed, the download matched
        # to another release of the album, where every track is empty.
        other = [dict(t, id=t["id"] + 5000, hasFile=False)
                 for t in self.lid.cast_tracks]
        self._cands(CAST, other)
        for t in self.lid.cast_tracks:
            t["hasFile"] = True
        self.assertFalse(self._force())
        self.assertEqual(self.lid.sent, [])

    def test_partial_with_every_file_still_there_is_a_failure(self):
        # Lidarr: "destination already exists" for each, "Manually imported 6".
        self._cands(CAST, self.lid.cast_tracks)
        self.lid.lands = 0
        self.assertFalse(self._force())
        self.assertEqual(self.recorded, [])

    def test_partial_that_lands_some_is_an_import(self):
        self._cands(CAST, self.lid.cast_tracks)
        self.lid.lands = 2
        self.assertTrue(self._force())
        self.assertEqual(sum(p.exists() for p in self.audios), 4)

    def _superset(self, lands):
        self.lid.std_tracks = _rows(SONGS[:5], 100, "studio ")
        self.lid.get_album = lambda i: {
            "id": i, "title": "Jagged Little Pill", "statistics": {},
            "releases": [{"id": STD, "monitored": True, "trackCount": 5}]}
        self._cands(OWNED, self.lid.std_tracks)
        self.lid.lands = lands
        lib = self.folder.parent / "library"
        lib.mkdir()
        self.o._find_album_on_disk = lambda a, b: (lib, [])
        return self._force("Jagged Little Pill"), sorted(p.name for p in lib.iterdir())

    def test_superset_moves_no_unfiled_song_beside_the_album(self):
        self.assertEqual(self._superset(0), (False, []))
        self.assertTrue(all(p.exists() for p in self.audios))

    def test_superset_with_a_song_not_filed_keeps_the_source(self):
        self.assertEqual(self._superset(4), (True, []))
        self.assertEqual(sum(p.exists() for p in self.audios), 2)

    def test_superset_moves_its_extras(self):
        self.assertEqual(self._superset(5), (True, ["06.Forgiven.flac"]))


class AnOwnedAlbumIsARivalOfTheGap(_Case):

    def _identify(self, folder=None):
        return self.o._identify_album_by_content(
            folder or self.folder, self.audios, "Alanis Morissette", gap_only=True)

    def test_the_folder_of_an_album_held_complete_is_not_the_gap(self):
        self.assertIsNone(self._identify())

    def test_the_gap_is_found_when_the_folder_names_it(self):
        f = self.folder.parent / (
            "Jagged Little Pill (Original Broadway Cast Recording) 2019")
        self.assertEqual(self._identify(f),
                         "Jagged Little Pill (Original Broadway Cast Recording)")

    def test_the_gap_is_found_when_the_owned_album_lacks_its_songs(self):
        self.lid.std_tracks = _rows(SONGS[:2] + ["X one", "Y two", "Z six"], 100, "s")
        self.assertEqual(self._identify(),
                         "Jagged Little Pill (Original Broadway Cast Recording)")


if __name__ == "__main__":
    unittest.main()
