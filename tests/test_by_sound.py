"""A download is what it sounds like, not what it is called.

23 Dec 2026: the 2025 SACD and the 25th Anniversary edition of 'Jagged Little
Pill' (700 MB), both taken for the 2019 cast recording, stayed for good: "'Jagged
Little Pill' matches 3 albums by that name -- 1 still incomplete, so NOT treating
it as owned". Every file of them is a recording the library plays, or a live one."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import by_sound as B  # noqa: E402
import handadded  # noqa: E402
import song_harvest as SH  # noqa: E402
from tests.test_held_auto_discard import _Held  # noqa: E402

FLAC, MP3 = (True, 16, 2, 900), (False, 16, 2, 320)


def sound(n):
    """A fingerprint of its own for every n."""
    x, out = 1000003 * (n + 7), []
    for _ in range(400):
        x = (x * 1103515245 + 12345) % (1 << 32)
        out.append(x ^ (x >> 7))
    return out


class Judge(unittest.TestCase):
    """`self.world`: path -> (fingerprint no., seconds, media, AcoustID answer)."""

    def setUp(self):
        self.world, self.songs = {}, []

    def lib(self, title, n, secs, rec="", album="Jagged Little Pill", q=FLAC, says=None):
        p = "/music/%s/%s-%d" % (album, title, len(self.songs))
        self.world[p] = (n, secs, q, None)
        self.songs.append(B.Song(title, rec, album, p, says or secs))

    def dl(self, title, n, secs, recs=("r",), q=MP3, says=None):
        p = "/downloads/x/%d - %s" % (len(self.world), title)
        self.world[p] = (n, secs, q, {"title": says or title, "recording_ids": list(recs)}
                         if recs else None)
        return SH.SourceFile(p, title=title, duration_ms=int(secs * 1000))

    def kinds(self, *files, wanted=(), takes=()):
        self.heard = B.judge(
            files, self.songs, set(wanted), set(takes),
            lambda p: self.world[p][3], lambda p: sound(self.world[p][0]),
            lambda p: (self.world[p][1],) + self.world[p][2])
        return [h.kind for h in self.heard]

    def test_the_same_recording_whatever_the_file_is_called(self):
        self.lib("Ironic", 1, 230)
        self.assertEqual(self.kinds(self.dl("Track 10", 1, 231, recs=())), ["copy"])
        self.assertTrue(B.spare(self.heard))
        self.assertIn("1 of 1 song(s) sound like the library's own ('Jagged Little Pill' 1)",
                      B.said(self.heard))

    def test_the_same_title_and_length_but_another_recording(self):
        self.lib("Ironic", 1, 230)
        self.assertEqual(self.kinds(self.dl("Ironic", 2, 230)), ["other"])
        self.assertFalse(B.spare(self.heard))

    def test_the_first_two_minutes_alike_but_longer(self):
        """An extended version: the fingerprint hears two minutes only."""
        self.lib("Sunny Holiday", 1, 200)
        self.assertEqual(self.kinds(self.dl("Sunny Holiday [Extended Mix]", 1, 295)), ["version"])

    def test_a_song_lidarr_misses_keeps_it(self):
        self.lib("Ironic", 1, 230)
        a, b = self.dl("Ironic", 1, 230), self.dl("Predator", 3, 200, recs=("gap",))
        self.assertEqual(self.kinds(a, b, wanted={"gap"}), ["copy", "gap"])
        self.assertFalse(B.spare(self.heard))
        c = self.dl("Smiling", 4, 200, recs=())
        self.assertEqual(self.kinds(a, c, takes={c.path}), ["copy", "gap"])
        self.assertFalse(B.spare(self.heard))
        # ... also when the library plays that recording on another album
        self.assertEqual(self.kinds(self.dl("Ironic", 1, 230, recs=("gap",)),
                                    wanted={"gap"}), ["gap"])

    def test_a_better_file_keeps_it(self):
        for theirs, mine, kind in (
                (MP3, FLAC, "better"), (FLAC, MP3, "copy"), (FLAC, FLAC, "copy"),
                (FLAC, (True, 24, 2, 2900), "better"), ((True, 24, 2, 2900), FLAC, "copy"),
                ((False, 16, 2, 192), MP3, "better"), (MP3, (False, 16, 2, 321), "copy"),
                (FLAC, (False, 16, 6, 448), "better"), ((True, 24, 6, 9000), FLAC, "copy")):
            with self.subTest(theirs=theirs, mine=mine):
                self.setUp()
                self.lib("Ironic", 1, 230, q=theirs)
                self.assertEqual(self.kinds(self.dl("Ironic", 1, 230, q=mine)), [kind])
                self.assertEqual(B.spare(self.heard), kind == "copy")

    def test_live_takes_and_remixes_beside_copies_do_not_keep_it(self):
        self.lib("Ironic", 1, 230)
        got = self.kinds(
            self.dl("Ironic", 1, 230),
            self.dl("Ironic (Live at London's O2 Shepherd's Bush Empire, 2020)", 5, 250),
            self.dl("Hey Mambo", 6, 300, says="Hey Mambo (12\" remix)"))
        self.assertEqual(got, ["copy", "version", "version"])
        self.assertTrue(B.spare(self.heard))
        self.assertIn("2 live, remix or edit", B.said(self.heard))

    def test_only_live_takes_are_no_copy_of_anything(self):
        self.assertEqual(self.kinds(self.dl("Lowdown (Live 1976)", 5, 250)), ["version"])
        self.assertFalse(B.spare(self.heard))

    def test_a_song_the_library_has_not_keeps_it(self):
        self.lib("Miami", 1, 200, album="Big Willie Style")
        self.assertEqual(self.kinds(
            self.dl("Miami", 1, 200), self.dl("Summertime (Bonus)", 9, 237)), ["copy", "other"])
        self.assertFalse(B.spare(self.heard))

    def test_an_unknown_one_keeps_it(self):
        self.lib("Ironic", 1, 230)
        a = self.dl("Ironic", 1, 230)
        b = self.dl("Ironic (live)", 9, 237, recs=())        # AcoustID does not know it
        self.assertEqual(self.kinds(a, b), ["copy", "unknown"])
        self.assertFalse(B.spare(self.heard))
        self.world[b.path] = (9, 237, MP3, {"title": "", "recording_ids": ["r"]})
        self.assertEqual(self.kinds(a, b), ["copy", "unknown"])

    def test_a_file_that_cannot_be_read_keeps_it(self):
        self.lib("Ironic", 1, 230)
        a = self.dl("Ironic", 1, 230)
        for fp, m in ((lambda p: None, B.media), (lambda p: sound(1), lambda p: None)):
            got = B.judge([a], self.songs, set(), set(), lambda p: None, fp, m)
            self.assertEqual([h.kind for h in got], ["unknown"])

    def test_nothing_is_not_spare(self):
        self.assertFalse(B.spare([]))

    def test_the_library_file_s_own_length_counts_not_the_songs(self):
        """Lidarr's length of a song can be of another edition."""
        self.lib("You Oughta Know / Your House", 1, 491, says=250)
        self.assertEqual(self.kinds(self.dl("You Oughta Know", 1, 250)), ["other"])

    def test_real_files_are_measured(self):
        self.assertIsNone(B.media("/nowhere/x.flac"))


