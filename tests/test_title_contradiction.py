"""Two titles that share words and still name two records (titlematch.contradiction).
The pairs are real: stored questions of the album match, asked again of a 7.5B
model on 2026-12-31, which took each wrong pair here for one album."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ollama_client as oc  # noqa: E402
import titlematch as tm  # noqa: E402

GOT4 = "Game of Thrones: Music From the HBO Series, Season 4"
LOVE = "The Greatest Love Songs of All Time"


class Contradiction(unittest.TestCase):
    def test_two_records(self):
        for folder, owned in (
                ("Game of Thrones", GOT4), ("Game of Thrones_ Season 6", GOT4),
                ("Seal II", "Seal"), ("Barry Manilow I", "Barry Manilow II"),
                ("Greatest Hits Vol. 2", "Greatest Hits, Volume 1"),
                ("Live Disc 1", "Live in London"), ("Live Disc 2", "Live in London"),
                ("2 Nights Live Disc 1", "Live in London"),
                ("Live in Britain", "Live in London"),
                ("Greatest Hits Platinum", LOVE), ("Love Me Do EP", "Love"),
                ("Without a Care", "A Fool to Care")):
            self.assertTrue(tm.contradiction(folder, owned), (folder, owned))

    def test_one_record(self):
        for folder, owned in (
                ("Game of Thrones_ Season 7",
                 "Game of Thrones: Music From the HBO Series, Season 7"),
                ("Barry Manilow I", "Barry Manilow"),
                ("2 AM Paradise Café", "2:00 AM Paradise Café"),
                ("Maroon 5 - Songs About Jane", "Songs About Jane"),
                ("Maroon 5 - It Won't Be Soon Before Long",
                 "It Won’t Be Soon Before Long"),
                ("The Ring 2", "The Ring / The Ring Two"),
                ("Der kleine Eisbar 2", "Der kleine Eisbär 2: Die geheimnisvolle Insel"),
                ("The Man in Black '54-'58", "Man in Black"),
                ("A Family Affair 1955-1984",
                 "The Ultimate Staple Singers: A Family Affair 1955-1984"),
                ("King Arthur Expanded Score", "King Arthur (Original Score)"),
                ("Tears of the Sun OST",
                 "Tears of the Sun: Original Motion Picture Soundtrack")):
            self.assertEqual(tm.contradiction(folder, owned), "", (folder, owned))

    def test_the_same_title_in_a_folder_name(self):
        for t in ("16 Greatest Hits", "Night Songs II", "Seal", GOT4, LOVE,
                  "K2: Original Motion Picture Soundtrack", "Blade Runner 2049",
                  "The Best of Hans Zimmer, Volume 1", "Live in London"):
            for name in (t, t + " (2001) [FLAC]", "Some Artist - " + t + " CD1",
                         "Some Artist - 1999 - " + t + " (Deluxe Edition)",
                         t.replace(":", "_") + " 24bit 96", t + " Disc 2",
                         "Some Artist " + t, "1987. " + t):
                self.assertEqual(tm.contradiction(name, t), "", (name, t))


class Client(unittest.TestCase):
    def client(self, answer):
        c = oc.OllamaClient("http://x:1", "small")
        self.asked = 0

        def generate(*a, **k):
            self.asked += 1
            return answer
        c._generate = generate
        return c

    def test_a_wrong_yes_is_refused(self):
        c = self.client("Live in London")
        self.assertIsNone(c.pick_owned_album(
            "Live in Britain London Philharmonic", ["Live in London II"]))
        c = self.client(GOT4)
        self.assertIsNone(c.pick_owned_album(
            "Game of Thrones Season 6", [GOT4, GOT4.replace("4", "6")]))
        self.assertEqual(self.asked, 1)

    def test_nothing_possible_is_not_asked(self):
        c = self.client(GOT4)
        self.assertIsNone(c.pick_owned_album("Game of Thrones Season 6", [GOT4]))
        self.assertEqual(self.asked, 0)


if __name__ == "__main__":
    unittest.main()
