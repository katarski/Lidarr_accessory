"""
One-off cleanup: delete download folders whose album is ALREADY fully in
the Lidarr library. Safe by design -- a folder is only ever removed when
Lidarr confirms every monitored track of that album has an imported file,
AND the library has at least as many tracks as the download (so a larger
edition is never deleted against a smaller complete album).

Usage (from C:\\ESD\\cue_pipeline, with the venv active):

    python dedup_downloads.py                 # DRY RUN -- shows what it would do
    python dedup_downloads.py --delete        # actually delete the dupes
    python dedup_downloads.py --config config.yaml

Nothing in the LIBRARY is ever touched -- Lidarr is queried read-only and
only the redundant DOWNLOAD folders are removed.
"""

from __future__ import annotations

import argparse
import os
import logging
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yaml

import claims
import titlematch
from ollama_client import is_unavailable

# Windows consoles default to cp1252 and choke on album names with curly
# quotes, accents, emoji, etc. Force UTF-8 so printing paths never crashes.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

def is_disc_folder(name: str) -> bool:
    """
    True if a folder name is ONE disc of a multi-disc set, so we never
    auto-delete a partial album. Catches disc DESIGNATORS -- 'CD1', 'CD 2',
    'Disc2', 'Disk 3', bare 'Disc', 'Green disc', 'Bonus Disc' -- while NOT
    tripping on a 'CD' *source tag* inside a long release name (e.g.
    '[FLAC CD]', '-CD-FLAC-', '{CD}', 'Pearl (Columbia CD 64188)').

    Rule: a glued designator like 'cd1'/'disc2' always counts; a bare
    cd/disc/disk token only counts when the whole folder name is short
    (<=3 tokens), i.e. the name's whole purpose is naming a disc.
    """
    # Folded words of any script, so a Cyrillic "Диск 2" reads as "disk 2".
    toks = titlematch.words(name or "")
    for tok in toks:
        if re.match(r"^(cd|disc|disk)\d+$", tok):   # cd1, disc2, disk3
            return True
    if len(toks) <= 3 and any(t in ("cd", "disc", "disk") for t in toks):
        return True                                  # "CD 2", "Green disc", "Disc"
    return False


_BRACKETS_RE = re.compile(r"[\(\[][^)\]]*[\)\]]")


def norm_title(s: str) -> str:
    """
    Aggressively normalize an album title for EQUALITY comparison: folded
    (titlematch.fold -- case, accents, '&' -> 'and', Cyrillic/Greek
    transliterated), ()/[] edition tags dropped, everything but the letters
    and digits of ANY script removed. So "Traveler's Blues" == "Travelers
    Blues", "Up!" == "Up", and "Rare Pearls" != "Pearl",
    "Congratulations Remixes [EP]" != "Congratulations".

    The old [^a-z0-9] filter deleted every non-Latin letter: all Japanese,
    Greek, Arabic and Korean titles keyed to "" and so equalled each other.
    """
    t = _BRACKETS_RE.sub(" ", titlematch.fold(s))
    return "".join(titlematch._runs(t))


# Edition / format / filler words that an UNBRACKETED download title may carry on
# top of the real album title ("Album Deluxe Edition", "Album Remastered 2020").
# The word-subset fallback only bridges an owned title to a download when the
# EXTRA download words are all in here (or a year) -- so "Disintegration Deluxe
# Edition" still matches owned "Disintegration", but "Blue Train" does NOT match
# owned "Blue" ("train" is a real title word) and the missing album is kept.
_EDITION_WORDS = frozenset({
    "the", "and", "a", "an",
    "deluxe", "expanded", "remaster", "remastered", "remasters", "remaster's",
    "edition", "editions", "anniversary", "bonus", "disc", "discs", "cd", "cds",
    "mono", "stereo", "version", "versions", "reissue", "reissued",
    "collectors", "collector", "special", "limited", "digital",
    "hd", "hires", "hi", "res", "sacd", "hdcd", "mfsl", "dsd", "flac", "mp3",
    "kbps", "vbr", "bit", "24bit", "16bit", "24", "16", "remaster",
})


# Rip tags a download name ENDS with: a bitrate ('320', '192-320', '320
# kbps', 'V0'), a bit depth and sample rate ('24-44.1', '24-96'), a codec word,
# a trailing symbol ('⭐️') -- not codec names that are words ('Magnum Opus',
# "Charlotte's Web"). Never part of WHICH album -- 'Black Roses 320' is
# the 'Black Roses' Inner Circle owns, and four such names went to the model
# on 28 Sep-1 Oct only for the number. Only the TAIL is cut, so a number in a
# title ('Room 192 Blues', '21') stays.
_RIP_TOKEN = (
    r"(?:(?:16|24|32)\s*[-/_]\s*(?:44(?:[.,]1)?|48|88(?:[.,]2)?|96|176(?:[.,]4)?"
    r"|192)(?:\s*khz)?"
    r"|(?:320|256|224|192|160|128)(?:\s*[-/]\s*(?:320|256|224|192|160|128))*"
    r"(?:\s*kbps|k)?"
    r"|v[02]|flac|mp3|aac|alac|wv|wav|ogg|lossless|cbr|vbr|kbps)")
_RIP_TAIL_RE = re.compile(r"(?i)(?:[\s_.\-]+" + _RIP_TOKEN + r")+$")
_SYMBOL_TAIL_RE = re.compile(r"[^\w)\]]+$")


def strip_rip_tail(name: str) -> str:
    """`name` without the rip tags it ends with; `name` itself if that would
    leave nothing."""
    s = (name or "").strip()
    while True:
        cut = _RIP_TAIL_RE.sub("", _SYMBOL_TAIL_RE.sub("", s)).strip()
        if cut == s:
            break
        s = cut
    return s or (name or "").strip()