class HeldBySound(_Held):
    """The curator's step: what it may touch, what it says, what it deletes."""

    def setUp(self):
        super().setUp()
        self.verdict = {}                 # folder name -> kinds
        self.asked = []

        def by_sound(it, folder):
            self.asked.append(folder.name)
            k = self.verdict.get(folder.name, ["copy"])
            return k and [B.Heard("x", x, "Jagged Little Pill") for x in k]
        self.o._held_by_sound = by_sound
        self.o._held_assembly_sources = lambda: set(self.planned)
        self.planned = set()
        p = mock.patch.object(handadded, "protected", lambda p: (
            "by hand" if "by hand" in str(p) else None))
        p.start()
        self.addCleanup(p.stop)

    def run_pass(self, budget=5):
        self.ledger_file.write_text(json.dumps(
            {"checked": self.checked, "pending": self.pending}))
        return self.o._discard_held_copies(budget=budget)

    def test_a_copy_goes_and_the_log_says_the_proof(self):
        self.row("JLP SACD")
        with self.assertLogs("orchestrator", "INFO") as log:
            self.assertEqual(self.run_pass(), 1)
        self.assertEqual((self.discarded, self.left()), (["JLP SACD"], []))
        self.assertIn("1 of 1 song(s) sound like the library's own", log.output[-1])

    def test_without_a_budget_it_is_said_once_a_day_and_nothing_goes(self):
        self.row("JLP SACD")
        with self.assertLogs("orchestrator", "INFO") as log:
            for _ in range(3):
                self.assertEqual(self.run_pass(budget=0), 0)
        self.assertEqual((self.discarded, self.left()), ([], ["JLP SACD"]))
        said = [x for x in log.output if "would remove" in x]
        self.assertEqual(len(said), 1)
        self.assertIn("JLP SACD", said[0])
        self.assertEqual(self.asked, ["JLP SACD"])          # listened to once

    def test_the_default_is_to_say_it_only(self):
        from orchestrator import OrchestratorConfig
        self.assertEqual(OrchestratorConfig.held_sound_discard_max_per_pass, 0)

    def test_what_is_of_use_stays_and_is_not_heard_again(self):
        for k in ("gap", "better", "other", "unknown"):
            self.verdict = {k: ["copy", k]}
            self.row(k)
            self.run_pass()
            self.run_pass()
            self.assertEqual(self.asked.count(k), 1, k)
        self.assertEqual(self.discarded, [])

    def test_a_song_that_cannot_be_filed_is_tried_once(self):
        """'The Double Album' CD1: 113 times in 12 hours, one of two a pass."""
        self.o.cfg.lossless_files_max_per_pass = 1
        self.row("x")
        self.o._held_by_sound = lambda it, folder: self.asked.append(folder.name) or [
            B.Heard("x", "better", "Outland", 1, True, 2, "/m/x.mp3")]
        left = [2]                        # songs that can be filed, one a pass

        def file_it(folder, heard, budget):
            if not budget[0] or not left[0]:
                return 0
            left[0] -= 1
            budget[0] -= 1
            return 1
        self.o._file_lossless_songs = file_it
        for _ in range(6):
            self.run_pass(budget=0)
        self.assertEqual((left, len(self.asked)), ([0], 3))
        self.assertEqual(self.discarded, [])

    def test_it_is_heard_again_when_the_folder_changed(self):
        self.verdict = {"x": ["gap"]}
        d = self.row("x")
        self.run_pass()
        (d / "01.flac").unlink()
        (d / "02.flac").write_bytes(b"y" * 20)
        self.verdict = {"x": ["copy"]}
        self.assertEqual(self.run_pass(), 0)                # the harvest has not judged it so
        self.checked[str(d)]["folder"] = SH.folder_signature(str(d))
        self.assertEqual(self.run_pass(), 1)

    def test_a_stored_verdict_deletes_nothing(self):
        """The library may have lost the song since."""
        self.row("x")
        self.run_pass(budget=0)
        self.verdict = {"x": ["gap"]}
        self.assertEqual(self.run_pass(budget=5), 0)
        self.assertEqual(self.discarded, [])

    def test_hands_off(self):
        self.row("by hand")
        self.row("not judged", judged=False)
        self.pending = {str(self.row("pending")): {"paths": []}}
        self.planned = {str(self.row("planned")).replace("\\", "/")}
        keep = self.keep / "sub"
        keep.mkdir()
        (keep / "1.flac").write_bytes(b"x")
        e = self.store.add(str(keep), artist="a", album="b", tracks=1, reason="", outcome="failed")
        self.checked[str(keep)] = {"folder": SH.folder_signature(str(keep)), "titles": []}
        loading = self.row("loading")
        self.qbt.t = [{"content_path": str(loading), "progress": 0.5}]
        self.assertTrue(e)
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual((self.discarded, self.asked), ([], []))

    def test_a_folder_outside_the_downloads_is_none_of_its_business(self):
        lib = self.root / "library" / "x"
        lib.mkdir(parents=True)
        (lib / "1.flac").write_bytes(b"x")
        self.store.add(str(lib), artist="a", album="b", tracks=1, reason="", outcome="failed")
        self.checked[str(lib)] = {"folder": SH.folder_signature(str(lib)), "titles": []}
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.asked, [])

    def test_no_answer_is_no_verdict(self):
        self.verdict = {"x": None}
        self.row("x")
        self.run_pass()
        self.run_pass()
        self.assertEqual((self.discarded, self.asked), ([], ["x", "x"]))

    def test_small_portions(self):
        for i in range(5):
            self.row("d%d" % i, created=100 + i)
        self.assertEqual(self.run_pass(budget=9), self.o._HEARD_PER_PASS)
        self.assertEqual(self.run_pass(budget=1), 1)

    def test_no_live_harvest_nothing(self):
        self.row("x")
        self.o.cfg.harvest_dry_run = True
        self.assertEqual(self.run_pass(), 0)
        self.assertEqual(self.asked, [])


