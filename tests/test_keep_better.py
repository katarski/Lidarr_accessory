"""No ManualImport puts a file over a better one.

On 23 Dec 2026 an MP3 folder of 22 songs replaced the 18 FLACs of a complete
album: Lidarr only said "Has unmatched tracks", and the import deletes the
file a track has whatever its quality."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lidarr as L  # noqa: E402

MP3_128, MP3_320, FLAC = 1, 4, 6
HOME = "/music/Music/Barry Manilow"


class _Client(L.LidarrClient):
    """Album 17: track 1 held as `have`, track 2 without a file."""

    def __init__(self, have=FLAC, fail="", home=HOME):
        self.failure_generation = 0
        self.posted, self.have, self.fail, self.home = [], have, fail, home

    def _get(self, path, **kw):
        if self.fail and self.fail in path:
            self.failure_generation += 1
            raise OSError("Lidarr is away")
        if "/album/" in path:
            return {"id": 17, "title": "Seventies",
                    "artist": {"path": self.home, "qualityProfileId": 1},
                    "releases": [{"id": 5, "monitored": True}]}
        if "qualityprofile" in path:
            return {"items": [
                {"quality": {"id": MP3_128}},
                {"items": [{"quality": {"id": MP3_320}}]},
                {"items": [{"quality": {"id": FLAC}}]}]}
        if "trackfile" in path:
            return [{"id": 900, "quality": {"quality": {"id": self.have}}}]
        return [{"id": 1, "hasFile": True, "trackFileId": 900},
                {"id": 2, "hasFile": False, "trackFileId": 0}]

    def _post(self, path, payload):
        self.posted.append([f["path"] for f in payload["files"]])
        return {"id": 99}

    def manual_import_candidates(self, *a, **kw):
        return [dict(_item(1, MP3_320), albumReleaseId=5,
                     album={"id": 17, "artistId": 4})]


def _item(track, q, path="/downloads/x/01.mp3"):
    return {"path": path, "artist": {"id": 4}, "album": {"id": 17},
            "albumRelease": {"id": 5}, "tracks": [{"id": track}],
            "quality": {"quality": {"id": q}}}


def _file(tracks, q, path="/downloads/x/01.mp3"):
    return {"path": path, "artistId": 4, "albumId": 17, "albumReleaseId": 5,
            "trackIds": tracks, "quality": {"quality": {"id": q}}}


class KeepBetter(unittest.TestCase):

    def test_no_way_in_takes_an_mp3_over_a_flac(self):
        c = _Client()
        self.assertIsNone(c.manual_import_apply([_item(1, MP3_320)]))
        self.assertIsNone(c.manual_import_apply_files([_file([1], MP3_320)]))
        self.assertIsNone(c.manual_import_positional(
            [_item(1, MP3_320)], [{"id": 1}], 17, 5, 4))
        self.assertEqual(c.manual_import_folder("/downloads/x"), (None, 0, []))
        self.assertEqual(c.posted, [])

    def test_the_missing_song_of_the_same_folder_is_sent(self):
        c = _Client()
        self.assertEqual(c.manual_import_apply(
            [_item(1, MP3_320), _item(2, MP3_320, "/downloads/x/02.mp3")]), 99)
        self.assertEqual(c.posted, [["/downloads/x/02.mp3"]])

    def test_better_and_equal_are_sent(self):
        for have, q in ((MP3_320, FLAC), (MP3_320, MP3_320), (FLAC, FLAC),
                        (MP3_128, MP3_320)):
            self.assertEqual(
                _Client(have).manual_import_apply_files([_file([1], q)]), 99)

    def test_worse_mp3_over_better_mp3_is_not_sent(self):
        c = _Client(MP3_320)
        self.assertIsNone(c.manual_import_apply_files([_file([1], MP3_128)]))

    def test_a_file_of_two_songs_counts_for_both(self):
        self.assertIsNone(
            _Client().manual_import_apply_files([_file([2, 1], MP3_320)]))

    def test_a_quality_nobody_knows_is_not_better(self):
        self.assertIsNone(_Client().manual_import_apply_files([_file([1], 77)]))
        f = dict(_file([1], 0), quality=None)
        self.assertIsNone(_Client().manual_import_apply_files([f]))

    def test_a_file_in_the_artists_own_folder_is_the_callers_matter(self):
        # _link_songs: the right recording as MP3 over a wrong one as FLAC.
        f = _file([1], MP3_320, HOME + "/Seventies (2007)/01.mp3")
        self.assertEqual(_Client().manual_import_apply_files([f]), 99)
        other = _file([1], MP3_320, HOME + " Jr/01.mp3")
        self.assertIsNone(_Client().manual_import_apply_files([other]))

    def test_an_outage_sends_nothing(self):
        for part in ("/album/", "/track", "trackfile", "qualityprofile"):
            c = _Client(fail=part)
            self.assertIsNone(
                c.manual_import_apply_files([_file([1], FLAC)]), part)
            self.assertEqual(c.posted, [])

    def test_an_album_without_files_needs_no_quality(self):
        c = _Client(fail="qualityprofile")
        self.assertEqual(c.manual_import_apply_files([_file([2], MP3_128)]), 99)


if __name__ == "__main__":
    unittest.main()
