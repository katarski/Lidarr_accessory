"""Songs that are there already, and releases that are another record.

Order 311 (23 Dec 2026), out of the scouting of all downloads: 'Outland' was
fetched 16 times for three songs that lay in its folder, only linked to a
release Lidarr does not follow; one torrent of 'Jagged Little Pill' (1995) 38
times for the cast recording of 2019; five of the ten files set aside with
Natalie Cole's 'Christmas With You' were its own recordings."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import acoustid_client  # noqa: E402
import by_sound  # noqa: E402
from assembly import AssemblyPlanner, SourceIndex  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402
from release_memory import ReleaseMemory  # noqa: E402
from test_put_aside import FakeLidarr, Q, secs_of  # noqa: E402


class Ears:
    """AcoustID: a file is 'seconds|recording|title'."""
    enabled, unanswered = True, 0

    def identify_file(self, path):
        _s, rec, title = Path(path).read_text().split("|")
        return {"title": title, "artist": "Artist", "score": .98,
                "recording_ids": [rec] if rec else []} if title else None


class Lidarr(FakeLidarr):
    stats = None

    def artists(self, force=False):
        return [{"id": 5, "artistName": "Artist", "path": self.home}]

    def list_albums_for_artist(self, _):
        return [self.get_album(a) for a in self.albums]

    def get_album(self, a):
        ts = self.list_tracks_for_album(a)
        n = len({t["trackFileId"] for t in ts} - {0})
        return dict(super().get_album(a), title=self.names[a][0], monitored=True,
                    releaseDate="%d-01-01" % self.names[a][1], artistId=5,
                    artist={"id": 5, "artistName": "Artist", "path": self.home},
                    statistics={"trackFileCount": n, "trackCount": len(ts),
                                "totalTrackCount": len(ts)})

    def manual_import_candidates(self, folder, artist_id=None, force=False):
        return [{"path": str(p), "quality": Q} for p in Path(folder).iterdir()]


def track(n, title, secs, rec):
    return {"id": n, "title": title, "duration": secs * 1000, "trackFileId": 0,
            "foreignRecordingId": rec, "mediumNumber": 1, "absoluteTrackNumber": n}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Music"
        self.home = self.root / "Artist"
        self.dir = self.home / "Outland (1991)"
        self.dir.mkdir(parents=True)
        self.li = Lidarr(self.home)
        self.li.names = {1: ("Outland", 1991)}
        # release 11 is followed, 12 is not
        self.li.albums = {1: {
            11: [track(1, "(Interval 1)", 74, "i1"), track(2, "Confession", 180, "c")],
            12: [track(21, "Interval 1", 74, "i1")]}}
        o = self.o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(library_root_windows=self.root, qbt_category="lidarr",
                                sweep_ledger_file=None)
        o.lidarr, o.acoustid = self.li, Ears()
        o._audio_duration_seconds = secs_of
        o._names_signature = lambda d, a: sorted(p.name for p in a)
        fp = mock.patch.object(acoustid_client, "raw_fingerprint",
                               lambda p, *a: Path(p).read_text().split("|")[1:2])
        same = mock.patch.object(acoustid_client, "same_recording",
                                 lambda a, b: a == b)
        for m in (fp, same):
            m.start()
            self.addCleanup(m.stop)

    def _file(self, name, secs, rec, title, folder=None, on=None, album=0, known=True):
        p = (folder or self.dir) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("%s|%s|%s" % (secs, rec, title))
        if known:
            self.li.link(p, on, album)
        return p

    def _of(self, release, n, album=1):
        return next(t for t in self.li.albums[album][release] if t["id"] == n)

    def _outland(self):
        self._file("02 - Confession.flac", 180, "c", "Confession",
                   on=self._of(11, 2), album=1)
        return self._file("01 - (Interval 1).flac", 74, "i1", "(Interval 1)",
                          on=self._of(12, 21), album=1)


class LyingThere(Base):
    """A missing song whose file lies in the album's folder."""

    def _link(self, budget=1):
        self.seen = getattr(self, "seen", {})
        return self.o._link_lying_songs(
            self.li.get_album(1), 5, self.dir, sorted(self.dir.iterdir()),
            self.seen, [budget])

    def test_on_a_release_lidarr_does_not_follow_it_is_linked(self):
        p = self._outland()
        self.assertEqual(self.li.filed(), 1)
        self.assertIn("linked 1 missing", self._link())
        self.assertEqual(self.li.filed(), 2)
        self.assertEqual(self.li.sent[0][0]["path"], str(p))
        self.assertFalse(self.li.sent[0][0]["replaceExistingFiles"])
        self.assertEqual(self._link(), "")            # nothing left

    def test_on_no_song_it_is_linked(self):
        self._file("06 - Everything Epilogue.flac", 74, "i1", "x")
        self.assertIn("linked", self._link())

    def test_another_take_or_length_is_not(self):
        self._file("01 - (Interval 1).flac", 74, "live", "(Interval 1)")
        self._file("01 - (Interval 1).mp3", 90, "i1", "(Interval 1)")
        self.assertEqual(self._link(), "")
        self.assertEqual(self.li.sent, [])

    def test_a_file_outside_the_artists_folder_or_unknown_to_lidarr_is_not_sent(self):
        self._file("01 - (Interval 1).flac", 74, "i1", "(Interval 1)", known=False)
        self.assertEqual(self._link(), "")
        self.li.home = str(self.root / "Someone")
        self._outland()
        self.assertEqual(self._link(), "")
        self.assertEqual(self.li.sent, [])

    def test_no_budget_or_no_answer_is_no_verdict(self):
        self._outland()
        self.assertEqual(self._link(0), "")
        self.li.dead = True
        self.assertEqual(self._link(), "")
        self.assertEqual(self.seen, {})

    def _alb(self):
        return self.li.get_album(1)

    def test_it_is_not_fetched(self):
        self._outland()
        self.assertEqual([t["id"] for t in self.o._songs_lying_there(self._alb())], [1])

    def test_a_song_of_that_name_by_its_sound_is_not_fetched_either(self):
        """'Da Bomb' of 2011 has the songs of 1996 under other ids."""
        self._file("03 - Book of Rules.mp3", 180, "of 1996", "Confession")
        self.assertEqual([t["id"] for t in self.o._songs_lying_there(self._alb())], [2])

    def test_a_live_take_or_the_song_of_a_linked_file_is_fetched(self):
        self._file("01 - (Interval 1).mp3", 74, "x", "(Interval 1) (live)")
        self._file("02 - Confession.flac", 180, "c", "Confession",
                   on=self._of(11, 2), album=1)
        self.assertEqual(self.o._songs_lying_there(self._alb()), [])

    def test_the_folder_is_the_albums_by_title_and_year(self):
        for name, year in (("Da Bomb (1996)", 2011), ("Da Bomb Two (2011)", 2011)):
            self.assertFalse(Orchestrator._folder_is_album(
                name, {"title": "Da Bomb", "releaseDate": "%d-01-01" % year}))
        self.assertTrue(Orchestrator._folder_is_album(
            "Da Bomb (2011)", {"title": "Da Bomb", "releaseDate": "2011-01-01"}))

    def test_the_gap_a_search_fills_is_without_them(self):
        self.o._lying = {1: [{"id": 1}]}
        self.assertEqual(self.o._songs_missing(self._alb()), 2)
        self.assertEqual(self.o._songs_to_fetch(self._alb()), 1)


