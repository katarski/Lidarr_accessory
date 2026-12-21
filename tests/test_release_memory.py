"""A rejected release is never grabbed again -- also when Lidarr's blocklist
cannot hold it.

Live, 19-21 Dec 2026: '(Blues) [CD] Lowell Fulson - Reconsider Baby' was
grabbed four times and '(chanson) [CD] Edith Piaf - La vie en rose' four
times, each rejected and logged "blocklisted", while Lidarr's blocklist held
neither: the Piaf torrent was a Prowlarr add Lidarr never grabbed (its queue
DELETE with blocklist=true answers 200 and lists nothing), and Fulson's queue
row was already gone when the discard came. The same days the search grabbed
six releases Lidarr HAD blocklisted, because a grab through the API does not
check Lidarr's "Release is blocklisted" verdict."""
import inspect
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import release_memory as RM  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402

PIAF = "(chanson) [CD] Edith Piaf - La vie en rose - 1998, FLAC (image+.cue), lossless"
PIAF_H = "c0ffee" * 6 + "abcd"
FULSON = ("(Blues) [CD] Lowell Fulson - Reconsider Baby - 1992, FLAC "
          "(image+.cue), lossless")
FULSON_H = "853cfcf58ae5723d8e939b89fc5186b5ceda1f31"


class _Qbt:
    def __init__(self, torrents=()):
        self._t = list(torrents)
        self.removed = []

    def torrents(self, category=""):
        return list(self._t)

    def lookup(self, h):
        return True, next((t for t in self._t
                           if str(t.get("hash")).lower() == str(h).lower()), None)

    def remove(self, h, delete_files=False):
        self.removed.append((h, delete_files))
        self._t = [t for t in self._t if t.get("hash") != h]
        return True


class _Lidarr:
    def __init__(self, rows=(), grabbed=False):
        self.failure_generation = 0
        self.rows, self.grabbed = list(rows), grabbed
        self.removed = []

    def queue_list(self):
        return list(self.rows)

    def queue_remove(self, i, remove_from_client=False, blocklist=False):
        self.removed.append((i, remove_from_client, blocklist))
        self.rows = [r for r in self.rows if r.get("id") != i]
        return True                         # Lidarr answers 200 either way

    def grabbed_download(self, h):
        return self.grabbed

    def list_albums_for_artist(self, aid):
        return []

    def available(self):
        return True


def _orch(state_dir, lidarr, qbt):
    o = Orchestrator.__new__(Orchestrator)
    o.cfg = SimpleNamespace(
        sweep_ledger_file=str(Path(state_dir) / "sweep_seen.json"),
        qbt_category="lidarr", watch_root=Path(state_dir),
        interactive_search_require_lossless=True,
        interactive_search_min_title_ratio=0.45,
        interactive_search_min_seeders=1,
        interactive_search_refuse_unofficial=True,
        interactive_search_max_candidates=1000,
        interactive_search_dry_run=False)
    o.lidarr = lidarr
    o._get_qbt = lambda: qbt
    return o


def _rel(title, guid, seeders=5, **extra):
    r = {"protocol": "torrent", "guid": guid, "indexerId": 1, "title": title,
         "seeders": seeders, "leechers": 0,
         "quality": {"quality": {"name": "FLAC"}}}
    r.update(extra)
    return r