def _extra_words_are_noise(dl_words: set, ow_words: set) -> bool:
    """True if every download word NOT in the owned title is an edition/format
    token or a 4-digit year (i.e. not a real distinguishing title word)."""
    for w in (dl_words - ow_words):
        if w in _EDITION_WORDS:
            continue
        if re.fullmatch(r"(?:19|20)\d{2}", w):
            continue
        return False
    return True

from lidarr import LidarrClient, LidarrConfig, UnmappedPath

logger = logging.getLogger("dedup")

# Folders the pipeline itself works in while it extracts a disc image
# (Orchestrator._extract_sacd_folder / _extract_dvda_folder). No pass may take
# one for a download: after the 31 Oct 2026 15:24 restart the cueless sweep took
# the leftover `.sacd_extract_tmp/9/6ch` of Lara Fabian's killed SACD
# extraction for a DSD album and transcoded its half-written track ("02 - UN
# AVE MARIA.flac encoded but is unreadable"), and reconcile probed it.
#
# The Assembly tab's staging is one too (Orchestrator.assembly_add_to_library).
# It sat at `/downloads/assembly-<id>`, so when an Add left it behind the sweep
# took it for a download: on 5 Nov `assembly-37` was "Record step"-imported,
# which switched Jagged Little Pill's release and cost the album the 29 files
# the audit had just filed. No dot: Lidarr's scan skips dot folders, and the
# staged files are read through its ManualImport.
ASSEMBLY_STAGING_DIR = "_cue_assembly_staging"
PIPELINE_TEMP_DIRS = frozenset({".sacd_extract_tmp", ".dvda_extract_tmp",
                                ASSEMBLY_STAGING_DIR})


def in_pipeline_temp(path) -> bool:
    """Is `path` inside one of the pipeline's own working folders?"""
    try:
        return any(part in PIPELINE_TEMP_DIRS for part in Path(path).parts)
    except (TypeError, ValueError):
        return False


AUDIO_EXTS = {
    ".flac", ".ape", ".wv", ".wav", ".aiff", ".aif",
    ".m4a", ".m4b", ".alac",
    ".mp3", ".ogg", ".opus", ".oga",
    ".wma", ".dsf", ".dff", ".tak", ".tta", ".shn",
}

# Anything here marks a folder as NON-music (TV, movies, concert/bonus DVDs).
# The music cleanup must never delete or re-acquire a folder containing these.
VIDEO_EXTS = {
    ".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".mpg", ".mpeg",
    ".ts", ".m2ts", ".iso", ".vob", ".flv", ".webm", ".divx", ".ogm",
}


def read_tags(path: Path) -> tuple[str, str]:
    """(artist, album) from a file's tags, filename fallback. Empty on failure."""
    artist = album = ""
    try:
        from audio_open import File as MutagenFile
        mf = MutagenFile(str(path))
        if mf is not None and mf.tags:
            def first(keys):
                for k in keys:
                    v = mf.tags.get(k)
                    if v:
                        if isinstance(v, list) and v:
                            v = v[0]
                        s = str(v).strip()
                        if s:
                            return s
                return ""
            artist = first(("albumartist", "ALBUMARTIST", "artist", "ARTIST",
                            "\xa9ART", "aART", "TPE1", "TPE2"))
            album = first(("album", "ALBUM", "\xa9alb", "TALB"))
    except Exception:
        pass
    if not artist or not album:
        parts = [p.strip() for p in path.stem.split(" - ")]
        if len(parts) >= 2:
            artist = artist or parts[0]
            album = album or parts[1]
    return artist, album


def _year_of(text: str) -> str:
    """A 19xx/20xx year in the folder or album name, else ''."""
    m = re.search(r"(?:^|[^0-9])((?:19|20)\d{2})(?:[^0-9]|$)", str(text or ""))
    return m.group(1) if m else ""


def _album_full(a: Dict[str, Any]) -> bool:
    st = a.get("statistics") or {}
    f = int(st.get("trackFileCount") or 0)
    t = int(st.get("totalTrackCount") or 0)
    return f > 0 and t > 0 and f >= t


# Words that make another EDITION of a record, not another record: the edition
# words above, numbers excepted ('24 Hours' is not 'Hours'), and 'extended'.
_CORE_NOISE = frozenset(w for w in _EDITION_WORDS if not w.isdigit()) | {"extended"}


def _core(title: str) -> list:
    """The words that say WHICH record a title is, in order: bracketed text,
    edition words and years dropped. 'Breathe In Extended Edition' and
    'Breathe In' share one core; 'Breathe' has another."""
    return [w for w in titlematch.tokens(_BRACKETS_RE.sub(" ", title or ""))
            if w not in _CORE_NOISE and not re.fullmatch(r"(?:19|20)\d{2}", w)]


def _records_named(core: list, albums: list, artist_words: set) -> list:
    """The artist's albums whose whole core appears in `core` as consecutive
    words, one per title, dropping any found only inside a longer one ('Blue'
    within 'Blue Train') -- and [] unless two of them sit on separate words:
    'Unforgettable' and 'The Unforgettable' both found on the same word of
    'The Unforgettable Nat King Cole' are two readings of one title, not a
    two-in-one."""
    spans = []
    for a in albums:
        c = _core(a.get("title") or "")
        if not c or set(c) <= artist_words:
            continue
        for i in range(len(core) - len(c) + 1):
            if core[i:i + len(c)] == c:
                spans.append((i, i + len(c), a))
                break
    out, seen = [], set()
    for s, e, a in spans:
        if any(s2 <= s and e <= e2 and (e2 - s2) > (e - s) for s2, e2, _ in spans):
            continue
        k = norm_title(a.get("title"))
        if k not in seen:
            seen.add(k)
            out.append((s, e, a))
    if not any(e1 <= s2 or e2 <= s1
               for i, (s1, e1, _) in enumerate(out) for s2, e2, _ in out[i + 1:]):
        return []
    return [a for _s, _e, a in out]


