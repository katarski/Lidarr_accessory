"""The library audit does not repeat a repair on a folder that has not
changed since it last acted on it (neither on disk nor in Lidarr).

Every pass re-ran the whole repair -- two RefreshArtist calls, an album PUT,
a /manualimport probe -- on every folder it could not fix."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402

ALBUM = {"id": 9, "title": "Album", "artistId": 5,
         "statistics": {"trackFileCount": 1, "totalTrackCount": 5}}


def _orch(root, state, touched, rows):
    o = Orchestrator.__new__(Orchestrator)
    o.cfg = SimpleNamespace(library_root_windows=root,
                            library_audit_report_file=Path(state) / "r.csv")
    o.lidarr = SimpleNamespace(
        failure_generation=0,
        list_albums_for_artist=lambda aid: [ALBUM],
        list_trackfiles_for_artist=lambda aid: [],
        get_album=lambda i: ALBUM,
        refresh_artist=lambda aid: touched.append("refresh"),
        set_album_auto_switch=lambda i, v: touched.append("put"),
        manual_import_candidates=lambda p, **k: touched.append("probe") or [],
        windows_to_lidarr=str)
    o._audit_load_report = lambda p: (True, set())      # act mode
    o._build_lidarr_artist_index = lambda: {"artist": {"id": 5}}
    o._lidarr_lookup_artist = lambda name, idx: {"id": 5}
    o._library_album_dirs = lambda d: [p for p in d.iterdir() if p.is_dir()]
    o._audit_append_rows = lambda f, r: rows.extend(r)
    o._prefer_lossless_in_album = lambda *a: None
    o._align_release_to_disk = lambda *a, **k: None
    o._import_library_folder_by_tracknumber = lambda *a, **k: None
    o._album_from_tags = lambda a: ""
    return o


class AuditRemembersWhatItDid(unittest.TestCase):

    def test_an_unchanged_folder_is_not_repaired_again(self):
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as state:
            root = Path(tmp) / "Music"
            album = root / "Artist" / "Album"
            album.mkdir(parents=True)
            for n in ("01.flac", "02.flac", "03.flac"):
                (album / n).write_bytes(b"x")
            touched, rows = [], []
            _orch(root, state, touched, rows).audit_library_vs_lidarr()
            self.assertIn("refresh", touched)
            n = len(touched)
            _orch(root, state, touched, rows).audit_library_vs_lidarr()  # restart
            self.assertEqual(len(touched), n)
            self.assertIn("not repeated", rows[-1][-1])
            (album / "04.flac").write_bytes(b"y")                      # changed
            os.utime(album / "04.flac", (2e9, 2e9))
            _orch(root, state, touched, rows).audit_library_vs_lidarr()
            self.assertGreater(len(touched), n)

    def test_an_album_with_files_is_never_filed_by_position(self):
        # The Postal Service / Give Up: disc 1 at the top, disc 2 below, the
        # release has as many tracks as there are files -- in another order.
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as state:
            album = Path(tmp) / "Music" / "Artist" / "Album"
            for n in ("a.flac", "b.flac", "CD 2/a.flac", "CD 2/b.flac", "CD 2/c.flac"):
                (album / n).parent.mkdir(parents=True, exist_ok=True)
                (album / n).write_bytes(b"x")
            touched, rows, by_title = [], [], []
            o = _orch(Path(tmp) / "Music", state, touched, rows)
            o._positional_release = lambda *a: (1, [{"id": i} for i in range(5)], 1)
            o.lidarr.manual_import_positional = (
                lambda *a: touched.append("position") or 5)
            o._import_library_folder_by_tracknumber = (
                lambda rec, aid, audios, **k: by_title.append(len(audios)) or 77)
            o.audit_library_vs_lidarr()
            self.assertNotIn("position", touched)
            self.assertEqual(by_title, [5])
            # An album without any file still is (Voces8 / Twenty).
            empty = dict(ALBUM, statistics={"trackFileCount": 0, "totalTrackCount": 5})
            o.lidarr.list_albums_for_artist = lambda aid: [empty]
            o.lidarr.get_album = lambda i: empty
            (Path(state) / "r.seen.json").unlink()
            o.audit_library_vs_lidarr()
            self.assertIn("position", touched)

    def test_rewritten_tags_are_no_change(self):
        # Don Davis / The Matrix Revolutions: the audit's refresh makes Lidarr
        # rewrite the tags, so every file is newer on the next pass.
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as state:
            root = Path(tmp) / "Music"
            album = root / "Artist" / "Album"
            album.mkdir(parents=True)
            files = [album / n for n in ("01.m4a", "02.m4a", "03.m4a")]
            for f in files:
                f.write_bytes(b"x")
            touched, rows = [], []
            _orch(root, state, touched, rows).audit_library_vs_lidarr()
            n = len(touched)
            self.assertGreater(n, 0)
            for f in files:
                os.utime(f, (2e9, 2e9))
            _orch(root, state, touched, rows).audit_library_vs_lidarr()
            self.assertEqual(len(touched), n)
            files[0].rename(album / "04.m4a")                  # other files
            _orch(root, state, touched, rows).audit_library_vs_lidarr()
            self.assertGreater(len(touched), n)

    def test_what_was_saved_by_time_still_counts(self):
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as state:
            root = Path(tmp) / "Music"
            album = root / "Artist" / "Album"
            album.mkdir(parents=True)
            files = [album / "01.flac", album / "02.flac"]
            for f in files:
                f.write_bytes(b"x")
            o = _orch(root, state, [], [])
            seen = Path(state) / "r.seen.json"
            seen.write_text(json.dumps({str(album): [
                o._folder_signature(files), 1, time.time(), "no-candidates"]}))
            touched = []
            _orch(root, state, touched, []).audit_library_vs_lidarr()
            os.utime(files[0], (2e9, 2e9))
            _orch(root, state, touched, []).audit_library_vs_lidarr()
            self.assertEqual(touched, [])

    def test_disc_folders_count_as_the_albums_files(self):
        # Safri Duo / Episode II: files at the top and in disc folders.
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as state:
            album = Path(tmp) / "Music" / "Artist" / "Album"
            for n in ("01.flac", "CD 1/02.flac", "CD 2/01.flac",
                      "CD 2/_superseded_by_lossless/01.mp3"):
                (album / n).parent.mkdir(parents=True, exist_ok=True)
                (album / n).write_bytes(b"x")
            touched, rows, filed = [], [], []
            o = _orch(Path(tmp) / "Music", state, touched, rows)
            o._import_library_folder_by_tracknumber = (
                lambda rec, aid, audios, **k: filed.extend(
                    str(p.relative_to(album)) for p in audios) or 77)
            o.audit_library_vs_lidarr()
            self.assertEqual(sorted(filed),
                             ["01.flac", "CD 1/02.flac", "CD 2/01.flac"])
            self.assertIn("3 file(s) on disk, Lidarr has 1 of 5", rows[-1][6])


if __name__ == "__main__":
    unittest.main()