class MemoryItself(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "rejected_releases.json")

    def test_a_rejection_known_only_by_hash_learns_its_title_from_the_grab(self):
        m = RM.ReleaseMemory(self.path)
        m.note_grab(FULSON_H, "1_https://rutracker/t/1", FULSON)
        self.assertEqual(m.rejected(title=FULSON), "")
        m.reject(FULSON_H, why="held discard")
        # Another process / a restart reads the same file.
        m2 = RM.ReleaseMemory(self.path)
        self.assertEqual(m2.rejected(thash=FULSON_H.upper()), "hash")
        self.assertEqual(m2.rejected(guid="1_https://rutracker/t/1"), "guid")
        # Lidarr's and Prowlarr's copies of the title differ in punctuation.
        self.assertEqual(m2.rejected(
            {"title": "(Blues) [CD] Lowell Fulson - Reconsider Baby - 1992, "
                      "FLAC (image+.cue) lossless", "guid": "other"}), "title")
        self.assertEqual(m2.rejected(
            {"title": "(Blues) [CD] Lowell Fulson - Hold On - 1992, FLAC",
             "guid": "x"}), "")

    def test_a_magnet_result_matches_by_its_infohash(self):
        m = RM.ReleaseMemory(None)
        m.reject(PIAF_H)
        self.assertEqual(m.rejected(
            {"guid": "magnet:?xt=urn:btih:%s&dn=x" % PIAF_H.upper(),
             "title": "something else entirely"}), "hash")

    def test_an_entry_ages_out_and_a_short_title_identifies_nothing(self):
        now = [1_000_000.0]
        m = RM.ReleaseMemory(self.path, ttl_days=10, now=lambda: now[0])
        self.assertFalse(m.reject(title="Hits"))         # too short to be a key
        m.reject(title=PIAF)
        self.assertEqual(m.rejected(title=PIAF), "title")
        now[0] += 11 * 86400
        self.assertEqual(m.rejected(title=PIAF), "")

    def test_an_unreadable_file_is_not_fatal(self):
        Path(self.path).write_text("{not json", encoding="utf-8")
        m = RM.ReleaseMemory(self.path)
        self.assertEqual(m.rejected(title=PIAF), "")
        m.reject(title=PIAF)
        self.assertEqual(RM.ReleaseMemory(self.path).rejected(title=PIAF), "title")