def _musicbrainz_identity(lidarr, arec, album: str, albums: list):
    """Which of the artist's records MusicBrainz says `album` is:
    ("album", rec) for one of the artist's Lidarr albums, ("other", title)
    for a record Lidarr does not list -- which it therefore cannot hold --
    or None when MusicBrainz cannot tell (no client, no artist id, no answer,
    no record with this core, or several Lidarr albums)."""
    mb = getattr(lidarr, "mb", None)
    mbid = (arec or {}).get("foreignArtistId")
    core = _core(album)
    if mb is None or not mbid or not core:
        return None
    try:
        groups = mb.release_groups(mbid, studio_only=False, include_eps=True,
                                   all_types=True) or []
    except Exception as exc:  # noqa: BLE001
        logger.debug("musicbrainz release groups for %s failed: %s", mbid, exc)
        return None
    hits = [g for g in groups if _core(g.get("title") or "") == core]
    if not hits:
        return None
    by_fid = {str(a.get("foreignAlbumId") or ""): a for a in albums}
    listed = [by_fid[str(g.get("mbid"))] for g in hits
              if str(g.get("mbid")) in by_fid]
    if listed:
        return ("album", listed[0]) if len(listed) == 1 else None
    return ("other", hits[0].get("title"))


def _pick_among_same_title(same_title, album: str, folder_hint):
    """
    The album a download names, from the albums that share its title, as
    (album or None, verdict or None). A verdict is returned instead of an album
    when they cannot be told apart and one of them is incomplete.

    SEVERAL ALBUMS, ONE TITLE. Weezer has seven records all called "Weezer" --
    Blue, Green, Red, White, Teal, Black, Gold -- separated only by year and
    Lidarr's `disambiguation`. Taking the first hit meant the complete Blue
    Album answered for all of them, so a discography grab deselected the GREEN
    album folder (2/10) as "already owned" and the torrent was left with
    nothing to download.
    """
    if not same_title:
        return None, None
    if len(same_title) == 1:
        return same_title[0], None
    year = _year_of(folder_hint or album)
    by_year = [a for a in same_title
               if year and str(a.get("releaseDate") or "")[:4] == year]
    if len(by_year) == 1:
        return by_year[0], None
    # Cannot tell them apart. If ANY of them is still incomplete, answer "not
    # complete" -- deselecting on a coin flip is how the one album actually
    # missing stops downloading.
    incomplete = [a for a in same_title if not _album_full(a)]
    if not incomplete:
        return same_title[0], None
    st = (incomplete[0].get("statistics") or {})
    logger.info(
        "  %r matches %d albums by that name (%s) -- %d still "
        "incomplete, so NOT treating it as owned",
        album[:40], len(same_title),
        ", ".join(filter(None, (a.get("disambiguation")
                                for a in same_title)))[:60],
        len(incomplete))
    return None, (False, int(st.get("trackFileCount") or 0),
                  int(st.get("totalTrackCount") or 0))


