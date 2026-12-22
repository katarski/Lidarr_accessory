"""Files are paired with tracks by song title, never onto a track that already
has a file, and a folder whose titles contradict the album imports nothing."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from orchestrator import Orchestrator  # noqa: E402


class _Lidarr:
    def __init__(self, tracks):
        self.tracks = tracks
        self.applied = None

    def get_album(self, album_id):
        return {"id": album_id, "title": "Album",
                "releases": [{"id": 7, "monitored": True}]}

    def list_tracks_for_release(self, album_id, rid):
        return self.tracks

    def list_tracks_for_album(self, album_id):
        return self.tracks

    def manual_import_candidates(self, folder, artist_id=None):
        return [{"path": str(p), "quality": {"q": 1}} for p in self.files]

    def windows_to_lidarr(self, p):
        return str(p)

    def manual_import_apply_files(self, items, import_mode="move"):
        self.applied = items
        return 99


def _tracks(titles, filled=(), per_disc=None):
    out = []
    for i, title in enumerate(titles, 1):
        md, tn = per_disc[i - 1] if per_disc else (1, i)
        out.append({"id": 100 + i, "title": title, "mediumNumber": md,
                    "trackNumber": tn, "hasFile": i in filled})
    return out


def _orch(tracks, files, tags=None, numbers=None):
    o = Orchestrator.__new__(Orchestrator)
    o.cfg = type("C", (), {"verify_track_titles_accept": 0.60,
                           "verify_track_titles_reject": 0.25})()
    o.lidarr = _Lidarr(tracks)
    o.lidarr.files = files
    tags = tags or {}
    numbers = numbers or {}
    o._tag_title = lambda p: tags.get(p.name, "")
    o._tag_disc_and_track = lambda p: numbers.get(p.name, (0, 0))
    return o


def _run(o, files):
    o.lidarr.applied = None
    o._import_library_folder_by_tracknumber({"id": 1, "title": "Album"}, 5, files)
    return {Path(i["path"]).name: i["trackIds"][0] for i in (o.lidarr.applied or [])}


class Pairing(unittest.TestCase):
    def test_another_records_songs_are_not_filed_by_their_numbers(self):
        blue = ["Mellow My Mind", "Someday in My Life", "Sad Old Red", "Blue"]
        files = [Path("/d/CD 2/%02d - %s.flac" % (i, t)) for i, t in enumerate(
            ["King Bee", "Rainin' in My Heart", "Scratch My Back", "Te-Ni-Nee-Ni-Nu"], 1)]
        o = _orch(_tracks(blue), files,
                  numbers={f.name: (2, i) for i, f in enumerate(files, 1)})
        self.assertEqual(_run(o, files), {})

    def test_a_track_that_has_a_file_is_never_a_target(self):
        titles = ["Coming Home", "Dust My Broom", "The Sky Is Crying"]
        files = [Path("/d/%02d - %s.flac" % (i, t)) for i, t in enumerate(titles, 1)]
        o = _orch(_tracks(titles, filled={1, 3}), files)
        self.assertEqual(_run(o, files), {"02 - Dust My Broom.flac": 102})

    def test_a_gap_stays_a_gap(self):
        titles = ["One", "Two", "Three", "Four", "Five", "Six"]
        have = [t for t in titles if t != "Four"]
        files = [Path("/d/%02d - %s.mp3" % (i, t)) for i, t in enumerate(have, 1)]
        o = _orch(_tracks(titles), files,
                  numbers={f.name: (1, i) for i, f in enumerate(files, 1)})
        got = _run(o, files)
        self.assertEqual(got["04 - Five.mp3"], 105)
        self.assertNotIn(104, got.values())

    def test_equal_titles_are_told_apart_by_number(self):
        titles = ["Intro", "That's All", "Middle", "That's All"]
        files = [Path("/d/%02d - %s.flac" % (i, t)) for i, t in enumerate(titles, 1)]
        o = _orch(_tracks(titles, per_disc=[(1, 1), (1, 2), (2, 1), (2, 2)]), files,
                  numbers={f.name: (0, i) for i, f in enumerate(files, 1)})
        got = _run(o, files)
        self.assertEqual(got["02 - That's All.flac"], 102)
        self.assertEqual(got["04 - That's All.flac"], 104)

    def test_a_version_never_goes_in_as_another_version(self):
        # Safri Duo / Episode II: flac and mp3 of each song in the album's
        # folders, some tracks filled. Brackets are dropped from the key.
        titles = ["Everything", "Everything (Epilogue)", "Sweet Freedom (radio version)",
                  "Sweet Freedom (extended club version)", "Baya Baya",
                  "Baya Baya (ATFC's Dawn vocal)", "Everything (DJ Asle Deep Dub edit)"]
        names = ["Everything (Epilogue).flac", "Everything (Epilogue).mp3",
                 "Sweet Freedom.flac", "Baya Baya.flac", "Everything.flac",
                 "Baya Baya (ATFCs Dawn vocal).mp3"]
        files = [Path("/d/%s" % n) for n in names]
        o = _orch(_tracks(titles, filled={1, 3, 5}), files,
                  tags={n: n.rsplit(".", 1)[0] for n in names})
        self.assertEqual(_run(o, files), {"Everything (Epilogue).flac": 102,
                                          "Baya Baya (ATFCs Dawn vocal).mp3": 106})
        # The number still tells versions apart where the title does not.
        o = _orch(_tracks(titles, filled={1, 3, 5}), files[4:5],
                  tags={"Everything.flac": "Everything"},
                  numbers={"Everything.flac": (1, 7)})
        self.assertEqual(_run(o, files[4:5]), {"Everything.flac": 107})

    def test_a_version_spelt_out_stands_above_the_number(self):
        # The Beatles (2018): the Esher demos are filed, a second copy of one
        # is numbered 1 like the 2018 mix.
        files = [Path("/d/01 - Back in the U.S.S.R. (Esher demo).flac"),
                 Path("/d/02 - Dear Prudence.flac")]
        tracks = _tracks(["Back in the U.S.S.R. (2018 mix)", "Dear Prudence (2018 mix)",
                          "Back in the U.S.S.R. (Esher demo)",
                          "Dear Prudence (Esher demo)"], filled={3, 4})
        o = _orch(tracks, files,
                  tags={f.name: f.stem.split(" - ", 1)[1] for f in files},
                  numbers={f.name: (1, i) for i, f in enumerate(files, 1)})
        self.assertEqual(_run(o, files), {files[1].name: 102})

    def _lengths(self, titles, secs, files, filled=()):
        tracks = _tracks(titles, filled=filled)
        for t, s in zip(tracks, secs):
            t["duration"] = s * 1000
        o = _orch(tracks, [Path("/d/" + n) for n in files])
        o._audio_duration_seconds = lambda p: files[p.name]
        o.lidarr.applied = None
        o._import_library_folder_by_tracknumber(
            {"id": 1, "title": "Album"}, 5, [Path("/d/" + n) for n in files],
            length_tolerance=5.0)
        return {Path(i["path"]).name: i["trackIds"][0]
                for i in (o.lidarr.applied or [])}

    def test_a_file_of_another_length_is_not_the_song(self):
        # Episode II: 'Everything' lies there once more, tagged '(Epilogue)'.
        titles = ["Everything", "Everything (Epilogue)", "Crazy Benny", "Adagio"]
        self.assertEqual(self._lengths(titles, [361, 157, 200, 0], {
            "02 - Everything (Epilogue).flac": 361.8,
            "02 - Everything (Epilogue).mp3": 158.0,
            "03 - Crazy Benny.mp3": 201.0,
            "04 - Adagio.mp3": 300.0}, filled={1}),       # length not known
            {"02 - Everything (Epilogue).mp3": 102, "03 - Crazy Benny.mp3": 103,
             "04 - Adagio.mp3": 104})

    def test_a_folder_named_one_song_off_is_not_filed(self):
        # Da Bomb (2011): every file bears the title of the song before it.
        titles = ["Speak", "Book of Rules", "Romance", "Rockers", "What I See", "Reggae"]
        secs = [240, 207, 215, 223, 253, 230]
        files = {"%02d - %s.mp3" % (i, t): float(s) for i, (t, s) in enumerate(
            zip(titles, [240, 215, 223, 253, 230, 212]), 1)}
        self.assertEqual(self._lengths(titles, secs, files), {})

    def test_a_plain_title_is_the_first_version(self):
        files = [Path("/d/Song.flac")]
        o = _orch(_tracks(["Song (album version)", "Song (live)"]), files,
                  tags={"Song.flac": "Song"})
        self.assertEqual(_run(o, files), {"Song.flac": 101})

    def test_a_wrong_tag_loses_to_a_right_filename(self):
        titles = ["I Know You Can Feel It", "A Question of Trust"]
        files = [Path("/d/NIN - TRON - 01 - I Know You Can Feel It.flac"),
                 Path("/d/NIN - TRON - 02 - A Question of Trust.flac")]
        o = _orch(_tracks(titles, filled={1}), files,
                  tags={files[1].name: "I Know You Can Feel It"})
        self.assertEqual(_run(o, files), {files[1].name: 102})

    def test_untitled_files_go_by_number_only_when_the_folder_is_this_album(self):
        titles = ["Alpha", "Beta", "Gamma"]
        files = [Path("/d/Track %02d.wav" % i) for i in (1, 2, 3)]
        nums = {f.name: (1, i) for i, f in enumerate(files, 1)}
        o = _orch(_tracks(titles), files, numbers=nums)
        self.assertEqual(len(_run(o, files)), 3)          # count is the release's
        o = _orch(_tracks(titles + ["Delta"]), files, numbers=nums)
        self.assertEqual(_run(o, files), {})              # no evidence at all

    def test_a_song_whose_title_is_a_number_is_filed(self):
        # '0=2' was downloaded with its whole album three times and never filed
        titles = ["4:17 am", "0=2", "LOE", "ZIM", "VTA", "0", "5:45 am"]
        files = [Path("/d/%02d %s.flac" % (i, t.replace(":", "_")))
                 for i, t in enumerate(titles, 1)]
        tags = {f.name: t for f, t in zip(files, titles)}
        numbers = {f.name: (1, i) for i, f in enumerate(files, 1)}
        o = _orch(_tracks(titles, filled=(1, 3, 4, 5, 6, 7)), files, tags, numbers)
        self.assertEqual(_run(o, files), {"02 0=2.flac": 102})
        # Chic's '26' alone, from a folder where the library has the rest
        chic = ["Open Up", "Real People", "I Loved You More", "I Got Protection",
                "Rebels Are We", "Chip Off the Old Block", "26"]
        f = Path("/d/Chic - Real People - 07 - 26.flac")
        o = _orch(_tracks(chic, filled=range(1, 7)), [f], {f.name: "26"},
                  {f.name: (1, 7)})
        self.assertEqual(_run(o, [f]), {f.name: 107})

    def test_a_title_that_stands_in_brackets_is_a_title(self):
        # Gary Numan's 'Outland', 15 of 18 with all 18 files in its folder
        titles = ["(Interval 1)", "Confession", "My World Storm",
                  "(Interval 2)", "Outland"]
        names = ["Gary Numan - Outland - %02d - %s.flac" % (i, t)
                 for i, t in enumerate(titles, 1)]
        files = [Path("/d/" + n) for n in names]
        for tags in ({}, dict(zip(names, titles))):
            with self.subTest(tags=bool(tags)):
                o = _orch(_tracks(titles, filled=(2, 3, 5)), files, tags)
                self.assertEqual(_run(o, files), {names[0]: 101, names[3]: 104})

    def test_a_title_written_without_its_brackets_is_that_title(self):
        # Safri Duo's 'Everything Epilogue' is 'Everything (Epilogue)'
        titles = ["Everything", "Everything (Epilogue)",
                  "Everything (DJ Asle Deep Dub edit)", "Snakefood"]
        f = Path("/d/06 - Everything Epilogue.flac")
        o = _orch(_tracks(titles, filled=(1, 3, 4)), [f])
        self.assertEqual(_run(o, [f]), {f.name: 102})
        o = _orch(_tracks(titles, filled=(1, 2, 4)), [f])       # it has its file
        self.assertEqual(_run(o, [f]), {})
        # merely alike is not equal: no guess between a song's versions
        f = Path("/d/06 - Everything Epilog.flac")
        o = _orch(_tracks(titles, filled=(1, 3, 4)), [f])
        self.assertEqual(_run(o, [f]), {})

    def test_a_number_that_is_not_the_songs_title_names_nothing(self):
        # tagged with its track number: number 7 is not the song called '7'
        titles = ["7", "One", "Two", "Three", "Four", "Five", "Six"]
        f = Path("/d/07.flac")
        o = _orch(_tracks(titles), [f], {f.name: "7"}, {f.name: (1, 7)})
        self.assertEqual(_run(o, [f]), {})
        # a number in the file's name alone, and one no song is called
        f = Path("/d/1-07.flac")
        o = _orch(_tracks(titles), [f], {}, {})
        self.assertEqual(_run(o, [f]), {})
        o = _orch(_tracks(titles), [f], {f.name: "26"}, {f.name: (1, 3)})
        self.assertEqual(_run(o, [f]), {})

    def test_a_transliterated_folder_meets_cyrillic_metadata(self):
        titles = ["Ветрове", "Стари мой приятелю", "Панаири"]
        files = [Path("/d/%02d - %s.mp3" % (i, t)) for i, t in enumerate(
            ["Vetrove", "Stari moi priyatelyu", "Panairi"], 1)]
        o = _orch(_tracks(titles), files)
        self.assertEqual(len(_run(o, files)), 3)


class GrabTarget(unittest.TestCase):
    def test_our_own_record_still_needs_the_songs_to_agree(self):
        o = _orch(_tracks(["Blue", "Sad Old Red"]), [])
        o._best_release_title_coverage = lambda files, aid: (0.0, 0, 2)
        o._align_release_to_disk = lambda *a, **k: None
        called = []
        o._import_library_folder_by_tracknumber = lambda *a: called.append(1)
        files = [Path("/d/01 - King Bee.flac"), Path("/d/02 - Shake Your Hips.flac")]
        ok = o._import_grab_target(Path("/d"), Path("/d"), files,
                                   {"album_id": 1, "artist_id": 5,
                                    "source": "recorded"}, "test")
        self.assertFalse(ok)
        self.assertEqual(called, [])


class PositionalNeedsAnExactRelease(unittest.TestCase):
    """orch2 F10 / loops F8: positional pairing took the closest release
    within +/-1, flipped the album to it and refreshed the artist, and only
    then was refused for the count mismatch -- every pass, for the same
    albums. It now takes an exact release, decided before any write."""

    class Lid:
        def __init__(self, releases, rows_by_release, files=11):
            self.releases = releases
            self.rows = rows_by_release
            self.cands = [{"path": "/music/A/%02d.flac" % i}
                          for i in range(1, files + 1)]
            self.writes = []

        def windows_to_lidarr(self, p):
            return str(p)

        def manual_import_candidates(self, path, artist_id=None, force=False):
            return list(self.cands)

        def get_album(self, album_id):
            return {"id": album_id, "releases": self.releases,
                    "statistics": {"trackFileCount": 0}}

        def list_tracks_for_release(self, album_id, rid):
            return self.rows.get(rid, [])

        def find_release_matching_track_count(self, album_id, n):
            # the real +/-1 pick, which the positional paths used to call
            import lidarr
            return lidarr.LidarrClient.find_release_matching_track_count(
                self, album_id, n)

        def list_tracks_for_album(self, album_id):
            return [t for r in self.releases if r.get("monitored")
                    for t in self.rows.get(r["id"], [])]

        def set_album_monitored_release(self, album_id, rid, **kw):
            self.writes.append(("release", rid))
            return True

        def refresh_artist(self, aid):
            self.writes.append(("refresh", aid))
            return None

        def manual_import_positional(self, cands, tracks, album_id, rid, aid):
            self.writes.append(("import", rid, len(cands), len(tracks)))
            return 99 if len(cands) == len(tracks) else None

    @staticmethod
    def rows(rid, n):
        return [{"id": rid * 100 + i, "albumReleaseId": rid,
                 "mediumNumber": 1, "absoluteTrackNumber": i}
                for i in range(1, n + 1)]

    def nudge(self, lid):
        o = Orchestrator.__new__(Orchestrator)
        o.lidarr = lid
        return o._nudge_positional(5, 1, Path("/music/A"), 11)

    def test_a_release_one_track_off_is_never_flipped_to(self):
        lid = self.Lid([{"id": 1, "trackCount": 10, "monitored": True},
                        {"id": 2, "trackCount": 12}],
                       {1: self.rows(1, 10), 2: self.rows(2, 12)})
        self.assertFalse(self.nudge(lid))
        self.assertEqual(lid.writes, [])          # no PUT, no refresh

    def test_the_exact_release_is_flipped_to_and_its_rows_are_paired(self):
        lid = self.Lid([{"id": 1, "trackCount": 12, "monitored": True},
                        {"id": 2, "trackCount": 11}],
                       {1: self.rows(1, 12), 2: self.rows(2, 11)})
        self.assertTrue(self.nudge(lid))
        self.assertEqual(lid.writes, [("release", 2), ("refresh", 1),
                                      ("import", 2, 11, 11)])

    def test_a_release_whose_rows_disagree_with_its_count_is_not_used(self):
        lid = self.Lid([{"id": 1, "trackCount": 12, "monitored": True},
                        {"id": 2, "trackCount": 11}],
                       {1: self.rows(1, 12), 2: self.rows(2, 10)})
        self.assertFalse(self.nudge(lid))
        self.assertEqual(lid.writes, [])


if __name__ == "__main__":
    unittest.main()