class TheRealQuestion(_Held):
    """_held_by_sound on Lidarr's answers: whose songs, which are missed."""

    def setUp(self):
        super().setUp()
        lib = self.root / "library"
        lib.mkdir()
        self.lidarr._artists = [{"id": 9, "artistName": "Alanis Morissette",
                                 "foreignArtistId": "mb-am"}]
        self.lidarr._albums = {9: [
            {"id": 37, "title": "Jagged Little Pill", "monitored": True,
             "statistics": {"trackFileCount": 1, "totalTrackCount": 1}},
            {"id": 13328, "title": "Jagged Little Pill (Original Broadway Cast Recording)",
             "monitored": True, "statistics": {"trackFileCount": 0, "totalTrackCount": 1},
             "artist": {"id": 9, "artistName": "Alanis Morissette",
                        "foreignArtistId": "mb-am"}}]}
        self.lidarr.tracks = {
            37: [{"id": 1, "title": "Ironic", "duration": 230000, "trackFileId": 5,
                  "hasFile": True, "foreignRecordingId": "rec95"}],
            13328: [{"id": 2, "title": "Ironic", "duration": 243000, "hasFile": False,
                     "monitored": True, "foreignRecordingId": "rec19"}]}
        self.lidarr.list_trackfiles_for_artist = lambda aid: [
            {"id": 5, "albumId": 37, "path": str(lib / "ironic.flac")}]
        self.lidarr.lidarr_to_windows = lambda p: p
        self.answer = {"title": "Ironic", "artist": "Alanis Morissette", "score": 1.0,
                       "recording_ids": ["rec95"], "artist_ids": ["mb-am"]}
        self.o.acoustid = SimpleNamespace(
            enabled=True, unanswered=0, fpcalc="fpcalc",
            identify_file=lambda p: self.answer)
        self.o._lidarr_generation = lambda: self.lidarr.failure_generation
        self.d = self.row("Alanis Morissette - Jagged Little Pill (2025 MFSL SACD DSF)",
                          artist="The Lana Sisters")

    def heard(self, prints=lambda p, f=None: sound(1)):
        with mock.patch("acoustid_client.raw_fingerprint", prints), \
                mock.patch.object(SH, "scan_folder", lambda f, limit=0: [SH.SourceFile(
                    str(self.d / "01.flac"), title="Ironic", artist="Alanis Morissette",
                    duration_ms=230000)]), \
                mock.patch.object(B, "judge", wraps=lambda *a, **k: self._judge(*a)):
            got = self.o._held_by_sound(self.store.list()[0], self.d)
        return got and [h.kind for h in got]

    def _judge(self, files, songs, wanted, takes, identify, fingerprint):
        self.got = (songs, wanted, takes)
        return JUDGE(files, songs, wanted, takes, identify, fingerprint,
                     lambda p: (230.0,) + FLAC)

    def test_the_1995_recording_is_a_copy_though_the_cast_misses_that_title(self):
        self.assertEqual(self.heard(), ["copy"])
        self.assertEqual([s.album for s in self.got[0]], ["Jagged Little Pill"])
        self.assertEqual(self.got[1:], ({"rec19"}, set()))

    def test_the_cast_s_own_recording_is_the_gap(self):
        self.answer = dict(self.answer, recording_ids=["rec19"])
        self.assertEqual(self.heard(), ["gap"])

    def test_the_harvest_would_take_it(self):
        self.lidarr.tracks[13328][0]["duration"] = 233000
        self.answer = dict(self.answer, recording_ids=["unlisted"])
        self.assertEqual(self.heard(), ["gap"])

    def test_no_verdict_while_somebody_does_not_answer(self):
        def fails(aid):
            self.lidarr.failure_generation += 1
            return []
        self.lidarr.list_trackfiles_for_artist, keep = fails, self.lidarr.list_trackfiles_for_artist
        self.assertIsNone(self.heard())
        self.lidarr.list_trackfiles_for_artist = keep

        def silent(p):
            self.o.acoustid.unanswered += 1
        self.o.acoustid.identify_file = silent
        self.assertIsNone(self.heard())
        self.o.acoustid = None
        self.assertIsNone(self.heard())

    def test_a_video_or_an_image_in_it_is_no_music_folder(self):
        for n in ("bonus.mkv", "disc.iso"):
            f = self.d / n
            f.write_bytes(b"x")
            self.assertIsNone(self.heard(), n)
            f.unlink()

    def test_an_artist_lidarr_has_not_is_no_verdict(self):
        self.answer = dict(self.answer, artist_ids=["somebody"])
        self.assertIsNone(self.heard())


JUDGE = B.judge

if __name__ == "__main__":
    unittest.main()