def album_complete_in_library(
    lidarr: LidarrClient, artist: str, album: str, _cache: dict = None, llm=None,
    out: dict = None, folder_hint: str = "",
):
    """
    Return (complete: bool, have: int, total: int). `complete` is True only
    when Lidarr knows the artist+album and every monitored track has a file.
    Mirrors the pipeline's _album_already_in_library check.

    `out`, when given, receives the matched Lidarr album record under "album"
    (however it was matched -- exact, word-subset or LLM). Callers that need to
    ask a follow-up question about the album should use it rather than redo the
    matching, which is the delicate part. It also receives "artist" (the Lidarr
    artist record, or None when Lidarr does not know the artist) and
    "llm_deferred" = True when the answer hinged on the LLM and the LLM could
    not be asked: the (False, 0, 0) that comes back then means "not decided",
    and must not be remembered as "not in the library".

    Matching is EXACT on a normalized title against the artist's full album
    list -- not Lidarr's fuzzy find_album substring search, which both
    over-matched ("Rare Pearls" -> "Pearl") and, more damagingly here,
    under-matched when the download folder carried a year/label prefix.
    `_cache` (dict) memoizes the per-artist (record, albums) lookup so a
    100-folder discography doesn't hammer the API.
    """
    artist = (artist or "").strip()
    album = strip_rip_tail(album)
    if not artist or not album:
        return False, 0, 0
    try:
        if _cache is None:
            _cache = {}
        akey = artist.lower()
        if akey in _cache:
            arec, albums = _cache[akey]
        else:
            arec = lidarr.find_artist(artist)
            albums = lidarr.list_albums_for_artist(arec["id"]) if arec else []
            _cache[akey] = (arec, albums)
        if out is not None:
            out["artist"] = arec
        if not arec:
            return False, 0, 0
        target = norm_title(album)
        alb, verdict = _pick_among_same_title(
            [a for a in albums if norm_title(a.get("title")) == target],
            album, folder_hint)
        if verdict is not None:
            return verdict
        # The artist's catalogue says which record a download is before any
        # guess does. A title that, without its edition words, IS one of the
        # artist's albums -- owned or not -- is that album: 'Breathe In
        # Extended Edition' is Armin van Buuren's 'Breathe In', which the
        # model took for the owned 'Breathe' (29 Sep: torrent removed).
        if alb is None and _core(album):
            alb, verdict = _pick_among_same_title(
                [a for a in albums if _core(a.get("title") or "") == _core(album)],
                album, folder_hint)
            if verdict is not None:
                return verdict
        # A name carrying two or more of the artist's titles is a multi-album
        # release; it is not owned while one of them is missing. 'Ultravox_
        # Quartet_Lament_2000' was taken for the owned 'Lament' and its
        # torrent removed, with Quartet at 0/118. (Only ever a "not owned":
        # when all are owned the usual matching goes on.)
        if alb is None:
            named = _records_named(_core(album), albums,
                                   set(titlematch.tokens(artist)))
            short = [a.get("title") for a in named if not _album_full(a)]
            if len(named) >= 2 and short:
                logger.info(
                    "  %r carries %d of the artist's titles (%s) -- %s not "
                    "complete, so not owned", album[:60], len(named),
                    ", ".join(str(a.get("title")) for a in named)[:80],
                    ", ".join(map(str, short))[:60])
                return False, 0, 0
        def _owned(a: Dict[str, Any]) -> bool:
            st = a.get("statistics") or {}
            f = int(st.get("trackFileCount") or 0)
            t = int(st.get("totalTrackCount") or 0)
            return f > 0 and t > 0 and f >= t
        # Word-subset match: catch editions/variants of an album you OWN whose
        # folder carries extra words that aren't in parentheses (so _clean_album
        # can't strip them) -- "Album Deluxe Edition", "Album_Official_Release",
        # "Album.Remastered.2020". If EVERY word of an owned album's title also
        # appears in the download name (tokens split on spaces/_/./-), treat the
        # download as that album so all such editions get deselected. Only OWNED
        # (complete) albums are considered, so this never deselects something you
        # don't have. Prefer the owned album with the most words matched, so a
        # generic 1-word title can't win over a more specific fit.
        if alb is None:
            dl_words = set(titlematch.tokens(album))
            # A self-titled album's words ARE the artist name, which appears in
            # virtually every download by that artist -- so it must NOT be
            # eligible for the fuzzy word-subset match (it can still match
            # EXACTLY above). Without this, owning "Elton John" (self-titled)
            # would deselect "Elton John - <anything>".
            artist_words = set(titlematch.tokens(artist))
            if dl_words:
                best = None
                for a in albums:
                    ow_words = set(titlematch.tokens(a.get("title") or ""))
                    if ow_words and ow_words <= artist_words:
                        continue  # self-titled / artist-named -> exact-only
                    if (ow_words and ow_words <= dl_words and _owned(a)
                            and _extra_words_are_noise(dl_words, ow_words)):
                        if best is None or len(ow_words) > best[0]:
                            best = (len(ow_words), a)
                if best is not None:
                    alb = best[1]
        # MusicBrainz knows the records Lidarr's list leaves out (singles,
        # compilations, other editions): a download it names as one of those
        # is a record Lidarr cannot hold. VOCES8's 'A Choral Christmas'
        # (2023) went to the model, which said the owned 'Christmas' (2012).
        if alb is None:
            mbid_says = _musicbrainz_identity(lidarr, arec, album, albums)
            if mbid_says and mbid_says[0] == "album":
                alb = mbid_says[1]
            elif mbid_says:
                logger.info("  %r is %r on MusicBrainz, a record Lidarr does "
                            "not list -- not owned", album[:60], mbid_says[1])
                return False, 0, 0
        # AI fallback: only when the deterministic matches missed. Ask the LLM to
        # map the download folder to an album the user ACTUALLY OWNS (has files
        # for). It never sees not-owned albums, so it can't cause us to deselect
        # something absent -- ownership stays grounded in Lidarr's data.
        if alb is None and llm is not None:
            owned = sorted({a.get("title", "") for a in albums
                            if a.get("title") and _owned(a)})
            if owned:
                web = getattr(lidarr, "web", None)
                if web is not None:
                    picked = llm.pick_owned_album(
                        album, owned,
                        evidence=lambda: web.titles("%s %s album" % (artist, album)))
                else:
                    picked = llm.pick_owned_album(album, owned)
                if is_unavailable(picked):
                    if out is not None:
                        out["llm_deferred"] = True
                    return False, 0, 0
                if picked:
                    # The owned list is a SET of titles, so the answer names
                    # a title, not an album. Several albums may carry it (a
                    # complete 2011 "Evanescence" and a missing 1998 EP); the
                    # same resolver as the exact match picks among them, or
                    # answers "not complete" when it cannot tell.
                    np_ = norm_title(picked)
                    alb, verdict = _pick_among_same_title(
                        [a for a in albums if norm_title(a.get("title")) == np_],
                        album, folder_hint)
                    # The download names a year the picked album does not
                    # carry: another release of that title, possibly one the
                    # library is missing (the 1998 "Evanescence" vs the owned
                    # 2011 one) -- not owned. Rejecting costs a duplicate
                    # download; accepting costs a deselect (llm missed).
                    dl_year = _year_of(folder_hint or album)
                    al_year = str((alb or {}).get("releaseDate") or "")[:4]
                    if alb is not None and dl_year and al_year and al_year != dl_year:
                        logger.info(
                            "  LLM pick %r is from %s; the download says %s -- "
                            "not treating it as owned", alb.get("title"),
                            al_year, dl_year)
                        alb = None
                    if out is not None and alb is not None:
                        out["by_llm"] = True     # a guess: never grounds a delete
                    if verdict is not None:
                        return verdict
        if not alb:
            return False, 0, 0
        if out is not None:
            out["album"] = alb
        album_id = alb.get("id")
        full = lidarr.get_album(album_id) or {}
        stats = full.get("statistics") or alb.get("statistics") or {}
        sfile = int(stats.get("trackFileCount") or 0)
        stotal = int(stats.get("totalTrackCount") or 0)
        tfile = ttotal = 0
        for t in (lidarr.list_tracks_for_album(album_id) or []):
            if not t.get("monitored", True):
                continue
            ttotal += 1
            if t.get("hasFile"):
                tfile += 1
    except Exception as exc:
        print(f"    ! Lidarr lookup failed for {artist} / {album}: {exc}")
        return False, 0, 0

    def complete(h, w):
        return h > 0 and w > 0 and h >= w

    if complete(sfile, stotal):
        return True, sfile, stotal
    if complete(tfile, ttotal):
        return True, tfile, ttotal
    return False, max(sfile, tfile), max(stotal, ttotal)


def dir_size(path: Path) -> int:
    total = 0
    for dp, _dn, fn in os.walk(path):
        for f in fn:
            try:
                total += (Path(dp) / f).stat().st_size
            except OSError:
                pass
    return total


def human(n: int) -> str:
    x = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if x < 1024:
            return f"{x:.1f} {unit}"
        x /= 1024
    return f"{x:.1f} PB"


