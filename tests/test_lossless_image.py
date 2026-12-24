"""A lossless disc image (.cue) of an album the library has lossy is split and
held, not deleted as "already in Lidarr library". 'The Grand Circle' (APE +
.cue, fetched by the lossless search for ten MP3s) was, on 23 Dec 2026."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import by_sound  # noqa: E402
import orchestrator as O  # noqa: E402
from splitter import SplitResult  # noqa: E402

SHEET = '''PERFORMER "Ah Nee Mah"
TITLE "The Grand Circle"
FILE "Circle.ape" WAVE
  TRACK 01 AUDIO
    TITLE "The Red Tower"
    INDEX 01 00:00:00
  TRACK 02 AUDIO
    TITLE "Cliff Palace"
    INDEX 01 05:00:00
'''
MP3 = [(2, "MP3-320")] * 2
FLAC = [(2, "FLAC")] * 2


class LosslessImage(unittest.TestCase):

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name) / "Ah Nee Mah - The Grand Circle"
        self.dir.mkdir()
        self.cue = self.dir / "Circle.cue"
        self.cue.write_text(SHEET, encoding="utf-8")
        self.ape = self.dir / "Circle.ape"
        self.ape.write_bytes(b"x" * 1000)
        self.bad = []
        self.lossless = True
        for m in (mock.patch.object(O.handadded, "protected", lambda p: None),
                  mock.patch.object(O, "split_cue", self._split),
                  mock.patch.object(O, "tag_splits", lambda cue, splits: []),
                  mock.patch.object(O, "incomplete_splits", lambda *a, **k: self.bad),
                  mock.patch.object(by_sound, "media", lambda p: (
                      600.0, self.lossless, 16, 2, 800))):
            m.start()
            self.addCleanup(m.stop)

    def _split(self, cue, audio_path, staging_dir, **k):
        out = []
        for t in cue.tracks:
            p = Path(staging_dir) / ("%02d - %s.flac" % (t.number, t.title))
            p.write_bytes(b"f" * 10)
            out.append(SplitResult(track=t, output_path=p))
        return out

    def run_it(self, media, total=2):
        o = O.Orchestrator.__new__(O.Orchestrator)
        o._skip_seen = set()
        o.ollama = None
        o.cfg = O.OrchestratorConfig.__new__(O.OrchestratorConfig)
        o.cfg.wait_for_lidarr = False
        o.cfg.staging_mode = "in_place"
        o.cfg.pre_check_lidarr_library = True
        o.cfg.delete_originals_on_success = True
        o.cfg.delete_source_folder_on_success = True
        o.cfg.album_folder_template = "{album} ({year})"
        o.cfg.filename_template = "{track}"
        o.cfg.ffmpeg_binary, o.cfg.ffmpeg_extra_args = "ffmpeg", []
        o.cfg.flac_compression_level = 5
        self.imports, self.records, self.folders = [], [], []

        def scan(*a, **k):
            self.imports.append(a)
            raise AssertionError("imported over the library's files")
        o.lidarr = SimpleNamespace(
            album_trackfile_media=lambda aid: list(media),
            queue_find_for=scan, downloaded_albums_scan=scan)
        o._cue_ledger_verdict = lambda p: None
        o._wait_for_stability = lambda p: True
        o._looks_pre_split = lambda p: False
        o._find_companion_candidates = lambda p: [self.ape]
        o._pick_decodable_companion = lambda c, a: (self.ape, 600.0, [])
        o._heal_cue_file_reference = lambda c, a: None
        o._combined_disc_fully_owned = lambda a, b: None
        o._already_in_library = lambda cue: {"id": 6654, "statistics": {
            "trackFileCount": total, "totalTrackCount": total}}
        o._activity_start = o._activity_end = lambda *a, **k: None
        o._rename_to_plan = lambda splits, plans, cue: splits
        o._multidisc_cue_unit = lambda p: None
        o._delete_twin_cues = lambda *a, **k: None
        o._delete_source_folder = lambda *a, **k: self.folders.append(k.get("context"))
        o._record = lambda *a, **k: self.records.append(k.get("outcome"))
        o._process(self.cue)
        return sorted(str(p.relative_to(self.dir)) for p in self.dir.rglob("*")
                      if p.is_file())

    SPLIT = ["The Grand Circle/01 - The Red Tower.flac",
             "The Grand Circle/02 - Cliff Palace.flac"]

    def test_over_lossy_files_it_is_split_and_held(self):
        self.assertEqual(self.run_it(MP3), self.SPLIT)
        self.assertEqual((self.imports, self.folders), ([], []))

    def test_one_lossy_song_is_enough(self):
        self.assertEqual(self.run_it([FLAC[0], MP3[0]]), self.SPLIT)

    def test_over_lossless_files_it_goes_as_before(self):
        self.assertEqual(self.run_it(FLAC), [])
        self.assertEqual((self.folders, self.records),
                         (["already in Lidarr library"], ["already_in_lidarr"]))

    def test_a_lossy_image_goes_as_before(self):
        self.lossless = False
        self.assertEqual(self.run_it(MP3), [])

    def test_no_answer_from_lidarr_is_as_before(self):
        self.assertEqual(self.run_it([]), [])

    def test_a_sheet_with_more_songs_is_kept_as_before(self):
        self.assertEqual(self.run_it(MP3, total=1), ["Circle.ape", "Circle.cue"])

    def test_a_split_that_does_not_check_out_keeps_the_image(self):
        self.bad = ["02 - Cliff Palace.flac"]
        self.assertEqual(self.run_it(MP3), ["Circle.ape", "Circle.cue"])
        self.assertEqual((self.imports, self.records), ([], ["failed"]))


if __name__ == "__main__":
    unittest.main()
