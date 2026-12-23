"""A finished torrent whose own files the pipeline took leaves the client,
its data stays.

The owner, 23 Dec 2026: "qbittorrent has torrents where files are deleted. at
some ponint track why the torrent is still present". Five of 52: 13 .dsf turned
into 12 .flac, one image cut into 13 songs, and three with 26 of 29, 27 of 344
and 1 of 273 songs left. 'Torrent and files are only removed together', and a
song that may still be wanted kept both."""
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import qbt_deselect as QD  # noqa: E402
from tests.test_lifecycle_zero_percent import (  # noqa: E402
    DAY, NAME, NOW, Base, _Qbt, torrent)
from tests.test_release_memory import _Lidarr, _orch  # noqa: E402
from tests.test_release_memory import _Qbt as _OQbt  # noqa: E402

HOUR = 3600.0


def files(*names, priority=1):
    return [{"name": NAME + "/" + n, "index": i, "priority": priority}
            for i, n in enumerate(names)]


class Spent(Base):
    def setUp(self):
        super().setUp()
        self.held, self.kept = [], []

    def go(self, q, budget=5, quiet=HOUR, worked=True, age=2 * HOUR, **kw):
        for dp, _d, fs in os.walk(self.folder):
            for p in [dp] + [os.path.join(dp, f) for f in fs]:
                os.utime(p, (NOW - age, NOW - age))
        return self.run_pass(
            q, plan=[], on_leftovers=lambda f, why="": self.held.append((f, why)),
            on_release=lambda h, f: self.kept.append((h, f)),
            spent_after_seconds=quiet, spent_budget=budget,
            worked_on=(lambda f: worked) if worked is not None else None, **kw)

    def q(self, *names, state="missingFiles", others=(), **kw):
        return _Qbt([torrent(state=state, size=9, **kw)] + list(others),
                    {"h1": files(*names)})

    def test_converted_split_or_partly_imported_it_leaves_its_data_stays(self):
        for on_disk, names in (
                (("01.All I Really Want.flac",), ("01.All I Really Want.dsf", "02.You Oughta Know.dsf")),
                (("Outland - 01.flac", "Outland - 02.flac"), ("Outland.flac",)),
                (("CD1/02 - b.mp3",), ("CD1/01 - a.mp3", "CD1/02 - b.mp3"))):
            with self.subTest(names[0]):
                self.setUp()
                self.make(*on_disk)
                q = self.q(*names)
                self.assertEqual(self.go(q), (1, 0))
                self.assertEqual(q.removed, [("h1", False)])       # never the data
                self.assertTrue(all((self.folder / n).exists() for n in on_disk))
                self.assertEqual(self.held[0][0], str(self.folder))
                self.assertIn("took or changed", self.held[0][1])
                self.assertEqual(self.kept, [("h1", str(self.folder))])
                self.assertTrue(any("REMOVED torrent entry" in x for x in self.lines))

    def test_a_stopped_one_with_songs_taken_leaves_too(self):
        self.make("02 - b.mp3")
        q = self.q("01 - a.mp3", "02 - b.mp3", state="stoppedUP", progress=1)
        self.assertEqual(self.go(q), (1, 0))
        self.assertEqual(q.removed, [("h1", False)])

    def test_a_whole_one_stays(self):
        self.make("01 - a.mp3", "02 - b.mp3")
        q = self.q("01 - a.mp3", "02 - b.mp3", state="forcedUP", progress=1)
        self.go(q)
        self.assertEqual((q.removed, self.held), ([], []))

    def test_a_deselected_file_that_is_not_there_is_not_missing(self):
        self.make("01 - a.mp3")
        q = _Qbt([torrent(state="forcedUP", size=9, progress=1)],
                 {"h1": files("01 - a.mp3") + files("02 - b.mp3", priority=0)})
        self.go(q)
        self.assertEqual(q.removed, [])

    def test_still_downloading_or_never_completed_stays(self):
        self.make("02 - b.mp3")
        for kw in ({"state": "forcedDL", "progress": .5, "completion_on": 0},
                   {"completion_on": 0}, {"completion_on": -1}):
            with self.subTest(kw):
                q = self.q("01 - a.mp3", "02 - b.mp3", **kw)
                self.go(q)
                self.assertEqual(q.removed, [])

    def test_a_folder_still_being_worked_on_waits(self):
        self.make("02 - b.mp3")
        q = self.q("01 - a.mp3", "02 - b.mp3")
        self.go(q, age=HOUR / 2)
        self.assertEqual(q.removed, [])

    def test_files_the_pipeline_never_touched_are_not_its_doing(self):
        self.make("02 - b.mp3")
        for worked in (False, None):
            q = self.q("01 - a.mp3", "02 - b.mp3")
            self.go(q, worked=worked)
            self.assertEqual((q.removed, self.held), ([], []))

    def test_a_disk_that_is_away_removes_nothing(self):
        self.make("02 - b.mp3")
        tv = torrent(h="tv", name="A Show S01", state="missingFiles", size=5,
                     category="tv-sonarr")
        q = self.q("01 - a.mp3", "02 - b.mp3", others=[tv])
        self.go(q)
        self.assertEqual((q.removed, self.held), ([], []))
        self.assertTrue(any("a disk may be away" in x for x in self.lines))

    def test_the_folder_gone_is_not_this_rule(self):
        q = self.q("01 - a.mp3")
        self.go(q)
        self.assertEqual((q.removed, self.held), ([("h1", False)], []))   # as before: the entry only

    def test_without_a_budget_it_is_only_said_and_once_a_day(self):
        self.make("02 - b.mp3")
        said, q = {}, self.q("01 - a.mp3", "02 - b.mp3")
        for _ in range(3):
            self.go(q, budget=0, spent_said=said)
        self.assertEqual((q.removed, self.held, self.kept), ([], [], []))
        self.assertEqual(len([x for x in self.lines if "would remove" in x]), 1)
        self.assertIn("1 of its 2 music file(s)", "".join(self.lines))

    def test_at_most_the_budget(self):
        self.make("02 - b.mp3")
        ts = [torrent(h=f"h{i}", state="missingFiles", size=9) for i in range(4)]
        q = _Qbt(ts, {t["hash"]: files("01 - a.mp3", "02 - b.mp3") for t in ts})
        self.go(q, budget=2)
        self.assertEqual(len(q.removed), 2)

    def test_no_curator_or_switched_off_changes_nothing(self):
        self.make("02 - b.mp3")
        q = self.q("01 - a.mp3", "02 - b.mp3")
        self.go(q, quiet=0)
        self.assertEqual(q.removed, [])

    def test_what_it_was_fetched_for_cannot_be_kept_it_stays(self):
        self.make("02 - b.mp3")
        q = self.q("01 - a.mp3", "02 - b.mp3")

        def boom(h, f):
            raise OSError("disk full")
        self.kept = types.SimpleNamespace(append=lambda x: boom(*x))
        self.go(q)
        self.assertEqual((q.removed, self.held), ([], []))


