"""The harvest does not file a song under the wanted name when it is the
recording the library has on another album.

20 and 22 Dec 2026: 'Ironic', 'Forgiven' and 'You Learn' of Alanis Morissette's
1995 album were filed as the 2019 cast recording's. Title and artist are the
same, the lengths 4 to 8 s off; AcoustID had named the 1995 recordings."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import song_harvest as SH  # noqa: E402

FLAC = {"quality": {"id": 6, "name": "FLAC"}}


class _AcoustId:
    """Names the recordings of a file by its name."""
    enabled = True

    def __init__(self, recs):
        self.recs = recs

    def identify_file(self, path):
        t = os.path.basename(path).split(".")[0]
        if t not in self.recs:
            return None
        return {"score": 1.0, "title": t, "artist": "Alanis Morissette",
                "recording_id": self.recs[t][0], "recording_ids": self.recs[t],
                "artist_ids": ["am"]}


class _Lidarr:
    """The 1995 album (1) is complete, the cast recording (2) empty."""

    def __init__(self):
        self.failure_generation = 0
        self.fail = 0             # this many reads of album 1 fail
        self.asked = []
        self.sent = []
        self.pill = [self._track(11, "Ironic", 230, "ironic-95", True),
                     self._track(12, "Uninvited", 276, "uninvited-98", False)]
        self.cast = [self._track(21, "Ironic", 234, "ironic-cast", False),
                     self._track(22, "Smiling", 253, "smiling-cast", False)]

    @staticmethod
    def _track(tid, title, secs, rec, has):
        return {"id": tid, "title": title, "duration": secs * 1000,
                "foreignRecordingId": rec, "hasFile": has, "monitored": True}

    def list_artists(self):
        return [{"id": 9, "artistName": "Alanis Morissette"}]

    def list_albums_for_artist(self, aid):
        self.asked.append(aid)
        art = {"id": 9, "artistName": "Alanis Morissette", "foreignArtistId": "am"}
        return [
            {"id": 1, "title": "Jagged Little Pill", "monitored": False, "artist": art,
             "statistics": {"trackFileCount": 1, "totalTrackCount": 2}},
            {"id": 2, "title": "Cast", "monitored": True, "artist": art,
             "statistics": {"trackFileCount": 0, "totalTrackCount": 2},
             "releases": [{"id": 5, "monitored": True}]}]

    def list_tracks_for_album(self, i):
        if i == 1 and self.fail:
            self.fail -= 1
            self.failure_generation += 1
            return []
        return {1: self.pill, 2: self.cast}[i]

    def manual_import_candidates(self, folder, **k):
        return [{"path": os.path.join(folder, n), "quality": FLAC}
                for n in os.listdir(folder)]

    def manual_import_apply_files(self, files, import_mode="move"):
        self.sent += [(os.path.basename(f["path"]), f["albumId"], f["trackIds"])
                      for f in files]
        return 77


class OtherRecording(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = os.path.join(tmp.name, "Alanis Morissette - Jagged Little Pill")
        os.makedirs(self.src)
        self.led = SH.HarvestLedger(os.path.join(tmp.name, "led.json"))
        self.lid = _Lidarr()
        self.secs = {"Ironic": 228.7}
        self.recs = {"Ironic": ["ironic-live", "ironic-95"]}
        patch = mock.patch.object(SH, "read_tags", self._tags)
        patch.start()
        self.addCleanup(patch.stop)

    def _tags(self, path):
        t = os.path.basename(path).split(".")[0]
        return SH.SourceFile(path=path, title=t, artist="Alanis Morissette",
                             duration_ms=int(self.secs[t] * 1000))

    def _pass(self):
        for t in self.secs:
            Path(self.src, t + ".flac").write_bytes(b"x")
        self.lid.sent = []
        return SH.harvest_pass(self.lid, [self.src], ledger=self.led,
                               dry_run=False, acoustid=_AcoustId(self.recs))

    IRONIC = [("Ironic.flac", 2, [21])]

    def test_the_1995_song_is_not_the_cast_s(self):
        with self.assertLogs(SH.logger, "WARNING") as log:
            st = self._pass()
        self.assertEqual(self.lid.sent, [])
        self.assertEqual(st["acoustid_rejected"], 1)
        self.assertIn("the recording on 'Jagged Little Pill', which has it; the "
                      "wanted one is 4.0s longer or shorter", log.output[0])

    def test_nor_is_the_1995_song_from_the_cd(self):
        self.secs["Ironic"] = 229.9           # 4.1 s off the cast's
        self._pass()
        self.assertEqual(self.lid.sent, [])

    def test_judged_once_and_the_folder_stays_as_it_is(self):
        self._pass()
        self.assertEqual(os.listdir(self.src), ["Ironic.flac"])
        self.assertEqual(self.led.pending, {})
        self.assertEqual(self._pass()["skipped_unchanged"], 1)

    def test_the_other_songs_of_the_folder_are_filed(self):
        self.secs["Smiling"] = 260.0
        self.recs["Smiling"] = ["smiling-studio"]
        self._pass()
        self.assertEqual(self.lid.sent, [("Smiling.flac", 2, [22])])

    def test_the_wanted_recording_is_filed_whatever_its_length(self):
        self.recs["Ironic"].append("ironic-cast")
        self._pass()
        self.assertEqual(self.lid.sent, self.IRONIC)

    def test_one_performance_under_two_entries_is_filed(self):
        # remasters and compilations: 'Casi amor' 305.6 and 305.0 s on
        # MusicBrainz, the file 309.7; 'Hey Porter' 138.7 and 139, 134.2
        for theirs, file in ((233.4, 238.1), (234.3, 229.5), (231.1, 230.0)):
            with self.subTest(theirs=theirs):
                self.setUp()
                self.lid.pill[0]["duration"] = int(theirs * 1000)
                self.secs["Ironic"] = file
                self._pass()
                self.assertEqual(self.lid.sent, self.IRONIC)

    def test_a_file_nearer_to_the_wanted_one_is_filed(self):
        self.secs["Ironic"] = 233.0
        self._pass()
        self.assertEqual(self.lid.sent, self.IRONIC)

    def test_one_of_several_recordings_we_have_may_be_the_wanted_s(self):
        self.lid.pill.append(self.lid._track(14, "Ironic", 233, "ironic-live", True))
        self._pass()
        self.assertEqual(self.lid.sent, self.IRONIC)

    def test_the_lengths_of_the_library_may_be_unknown(self):
        self.lid.pill[0]["duration"] = 0
        self._pass()
        self.assertEqual(self.lid.sent, self.IRONIC)

    def test_a_recording_the_library_has_not_is_left_to_the_title(self):
        for change in (lambda: self.recs.update(Ironic=["ironic-live"]),
                       lambda: self.lid.pill[0].update(hasFile=False)):
            with self.subTest(change=change):
                self.setUp()
                change()
                self._pass()
                self.assertEqual(self.lid.sent, self.IRONIC)

    def test_a_fingerprint_nobody_knows_is_filed_as_before(self):
        self.recs.clear()
        self._pass()
        self.assertEqual(self.lid.sent, self.IRONIC)

    def test_a_song_without_a_recording_id_is_filed_as_before(self):
        self.lid.cast[0]["foreignRecordingId"] = None
        self._pass()
        self.assertEqual(self.lid.sent, self.IRONIC)

    def test_the_library_is_asked_once_a_pass(self):
        self.lid.cast.append(self.lid._track(23, "You Learn", 234, "learn-cast", False))
        self.lid.pill.append(self.lid._track(13, "You Learn", 240, "learn-95", True))
        self.secs["You Learn"] = 239.2
        self.recs["You Learn"] = ["learn-95"]
        self._pass()
        self.assertEqual(self.lid.sent, [])
        self.assertEqual(self.lid.asked, [9, 9])

    def test_no_answer_files_nothing_and_is_asked_again(self):
        self.secs["Smiling"] = 253.0
        self.lid.fail = 1
        self._pass()
        self.assertEqual(self.lid.sent, [("Smiling.flac", 2, [22])])
        self.assertFalse(self.led.judged(self.src, SH.folder_signature(self.src)))
        st = self._pass()
        self.assertEqual((st["skipped_unchanged"], st["acoustid_rejected"]), (0, 1))
        self.assertTrue(self.led.judged(self.src, SH.folder_signature(self.src)))

    def test_after_no_answer_the_next_folder_asks_for_itself(self):
        other = os.path.join(os.path.dirname(self.src), "Another download")
        os.makedirs(other)
        Path(self.src, "Ironic.flac").write_bytes(b"x")
        Path(other, "Smiling.flac").write_bytes(b"x")
        self.secs["Smiling"], self.recs["Smiling"] = 260.0, ["smiling-studio"]
        self.lid.fail = 1
        st = SH.harvest_pass(self.lid, [self.src, other], ledger=self.led,
                             dry_run=False, acoustid=_AcoustId(self.recs))
        self.assertEqual((st["acoustid_rejected"], self.lid.sent),
                         (1, [("Smiling.flac", 2, [22])]))
        self.assertFalse(self.led.judged(self.src, SH.folder_signature(self.src)))
        self.assertTrue(self.led.judged(other, SH.folder_signature(other)))

    def test_a_caller_that_does_not_say_what_the_library_has(self):
        want = SH.WantedTrack("Ironic", 21, 2, "Cast", 9, "Alanis Morissette", 5,
                              duration_ms=234000, recording_id="ironic-cast")
        m = SH.Match(self._tags("/x/Ironic.flac"), want, 5300, "exact")
        self.assertEqual(SH.acoustid_verify([m], _AcoustId(self.recs)), ([m], []))

    def test_a_wanted_song_of_unknown_length_is_not_compared(self):
        self.lid.cast[0]["duration"] = 0
        want = SH.WantedTrack("Ironic", 21, 2, "Cast", 9, "Alanis Morissette", 5,
                              recording_id="ironic-cast")
        m = SH.Match(self._tags("/x/Ironic.flac"), want, 0, "duration-unknown")
        self.assertEqual(SH.acoustid_verify(
            [m], _AcoustId(self.recs), held=lambda i: self.fail("asked")),
            ([m], []))


if __name__ == "__main__":
    unittest.main()