class SetAside(Base):
    """'Christmas With You' (1998): ten files, five of them its own under each
    other's names, all ten on 'The Magic of Christmas' as well."""

    def setUp(self):
        super().setUp()
        self.li.names = {1: ("Christmas With You", 1998), 2: ("The Magic of Christmas", 1999)}
        self.li.albums = {
            1: {11: [track(1, "O' Tannenbaum", 238, "tan"),
                     track(2, "Silver Bells", 201, "bells"),
                     track(3, "Hark!", 223, "hark")]},
            2: {21: [track(31, "Hark!", 223, "hark"), track(32, "O' Tannenbaum", 238, "tan"),
                     track(33, "Sleigh Ride", 211, "sleigh")]}}
        self.album = self.home / "Christmas With You (1998)"
        magic = self.home / "The Magic of Christmas (1999)"
        for n, rec, secs in ((31, "hark", 223), (32, "tan", 238), (33, "sleigh", 211)):
            self._file("%s.flac" % rec, secs, rec, rec, magic, self._of(21, n, 2), 2)

    def _filed(self, own=True):
        ps = [self._file("01 - O' Tannenbaum.flac", 223, "hark" if own else "sleigh2", "Hark!",
                         self.album, self._of(11, 1), 1),
              self._file("02 - Silver Bells.flac", 211, "sleigh", "Sleigh Ride",
                         self.album, self._of(11, 2), 1)]
        return ps

    def _whose(self, ps):
        got = self.o._album_these_files_are(
            self.li.get_album(1), [self.li.get_album(a) for a in (1, 2)],
            self.li.list_trackfiles_for_artist(5), ps)
        return (got or {}).get("title")

    def test_a_folder_with_a_song_of_its_own_under_another_name_stays(self):
        self.assertIsNone(self._whose(self._filed()))

    def test_a_folder_of_the_other_albums_songs_only_does_not(self):
        self.li.albums[1][11][2]["foreignRecordingId"] = "hark of 1998"
        self.assertEqual(self._whose(self._filed()), "The Magic of Christmas")

    def _aside(self):
        d = self.root / ".set_aside" / "Artist" / "Christmas With You (1998)"
        return [self._file("02 - O' Tannenbaum.flac", 223, "hark", "Hark!", d, known=False),
                self._file("03 - Silver Bells.flac", 238, "tan", "O' Tannenbaum", d, known=False),
                self._file("05 - Twelve Days.flac", 211, "sleigh", "Sleigh Ride", d, known=False)]

    def test_its_own_songs_are_only_named_without_a_budget(self):
        ps = self._aside()
        with self.assertLogs("orchestrator", "INFO") as log:
            self.assertEqual(self.o._bring_back_set_aside(0), 0)
        self.assertIn("would bring back 2 of the 3 file(s)", log.output[-1])
        self.assertTrue(all(p.exists() for p in ps))
        with self.assertNoLogs("orchestrator", "INFO"):
            self.o._bring_back_set_aside(0)           # said once

    def test_they_come_back_under_their_right_names(self):
        ps = self._aside()
        self.assertEqual(self.o._bring_back_set_aside(1), 1)
        self.assertEqual(sorted(p.name for p in self.album.iterdir()), [
            "Artist - Christmas With You - 01 - O' Tannenbaum.flac",
            "Artist - Christmas With You - 03 - Hark!.flac"])
        self.assertEqual([p.exists() for p in ps], [False, False, True])
        self.assertEqual(self.li.filed(1), 2)
        self.assertEqual(self.li.filed(2), 3)         # the other keeps its own

    def test_a_file_in_the_way_stays_and_so_does_the_song(self):
        ps = self._aside()
        self._file("Artist - Christmas With You - 03 - Hark!.flac", 9, "", "", self.album)
        self.o._bring_back_set_aside(1)
        self.assertEqual([p.exists() for p in ps], [True, False, True])

    def test_an_album_not_monitored_or_unknown_gets_nothing(self):
        ps = self._aside()
        with mock.patch.object(self.li, "list_albums_for_artist", return_value=[
                dict(self.li.get_album(1), monitored=False)]):
            self.assertEqual(self.o._bring_back_set_aside(1), 0)
        self.assertTrue(all(p.exists() for p in ps))