def _newest_mtime(folder: Path) -> float:
    """Most recent mtime of any file under `folder` (0.0 if empty/unreadable)."""
    newest = 0.0
    for dp, _dn, fn in os.walk(folder):
        for f in fn:
            try:
                m = (Path(dp) / f).stat().st_mtime
                if m > newest:
                    newest = m
            except OSError:
                pass
    return newest


def robust_rmtree(folder: Path, emit=print, attempts: int = 5) -> bool:
    """
    Delete a folder tree, tolerating the transient ENOTEMPTY that Unraid's
    shfs/FUSE throws when a just-unlinked child hasn't settled yet. Between
    attempts it does a manual bottom-up unlink and lets the share catch up.
    Returns True once the folder is gone.
    """
    hit = claims.busy(folder)
    if hit:
        emit(f"  not deleting {folder} yet -- {hit} is being processed right now")
        return False
    for i in range(attempts):
        try:
            shutil.rmtree(folder)
            return True
        except FileNotFoundError:
            return True
        except OSError as exc:
            if i == attempts - 1:
                emit(f"purge: failed to delete {folder}: {exc}")
                return not folder.exists()
            try:
                for dp, _dn, fn in os.walk(folder, topdown=False):
                    for f in fn:
                        try:
                            (Path(dp) / f).unlink()
                        except OSError:
                            pass
                    try:
                        os.rmdir(dp)
                    except OSError:
                        pass
            except OSError:
                pass
            time.sleep(1.5)
    return not folder.exists()


# Lidarr's per-file verdict that a file is owned at the same or a better
# quality -- the only proof that deleting a download loses nothing.
NOT_AN_UPGRADE = "not an upgrade"
_PARTIAL_EXTS = (".part", ".!qb", ".crdownload")


def _left_behind(partial: Path) -> bool:
    """A rip's log, sheet or picture whose download stopped a day ago. The
    auto-deselect drops an owned album's sidecars with its audio, and what had
    begun stays as `.!qB` for ever: `Express (Japan).log.!qB` kept Solid
    Base's finished, owned album as "still downloading" for good. Music, an
    image or anything unknown still means a download."""
    from handadded import SIDECAR_EXTS      # inside: it would be a cycle
    if partial.with_suffix("").suffix.lower() not in SIDECAR_EXTS:
        return False
    return time.time() - partial.stat().st_mtime > 86400