class FetchedFor(unittest.TestCase):
    """The folder still knows its album once the torrent has left."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.li, self.qb = _Lidarr(), _OQbt()
        self.o = _orch(tmp.name, self.li, self.qb)
        self.root = Path(self.o.cfg.watch_root or tmp.name)
        self.folder = self.root / "Betty Boo - Boomerang"

    def test_the_target_is_found_by_the_folder(self):
        self.o.record_grab_target("AB12", 5985, 327, "Betty Boo - Boomerang")
        self.assertIsNone(self.o._grab_target_for_folder(self.folder))
        self.o.keep_grab_folder("AB12", self.folder)
        for f in (self.folder, self.folder / "CD1"):
            got = self.o._grab_target_for_folder(f)
            self.assertEqual((got["album_id"], got["hash"], got["root"]),
                             (5985, "ab12", str(self.folder)))
        self.assertIsNone(self.o._grab_target_for_folder(self.root / "Betty Boo - Boomerang 2"))

    def test_lidarrs_queue_row_is_kept_too_and_no_record_is_none(self):
        self.o._queue_target_for_hash = lambda h: (
            {"album_id": 7, "artist_id": 1, "title": "x", "source": "queue"}
            if h == "cd34" else None)
        self.o.keep_grab_folder("CD34", self.folder)
        self.assertEqual(self.o._grab_target_for_folder(self.folder)["album_id"], 7)
        self.o.keep_grab_folder("ef56", self.root / "other")
        self.assertIsNone(self.o._grab_target_for_folder(self.root / "other"))

    def test_only_a_folder_the_ledger_names_was_worked_on(self):
        led = self.root / "ledger.csv"
        led.write_text("timestamp_utc,cue_path,artist\n2026-12-20,/downloads/"
                       "Betty Boo - Boomerang/CD1/x.cue,Betty\n2026-12-20,\"/downloads/"
                       "Gary Numan Outland (I.R.S., 71)/x.cue\",Gary\n", encoding="utf-8")
        self.o.cfg.ledger_file = led
        self.assertTrue(self.o.worked_on(self.folder))
        self.assertTrue(self.o.worked_on(self.root / "Gary Numan Outland (I.R.S., 71)"))
        self.assertFalse(self.o.worked_on(self.root / "Betty Boo"))
        self.assertFalse(self.o.worked_on(self.folder / "CD1"))
        self.assertFalse(self.o.worked_on("/elsewhere/Betty Boo - Boomerang"))


if __name__ == "__main__":
    unittest.main()