JLP = "Alanis Morissette - Jagged Little Pill [25th Anniversary Deluxe Edition] (2020)"


class AnotherRecord(Base):
    """A release that turned out to be another record than the album."""

    def test_it_is_not_taken_for_that_album_again_but_for_others(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.json")
            m = ReleaseMemory(path)
            self.assertTrue(m.is_wrong_for(13328, "AB" * 20, title=JLP, why="1995"))
            self.assertFalse(m.is_wrong_for(13328, "AB" * 20, title=JLP, why="1995"))
            m = ReleaseMemory(path)                   # after a restart
            again = {"title": JLP, "guid": "another tracker"}
            self.assertEqual(m.wrong_for(13328, again), "1995")
            self.assertEqual(m.wrong_for(37, again), "")
            self.assertEqual(m.rejected(again), "")
            self.assertEqual(m.wrong_for(13328, {"title": "Something else"}), "")

    def test_the_search_asks(self):
        self.o._relmem = ReleaseMemory(None)
        self.o._relmem.is_wrong_for(13328, title=JLP, why="1995")
        raw = {"title": JLP, "guid": "g"}
        self.assertIn("another record", self.o._release_rejected(raw, 13328))
        self.assertEqual(self.o._release_rejected(raw, 37), "")
        self.assertEqual(self.o._release_rejected(raw), "")

    def test_what_is_another_record(self):
        H = by_sound.Heard
        old = [H("1", "copy", "JLP", 37), H("2", "version", "live")]
        self.assertTrue(by_sound.another_record(old, 13328))
        self.assertFalse(by_sound.another_record(old, 37))
        self.assertFalse(by_sound.another_record([H("1", "version", "live")], 13328))
        for kind in ("gap", "unknown"):
            self.assertFalse(by_sound.another_record(old + [H("3", kind)], 13328))

    def _note(self, heard):
        o = self.o
        o._relmem = ReleaseMemory(None)
        o._grab_target_for_folder = lambda f: {"album_id": 1, "hash": "ab", "title": JLP}
        return o._note_wrong_record(Path("/downloads/x"), heard)

    def test_it_is_noted_when_its_files_are_heard(self):
        H = by_sound.Heard
        self.assertTrue(self._note([H("1", "copy", "JLP", 37)]))
        self.assertTrue(self.o._relmem.wrong_for(1, {"title": JLP}))
        self.assertFalse(self._note([H("1", "copy", "Outland", 1)]))
        self._outland()
        self.li.link(self.dir / "01 - (Interval 1).flac", self._of(11, 1), 1)
        self.assertFalse(self._note([H("1", "copy", "JLP", 37)]))   # it is complete


class Assembled(unittest.TestCase):
    """14 songs of the cast recording were planned from the album of 1995."""

    def _plan(self, is_song):
        with tempfile.TemporaryDirectory() as d:
            for n in ("04 - Ironic.mp3", "15 - Ironic (Live).mp3", "02 - Perfect.mp3"):
                Path(d, n).write_text("x")
            ix = SourceIndex(tag_reader=lambda p: (
                p.stem.split(" - ")[1], "Alanis Morissette", "Jagged Little Pill"))
            ix.add_folder(Path(d))
            ix.build_lookup()
            got = AssemblyPlanner().plan_album(
                "Alanis Morissette", "Cast", [{"id": 1, "title": "Ironic"},
                                              {"id": 2, "title": "Perfect"}], ix, is_song=is_song)
            return {m["track"]: Path(m["source"]).name for m in got["matched"]}, got["n_missing"]

    def test_by_the_title_alone_it_takes_them(self):
        self.assertEqual(self._plan(None)[1], 0)

    def test_a_file_that_is_not_the_song_is_not_planned(self):
        self.assertEqual(self._plan(lambda p, t: False), ({}, 2))
        self.assertEqual(self._plan(lambda p, t: "Live" in p)[0],
                         {"Ironic": "15 - Ironic (Live).mp3"})

    def test_the_question_is_the_harvests(self):
        o = Orchestrator.__new__(Orchestrator)
        o.cfg, o.acoustid = SimpleNamespace(), Ears()
        o.lidarr = SimpleNamespace()
        import song_harvest as SH
        src = SH.SourceFile("/x/4.mp3", "Ironic", "Alanis Morissette", "", 229000)
        track_ = {"id": 1, "title": "Ironic", "duration": 233000, "foreignRecordingId": "cast"}
        ask = o._is_song_of({"id": 13328, "artistId": 5, "artist": {}},
                            {5: {"of 1995": [("Jagged Little Pill", 229000)]}})
        for rec, ok in (("of 1995", False), ("cast", True)):
            with mock.patch.object(SH, "read_tags", return_value=src), mock.patch.object(
                    Ears, "identify_file", return_value={
                        "title": "Ironic", "score": .9, "recording_ids": [rec]}):
                self.assertEqual(ask("/x/4.mp3", track_), ok)
                self.assertFalse(ask("/x/4.mp3", dict(track_, duration=300000)))
                self.assertEqual(ask("/x/4.mp3", dict(track_, duration=245000)), ok)


class Client:
    def __init__(self, *ts):
        self.ts, self.gone, self.lists = list(ts), [], {}

    def torrents(self, category=""):
        return [t for t in self.ts if t["category"] == category]

    def files(self, h):
        return [{"name": n} for n in self.lists.get(h, ["Bette/DISC.iso"])]


class Unneeded(Base):
    """Loading torrents that nothing needs."""

    def setUp(self):
        super().setUp()
        self.now = time.time()
        self.t = {"hash": "ab", "name": "Bette", "category": "lidarr", "progress": .27,
                  "size": 1.8e9, "added_on": self.now - 9000}
        self.q = Client(self.t)
        o = self.o
        o._relmem = ReleaseMemory(None)
        o._get_qbt = lambda: self.q
        o._grab_targets = lambda: {"ab": {"album_id": 1}}
        o._queue_target_for_hash = lambda h: None
        o._remove_torrent = lambda h, **k: self.q.gone.append((h, k)) or True
        self.li.album_trackfile_media = lambda a: [(2, "FLAC")] * self.li.filed(a)
        self.li.grabbed_for = lambda h: {1}
        for n, rec in ((1, "i1"), (2, "c")):
            self._file(rec + ".flac", 1, rec, rec, on=self._of(11, n), album=1)

    def _gone(self, budget=1):
        self.q.gone = []
        self.o._drop_unneeded_loads(budget)
        return [h for h, _k in self.q.gone]

    def test_its_album_is_complete_by_now(self):
        self.assertEqual(self._gone(), ["ab"])
        self.assertFalse(self.q.gone[0][1]["blocklist"])     # a good release

    def test_it_is_only_said_without_a_budget_and_once_a_day(self):
        with self.assertLogs("orchestrator", "INFO") as log:
            self.assertEqual(self._gone(0), [])
        self.assertIn("would remove 'Bette' (27 %", log.output[0])
        with self.assertNoLogs("orchestrator", "INFO"):
            self._gone(0)

    def test_an_album_with_a_gap_or_a_lossy_file_still_needs_it(self):
        self.li.album_trackfile_media = lambda a: [(2, "FLAC"), (2, "MP3-320")]
        self.assertEqual(self._gone(), [])
        self.li.album_trackfile_media = lambda a: [(2, "FLAC")] * 2
        self._of(11, 1)["trackFileId"] = 0
        self.assertEqual(self._gone(), [])

    def test_one_fetched_for_other_albums_too_stays(self):
        for ids, gone in (({1, 47156}, []), (None, []), (set(), ["ab"])):
            self.li.grabbed_for = lambda h: ids
            self.assertEqual(self._gone(), gone)

    def test_several_albums_a_finished_one_or_another_apps_stay(self):
        self.q.lists["ab"] = ["B/One/1.flac", "B/Two/1.flac"]
        self.assertEqual(self._gone(), [])
        self.q.lists["ab"] = ["B/One/1.flac", "B/One/2.flac", "B/cover.jpg"]
        self.assertEqual(self._gone(), ["ab"])
        self.t["progress"] = 1
        self.assertEqual(self._gone(), [])
        self.t.update(progress=.5, category="tv-sonarr")
        self.assertEqual(self._gone(), [])

    def test_one_that_was_rejected_and_not_removed(self):
        """'Artifacts III': qBittorrent had not answered at the rejection."""
        self.o._grab_targets = lambda: {}
        self.assertEqual(self._gone(), [])
        self.o._relmem.reject("ab", title="Bette", why="reject:single-album")
        self.assertEqual(self._gone(), ["ab"])
        self.t["added_on"] = self.now + 60       # added again since: his
        self.assertEqual(self._gone(), [])

    def test_the_settings_default_to_saying_so(self):
        from orchestrator import OrchestratorConfig as C
        self.assertEqual((C.unneeded_loads_max_per_pass,
                          C.set_aside_return_max_per_pass), (0, 0))


class Lossless(Base):
    """"Lossless takes precedence" (the owner, 23 Dec 2026)."""

    def setUp(self):
        super().setUp()
        self.o.cfg.lossless_files_max_per_pass = 1
        self.o._release_memory = lambda: ReleaseMemory(None)
        self.mp3 = self._file("02 - Confession.mp3", 180, "c", "Confession",
                              on=self._of(11, 2), album=1)
        self.down = self.root.parent / "downloads"
        self.new = self._file("CD1 02.flac", 180, "c", "Confession", self.down, known=False)
        m = mock.patch.object(by_sound, "media", lambda p: (
            secs_of(p), p.endswith(".flac"), 16, 2, 320))
        m.start()
        self.addCleanup(m.stop)

    def _heard(self, **k):
        return [by_sound.Heard(**{**dict(
            path=str(self.new), kind="better", what="Outland", album_id=1,
            lossless=True, track_id=2, over=str(self.mp3)), **k})]

    def _file_it(self, budget=1, **k):
        return self.o._file_lossless_songs(self.down, self._heard(**k), [budget])

    def test_judge_names_the_song_and_the_lossy_file(self):
        import song_harvest as SH
        song = by_sound.Song("Confession", "c", "Outland", str(self.mp3), 180, 1, 2)
        for path, over in ((self.new, str(self.mp3)), (self.mp3, "")):
            got = by_sound.judge([SH.SourceFile(str(path), "Confession")], [song], set(),
                                 set(), self.o.acoustid.identify_file,
                                 lambda p: Path(p).read_text().split("|")[1:2],
                                 by_sound.media)[0]
            self.assertEqual((got.over, got.track_id), (over, 2 if over else 0))

    def test_it_is_filed_beside_and_nothing_goes(self):
        self.assertEqual(self._file_it(), 1)
        self.assertEqual(self.li.of("Confession"), "Outland (1991)/02 - Confession.flac")
        self.assertTrue(self.mp3.exists() and self.new.exists())
        self.assertFalse(self.li.sent[0][0]["replaceExistingFiles"])

    def test_it_is_only_said_without_a_budget(self):
        with self.assertLogs("orchestrator", "INFO") as log:
            self.assertEqual(self._file_it(0), 0)
        self.assertIn("would file 1 song(s) of 'Outland'", log.output[0])
        self.assertEqual(self.li.sent, [])

    def test_a_copy_that_does_not_read_or_sound_the_same_is_taken_away(self):
        def torn(a, b):
            Path(b).write_text("180|x|")
        with mock.patch("shutil.copyfile", torn):
            self.assertEqual(self._file_it(), 0)
        self.assertFalse(self.mp3.with_suffix(".flac").exists())
        self.assertEqual(self.li.sent, [])

    def test_a_file_that_is_there_or_a_song_that_changed_is_left(self):
        there = self.mp3.with_suffix(".flac")
        there.write_text("1|z|z")
        self.assertEqual(self._file_it(), 0)
        self.assertEqual(there.read_text(), "1|z|z")
        there.unlink()
        self._of(11, 2)["trackFileId"] = 0           # it plays another by now
        self.assertEqual(self._file_it(), 0)

    def test_the_only_lossless_take_keeps_the_folder(self):
        H = by_sound.Heard
        self.assertTrue(by_sound.spare([H("1", "copy"), H("2", "version")]))
        self.assertFalse(by_sound.spare([H("1", "copy"), H("2", "version", lossless=True)]))

    def _search(self, wanted, per_day=2, **k):
        o, self.asked = self.o, []
        o.cfg.interactive_search_state_file = self.root.parent / "interactive_search.json"
        o.cfg.lossless_search_per_day = per_day
        f = o._lossless_wanted_file()
        f.write_text(__import__("json").dumps(wanted))
        self.li.trackfile_media = lambda ids: {
            i: (2, "FLAC" if self.li.files[i]["path"].endswith("flac") else "MP3-320")
            for i in ids}
        o._isearch_one_album = lambda alb, st, q: (
            self.asked.append((alb["id"], alb["_lossless_only"])) or True)
        n = o.lossless_search_pass(None)
        return n, o._lossless_wanted()

    def test_the_lost_albums_are_searched_a_few_a_day(self):
        n, w = self._search({"1": {"tracks": [2]}})
        self.assertEqual((n, self.asked), (1, [(1, True)]))
        self.assertEqual(self._search(w)[0], 0)                      # not again so soon
        self.assertEqual(self._search({"1": {"tracks": [2]}}, 0)[0], 0)
        day = {"tried": time.time() - 60}
        self.assertEqual(self._search({"1": {"tracks": [2]}, "8": day, "9": day})[0], 0)

    def test_a_song_that_is_lossless_again_is_done(self):
        self._file_it()
        n, w = self._search({"1": {"tracks": [2]}})
        self.assertEqual((n, self.asked), (0, []))
        self.assertTrue(w["1"]["done"])

    def test_only_a_lossless_torrent_is_accepted_and_the_deselect_told(self):
        st, v = {}, Orchestrator._lossless_verdict
        lossy, flac = ({"is_lossless": x, "audio_count": 9} for x in (False, True))
        self.assertEqual(v({}, st, "AB", "accept", lossy), "accept")
        self.assertEqual(v({"_lossless_only": 1}, st, "AB", "accept", lossy),
                         "unsure:not-lossless")
        self.assertEqual(v({"_lossless_only": 1}, st, "AB", "accept", flac), "accept")
        self.assertEqual(st, {"grabs": ["ab"]})
        self._search({"1": st}, 0)
        self.assertEqual(self.o.lossless_grabs(), {"ab"})

    def test_the_deselect_leaves_it_whole(self):
        import qbt_deselect as QD
        files = [{"index": 0, "name": "A/01.flac", "size": 9, "priority": 1}]
        plan = [{"artist": "A", "album": "A", "files": files, "size": 9, "have": True,
                 "owned": True, "have_count": 1, "total": 1}]
        with mock.patch.object(QD, "plan_torrent", return_value=plan):
            for keep, n in ((None, 1), ({"ab"}, 0)):
                q = mock.Mock()
                self.assertEqual(QD.process_torrent(
                    q, None, {"hash": "AB", "name": "A"}, files=files, apply=False,
                    emit=lambda _m: None, keep_hashes=keep)[0], n)


if __name__ == "__main__":
    unittest.main()
