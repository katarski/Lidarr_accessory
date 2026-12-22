"""An empty album that is song for song a complete album of the same title is
not searched: MusicBrainz lists some records twice (Jane Monheit 'Never Never
Land' 2000 and 2002; Arielle Dombasle 'Empire'), and the empty entry was
grabbed again every 12 hours."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402

ARTIST = {"id": 5, "artistName": "Jane Monheit", "added": "2020-01-01T00:00:00Z"}


def _album(i, title, have, total, released="2000-01-01T00:00:00Z"):
    return {"id": i, "title": title, "artistId": 5, "artist": ARTIST,
            "releaseDate": released, "albumType": "Album", "secondaryTypes": [],
            "statistics": {"trackFileCount": have, "trackCount": total,
                           "totalTrackCount": total}}


def _tracks(titles, have, ids=None, secs=200):
    return [{"id": 100 + n, "title": t, "duration": (secs + n) * 1000,
             "hasFile": have, "foreignRecordingId": (ids or {}).get(n, "")}
            for n, t in enumerate(titles)]


class OwnedTwin(unittest.TestCase):

    def run_pass(self, albums, tracks, missing):
        searched, artist_fill = [], []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        o = Orchestrator.__new__(Orchestrator)
        o.cfg = SimpleNamespace(
            interactive_search_min_missing_days=1, interactive_search_dry_run=False,
            interactive_search_cooldown_seconds=3600,
            interactive_search_max_albums_per_pass=10,
            interactive_search_artist_level=True,
            interactive_search_state_file=Path(tmp.name) / "s.json")
        o.lidarr = SimpleNamespace(
            failure_generation=0, available=lambda: True,
            wanted_missing=lambda: [a for a in albums if a["id"] in missing],
            queue_list=lambda: [],
            list_albums_for_artist=lambda aid: albums,
            list_tracks_for_album=lambda i: tracks[i])
        o._not_an_album_reason = lambda *a: ""
        o._isearch_one_album = lambda alb, st, qbt: searched.append(alb["id"]) or False
        o._try_artist_fill = lambda aid, name, gaps, bl, qbt, st=None: (
            artist_fill.extend(g[2] for g in gaps) or False)
        o.state = {}
        o._load_isearch_state = lambda: o.state
        o._save_isearch_state = lambda st: None
        o.interactive_search_pass()
        self.o = o
        return searched, artist_fill

    def test_the_same_recordings_are_not_searched(self):
        songs = ["Never Let Me Go", "Save Your Love for Me", "My Foolish Heart"]
        rec = {n: "rec%d" % n for n in range(3)}
        albums = [_album(47996, "Never Never Land", 3, 3),
                  _album(48008, "Never Never Land", 0, 3),
                  _album(48010, "Taking a Chance on Love", 0, 3)]
        tracks = {47996: _tracks(songs, True, rec),
                  48008: _tracks(songs, False, rec, secs=900),
                  48010: _tracks(["A", "B", "C"], False)}
        searched, fill = self.run_pass(albums, tracks, {48008, 48010})
        self.assertEqual(searched, [48010])
        self.assertEqual(fill, [48010])     # nor is it a gap of the artist
        self.assertEqual(self.o.state["48008"]["owned_as"], 47996)

    def test_same_songs_of_the_same_length_are_the_same_record(self):
        a = ["Hells Bells", "Given the Dog a Bone", "Back in Black"]
        b = ["Hells Bells", "Givin the Dog a Bone", "Back in Black"]
        albums = [_album(6651, "Back in Black", 3, 3),
                  _album(47815, "Back in Black", 0, 3)]
        tracks = {6651: _tracks(a, True), 47815: _tracks(b, False, secs=203)}
        self.assertEqual(self.run_pass(albums, tracks, {47815})[0], [])

    def test_another_record_of_that_title_is_searched(self):
        songs = ["Hells Bells", "Shoot to Thrill", "Back in Black"]
        for other, secs, have in (
                (["Intro", "Tear Down the Walls", "Rock With You"], 200, 3),
                (songs, 260, 3),                 # live takes: other lengths
                (songs + ["Bonus"], 200, 3),     # a song the owned one lacks
                (songs, 200, 2)):                # the other is incomplete
            albums = [_album(1, "Back in Black", have, 3),
                      _album(2, "Back in Black", 0, len(other))]
            tracks = {1: _tracks(songs, True), 2: _tracks(other, False, secs=secs)}
            self.assertEqual(self.run_pass(albums, tracks, {2})[0], [2],
                             (other, secs, have))


if __name__ == "__main__":
    unittest.main()