class ProwlarrGrabLidarrNeverGrabbed(unittest.TestCase):
    """Edith Piaf: added through Prowlarr, refused at the import, removed with
    a 'blocklist' Lidarr could not apply -- then found again by Prowlarr."""

    def test_the_rejected_release_is_not_ranked_again_even_after_a_restart(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        row = {"id": 1216391755, "downloadId": PIAF_H.upper(), "title": "Piaf",
               "albumId": None}
        lid = _Lidarr([row], grabbed=False)
        q = _Qbt([{"hash": PIAF_H, "name": "Piaf", "category": "lidarr",
                   "content_path": tmp.name + "/Piaf"}])
        o = _orch(tmp.name, lid, q)
        alb = {"id": 7, "artistId": 3, "title": "La Vie En Rose"}
        found = [_rel(PIAF, "prowlarr-guid-1")]
        self.assertEqual(len(o._rank_releases(
            found, "Edith Piaf", "La Vie En Rose", [], album_rec=alb)), 1)
        o._note_grab(PIAF_H, "prowlarr-guid-1", PIAF)
        with self.assertLogs("orchestrator", "INFO") as logs:
            self.assertTrue(o._remove_torrent(PIAF_H, delete_files=True,
                                              blocklist=True, why=" (test)"))
        self.assertEqual(q.removed, [(PIAF_H, True)])
        removed_line = [m for m in logs.output if "removed torrent" in m][0]
        self.assertNotIn("(blocklisted)", removed_line)
        self.assertIn("not on Lidarr's blocklist", removed_line)
        self.assertIs(o._release_memory().lidarr_took(PIAF_H), False)
        # Prowlarr finds it again, under a new guid.
        again = [_rel(PIAF, "prowlarr-guid-2")]
        self.assertEqual(o._rank_releases(
            again, "Edith Piaf", "La Vie En Rose", [], album_rec=alb), [])
        o2 = _orch(tmp.name, _Lidarr(), _Qbt())
        self.assertEqual(o2._rank_releases(
            again, "Edith Piaf", "La Vie En Rose", [], album_rec=alb), [])


class QueueRowAlreadyGone(unittest.TestCase):
    """Lowell Fulson: grabbed by the artist-scope search, its import-failed
    queue row dropped, then discarded from the held list days later."""

    def test_a_discard_with_no_queue_row_is_remembered_and_said_truthfully(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        wr = str(Path(tmp.name).resolve()).replace("\\", "/")
        folder = wr + "/THE WORLD OF LOWELL FULSON"
        lid = _Lidarr([], grabbed=True)
        q = _Qbt([{"hash": FULSON_H, "name": "THE WORLD OF LOWELL FULSON",
                   "category": "lidarr", "content_path": folder,
                   "save_path": wr}])
        o = _orch(tmp.name, lid, q)
        o._note_grab(FULSON_H, "1_https://rutracker/t/1", FULSON)
        msg = o._discard_torrent_for_folder(Path(folder))
        self.assertEqual(q.removed, [(FULSON_H, True)])
        self.assertNotIn("blocklisted", msg)
        self.assertIn("will not grab it again", msg)
        missing = [("Reconsider Baby", 15, 47202)]
        rel = _rel(FULSON, "1_https://rutracker/t/1", artistName="Lowell Fulson")
        self.assertEqual(o._rank_artist_releases(
            [rel], "Lowell Fulson", missing, [], artist_id=745), [])
        fresh = _orch(tempfile.mkdtemp(dir=tmp.name), _Lidarr(), _Qbt())
        self.assertEqual(len(fresh._rank_artist_releases(
            [rel], "Lowell Fulson", missing, [], artist_id=745)), 1)

    def test_a_release_lidarr_really_blocklisted_still_says_so(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        row = {"id": 5, "downloadId": FULSON_H.upper(), "title": FULSON}
        lid = _Lidarr([row], grabbed=True)
        q = _Qbt([{"hash": FULSON_H, "name": "F", "category": "lidarr",
                   "content_path": tmp.name + "/F"}])
        o = _orch(tmp.name, lid, q)
        with self.assertLogs("orchestrator", "INFO") as logs:
            self.assertTrue(o._remove_torrent(FULSON_H, blocklist=True))
        self.assertEqual(lid.removed, [(5, False, True)])
        self.assertTrue(any("(blocklisted)" in m for m in logs.output))
        self.assertIs(o._release_memory().lidarr_took(FULSON_H), True)
        self.assertEqual(o._reap_note(FULSON_H),
                         " and removed + blocklisted the torrent")


class LidarrsOwnBlocklistIsHonoured(unittest.TestCase):
    def test_a_release_lidarr_marks_blocklisted_is_never_ranked(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        o = _orch(tmp.name, _Lidarr(), _Qbt())
        title = "Counting Crows - This Desert Life (1999 Rock) [Flac 16-44]"
        alb = {"id": 6593, "artistId": 2, "title": "This Desert Life"}
        ok = _rel(title, "g1", artistName="Counting Crows")
        bl = _rel(title, "g1", artistName="Counting Crows",
                  rejections=["Release is blocklisted"])
        self.assertEqual(len(o._rank_releases(
            [ok], "Counting Crows", "This Desert Life", [], album_rec=alb)), 1)
        self.assertEqual(o._rank_releases(
            [bl], "Counting Crows", "This Desert Life", [], album_rec=alb), [])
        disco = "Macy Gray - Discography (1999-2018) (320) [DJ]"
        rel = _rel(disco, "g2", artistName="Macy Gray",
                   rejections=[{"reason": "Release is blocklisted"}])
        self.assertEqual(o._rank_artist_releases(
            [rel], "Macy Gray", [("Big", 12, 5361)], [], artist_id=9), [])


class WrongGrabGoesThroughTheOneRemover(unittest.TestCase):
    def test_reject_wrong_grab_never_lets_lidarr_remove_from_the_client(self):
        src = inspect.getsource(Orchestrator._reject_wrong_grab)
        self.assertNotIn("remove_from_client=True", src)
        self.assertIn("self._remove_torrent(", src)


if __name__ == "__main__":
    unittest.main()