def multichannel_over_library(lidarr, local_path, candidate) -> Optional[Tuple[int, int]]:
    """(the file's channels, the library's channels) when the local file has
    MORE channels than the library's copy of the track it matches; None for
    anything else -- equal or fewer channels, no library file for the track,
    or a count that cannot be read (unknown never counts, either side).

    The owner's rule (31 Oct 2026): "multichannel takes precedence over 2
    Chanel and should have been replaced". Lidarr never counts channels: a
    6-channel FLAC over the library's stereo FLAC is rejected "Not an upgrade
    for existing track file(s)", so the rejection alone would call the
    download redundant and delete it (Lara Fabian's '9' came from its SACD as
    6-channel FLAC against a library of 2-channel AAC). `candidate` is a
    ManualImport candidate: its tracks[].trackFileId are the library's files
    for the track (> 0 when there is one)."""
    ids = []
    for t in (candidate.get("tracks") or []):
        try:
            n = int((t or {}).get("trackFileId") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        if n > 0 and n not in ids:
            ids.append(n)
    if not ids:
        return None
    try:
        media = lidarr.trackfile_media(ids)
    except Exception as exc:  # noqa: BLE001
        logger.debug("multichannel check: Lidarr could not be asked: %s", exc)
        return None
    if not isinstance(media, dict):
        return None
    lib_ch = 0
    for i in ids:
        try:
            lib_ch = max(lib_ch, int(media.get(i, (0, ""))[0] or 0))
        except (IndexError, TypeError, ValueError):
            continue
    if lib_ch <= 0:
        return None
    local_ch = 0
    try:
        from audio_open import File as MutagenFile  # lazy
        mf = MutagenFile(str(local_path))
        local_ch = int(getattr(getattr(mf, "info", None), "channels", 0) or 0)
    except Exception:  # noqa: BLE001
        local_ch = 0
    if local_ch > lib_ch > 0:
        return local_ch, lib_ch
    return None


# Lidarr's words about a folder as a whole. It says them INSTEAD of what it
# thinks of each file, "Not an upgrade" too.
_AS_A_WHOLE = ("has unmatched tracks", "has missing tracks",
               "has fewer tracks than existing release")
_LOSSLESS_WORDS = ("flac", "alac", "ape", "wavpack", "wav", "aiff", "dsd")
ONLY_LOSSY = "is lossless, the library's file of it is not"
_LOSSLESS_EXTS = (".flac", ".wav", ".ape", ".wv", ".aiff", ".aif", ".dsf", ".dff")


def _library_has(lidarr, f, c, reasons) -> str:
    """'' when the library's file of the song is as good as download `f`;
    else why not. Asked where Lidarr has not said it of the file itself (it
    turned the folder down as a whole: 18 FLACs of a complete album got the MP3s
    of a 22-song edition for it on 23 Dec 2026), and of a lossless file always:
    a lossless one is never given up for a lossy one (the owner, 23 Dec 2026:
    "Lossless takes precedence")."""
    said = any(NOT_AN_UPGRADE in r for r in reasons)
    if not said and not (reasons and all(
            any(r.startswith(w) for w in _AS_A_WHOLE) for r in reasons)):
        return "would be imported (Lidarr: %s)" % ("; ".join(reasons) or "accepted")
    ids = [int(t.get("trackFileId") or 0) for t in c["tracks"]]
    if Path(f).suffix.lower() in _LOSSLESS_EXTS and any(ids):
        held = lidarr.trackfile_media([i for i in ids if i]) or {}
        if any(not str(m[1]).lower().startswith(_LOSSLESS_WORDS)
               for m in held.values()):
            return ONLY_LOSSY
    if said:
        return ""
    if not all(ids):
        return "is a song the library does not have"
    album = lidarr.get_album((c.get("album") or {}).get("id")) or {}
    have = lidarr.trackfile_qualities(ids)
    rank = lidarr.quality_profile_index(
        (album.get("artist") or {}).get("qualityProfileId"))
    if not rank or set(have) != set(ids):
        return "could not be compared (Lidarr did not say what the library has)"
    mine = ((c.get("quality") or {}).get("quality") or {}).get("id")
    if any(rank.get(mine, 10 ** 6) > rank.get(q, -1) for q in have.values()):
        return "is of a better quality than the library's"
    # Lidarr paired it loosely; it is the song only when it is as long.
    from by_sound import media
    m, secs = media(str(f)), sum(float(t.get("duration") or 0)
                                 for t in c["tracks"]) / 1000.0
    if not m or not secs or abs(m[0] - secs) > 5.0:
        return "is longer or shorter than the library's song"
    return ""


def folder_fully_owned(lidarr, folder: Path, audios, artist_id=None,
                       extras: Optional[list] = None):
    """
    Is EVERY audio file in `folder` already in the library at the same or a
    better quality? (True, why) only when Lidarr's ManualImport maps each file
    to a track AND rejects it as "Not an upgrade for existing track file(s)" --
    Lidarr's own ownership-and-quality verdict, per file. (False, why) for
    anything else: an unmapped file, a file Lidarr would import (a FLAC over
    the library's MP3 is an upgrade), a Lidarr error. (None, why) when the
    folder is gone. The ONE redundancy test: the pipeline's pre-split check
    and the imported-downloads purge both ask it, instead of comparing track
    COUNTS -- which deleted a song Lidarr did not know at all, and lossless
    copies of albums the library holds as MP3.

    One more verdict is Lidarr's blind spot: it never counts channels, so a
    file it calls "not an upgrade" can still have more channels than the
    library's copy. Multichannel takes precedence (multichannel_over_library):
    such a file is NOT owned, however the quality profile ranks it.

    `extras`: a list that takes the files Lidarr has no track for, instead of
    their ending the test; (True, why) then speaks of all the others, of which
    there is at least one.
    """
    folder = Path(folder)
    if not folder.exists():
        return None, "the folder is gone"
    try:
        partial = [f for f in folder.rglob("*") if f.suffix.lower() in _PARTIAL_EXTS
                   and not _left_behind(f)]
    except OSError as exc:
        return False, "the folder cannot be read (%s)" % exc
    if partial:
        return False, "it is still downloading (%s)" % partial[0].name
    if not audios:
        return False, "it holds no audio"
    if not artist_id:
        return False, "Lidarr does not know the artist"
    try:
        lidarr_folder = lidarr.windows_to_lidarr(folder)
    except UnmappedPath as exc:
        return False, "Lidarr cannot see it (%s)" % exc
    cands = lidarr.manual_import_candidates(
        lidarr_folder, artist_id=int(artist_id))
    if not cands:
        return False, "Lidarr's import check returned nothing (or failed)"
    by_path = {str(c.get("path") or ""): c for c in cands}
    for f in audios:
        c = by_path.get(lidarr.windows_to_lidarr(f))
        if c is None or not c.get("tracks"):
            if extras is not None and c is not None:
                extras.append(f)
                continue
            return False, "%s matches no track in the library" % Path(f).name
        reasons = [str(r.get("reason") or "").lower()
                   for r in (c.get("rejections") or [])]
        why = _library_has(lidarr, f, c, reasons)
        if why:
            return False, "%s %s" % (Path(f).name, why)
        mc = multichannel_over_library(lidarr, f, c)
        if mc is not None:
            return False, ("%s has %d channel(s), the library's copy %d -- "
                           "multichannel takes precedence"
                           % (Path(f).name, mc[0], mc[1]))
    if extras and len(extras) == len(audios):
        return False, "%s matches no track in the library" % Path(audios[0]).name
    return True, "%s %d file(s) are owned at the same or better quality" % (
        "all" if not extras else "all but %d of" % len(extras), len(audios))


def purge_imported_downloads(
    lidarr, watch_root, excluded_res=None, *, delete: bool = False,
    llm=None, min_stable_seconds: int = 300, emit=print, _now=None,
):
    """
    Scan `watch_root` for album download folders whose album Lidarr ALREADY
    has fully, and (when delete=True) remove them. This is the CONTINUOUS form
    of the pipeline's process-time `pre_check_library`: it also catches
    re-downloads the pipeline skipped via its in-memory `_skip_seen` set, which
    otherwise pile up on disk until a restart.

    SAFE BY DESIGN -- only the "fully in library" category is ever deleted:
      * partial (library has SOME tracks) is never touched;
      * unmatched (Lidarr knows nothing) is never touched;
      * any folder with VIDEO under it (album + bonus DVD, TV, movies) is left;
      * a disc subfolder (CD1 / Disc 2 / ...) is skipped, so a partially-
        imported multi-disc set or discography container is never gutted --
        each fully-imported album subfolder is removed on its own, incomplete
        siblings stay;
      * `total >= len(audios)` guards against deleting a LARGER edition than
        the complete album Lidarr has;
      * a folder whose newest file changed within `min_stable_seconds` is
        skipped, so an in-flight download/import is never yanked mid-write.

    Matching reuses `album_complete_in_library` (exact normalized title, NOT
    Lidarr's fuzzy substring find_album). Returns (deleted, freed_bytes, dupes)
    where `dupes` is the list of (folder, size, have, total) found regardless
    of `delete`, so a dry run can report exactly what it WOULD remove.
    """
    import handadded       # inside: a module-level import would be a cycle
    watch_root = Path(watch_root)
    excluded_res = list(excluded_res or [])
    now = _now if _now is not None else time.time()
    cache: dict = {}

    def is_excluded(p: Path) -> bool:
        try:
            pr = p.resolve(strict=False)
        except OSError:
            pr = p
        for e in excluded_res:
            if pr == e or e in pr.parents:
                return True
        # A torrent added by hand stays as it is (handadded.py).
        if handadded.protected(pr) is not None:
            return True
        if in_pipeline_temp(p):
            return True            # an extraction's own working folder
        return "_processed" in p.parts

    candidates: list = []
    video_dirs: list = []
    for dp, dn, fn in os.walk(watch_root):
        folder = Path(dp)
        if is_excluded(folder):
            dn[:] = []
            continue
        exts = {Path(f).suffix.lower() for f in fn}
        if exts & VIDEO_EXTS or folder.name.upper() == "VIDEO_TS":
            video_dirs.append(folder)
        if exts & AUDIO_EXTS:
            candidates.append(folder)

    def has_video_under(folder: Path) -> bool:
        return any(vd == folder or folder in vd.parents for vd in video_dirs)

    dupes: list = []
    for folder in candidates:
        try:
            audios = [p for p in folder.iterdir()
                      if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
        except OSError:
            continue
        if not audios:
            continue
        if has_video_under(folder):
            continue
        # A disc subfolder holds only PART of an album -> never auto-delete;
        # this is what keeps a partially-imported multi-disc/discography set
        # intact.
        if is_disc_folder(folder.name):
            continue
        # In-flight guard: skip anything written to recently.
        if min_stable_seconds > 0:
            try:
                if now - _newest_mtime(folder) < min_stable_seconds:
                    continue
            except OSError:
                continue
        artist = album = ""
        for a in audios:
            artist, album = read_tags(a)
            if artist and album:
                break
        found: dict = {}
        complete, have, total = album_complete_in_library(
            lidarr, artist, album, _cache=cache, llm=llm, out=found
        )
        if not complete:
            continue
        owned, why = folder_fully_owned(
            lidarr, folder, audios, (found.get("artist") or {}).get("id"))
        if owned:
            dupes.append((folder, dir_size(folder), have, total))
        else:
            emit(f"purge: {folder.name}: album is complete in the library, but "
                 f"{why} -- keeping it")

    # Delete each parent once -- drop any dupe nested under another dupe.
    dupe_paths = {f for f, *_ in dupes}
    dupes = [(f, s, h, t) for (f, s, h, t) in dupes
             if not any(anc in dupe_paths for anc in f.parents)]

    deleted = freed = 0
    for folder, size, have, total in dupes:
        emit(
            f"purge: {folder} already fully in library ({have}/{total}) -- "
            f"{'deleting' if delete else 'would delete'} ({human(size)})"
        )
        if delete and robust_rmtree(folder, emit=emit):
            deleted += 1
            freed += size
    return deleted, freed, dupes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml", type=Path)
    ap.add_argument("--delete", action="store_true",
                    help="delete folders ALREADY IN LIBRARY (safe dupes)")
    ap.add_argument("--delete-empty", action="store_true",
                    help="delete EMPTY SHELLS (folders with no audio at all)")
    ap.add_argument("--delete-unmatched", action="store_true",
                    help="delete UNMATCHED audio folders Lidarr has NOTHING for "
                         "-- PERMANENT loss, these exist nowhere else")
    args = ap.parse_args()

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    lcfg = cfg["lidarr"]
    watch_root = Path(cfg["watch"]["root"])
    # Honor the same exclusions as the pipeline: `watch.exclude_dirs`,
    # entries either absolute or relative to watch.root (e.g. "torrents").
    excluded = []
    for p in (cfg["watch"].get("exclude_dirs") or []):
        pp = Path(p)
        excluded.append(pp if pp.is_absolute() else (watch_root / pp))

    lidarr = LidarrClient(LidarrConfig(
        base_url=lcfg["base_url"],
        api_key=lcfg["api_key"],
        library_root_lidarr=lcfg["library_root_lidarr"],
        library_root_windows=lcfg["library_root_windows"],
        path_mapping_from=lcfg["path_mapping"]["from"],
        path_mapping_to=lcfg["path_mapping"]["to"],
    ))
    if not lidarr.ping():
        print("Lidarr unreachable -- aborting (won't delete without confirmation).")
        return 1

    excluded_res = []
    for e in excluded:
        try:
            excluded_res.append(e.resolve(strict=False))
        except OSError:
            pass

    def is_excluded(p: Path) -> bool:
        try:
            pr = p.resolve(strict=False)
        except OSError:
            pr = p
        for e in excluded_res:
            if pr == e or e in pr.parents:
                return True
        # never touch the pipeline's own parked-originals area
        return "_processed" in p.parts

    # Single walk: collect dirs that DIRECTLY contain audio and dirs that
    # DIRECTLY contain video. Video marks a folder tree as non-music -- we
    # never delete or re-acquire anything with video under it (TV, movies,
    # concert/bonus DVDs live in this same downloads folder).
    candidates: list[Path] = []
    video_dirs: list[Path] = []
    for dp, dn, fn in os.walk(watch_root):
        folder = Path(dp)
        if is_excluded(folder):
            dn[:] = []
            continue
        exts = {Path(f).suffix.lower() for f in fn}
        if exts & VIDEO_EXTS or folder.name.upper() == "VIDEO_TS":
            video_dirs.append(folder)
        if exts & AUDIO_EXTS:
            candidates.append(folder)

    def has_video_under(folder: Path) -> bool:
        """True if `folder` itself or any subfolder holds video."""
        for vd in video_dirs:
            if vd == folder or folder in vd.parents:
                return True
        return False

    dupes: list = []       # fully in library                -> --delete
    review: list = []      # multi-disc, in library           -> manual only
    partial: list = []     # library has SOME tracks          -> NEVER delete
    unmatched: list = []   # audio present, Lidarr has NOTHING -> --delete-unmatched
    skipped_video: list = []  # contains video -> NEVER touched
    toplevel_with_audio: set = set()

    def _toplevel(folder: Path) -> Path:
        try:
            return watch_root / folder.relative_to(watch_root).parts[0]
        except (ValueError, IndexError):
            return folder

    print(f"Scanning {len(candidates)} music folder(s) under {watch_root}\n")
    for folder in candidates:
        # The pipeline may be running concurrently and moving/deleting source
        # folders out from under us -- tolerate a folder that's already gone.
        try:
            audios = [p for p in folder.iterdir()
                      if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
        except OSError:
            continue
        if not audios:
            continue
        toplevel_with_audio.add(str(_toplevel(folder)).lower())
        # Music folder that also carries video (album + bonus DVD, etc.):
        # leave it entirely -- deleting would destroy the video.
        if has_video_under(folder):
            skipped_video.append((folder, dir_size(folder)))
            continue
        artist = album = ""
        for a in audios:
            artist, album = read_tags(a)
            if artist and album:
                break
        complete, have, total = album_complete_in_library(lidarr, artist, album)
        if complete and total >= len(audios):
            # Multi-disc safety: a disc subfolder (CD1/Disc 2/...) holds only
            # PART of the album, so route to review, not auto-delete.
            if is_disc_folder(folder.name):
                review.append((folder, dir_size(folder), have, total))
            else:
                dupes.append((folder, dir_size(folder), have, total))
        elif total == 0:
            # Lidarr knows nothing about this artist/album at all.
            unmatched.append((folder, dir_size(folder), len(audios)))
        else:
            # Library has SOME of it -- might hold the tracks this download is
            # missing (or vice-versa). Never auto-delete.
            partial.append((folder, have, total, len(audios)))

    # Empty shells: top-level folders with NO audio anywhere -- BUT only true
    # metadata leftovers. A no-audio folder that holds VIDEO is a TV/movie/DVD
    # download, NOT a shell -- never delete it.
    SHELL_MAX_BYTES = 100 * 1024 * 1024   # 100 MB: art/nfo/log, never media
    shells: list = []
    try:
        children = sorted(watch_root.iterdir())
    except OSError:
        children = []
    for child in children:
        try:
            if not child.is_dir():
                continue
        except OSError:
            continue
        if is_excluded(child) or str(child).lower() in toplevel_with_audio:
            continue
        if has_video_under(child):
            skipped_video.append((child, dir_size(child)))
            continue
        # Never treat structural / system / pipeline folders as shells.
        if child.name.lower() in {
            "audio", "music", "cue_pipeline", "_processed", "_unmatched",
            "torrents", "scans", "artwork",
        }:
            skipped_video.append((child, dir_size(child)))
            continue
        # Multi-disc parent (holds CD1/Disc 2/Green disc/... subfolders):
        # deleting it would take the disc subfolders with it. Never a shell.
        try:
            if any(d.is_dir() and is_disc_folder(d.name) for d in child.iterdir()):
                skipped_video.append((child, dir_size(child)))
                continue
        except OSError:
            continue
        sz = dir_size(child)
        if sz <= SHELL_MAX_BYTES:
            shells.append((child, sz))
        else:
            # No audio, no video, but big -- unknown. Leave it alone.
            skipped_video.append((child, sz))

    # Drop any dupe nested under another dupe (delete the parent once).
    dupe_paths = {f for f, *_ in dupes}
    dupes = [(f, s, h, t) for (f, s, h, t) in dupes
             if not any(anc in dupe_paths for anc in f.parents)]

    def _report(title: str, rows: list) -> None:
        print(f"=== {title} ===")
        tot = 0
        for row in sorted(rows, key=lambda x: -x[1]):
            f, s = row[0], row[1]
            extra = f"   (library {row[2]}/{row[3]})" if len(row) >= 4 else ""
            print(f"  [{human(s):>10}]  {f}{extra}")
            tot += s
        print(f"\n  {len(rows)} folder(s), {human(tot)}\n")

    _report("ALREADY IN LIBRARY -- safe dupes  (--delete)", dupes)
    _report("EMPTY SHELLS -- tiny metadata leftovers  (--delete-empty)", shells)
    _report("UNMATCHED -- Lidarr has NOTHING; PERMANENT loss  (--delete-unmatched)",
            unmatched)
    if review:
        _report("REVIEW -- multi-disc, in library  (manual only)", review)
    if skipped_video:
        _report("SKIPPED -- video / non-music / bonus DVD (NEVER touched)",
                skipped_video)
    print("=== PARTIAL -- library has SOME tracks (never auto-deleted) ===")
    for f, have, total, n in partial:
        print(f"  {f}   (library {have}/{total}, folder {n})")
    print(f"\n  {len(partial)} folder(s) kept\n")

    if not (args.delete or args.delete_empty or args.delete_unmatched):
        print("DRY RUN -- nothing deleted. Flags:")
        print("  --delete            ALREADY-IN-LIBRARY dupes (safe)")
        print("  --delete-empty      EMPTY SHELLS (safe)")
        print("  --delete-unmatched  UNMATCHED audio -- PERMANENT, exists nowhere else")
        return 0

    def _do_delete(rows: list, label: str) -> tuple:
        removed = freed = 0
        for row in rows:
            f, s = row[0], row[1]
            if claims.busy(f):
                continue          # a worker is on it; the next pass decides
            try:
                shutil.rmtree(f)
                removed += 1
                freed += s
                print(f"  deleted [{label}] {f}")
            except OSError as exc:
                print(f"  ! failed to delete {f}: {exc}")
        return removed, freed

    tot_r = tot_f = 0
    if args.delete:
        r, fr = _do_delete(dupes, "in-library"); tot_r += r; tot_f += fr
    if args.delete_empty:
        r, fr = _do_delete(shells, "empty-shell"); tot_r += r; tot_f += fr
    if args.delete_unmatched:
        r, fr = _do_delete(unmatched, "unmatched"); tot_r += r; tot_f += fr
    print(f"\nDeleted {tot_r} folder(s), freed {human(tot_f)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
