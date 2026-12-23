"""A song that plays another song's file gets its own, lying unfiled beside it.

Avril Lavigne's 'Cannonball' (139 s) played 'Complicated' (247 s) with the right
file in the same folder; 291 songs in 58 folders on 22 Dec 2026. Lidarr is
modelled as its source reads (3.1.6): a file below the artist's own folder is
linked where it is, one from anywhere else DELETES the file the track has."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import audio_open  # noqa: E402
from lidarr import LidarrClient  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402

FLAC = {"quality": {"id": 6, "name": "FLAC"}}


class Relink(unittest.TestCase):
    """'Sux' has three songs: 'Cannonball' (139 s) has the file of the bonus
    song 'Complicated' (247 s), its own lies beside it. A file is written as
    '<seconds>|<tag title>|<track id in the tag>'."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Music"
        self.report = Path(tmp.name) / "r.csv"
        self.dir = self.root / "Avril" / "Sux (2022)"
        self.dir.mkdir(parents=True)
        self.tracks = {1: [self._track(1, "Cannonball", 139),
                           self._track(2, "Bois Lie", 163),
                           self._track(3, "Love Sux", 185)]}
        self.files = {}                      # id -> (path, album)
        self.wrong = self._file("Avril - Sux - 13 - Complicated", 247, "Cannonball", "ft-1")
        self.right = self._file("Avril - Sux - 01 - Cannonball", 139, "Cannonball", "ft-1")
        self._link(1, self.wrong)
        self._link(2, self._file("Avril - Sux - 02 - Bois Lie", 163, "Bois Lie", "ft-2"))
        self._link(3, self._file("Avril - Sux - 03 - Love Sux", 185, "Love Sux", "ft-3"))
        self.albums = [self._album(1, "Sux")]
        self.home = str(self.root / "Avril")
        self.queue, self.commands, self.sent, self.rows = [], [], [], []
        self.fitted, self.per_pass, self.takes = [], 3, True
        self.act = True
        self.sounds, self.asked, self.acoustid_on = {}, [], True
        self.quality = {}

    def _album(self, i, title):
        return {"id": i, "title": title, "releaseDate": "2022-01-01"}

    @staticmethod
    def _track(n, title, secs):
        return {"id": n, "title": title, "duration": secs * 1000,
                "trackNumber": str(n), "trackFileId": 0,
                "foreignTrackId": "ft-%d" % n, "foreignRecordingId": "rec-%d" % n}

    def _file(self, name, secs, tag="", tid="", folder=None, ext=".flac"):
        p = (folder or self.dir) / (name + ext)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("%s|%s|%s" % (secs, tag, tid))
        return p

    def _link(self, track_id, path, album=1):
        t = next(t for t in self.tracks[album] if t["id"] == track_id)
        for i, (p, _) in list(self.files.items()):
            if p == str(path):
                del self.files[i]
        n = max(self.files, default=100) + 1
        self.files[n] = (str(path), album)
        t["trackFileId"] = n

    def _of(self, track_id, album=1):
        """The name of the file the track has."""
        n = next(t for t in self.tracks[album] if t["id"] == track_id)["trackFileId"]
        return Path(self.files[n][0]).name if n in self.files else None

    def _linked(self, album=None):
        ids = {t["trackFileId"] for ts in self.tracks.values() for t in ts}
        return [{"id": i, "path": p, "albumId": a,
                 "quality": self.quality.get(Path(p).name, FLAC)}
                for i, (p, a) in self.files.items()
                if i in ids and album in (None, a)]

    def _unmapped(self):
        """/trackfile?unmapped=true: no track of any artist has them."""
        ids = {t["trackFileId"] for ts in self.tracks.values() for t in ts}
        has = {p for i, (p, _) in self.files.items() if i in ids}
        return {str(p): FLAC for p in self.root.rglob("*")
                if p.suffix in (".flac", ".mp3") and str(p) not in has}

    def _stats(self, i):
        return {"trackFileCount": sum(bool(t["trackFileId"]) for t in self.tracks[i]),
                "totalTrackCount": len(self.tracks[i])}

    def _get_album(self, i):
        return dict(next(a for a in self.albums if a["id"] == i),
                    statistics=self._stats(i), artist={"path": self.home},
                    releases=[{"id": 8, "monitored": False}, {"id": 9, "monitored": True}])

    def _import(self, files):
        self.sent.append(files)
        if not self.takes:
            return None
        for f in files:
            old = next(t["trackFileId"] for t in self.tracks[f["albumId"]]
                       if t["id"] == f["trackIds"][0])
            if not f["path"].startswith(self.home + "/") or f["replaceExistingFiles"]:
                Path(self.files[old][0]).unlink()
            self._link(f["trackIds"][0], f["path"], f["albumId"])
        return 55

    def _lidarr(self):
        li = LidarrClient.__new__(LidarrClient)
        li.failure_generation = 0
        li.queue_list = lambda: self.queue
        li._get = lambda path, **k: self.commands
        for name, f in dict(
                list_albums_for_artist=lambda aid: [self._get_album(a["id"]) for a in self.albums],
                list_trackfiles_for_artist=lambda aid: self._linked(),
                list_trackfiles_for_album=lambda i: self._linked(i) or [],
                unmapped_files=lambda: self._unmapped(),
                list_tracks_for_album=lambda i: [dict(t) for t in self.tracks[i]],
                get_album=self._get_album,
                manual_import_candidates=lambda p, **k: [],
                refresh_artist=lambda a: None,
                set_album_auto_switch=lambda i, v: None,
                manual_import_apply_files=self._import,
                wait_for_command=lambda c, **k: {"status": "completed"},
                windows_to_lidarr=str, lidarr_to_windows=str).items():
            setattr(li, name, f)
        return li

    def _orch(self, **cfg):
        o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(
            library_root_windows=self.root, library_audit_report_file=self.report,
            **(cfg or {"library_audit_relink_albums": self.per_pass}))
        o.lidarr = self.li = self._lidarr()
        o.acoustid = SimpleNamespace(
            enabled=self.acoustid_on, identify_file=lambda p: (
                self.asked.append(Path(p).name), self.sounds.get(Path(p)))[1])
        o._audit_load_report = lambda p: (self.act, set())
        o._audit_write_marker = lambda: None
        o._build_lidarr_artist_index = lambda: {"avril": {"id": 5}}
        o._lidarr_lookup_artist = lambda name, idx: {"id": 5}
        o._audit_append_rows = lambda f, r: self.rows.extend(r)
        o._prefer_lossless_in_album = lambda *a: None
        o._set_aside_wrong_songs = lambda *a: ""
        o._switch_to_fitting_release = lambda rec, *a, **k: self.fitted.append(rec["id"]) or "-"

        def part(p, n):
            return Path(p).read_text().split("|")[n]
        o._audio_duration_seconds = lambda p: float(part(p, 0) or 0) or None
        o._tag_title = lambda p: part(p, 1)
        o._tag_is_lidarrs = lambda p, ts: part(p, 2) in [t["foreignTrackId"] for t in ts]
        return o

    def _audit(self, **cfg):
        o = self._orch(**cfg)
        before = sorted(p for p in self.root.rglob("*") if p.is_file())
        out = o.audit_library_vs_lidarr()
        self.assertEqual(sorted(p for p in self.root.rglob("*") if p.is_file()), before)
        return out

    def _stays(self, msg=None):
        was = self._of(1)
        self._audit()
        self.assertEqual(self.sent, [], msg)
        self.assertEqual(self._of(1), was, msg)

    # -- what it does ------------------------------------------------------

    def test_the_right_file_is_linked_and_no_file_goes(self):
        self._audit()
        self.assertEqual([self._of(n) for n in (1, 2, 3)],
                         [self.right.name, "Avril - Sux - 02 - Bois Lie.flac",
                          "Avril - Sux - 03 - Love Sux.flac"])
        self.assertEqual(self.sent, [[{
            "path": str(self.right), "artistId": 5, "albumId": 1,
            "albumReleaseId": 9, "trackIds": [1], "quality": FLAC,
            "disableReleaseSwitching": False, "additionalFile": False,
            "replaceExistingFiles": False}]])
        self.assertEqual(self.rows[-1][-1], "re-linked 1 of 1 song(s) that had "
                         "another song's file (3 filed, 3 before)")

    def test_an_incomplete_album_and_disc_folders_too(self):
        self.tracks[1].append(self._track(4, "Dare to Love Me", 210))
        self.right.unlink()
        self.right = self._file("01 - Cannonball", 141, "Cannonball", "ft-1",
                                self.dir / "CD 01")
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    def test_the_wrong_file_may_lie_in_another_records_folder(self):
        # Erasure's 'The Circus' plays four files of 'EBX2'
        self.wrong.unlink()
        self.wrong = self._file("14 - The Circus (Bareback Rider Mix)", 247,
                                folder=self.root / "Avril" / "EBX2")
        self._link(1, self.wrong)
        self._file("Avril - Sux - 14 - Sk8er Boi", 206)
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    def test_a_live_take_or_a_remix_is_not_the_song(self):
        for name in ("01 - Cannonball (live at the Roxy)", "01 - Cannonball (acoustic version)"):
            with self.subTest(name):
                self.setUp()
                self.wrong.unlink()
                self._link(1, self._file(name, 247, "Cannonball", "ft-1"))
                self._audit()
                self.assertEqual(self._of(1), self.right.name)

    def test_a_number_before_the_title_in_the_name(self):
        self.right.unlink()
        self.right = self._file("Avril - 4 - 01 - Cannonball", 139)
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    # -- what keeps it from acting -----------------------------------------

    def test_a_file_as_long_as_its_song_stays(self):
        self.wrong.write_text("144|Cannonball|ft-1")
        self._stays()

    def test_an_unknown_length_is_not_judged(self):
        self.wrong.write_text("0|Cannonball|ft-1")
        self._stays("the filed one")
        self.setUp()
        self.tracks[1][0]["duration"] = 0
        self._stays("the song")
        self.setUp()
        self.right.write_text("0|Cannonball|ft-1")
        self._stays("the unfiled one")

    # -- what the fingerprint settles

    def _sounds(self, p, title, *recordings, score=0.98):
        """AcoustID names these recordings for the file, most of them `title`."""
        self.sounds[p] = {"title": title, "score": score,
                          "recording_ids": list(recordings)}
        return p

    def _renamed(self):
        """John Legend's 'Stay With You' (228 s) plays 'Ordinary People' (281 s)
        under the name '08 - Stay With You': Lidarr renamed it after the link."""
        named = self.wrong.with_name("Avril - Sux - 02 - Cannonball.flac")
        self.wrong.rename(named)
        self._link(1, named)
        self.wrong = self._sounds(named, "Complicated", "rec-77")
        self._sounds(self.right, "Cannonball", "rec-5", "rec-1")

    def test_a_wrong_file_renamed_after_the_song(self):
        self._renamed()
        self._audit()
        self.assertEqual(self._of(1), self.right.name)
        self.assertTrue(self.wrong.exists())

    def test_a_recording_id_of_the_song_on_another_songs_sound(self):
        """'Get Lifted - 07 - Ordinary People' is 'I Can Change'; somebody gave
        AcoustID the other recording for that sound as well."""
        self._renamed()
        self._sounds(self.wrong, "Complicated", "rec-77", "rec-1")
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    def test_two_takes_of_the_song_stay_as_they_are(self):
        self._renamed()
        for title in ("Cannonball", "Cannonball (live)"):
            self._sounds(self.wrong, title, "rec-77", "rec-1")
            self._stays(title)

    def test_what_the_fingerprint_does_not_prove_stays(self):
        for how in ("another recording", "not known", "hardly known",
                    "AcoustID off", "no id in Lidarr", "another length"):
            with self.subTest(how):
                self.setUp()
                self._renamed()
                if how == "another recording":
                    self._sounds(self.right, "Cannonball", "rec-5")
                elif how == "not known":
                    self.sounds.pop(self.right)
                elif how == "hardly known":
                    self._sounds(self.right, "Cannonball", "rec-1", score=0.4)
                elif how == "AcoustID off":
                    self.acoustid_on = False
                elif how == "no id in Lidarr":
                    self.tracks[1][0]["foreignRecordingId"] = ""
                    self._sounds(self.right, "Cannonball", "")
                else:
                    self.right.write_text("145|Cannonball|ft-1")
                self._stays()

    def test_a_title_that_is_only_near(self):
        """ATB's 'Signum remix' lies there as 'Signum mix'."""
        self.right.rename(self.right.with_name("Avril - Sux - 01 - Cannonballs.flac"))
        self.right = self.right.with_name("Avril - Sux - 01 - Cannonballs.flac")
        self._stays("not proven")
        self.setUp()
        self.right.rename(self.right.with_name("Avril - Sux - 01 - Cannonballs.flac"))
        self.right = self._sounds(
            self.right.with_name("Avril - Sux - 01 - Cannonballs.flac"),
            "Cannonball", "rec-1")
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    def test_a_near_title_that_is_another_songs(self):
        """'Part 1' and 'Part 2' of one take, and AcoustID knows it as both."""
        self.tracks[1][0]["title"], self.tracks[1][1]["title"] = "Suite Part 1", "Suite Part 2"
        self.right.unlink()
        self._sounds(self._file("Avril - Sux - 02 - Suite Part 2", 139),
                     "Suite", "rec-1", "rec-2")
        self._stays()

    def test_one_file_is_not_given_to_two_songs(self):
        self.tracks[1][0]["title"], self.tracks[1][1]["title"] = "Suite Part 1", "Suite Part 2"
        self.tracks[1][1].update(duration=139000, trackFileId=0)
        self._link(2, self._file("Avril - Sux - 14 - Avalanche", 300, "Avalanche"))
        self.right.unlink()
        self._sounds(self._file("Avril - Sux - 02 - Suite Part 3", 139),
                     "Suite", "rec-1", "rec-2")
        self._audit()
        self.assertEqual([len(s) for s in self.sent], [1])

    def test_one_file_named_after_two_songs_is_sent_for_one(self):
        """'04 - 3. Movement' is '3. Movement' and, the number taken for a
        track's, 'Movement'. Lidarr keeps one record per path."""
        self.tracks[1][0]["title"], self.tracks[1][1]["title"] = "Movement", "3. Movement"
        self.tracks[1][1].update(duration=139000, trackFileId=0)
        self._link(2, self._file("Avril - Sux - 14 - Avalanche", 300, "Avalanche"))
        self.right.unlink()
        self._file("Avril - Sux - 04 - 3. Movement", 139)
        self._audit()
        self.assertEqual([len(s) for s in self.sent], [1])

    def test_of_several_that_fit_the_lossless_then_the_nearest(self):
        disc = self.dir / "A disc"
        mp3 = self._file("Avril - Sux - 01 - Cannonball", 139, folder=disc, ext=".mp3")
        far = self._file("Avril - Sux - 02 - Cannonball", 142, folder=disc)
        self.right.write_text("140|Cannonball|ft-1")
        for known, best in (((mp3, far, self.right), self.right),
                            ((mp3, far), far), ((mp3,), mp3)):
            with self.subTest(best.name):
                self._link(1, self.wrong)
                self.sounds, self.sent = {}, []
                self.report.with_suffix(".seen.json").unlink(missing_ok=True)
                for p in known:
                    self._sounds(p, "Cannonball", "rec-1")
                self._audit()
                self.assertEqual(self._of(1), best.name)

    # -- songs filed crosswise

    def _crosswise(self, folder=None, other=True):
        """'One Deep River': every song plays another one of the record under
        its own name. 1 plays 2's, 2 plays 3's, 3 plays 1's; a cover version of
        no song lies beside them."""
        self.wrong.unlink()
        self.right.unlink()
        self.names = {}
        for t, plays in ((1, 2), (2, 3), (3, 1)):
            t, u = self.tracks[1][t - 1], self.tracks[1][plays - 1]
            p = self._file("Avril - Sux - 0%d - %s" % (t["id"], t["title"]),
                           u["duration"] // 1000, t["title"], t["foreignTrackId"],
                           folder=folder if t["id"] == 2 else None)
            self._sounds(p, u["title"], u["foreignRecordingId"])
            self._link(t["id"], p)
            self.names[plays] = p.name               # where song `plays` lies
        if other:
            self._sounds(self._file("14 - Hello", 300, "Hello"), "Hello", "rec-9")

    def _songs(self):
        return {i: self._of(i) for i in (1, 2, 3)}

    def test_songs_filed_crosswise_get_their_own(self):
        self._crosswise()
        self._audit()
        self.assertEqual(self._songs(), self.names)
        self.assertEqual([len(s) for s in self.sent], [3])     # or none has one

    def test_an_album_without_any_other_file(self):
        """Complete, as many files as songs: nothing to be seen by counting."""
        self._crosswise(other=False)
        self._audit()
        self.assertEqual(self._songs(), self.names)
        self.assertIn("re-linked 3 of 3", self.rows[0][-1])
        self.rows.clear()
        self._audit()
        self.assertEqual((self.rows, len(self.sent)), ([], 1))

    def test_a_right_album_is_no_row_of_the_report(self):
        self.wrong.unlink()
        self._link(1, self.right)
        self._audit()
        self.assertEqual((self.rows, self.sent, self.asked), ([], [], []))

    def test_a_look_at_a_right_album_asks_lidarr_for_its_songs_only(self):
        self.wrong.unlink()
        self._link(1, self.right)
        real, asked = self._lidarr, []

        def lidarr():
            li = real()
            for name in ("get_album", "list_trackfiles_for_album", "unmapped_files",
                         "list_tracks_for_album"):
                def f(*a, _n=name, _f=getattr(li, name), **k):
                    asked.append(_n)
                    return _f(*a, **k)
                setattr(li, name, f)
            return li
        self._lidarr = lidarr
        self._audit()
        self.assertEqual(asked, ["list_tracks_for_album"])

    def test_a_look_lidarr_could_not_answer_is_repeated(self):
        self._crosswise(other=False)
        real = self._lidarr
        for name, says in (("list_tracks_for_album", []),
                           ("list_trackfiles_for_artist", None)):
            def lidarr():
                li = real()

                def dead(*a):
                    li.failure_generation += 1
                    return says
                setattr(li, name, dead)
                return li
            self._lidarr = lidarr
            self._audit()
            self.assertEqual(self.sent, [], name)
        self._lidarr = real
        self._audit()
        self.assertEqual(self._songs(), self.names)

    def test_only_so_many_albums_are_looked_into_a_pass(self):
        self._crosswise(other=False)
        d = self.root / "Avril" / "Two (2023)"
        self.albums.append(self._album(2, "Two"))
        self.tracks[2] = [self._track(21, "Avalanche", 200)]
        self._link(21, self._file("01 - Avalanche", 200, folder=d), 2)
        looked = []
        real = Orchestrator._wrongly_filed
        with mock.patch.object(Orchestrator, "_LOOKS_PER_PASS", 1), \
                mock.patch.object(Orchestrator, "_wrongly_filed", lambda *a: (
                    looked.append(len(a[1])), real(*a))[1]):
            self.assertEqual(self._rounds(5), [1, 1, 1, 1, 0])
        self.assertEqual(looked, [3])      # the others have no wrong length
        self.assertEqual(self._songs(), self.names)

    def test_a_look_that_found_nothing_holds_for_two_months(self):
        self.wrong.unlink()
        self._link(1, self.right)
        read = []
        now = time.time()
        with mock.patch.object(Orchestrator, "_as_long_as_song",
                               lambda s, p, t: t["id"] != 1 or read.append(1) or True):
            for days, want in ((0, 1), (8, 1), (50, 1), (68, 2), (100, 2)):
                with mock.patch("orchestrator.time.time",
                                lambda: now + days * 86400):
                    self._audit()
                self.assertEqual(len(read), want, days)

    def _second_crosswise(self):
        """A second album whose two songs play one another."""
        self._crosswise(other=False)
        d = self.root / "Avril" / "Two (2023)"
        self.albums.append(self._album(2, "Two"))
        self.tracks[2] = [self._track(21, "Avalanche", 200), self._track(22, "Encore", 300)]
        for t, u in ((21, 1), (22, 0)):
            u = self.tracks[2][u]
            p = self._file("0%d - Song" % t, u["duration"] // 1000, folder=d)
            self._link(t, self._sounds(p, u["title"], u["foreignRecordingId"]), 2)

    def test_what_acoustid_did_not_answer_is_asked_again(self):
        """Down for an evening: not one album a look at which is good for two
        months, and one try a pass, each takes it a minute a song."""
        self._second_crosswise()
        real, sounds = self._orch, self.sounds
        who = SimpleNamespace(enabled=True, unanswered=0)

        def silent(p):
            self.asked.append(Path(p).parent.name)
            who.unanswered += 1
        for down, days, albums, sent in (
                (True, 0, ["Sux (2022)"], 0), (True, 0, ["Two (2023)"], 0),
                (True, 6, [], 0), (False, 8, None, 2)):
            def orch(**cfg):
                o = real(**cfg)
                if down:
                    who.identify_file = silent
                    o.acoustid = who
                return o
            self._orch, self.asked, now = orch, [], time.time()
            with mock.patch("orchestrator.time.time", lambda: now + days * 86400):
                self._audit()
            if albums is not None:
                self.assertEqual(sorted(set(self.asked)), albums, days)
            self.assertEqual(len(self.sent), sent, days)

    def test_without_acoustid_it_is_looked_at_again_in_a_week(self):
        self._second_crosswise()
        self.acoustid_on = False
        self._audit()
        seen = json.loads(self.report.with_suffix(".seen.json").read_text())
        self.assertEqual(len([k for k in seen if k.startswith("relink:")]), 2)
        self.acoustid_on, now = True, time.time()
        with mock.patch("orchestrator.time.time", lambda: now + 8 * 86400):
            self._audit()
        self.assertEqual(len(self.sent), 2)

    def test_a_song_whose_own_file_is_missing_goes_on_with_a_wrong_one(self):
        """2's own is not there (1 plays something else). 3 gets what 2 plays,
        1 what 3 plays; 2 gets what 1 played: wrong as before, not empty."""
        self._crosswise()
        self._sounds(self.dir / self.names[2], "Bois Lie (demo)", "rec-55")
        self._sounds(self.dir / self.names[2], "Avalanche", "rec-55")
        with self.assertLogs("orchestrator", "INFO") as log:
            self._audit()
        self.assertEqual(self._songs(), {1: self.names[1], 3: self.names[3],
                                         2: self.names[2]})
        self.assertIn("'Bois Lie' gave its file", "\n".join(log.output))
        self.assertIn("re-linked 2 of 2", self.rows[0][-1])
        self._audit()
        self._audit()
        self.assertEqual(len(self.sent), 1)

    def test_of_the_files_left_over_a_song_gets_the_nearest(self):
        """B.B. King's 'My Kind of Blues': two songs give their file away, and
        what is left over is called like one of them, 9 s too long for it."""
        d = self.root / "Avril" / "Blues (1961)"
        self.albums = [self._album(2, "Blues")]
        songs = [("Fool", 100), ("Doctor", 200), ("My Fault", 300), ("Catfish", 400)]
        self.tracks[2] = [self._track(21 + i, t, n) for i, (t, n) in enumerate(songs)]
        plays = {21: ("Doctor", 200, "rec-22"), 22: ("My Fault", 309, "rec-0"),
                 23: ("Catfish", 400, "rec-24"), 24: ("Train", 500, "rec-9")}
        for n, (says, secs, rec) in plays.items():
            p = self._file("Avril - Blues - 0%d - %s" % (n - 20, says), secs, folder=d)
            self._sounds(p, says, rec)
            self._link(n, p, 2)
        self._audit()
        self.assertEqual([self._of(n, 2)[16:-5] for n in (21, 22, 23, 24)],
                         ["04 - Train", "01 - Doctor", "02 - My Fault", "03 - Catfish"])

    def test_another_song_of_the_same_length_is_left_over_last(self):
        """2 gives its file away, two are left over: one 40 s longer than 2 and
        one just as long. That one may be 2's own under another recording; if
        it is another song nothing would show any more that 2 is wrong."""
        for heard, want in (("Bois Lie", "as long"), ("Avalanche", "longer")):
            with self.subTest(heard):
                self.setUp()
                self._crosswise(other=False)
                self.tracks[1].append(self._track(4, "Dare to Love Me", 250))
                own = self._sounds(self._file("15 - Kiss Me", 250), "Dare to Love Me", "rec-4")
                longer = self._sounds(self._file("16 - Encore", 203), "Encore", "rec-7")
                self._link(4, longer)
                one = self._sounds(self.dir / self.names[2], heard, "rec-6")   # what 1 plays
                self._audit()
                self.assertEqual((self._of(4), self._of(1)), (own.name, self.names[1]))
                self.assertEqual(self._of(2), {"as long": one, "longer": longer}[want].name)

    def test_nothing_is_passed_on_that_may_not_be_linked(self):
        """Without a file left over that may go to 2, 3 cannot have 2's."""
        for how in ("quality unknown", "in another artist's folder", "two songs' file"):
            with self.subTest(how):
                self.setUp()
                self._crosswise()
                one = self.dir / self.names[2]                  # what 1 plays
                if how == "in another artist's folder":
                    far = self.root / "Other" / "Album" / one.name
                    far.parent.mkdir(parents=True)
                    one.rename(far)
                    self._link(1, far)
                    one = far
                self._sounds(one, "Avalanche", "rec-55")
                if how == "quality unknown":
                    self.quality[one.name] = {"quality": {"id": 0}}
                elif how == "two songs' file":
                    self.tracks[1].append(dict(self._track(4, "Encore", 163),
                                               trackFileId=self.tracks[1][0]["trackFileId"]))
                was = self._songs()
                self._audit()
                self.assertEqual((self.sent, self._songs()), ([], was))

    def test_a_file_two_songs_share_is_not_taken(self):
        """'Encore' plays 2's own file, too, and is as long: it may be right."""
        self._crosswise()
        one = self.dir / self.names[2]
        self.tracks[1].append(dict(self._track(4, "Encore", 163),
                                   trackFileId=self.tracks[1][0]["trackFileId"]))
        free = self._sounds(self._file("15 - Hello", 185), "Love Sux", "rec-3")
        self._audit()
        self.assertEqual(dict(self._songs(), **{"4": self._of(4)}), {
            1: self.names[1], 2: self.names[3], 3: free.name, "4": one.name})

    def test_a_free_file_under_another_name_ends_the_chain(self):
        self._crosswise()
        self._sounds(self.dir / self.names[2], "Avalanche", "rec-55")
        free = self._sounds(self._file("15 - Dare to Love Me", 163), "Bois Lie", "rec-2")
        self._audit()
        self.assertEqual(self._songs(), {**self.names, 2: free.name})

    def test_a_free_file_comes_before_one_a_song_has(self):
        self._crosswise()
        free = self._sounds(self._file("15 - Dare to Love Me", 139, ext=".mp3"),
                            "Cannonball", "rec-1")
        self._audit()
        self.assertEqual(self._songs(), {**self.names, 1: free.name})

    def test_a_song_that_may_have_its_own_file_is_left_alone(self):
        """1 may be right: it keeps its file, and nobody is given that one."""
        for how in ("another take of the song", "not known", "no title",
                    "a recording twice on the release"):
            with self.subTest(how):
                self.setUp()
                self._crosswise()
                one = self.dir / self.names[2]                  # what 1 plays
                if how == "another take of the song":
                    self._sounds(one, "Cannonball", "rec-2")
                elif how == "not known":
                    self.sounds.pop(one)
                elif how == "no title":
                    self._sounds(one, "", "rec-2")
                else:
                    self.tracks[1].append(dict(self._track(4, "Encore", 139),
                                               foreignRecordingId="rec-1"))
                self._audit()
                self.assertEqual(self._songs(), {1: one.name, 2: self.names[1],
                                                 3: self.names[3]})

    def test_the_recording_under_another_title_is_not_the_song(self):
        self._crosswise()
        free = self._sounds(self._file("15 - Encore", 163), "Encore", "rec-2")
        self.sounds.pop(self.dir / self.names[2])
        self._audit()
        self.assertNotIn(free.name, self._songs().values())

    def test_without_acoustid_nothing_is_judged(self):
        self._crosswise()
        self.acoustid_on = False
        self._stays()

    def test_a_filed_file_nobody_knows_stays(self):
        self.right.unlink()
        self._sounds(self._file("15 - Avalanche", 139), "Cannonball", "rec-1")
        for says in (None, "", "Cannonball"):
            if says is not None:
                self._sounds(self.wrong, says, "rec-77")
            self._stays(says)
        self._sounds(self.wrong, "Complicated", "rec-77")
        self.report.with_suffix(".seen.json").unlink()
        self._audit()
        self.assertEqual(self._of(1), "15 - Avalanche.flac")

    def test_two_songs_of_one_title_do_not_get_one_file(self):
        """The take of two discs, under two recording ids."""
        self.right.unlink()
        self.tracks[1][1].update(title="Cannonball", duration=139000, trackFileId=0)
        self._link(2, self._sounds(self._file("16 - Avalanche", 300), "Avalanche", "rec-8"))
        self._sounds(self.wrong, "Complicated", "rec-77")
        self._sounds(self._file("15 - Dare to Love Me", 139), "Cannonball", "rec-1", "rec-2")
        self._audit()
        self.assertEqual([len(s) for s in self.sent], [1])

    def test_without_doubt_acoustid_is_asked_about_the_right_file_only(self):
        self._audit()
        self.assertEqual(self._of(1), self.right.name)
        self.assertEqual(set(self.asked), {self.right.name})

    def test_a_file_named_after_the_song_that_is_another_one(self):
        """Celia Cruz's 'Afro-cubana - 08 - Chango y loro' is as long and is
        'Mi desesperacion': Lidarr named it after a wrong link."""
        self._sounds(self.right, "Mi desesperacion", "rec-88")
        self._stays()
        for title, rec, score in (("Cannonball", "rec-88", 0.98), ("", "rec-88", 0.98),
                                  ("The Cannon Ball Song", "rec-1", 0.98),
                                  ("Mi desesperacion", "rec-88", 0.3)):
            with self.subTest(title or "no title"):
                self.setUp()
                self._sounds(self.right, title, rec, score=score)
                self._audit()
                self.assertEqual(self._of(1), self.right.name)

    def test_a_file_named_like_the_song_stays(self):
        # another take of it, maybe the one he wants
        for name in ("13 - Cannonball", "13 - Canonball", "Avril - Sux - 13 - Cannonball!"):
            with self.subTest(name):
                self.setUp()
                self.wrong.unlink()
                self._link(1, self._file(name, 247, "Cannonball", "ft-1"))
                self._stays()

    def test_a_tag_lidarr_did_not_write_is_heard(self):
        self.wrong.write_text("247|Cannonball|")
        self._stays()
        for tag in ("Complicated|", "|", "Love Sux|ft-3"):
            with self.subTest(tag):
                self.setUp()
                self.wrong.write_text("247|" + tag)
                self._audit()
                self.assertEqual(self._of(1), self.right.name)

    def test_two_that_fit_are_no_answer(self):
        self._file("Avril - Sux - 01 - Cannonball", 139, folder=self.dir / "CD 01")
        self._stays()

    def test_another_version_is_not_the_right_one(self):
        for name in ("01 - Cannonball (live)", "01 - Cannonball (remix)",
                     "01 - Cannonball [demo]", "01 - Cannonball (instrumental)"):
            with self.subTest(name):
                self.setUp()
                self.right.unlink()
                self._file(name, 139)
                self._stays()
        self.setUp()
        self.tracks[1][0]["title"] = "Cannonball (radio edit)"
        self._stays("the song is the version, the file does not say so")

    def test_another_length_is_not_the_right_one(self):
        self.right.write_text("145|Cannonball|ft-1")
        self._stays()

    def test_a_right_one_tagged_as_another_song_stays(self):
        for tag in ("Avalanche|", "Avalanche|ft-99", "Cannonball (live)|"):
            with self.subTest(tag):
                self.setUp()
                self.right.write_text("139|" + tag)
                self._stays()
        self.setUp()                         # Lidarr had it as 'Love Sux' once
        self.right.write_text("139|Love Sux|ft-3")
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    def test_a_song_twice_on_the_release_stays(self):
        self.tracks[1].append(self._track(4, "Cannonball", 140))
        self._stays()

    def test_a_file_another_album_has_stays(self):
        self.albums.append(self._album(2, "Greatest"))
        self.tracks[2] = [self._track(21, "Cannonball", 139)]
        self._link(21, self.right, 2)
        self._stays()
        self.assertEqual(self._of(21, 2), self.right.name)

    def test_a_file_linked_since_the_pass_began_stays(self):
        self.albums.append(self._album(2, "Greatest"))
        self.tracks[2] = [self._track(21, "Cannonball", 139)]
        real = self._unmapped

        def unmapped():
            self._link(21, self.right, 2)
            return real()
        self._unmapped = unmapped
        self._stays()

    def test_a_file_another_artist_has_stays(self):
        # ten of Roberta Flack's files lie in Donny Hathaway's folder
        self.tracks[7] = [self._track(71, "Cannonball", 139)]
        self._link(71, self.right, 7)
        real = self._linked
        self._linked = lambda album=None: [f for f in real(album) if f["albumId"] != 7]
        self._stays()

    def test_what_lidarr_cannot_say_waits(self):
        for what in ("_unmapped", "_linked"):
            with self.subTest(what):
                self.setUp()
                real = getattr(self, what)
                setattr(self, what, lambda *a: None)
                self._stays()
                setattr(self, what, real)
                self._audit()                        # not remembered
                self.assertEqual(self._of(1), self.right.name)

    def test_a_file_outside_the_artists_own_folder_is_never_sent(self):
        # Lidarr would take it as an upgrade and delete the one it replaces
        for home in ("/elsewhere/Avril", "", "Avri", "Avril/Su"):
            with self.subTest(home):
                self.setUp()
                self.home = home if home[:1] in ("", "/") else str(self.root / home)
                self._stays()

    def test_an_album_with_an_open_import_waits(self):
        job = {"name": "ManualImport", "status": "started",
               "body": {"files": [{"albumId": 1}]}}
        for what in (dict(queue=[{"albumId": 1, "artistId": 5}]),
                     dict(queue=[{"albumId": None, "artistId": 5}]),
                     dict(commands=[job]), dict(commands=[dict(job, status="queued")]),
                     dict(commands=None)):           # Lidarr did not say
            with self.subTest(what):
                self.setUp()
                self.__dict__.update(what)
                self._stays()
                self.queue, self.commands = [], []
                self._audit()                        # not remembered: tried again
                self.assertEqual(self._of(1), self.right.name)

    def test_others_downloads_do_not_hold_it_up(self):
        self.queue = [{"albumId": 3, "artistId": 5}, {"albumId": None, "artistId": None}]
        self.commands = [{"name": "ManualImport", "status": "completed",
                          "body": {"files": [{"albumId": 1}]}},
                         {"name": "ManualImport", "status": "started",
                          "body": {"files": [{"albumId": 3}]}},
                         {"name": "RefreshArtist", "status": "started", "body": {}}]
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    def test_the_switch_turns_it_off(self):
        self.per_pass = 0
        self._stays()
        self._audit(library_audit_skip_unchanged=True)      # not set at all
        self.assertEqual(self.sent, [])

    def test_a_dry_run_changes_nothing(self):
        self.act = False
        self._stays()

    def test_a_file_without_a_quality_is_not_sent(self):
        # none: Lidarr dies on it (NullReferenceException); "Unknown": any
        # download would count as better and replace it
        for q in (None, {}, {"quality": {"id": 0, "name": "Unknown"}}):
            with self.subTest(q):
                self.setUp()
                self._unmapped = lambda: {str(self.right): q}
                self._stays()

    def test_without_one_monitored_release_nothing_is_sent(self):
        real = self._get_album
        for on in ([], [8, 9]):
            with self.subTest(on):
                self.setUp()
                self._get_album = lambda i: dict(real(i), releases=[
                    {"id": r, "monitored": r in on} for r in (8, 9)])
                self._stays()

    # -- how often ---------------------------------------------------------

    def _second_album(self):
        d = self.root / "Avril" / "Two (2023)"
        self.albums.append(self._album(2, "Two"))
        self.tracks[2] = [self._track(21, "Avalanche", 200)]
        self._link(21, self._file("02 - Bite Me", 170, folder=d), 2)
        return self._file("01 - Avalanche", 200, folder=d)

    def test_only_so_many_albums_a_pass(self):
        second, self.per_pass = self._second_album(), 1
        self._audit()
        self.assertEqual(self._of(1), self.right.name)
        self.assertEqual(self._of(21, 2), "02 - Bite Me.flac")
        self._audit()
        self.assertEqual(self._of(21, 2), second.name)

    def _rounds(self, n, o=None):
        """n rounds of the audit's loop in one run of the program: 1 for one
        that walked the library, 0 for one that skipped it as unchanged."""
        o = o or self._orch(library_audit_relink_albums=self.per_pass,
                            library_audit_skip_unchanged=True)
        real, walked = o.audit_library_vs_lidarr, []
        o.audit_library_vs_lidarr = lambda: walked.append(1) or real()
        out = []
        for _ in range(n):
            walked.clear()
            o.maybe_audit_library()
            out.append(len(walked))
        return out

    def test_the_next_album_follows_though_nothing_changed_on_disk(self):
        second, self.per_pass = self._second_album(), 1
        self.assertEqual(self._rounds(2), [1, 1])
        self.assertEqual((self._of(1), self._of(21, 2)),
                         (self.right.name, second.name))
        # looked into once more, then the library is done with
        self.assertEqual(len(self.sent), 2)

    def test_the_walks_end_when_nothing_is_left_to_link(self):
        for limit, want in ((1, [1, 1, 0, 0]), (3, [1, 1, 0, 0]),
                            (0, [1, 0, 0, 0])):
            with self.subTest(limit):
                self.setUp()
                self.per_pass = limit
                self.assertEqual(self._rounds(4), want)
        self.setUp()
        self._second_album()
        self.per_pass = 1
        self.assertEqual(self._rounds(5), [1, 1, 1, 0, 0])

    def test_a_library_recorded_before_the_restart_is_walked_again(self):
        second, self.per_pass = self._second_album(), 1
        o = self._orch(library_audit_relink_albums=1,
                       library_audit_skip_unchanged=True)
        o._audit_save_state(signature=o._library_signature())
        self.assertEqual(self._rounds(2, o), [1, 1])
        self.assertEqual(self._of(21, 2), second.name)

    def test_what_went_wrong_is_not_tried_again_every_interval(self):
        self._second_album()
        real = self._import

        def loses(files):
            cmd = real(files)
            self.tracks[1][2]["trackFileId"] = 0
            return cmd
        self._import = loses
        with self.assertLogs("orchestrator", "ERROR"):
            self.assertEqual(self._rounds(2), [1, 0])
        for step in ("_empty_old_quarantine", "_lossless_under_another_number"):
            self.setUp()
            o = self._orch(library_audit_relink_albums=1,
                           library_audit_skip_unchanged=True)
            setattr(o, step, mock.Mock(side_effect=RuntimeError("fewer songs")))
            self.assertEqual(self._rounds(2, o), [1, 0], step)
            self.assertEqual(self.sent, [], step)

    def test_a_step_at_its_limit_has_more_to_do(self):
        self.wrong.write_text("139|Cannonball|ft-1")          # nothing to link
        for says, want in (("deferred (per-pass limit)", [1, 1]),
                           ("deferred (a download of this album is open)", [1, 0])):
            o = self._orch(library_audit_relink_albums=1,
                           library_audit_skip_unchanged=True)
            o._switch_to_fitting_release = lambda *a, **k: says
            self.assertEqual(self._rounds(2, o), want, says)

        def empties(n):
            def step(aid, d, held, seen, songs, folders):
                folders[0] = max(0, folders[0] - n)
                return ""
            return step
        for n, want in ((Orchestrator._OLD_QUARANTINES_PER_PASS, [1, 1]),
                        (1, [1, 0])):
            o = self._orch(library_audit_relink_albums=1,
                           library_audit_skip_unchanged=True)
            o._empty_old_quarantine = empties(n)
            self.assertEqual(self._rounds(2, o), want, n)

    def test_a_link_lidarr_takes_back_is_sent_again_after_a_week_only(self):
        self._audit()
        for _ in range(3):
            self._link(1, self.wrong)
            with mock.patch.object(Orchestrator, "_names_signature",
                                   lambda *a: str(time.monotonic())):
                self._audit()                        # looked into every time
        self.assertEqual(len(self.sent), 1)
        week = time.time() + 7 * 86400 + 60
        with mock.patch("orchestrator.time.time", lambda: week):
            self._audit()
            self._audit()
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self._of(1), self.right.name)

    def test_a_folder_is_looked_into_once_per_state(self):
        self.right.write_text("145|Cannonball|ft-1")         # nothing fits
        self._audit()
        read = []
        with mock.patch.object(Orchestrator, "_wrongly_filed",
                               lambda *a: read.append(1) or []):
            self._audit()
            self.assertEqual(read, [])
            self._file("04 - Avalanche", 200)
            self._audit()
            self.assertEqual(read, [1])

    def test_the_file_taken_off_may_be_the_right_one_of_another(self):
        self.tracks[1][1].update(title="Complicated", duration=247000)
        self._audit()
        self.assertEqual((self._of(1), self._of(2)),
                         (self.right.name, "Avril - Sux - 02 - Bois Lie.flac"))
        self._audit()
        self.assertEqual(self._of(2), self.wrong.name)

    def test_a_refused_import_is_asked_again(self):
        self.takes = False
        self._audit()
        self.takes = True
        self._audit()
        self.assertEqual(self._of(1), self.right.name)

    def test_an_album_that_lost_a_song_ends_it_for_the_pass(self):
        self._second_album()
        real = self._import

        def loses(files):
            self._import = real
            cmd = real(files)
            self.tracks[1][2]["trackFileId"] = 0
            return cmd
        self._import = loses
        with self.assertLogs("orchestrator", "ERROR") as log:
            self._audit()
        self.assertIn("left 2 of 3 filed song(s)", log.output[0])
        self.assertEqual(len(self.sent), 1)

    def test_a_lidarr_gone_silent_after_it_is_no_alarm(self):
        self._second_album()
        real = self._import

        def then_silent(files):
            cmd = real(files)
            self.li.failure_generation += 1
            self.li.list_tracks_for_album = lambda i: []
            return cmd
        self._import = then_silent
        with self.assertNoLogs("orchestrator", "ERROR"):
            self._audit()
        self.assertIn("could not be asked how it went", self.rows[0][-1])

    # -- the audit's other steps -------------------------------------------

    def test_the_usual_repair_goes_on_when_nothing_is_wrong(self):
        self.wrong.write_text("139|Cannonball|ft-1")
        self._audit()
        self.assertEqual(self.fitted, [1])

    def test_it_comes_the_pass_after_and_is_not_remembered_as_done(self):
        self._audit()
        self.assertEqual(self.fitted, [])
        self._audit()
        self.assertEqual(self.fitted, [1])

    def test_an_open_import_does_not_stop_it(self):
        self.queue = [{"albumId": 1}]
        self._audit()
        self.assertEqual(self.fitted, [1])


class WhoseTag(unittest.TestCase):
    def _is(self, tags, track):
        with mock.patch.object(audio_open, "File", lambda p, easy=True: tags):
            return Orchestrator._tag_is_lidarrs(Path("x.flac"), [{}, track])

    def test_only_a_tracks_id_makes_it_lidarrs(self):
        t = {"foreignTrackId": "ft-1", "foreignRecordingId": "rec-1"}
        self.assertTrue(self._is({"musicbrainz_releasetrackid": ["ft-1"]}, t))
        self.assertTrue(self._is({"musicbrainz_trackid": ["rec-1"]}, t))
        self.assertFalse(self._is({"musicbrainz_trackid": ["rec-2"]}, t))
        self.assertFalse(self._is({"title": ["Cannonball"]}, t))
        self.assertFalse(self._is({"musicbrainz_trackid": [""]}, {}))
        self.assertFalse(self._is(None, t))


if __name__ == "__main__":
    unittest.main()
