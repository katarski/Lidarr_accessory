"""What a downloaded folder is, by its sound: song by song, against the songs
the library holds and the songs Lidarr misses.

The names could not say it. 'Jagged Little Pill (2025 MFSL SACD DSF)' matches
three albums of that name, one of them (the cast recording) incomplete, so
neither the purge nor the held curator called it owned, and two downloads of
the album of 1995 (700 MB) stayed for good, though each of their files sounds
like one the library plays (the owner, 23 Dec 2026: "I would like the
unnesesary downloads to be removed").

Each file is one of:
  copy     the library plays this recording, as good or better
  better   the library plays it, but this file is the better one
  gap      Lidarr misses it (the harvest's own test, or the recording's id)
  version  a live take, remix, edit ... the library has not and nothing wants
  other    a known recording the library has not and nothing wants
  unknown  nobody can say what it is
A folder is spare only when every file is a copy or a version, and at least one
is a copy. One better, wanted, other or unknown file keeps all of it, and so
does a lossless version: a clean-up never takes the only lossless one.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from typing import (Any, Callable, Dict, Iterable, List, Optional, Sequence,
                    Set, Tuple)

import song_harvest as SH

# Two files of one recording are never further apart than this; an extended
# version shares the first two minutes with the short one, all a fingerprint
# hears.
SAME_LENGTH = 5.0
# Library files compared with one download at most.
_TRIES = 6
_VERSION_RE = re.compile(
    r"(?i)\b(mix|mixed|megamix|acoustic|extended|dub|medley|unplugged|"
    r"session|version|ao vivo|en vivo|dal vivo)\b")


@dataclass(frozen=True)
class Song:
    """A song the library plays."""
    title: str
    recording: str                      # MusicBrainz recording id
    album: str
    path: str
    seconds: float                      # Lidarr's length, of the song
    album_id: int = 0
    track_id: int = 0


@dataclass(frozen=True)
class Heard:
    path: str
    kind: str
    what: str = ""                      # the album it is on, or what it is
    album_id: int = 0                   # that album's id, of a copy or better
    lossless: bool = False
    # Of a "better" one that is lossless while the library's file is not: the
    # song's track in Lidarr, and that file.
    track_id: int = 0
    over: str = ""


def version_words(*titles: Any) -> Set[str]:
    """The words that make a recording another version, over all `titles`."""
    out: Set[str] = set()
    for t in titles:
        out |= set(SH.variant_markers(t))
        out |= {m.group(1).lower() for m in _VERSION_RE.finditer(str(t or ""))}
    return out


def media(path: str) -> Optional[Tuple[float, bool, int, int, int]]:
    """(seconds, lossless, bits, channels, kbit/s) of an audio file, or None."""
    from audio_open import File
    try:
        info = File(path).info
        ext = os.path.splitext(path)[1].lower()
        lossless = (ext in (".flac", ".wav", ".aiff", ".aif", ".ape", ".wv",
                            ".tta", ".dsf", ".dff")
                    or str(getattr(info, "codec", "")).lower().startswith("alac"))
        return (float(info.length), lossless,
                int(getattr(info, "bits_per_sample", 0) or 16),
                int(getattr(info, "channels", 0) or 2),
                int((getattr(info, "bitrate", 0) or 0) / 1000))
    except Exception:  # noqa: BLE001
        return None


def is_better(mine: Tuple, theirs: Tuple) -> bool:
    """Whether a download is the better file of one recording: more channels,
    lossless against lossy, more bits, or a clearly higher bit rate."""
    if mine[3] != theirs[3] and max(mine[3], theirs[3]) > 2:
        return mine[3] > theirs[3]
    if mine[1] != theirs[1]:
        return mine[1]
    if mine[1]:
        return mine[2] > theirs[2]
    return mine[4] > theirs[4] * 1.1


def judge(
    files: Iterable[SH.SourceFile], songs: Sequence[Song],
    wanted: Set[str], takes: Set[str],
    identify: Callable[[str], Optional[Dict[str, Any]]],
    fingerprint: Callable[[str], Optional[List[int]]],
    measure: Callable[[str], Optional[Tuple]] = media,
) -> List[Heard]:
    """`wanted`: recording ids of the songs Lidarr misses; `takes`: the paths
    the harvest would take for one."""
    from acoustid_client import same_recording
    out: List[Heard] = []
    for f in files:
        mine = measure(f.path)
        got = identify(f.path) or {}
        recs = {str(r) for r in got.get("recording_ids") or ()}
        if f.path in takes or recs & wanted:
            out.append(Heard(f.path, "gap", f.title))
            continue
        sound = fingerprint(f.path) if mine else None
        if not mine or not sound:
            out.append(Heard(f.path, "unknown", "cannot be read"))
            continue
        names = {SH.norm_title(t) for t in (f.title, got.get("title")) if t} - {""}

        def rank(s: Song) -> Tuple[int, float]:
            return (0 if s.recording and s.recording in recs else
                    1 if SH.norm_title(s.title) in names else 2,
                    abs(s.seconds - mine[0]))
        near = sorted((s for s in songs if rank(s)[0] < 2
                       or rank(s)[1] <= SAME_LENGTH), key=rank)[:_TRIES]
        for s in near:
            theirs = measure(s.path)
            if (theirs and abs(theirs[0] - mine[0]) <= SAME_LENGTH
                    and same_recording(sound, fingerprint(s.path))):
                kind = "better" if is_better(mine, theirs) else "copy"
                first = kind == "better" and mine[1] and not theirs[1]
                out.append(Heard(f.path, kind, s.album, s.album_id, mine[1],
                                 s.track_id if first else 0,
                                 s.path if first else ""))
                break
        else:
            title = str(got.get("title") or "")
            if not (recs and title):
                out.append(Heard(f.path, "unknown", f.title))
            else:
                out.append(Heard(
                    f.path, "version" if version_words(f.title, title)
                    else "other", title, lossless=mine[1]))
    return out


def spare(heard: Sequence[Heard]) -> bool:
    """Whether nothing in the folder is of use (see the module's head)."""
    kinds = Counter(h.kind for h in heard)
    # The only lossless one of a take is not given up, wanted or not.
    return (bool(kinds["copy"]) and set(kinds) <= {"copy", "version"}
            and not any(h.kind == "version" and h.lossless for h in heard))


def another_record(heard: Sequence[Heard], album_id: int) -> bool:
    """Whether these files, fetched for album `album_id`, are another record:
    each is known, none is a song Lidarr misses, some are songs of other
    albums the library plays, and none a song of that one."""
    return bool(heard) and not any(
        h.kind in ("gap", "unknown") or h.album_id == int(album_id)
        for h in heard) and any(h.kind in ("copy", "better") for h in heard)


def said(heard: Sequence[Heard]) -> str:
    """The proof, for the log: "12 of 12 song(s) sound like the library's own
    ('Jagged Little Pill' 12)"."""
    kinds = Counter(h.kind for h in heard)
    on = Counter(h.what for h in heard if h.kind in ("copy", "better"))
    parts = ["%d of %d song(s) sound like the library's own (%s)" % (
        kinds["copy"] + kinds["better"], len(heard),
        ", ".join("%r %d" % (a[:50], n) for a, n in on.most_common(4))
        or "none")]
    words = {"better": "%d of them better here", "gap": "%d Lidarr misses",
             "version": "%d live, remix or edit nothing wants",
             "other": "%d the library has not, and nothing wants",
             "unknown": "%d nobody knows"}
    parts += [w % kinds[k] for k, w in words.items() if kinds[k]]
    return ", ".join(parts)
