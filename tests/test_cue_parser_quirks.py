"""CUE sheets the format allows that the parser misread (cue-test F4, Dec
2026): an unquoted FILE line ("CUE has no FILE reference"), a title with
quotes in it (cut at the first inner quote), and an enhanced CD's data track
(cut as a bogus last song)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cue_parser import file_reference, parse_cue_text  # noqa: E402


def sheet(file_line, extra=""):
    return (
        'PERFORMER "Artist"\n'
        'TITLE "Album"\n'
        f'{file_line}\n'
        '  TRACK 01 AUDIO\n'
        '    TITLE "Say "Hi" now"\n'
        '    INDEX 01 00:00:00\n'
        '  TRACK 02 AUDIO\n'
        '    TITLE "Two"\n'
        '    INDEX 00 03:58:00\n'
        '    INDEX 01 04:00:00\n'
        f'{extra}')


DATA = ('  TRACK 03 MODE1/2352\n'
        '    TITLE "Data"\n'
        '    INDEX 01 09:00:00\n')


class FileLine(unittest.TestCase):
    def test_unquoted_file_line_names_its_file(self):
        cue = parse_cue_text(sheet("FILE CDImage.flac WAVE"))
        self.assertEqual(cue.audio_files, ["CDImage.flac"])
        self.assertTrue(cue.is_disc_image(600.0)[0])

    def test_unquoted_name_with_spaces(self):
        self.assertEqual(file_reference("FILE My Album.flac WAVE"),
                         "My Album.flac")

    def test_quoted_name_with_quotes_stays_whole(self):
        self.assertEqual(file_reference('FILE "Say "Hi".flac" WAVE'),
                         'Say "Hi".flac')

    def test_quoted_file_line_unchanged(self):
        self.assertEqual(parse_cue_text(sheet('FILE "a b.flac" WAVE'))
                         .audio_files, ["a b.flac"])

    def test_not_a_file_line(self):
        self.assertIsNone(file_reference("FILENAME x"))
        self.assertIsNone(file_reference('TITLE "x"'))


class Values(unittest.TestCase):
    def test_a_title_with_inner_quotes_is_whole(self):
        cue = parse_cue_text(sheet('FILE "a.flac" WAVE'))
        self.assertEqual(cue.tracks[0].title, 'Say "Hi" now')
        self.assertEqual(cue.title, "Album")


class DataTrack(unittest.TestCase):
    def test_a_data_track_is_not_a_song(self):
        cue = parse_cue_text(sheet('FILE "a.flac" WAVE', DATA))
        self.assertEqual([t.number for t in cue.tracks], [1, 2])
        self.assertEqual(cue.tracks[1].title, "Two")
        self.assertEqual(cue.tracks[1].start_seconds, 240.0)


if __name__ == "__main__":
    unittest.main()
