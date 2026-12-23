"""
Lidarr API client.

Two strategies, used in order:

1. Ask Lidarr to scan a staging folder (DownloadedAlbumsScan). Lidarr
   handles matching, moving, and renaming itself. This is the clean path.

2. If Lidarr doesn't move the files within a grace window, we move them
   into the library ourselves and trigger RefreshArtist so Lidarr picks
   up the on-disk state.

Path mapping: the Windows service sees paths like
`V:/Dan/Internet Downloads/_split_staging/<album>`; Lidarr (running in
Docker on Unraid) sees them as e.g. `/downloads/dan/_split_staging/<album>`.
The `path_mapping` config handles that translation.
"""

from __future__ import annotations

import difflib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

logger = logging.getLogger(__name__)


# The fold primitives live in titlematch (one fold for every matcher); they are
# re-exported here under their old names for the modules that import them.
from titlematch import (  # noqa: E402,F401
    _CYRILLIC_TO_LATIN, _demojibake, _runs as _word_runs, _translit_cyrillic,
    fold as _fold_text,
)


# A performer prefix a tracker/tagger adds that the canonical name omits.
# Anchored at the start and requires a separator, so "DJ Shadow" -> "Shadow"
# is only ever OFFERED as a candidate; the caller demands a normalized-exact
# hit on it, and "Djalma" / "MCartney" cannot match at all.
_PERFORMER_PREFIX_RE = re.compile(r"(?i)^\s*(?:dj|mc|vj|dr)[\s.\-_]+")


def _name_words(s: str) -> int:
    """How many words with a letter the name has, after the fold and the
    leading 'the' / honorific _norm_artist drops. Digits and punctuation are
    tagging junk ('77-Candi Staton', 'armin van Buuren ] 76'); a word is part
    of the name ('J. D. Blackfoot' is not 'Blackfoot')."""
    s = _fold_text(s)
    s = re.sub(r"^\s*the\s+", "", s)
    s = re.sub(r"^\s*(?:ms|mrs|miss|mr)\.?\s+(?=\S)", "", s)
    return sum(1 for w in _word_runs(s) if any(ch.isalpha() for ch in w))


def _norm_artist(s: str) -> str:
    """Fold an artist name for tolerant equality (titlematch.fold: case,
    accents, '&' -> 'and', Cyrillic/Greek transliterated), drop a leading
    'the ', keep the letters and digits of any script. So 'Sigur Ros' ==
    'Sigur Rós', 'Motorhead' == 'Motörhead', 'AC and DC' == 'AC & DC',
    'The Cure' == 'Cure', 'Lili Ivanova' == 'Лили Иванова'."""
    s = _fold_text(s)
    s = re.sub(r"^\s*the\s+", "", s)
    # Drop a leading HONORIFIC. Lidarr/MusicBrainz carry the legal-ish name
    # ("Ms. Lauryn Hill") while every torrent and tag says "Lauryn Hill", so
    # the two normalized to different keys and compared unequal everywhere
    # names are matched by equality rather than by find_artist's substring
    # fallback.
    #
    # Deliberately a SHORT list. "St." is part of real names (St. Vincent),
    # "Dr." of others (Dr. Dre, Dr. John) where stripping could collide with a
    # bare "Dre"/"John", and DJ/MC/Lil are integral to stage names. Only
    # titles that are never themselves the name are removed, and only when
    # something follows them.
    s = re.sub(r"^\s*(?:ms|mrs|miss|mr)\.?\s+(?=\S)", "", s)
    # Letters of EVERY script are kept. The old [^a-z0-9] filter deleted
    # them: an Arabic or CJK name folded to "" and every such artist collided
    # with every other; "Røyksopp" lost its ø and never met "Royksopp".
    return "".join(_word_runs(s))


class LidarrUnavailable(requests.ConnectionError):
    """Lidarr is not answering. Raised at once, without a request, while the
    client's breaker is open (see LidarrClient._send)."""


class SearchUnread(RuntimeError):
    """An album search neither Lidarr nor we could read: "couldn't check",
    never "no records" (LidarrClient.lookup_albums)."""


class UnmappedPath(ValueError):
    """A path under no root we share with Lidarr (LidarrClient.windows_to_lidarr).
    Lidarr cannot see it, and its empty answer about it would read as "nothing
    there", so it is never sent."""


class _TrackedSession:
    """The client's session, with every request passed through
    LidarrClient._send so a failure is counted wherever it happens."""

    def __init__(self, owner: "LidarrClient", inner: requests.Session):
        self._owner, self._inner = owner, inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def request(self, method, url, **kw):
        return self._owner._send(self._inner.request, method, url, **kw)

    def get(self, url, **kw):
        kw.setdefault("allow_redirects", True)
        return self.request("GET", url, **kw)

    def post(self, url, data=None, json=None, **kw):
        return self.request("POST", url, data=data, json=json, **kw)

    def put(self, url, data=None, **kw):
        return self.request("PUT", url, data=data, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)


@dataclass
class LidarrConfig:
    base_url: str
    api_key: str
    library_root_lidarr: str
    library_root_windows: str
    path_mapping_from: str
    path_mapping_to: str
    # Read budget for the /manualimport QUERY (distinct from
    # `manual_import_timeout_seconds`, which bounds waiting on the import
    # command to finish). Lidarr parses every file in the folder before it
    # replies, so large box sets need minutes, not 30 seconds.
    manualimport_timeout: int = 180


class LidarrClient:
    # Ceiling for the on-disk probe cache, and how often it may be written.
    _MI_FILE_BUDGET = 4 * 1024 * 1024
    _MI_SAVE_EVERY = 30.0
    # Only bother asking whether an earlier RefreshArtist is still running if
    # it was recent; beyond this it has certainly finished.
    _REFRESH_RECHECK = 600.0
    _MONITORED_TTL = 120.0
    # Long enough to collapse a burst of find_artist calls, short enough that
    # an artist added in Lidarr shows up on the next pass.
    _ARTISTS_TTL = 60.0
    # Lidarr's HTTP 500 for every read that maps an album holding more than one
    # monitored release (its mapper takes the monitored release with
    # SingleOrDefault): /queue, /album, /wanted/missing all fail on it.
    _MULTI_RELEASE_MARK = "Sequence contains more than one matching element"
    # Locating that album scans every artist's albums (~0.44 s per artist), so
    # the locate-and-repair runs at most once per this many seconds.
    _HEAL_INTERVAL = 1800.0
    # A release switch landing while a refresh of that artist or album runs can
    # leave two releases monitored; a switch waits this long for the refresh.
    _REFRESH_IDLE_WAIT = 120.0

    def __init__(self, cfg: LidarrConfig, session: Optional[requests.Session] = None):
        self.cfg = cfg
        # Every read method here answers [] / None when Lidarr fails, which a
        # caller cannot tell from "Lidarr has nothing": a 13-hour outage turned
        # folders into `skipped_unmonitored` and CUEs into "gave up". So the
        # session counts failures: `failure_generation` goes up on every
        # transport failure or 5xx, and a caller that read it before its work
        # knows whether what it saw can be trusted.
        self.failure_generation = 0
        # The same count per thread (thread_failures): a long read on
        # one thread is spoilt by ITS failures, not by another thread's
        # ManualImport timing out meanwhile.
        self._thread_fail = threading.local()
        self._down_until = 0.0
        self._down_backoff = 0.0
        self._down_lock = threading.Lock()
        self.session = _TrackedSession(self, session or requests.Session())
        self.session.headers.update({"X-Api-Key": cfg.api_key})
        self.manualimport_timeout = int(
            getattr(cfg, "manualimport_timeout", 180) or 180)
        # /manualimport costs ~20s per folder because Lidarr parses every
        # file before replying, and the same folder gets probed 3-5 times
        # within half a minute of one pass. Cache answers, keyed on a cheap
        # folder fingerprint so a folder that really changed is re-probed.
        self.manualimport_cache_seconds = int(
            getattr(cfg, "manualimport_cache_seconds", 900) or 0)
        self._mi_cache_file = Path(
            getattr(cfg, "manualimport_cache_file",
                    "/config/manualimport_cache.json"))
        self._mi_cache: Dict[str, Dict[str, Any]] = {}
        self._mi_last_save = 0.0
        # artistId -> (when, command id) of the last RefreshArtist we asked for.
        self._refresh_seen: Dict[int, Tuple[float, Optional[int]]] = {}
        self._refresh_skipped = 0
        # (kind, id) -> (when, monitored?, description). One lookup covers a
        # whole candidate loop for the same album.
        self._monitored_seen: Dict[Tuple[str, int], Tuple[float, bool, str]] = {}
        # The whole artist list is 8.1 MB of JSON and ~1.3s on this box, and
        # find_artist fetched it EVERY call from 15 call sites.
        self._artists_at = 0.0
        self._artists: List[Dict[str, Any]] = []
        # time.time() of the last 500 carrying _MULTI_RELEASE_MARK (0.0: none
        # yet; set by _send), and of the moment the last
        # heal_multi_release_albums FINISHED: a heal runs only for a 500 seen
        # after the previous one ended.
        self._multi_release_seen_at = 0.0
        self._heal_last_at = 0.0
        self._load_mi_cache()

    # ---- Path translation ------------------------------------------------

    def _path_roots(self) -> List[Tuple[str, str]]:
        """Every (our root, Lidarr's root) pair: the downloads mapping and the
        library. Longest of ours first, so a root nested inside another maps
        through its own pair."""
        pairs = []
        for ours, theirs in (
                (self.cfg.path_mapping_from, self.cfg.path_mapping_to),
                (getattr(self.cfg, "library_root_windows", ""),
                 getattr(self.cfg, "library_root_lidarr", ""))):
            ours, theirs = str(ours or ""), str(theirs or "")
            if ours and theirs:
                pairs.append((ours.replace("\\", "/").rstrip("/"),
                              theirs.replace("\\", "/").rstrip("/")))
        return sorted(pairs, key=lambda p: len(p[0]), reverse=True)

    @staticmethod
    def _below(norm: str, root: str) -> Optional[str]:
        """What `norm` holds below `root` ('' for the root itself), or None when
        it is not under it. Whole components only: /downloads2 is not under
        /downloads (the old prefix test made it /downloads/2). Case-blind, for
        Windows roots."""
        n, r = norm.lower(), root.lower()
        if n == r:
            return ""
        if n.startswith(r + "/"):
            return norm[len(root) + 1:].lstrip("/")
        return None

    def windows_to_lidarr(self, windows_path: Path) -> str:
        """Our path -> the path Lidarr sees, through whichever root it is under
        (_path_roots). The ONE translator: callers used to choose between this,
        which knew only the downloads mapping, and a library-only twin. The
        audit's per-file imports, its quality probe and prefer-lossless's
        rescan chose this one for library paths -- 1,612 "not under mapped
        prefix /downloads" warnings, and correct only because the library is
        /music/Music on both sides (orch2 F8). Raises UnmappedPath under no
        known root: it used to warn and send the path unchanged."""
        norm = str(windows_path).replace("\\", "/")
        roots = self._path_roots()
        for ours, theirs in roots:
            rest = self._below(norm, ours)
            if rest is not None:
                return f"{theirs}/{rest}" if rest else theirs
        raise UnmappedPath("%s is under no root Lidarr shares (%s)" % (
            norm, ", ".join(o for o, _ in roots) or "none configured"))

    # ---- HTTP helpers ----------------------------------------------------

    def _url(self, path: str) -> str:
        return f"{self.cfg.base_url.rstrip('/')}{path}"

    def _get(self, path: str, **params) -> Any:
        r = self.session.get(self._url(path), params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def _post(self, path: str, payload: Dict[str, Any]) -> Any:
        r = self.session.post(self._url(path), json=payload, timeout=30)
        r.raise_for_status()
        if r.content:
            return r.json()
        return None

    def _put(self, path: str, payload: Dict[str, Any]) -> Any:
        r = self.session.put(self._url(path), json=payload, timeout=30)
        r.raise_for_status()
        if r.content:
            return r.json()
        return None

    def set_album_auto_switch(self, album_id: int, enabled: bool) -> bool:
        """
        Set Lidarr's 'Automatically Switch Release' flag (album.anyReleaseOk).
        Returns False (no-op) if the flag is already at the requested value,
        avoiding spurious PUTs that trigger unnecessary artist refreshes.
        """
        album = self.get_album(album_id)
        if not album:
            return False
        if bool(album.get("anyReleaseOk")) == bool(enabled):
            return True  # already at desired state, no PUT needed
        if enabled:
            # Turning it on makes Lidarr unlink EVERY file of the album and
            # scan the artist again (its AlbumEditedService). On 22 Dec 2026
            # the audit emptied 'Gladiator' (22 files) so, and Lidarr's next
            # refresh deleted a compilation (94 files) as an empty album.
            have = self._files_held(album_id)
            if have:
                logger.info("anyReleaseOk stays off on album %s: %s", album_id,
                            "Lidarr could not be read" if have < 0 else
                            "it holds %d file(s), and Lidarr would unlink them"
                            % have)
                return False
        album["anyReleaseOk"] = bool(enabled)
        try:
            self._put(f"/api/v1/album/{album_id}", album)
            logger.info("Set anyReleaseOk=%s on album %s", enabled, album_id)
            return True
        except Exception as exc:
            logger.error("set_album_auto_switch failed: %s", exc)
            return False

    def iter_album_releases(self, album_id: int) -> List[Dict[str, Any]]:
        """Return every release for this album (id, trackCount, title, etc)."""
        album = self.get_album(album_id)
        if not album:
            return []
        return album.get("releases") or []

    def set_album_monitored_release(
        self, album_id: int, release_id: int, keep_manual: bool = False,
        allow_orphaning: bool = False,
    ) -> bool:
        """
        PUT /api/v1/album/{id} with the given release marked monitored=True
        and all other releases monitored=False. Lidarr's ManualImport maps
        files against the monitored release, so switching it lets us import
        files whose track count differs from the default release.

        `keep_manual`: the album was added by hand (addType manual). The PUT
        copies addOptions from its body and the GET never shows them, so the
        mark is lost -- and a refresh deletes an album the metadata profile
        leaves out that is not manual and holds no files (Lidarr's
        RefreshAlbumService.ShouldDelete). Lorde's 'Te ao mārama' EP went so.

        Refused when the album holds files NOW (read live, never from a
        caller's snapshot) and the release changes -- see _switch_orphans.
        `allow_orphaning` is for _switch_to_fitting_release alone: it files the
        folder again straight after, compares the counts and goes back.
        """
        album = self.get_album(album_id)
        if not album:
            return False
        releases = album.get("releases") or []
        if not any(r.get("id") == release_id for r in releases):
            logger.warning(
                "set_album_monitored_release: release %s not in album %s",
                release_id, album_id,
            )
            return False
        if self._refresh_running(album.get("artistId"), album_id):
            if not self._wait_refresh_idle(album.get("artistId"), album_id):
                logger.warning(
                    "set_album_monitored_release: a refresh of artist %s / "
                    "album %s is still running after %.0fs; not switching "
                    "album %s to release %s now (a switch during a refresh "
                    "can leave two releases monitored)",
                    album.get("artistId"), album_id, self._REFRESH_IDLE_WAIT,
                    album_id, release_id,
                )
                return False
            # The refresh may have rewritten the releases: switch from what
            # Lidarr holds now, never from the copy read before it (the PUT
            # writes every release of the body back).
            album = self.get_album(album_id)
            if not album:
                return False
            releases = album.get("releases") or []
            if not any(r.get("id") == release_id for r in releases):
                logger.warning(
                    "set_album_monitored_release: release %s no longer in "
                    "album %s after the refresh", release_id, album_id,
                )
                return False
        if not allow_orphaning:
            lost = self._switch_orphans(album, release_id)
            if lost:
                logger.warning(
                    "set_album_monitored_release: NOT switching album %r (%s) "
                    "to release %s -- %s",
                    album.get("title"), album_id, release_id,
                    "Lidarr could not be read" if lost < 0 else
                    "the %d file(s) it holds now would lose their track"
                    % lost)
                return False
        for r in releases:
            r["monitored"] = (r.get("id") == release_id)
        album["releases"] = releases
        if keep_manual:
            album["addOptions"] = {"addType": "manual", "searchForNewAlbum": False}
        try:
            self._put(f"/api/v1/album/{album_id}", album)
            logger.info(
                "Switched album %s monitored release to %s",
                album_id, release_id,
            )
            return True
        except Exception as exc:
            logger.error("set_album_monitored_release failed: %s", exc)
            return False

    def _files_held(self, album_id: int) -> int:
        """How many tracks of the album have their file right now; -1 when
        Lidarr could not be read (an outage is not an answer). Never from the
        album's statistics: after a release switch they still described the
        old release (`Allred / Covers, Volume II`: 0 of 10, 12 filed)."""
        gen = getattr(self, "failure_generation", 0)
        held = sum(1 for t in (self.list_tracks_for_album(album_id) or [])
                   if t.get("hasFile"))
        return held if getattr(self, "failure_generation", 0) == gen else -1

    def refresh_keeps_empty(self, album: Dict[str, Any]) -> bool:
        """Whether Lidarr's next refresh of the artist leaves `album` in the
        library when it holds no file. RefreshAlbumService.ShouldDelete takes
        out one that is not on the artist's list -- which holds the types the
        metadata profile allows (SkyHookProxy.FilterAlbums), less the
        exclusion list -- unless it was added by hand. The API never shows
        that mark (see set_album_monitored_release), so an album of another
        type counts as not kept. Hildegard Knef's box went so on 22 Dec 2026.
        Raises when Lidarr cannot say."""
        prof = self._get("/api/v1/metadataprofile/%d"
                         % int(album["artist"]["metadataProfileId"]))

        def allowed(rows: str, what: str) -> set:
            return {r[what]["name"] for r in prof[rows] if r["allowed"]}

        return (album.get("albumType") in allowed("primaryAlbumTypes", "albumType")
                and not allowed("secondaryAlbumTypes", "albumType").isdisjoint(
                    album.get("secondaryTypes") or ["Studio"])
                and not allowed("releaseStatuses", "releaseStatus").isdisjoint(
                    r.get("status") for r in album.get("releases") or [])
                and album["foreignAlbumId"] not in {
                    x["foreignId"] for x in self._get("/api/v1/importlistexclusion")})

    def _switch_orphans(self, album: Dict[str, Any], release_id: int) -> int:
        """How many of the files the album holds right now would lose their
        track if `release_id` became its monitored release; -1 when Lidarr
        could not be read.

        All of them, whatever is on the new release: a file belongs to a track
        ROW, every release has its own rows, and Lidarr carries no file over.
        On a changed release its AlbumEditedService empties the rows of the
        release now monitored and rescans for files without a row -- those of
        the old release still have theirs, so they are not looked at. They are
        then neither filed nor unmapped, and every later import onto their
        path fails on DestinationAlreadyExists. Until 22 Dec 2026 a switch was
        let through when the new release had the same recordings.

        Read live: on 5 Nov the library audit filed Jagged Little Pill's 29
        files on its 29-track release at 14:30; five minutes later the record
        step for an Assembly staging folder read the album from a snapshot
        ("no files") and switched it to the 12-track release."""
        album_id = int(album.get("id") or 0)
        cur = {r.get("id") for r in (album.get("releases") or [])
               if r.get("monitored")}
        if not album_id or cur == {release_id}:
            return 0
        return self._files_held(album_id)

    def heal_multi_release_albums(self) -> List[int]:
        """Repair every album that has more than one monitored release; returns
        the ids repaired.

        Why: Lidarr answers HTTP 500 "Sequence contains more than one matching
        element" to every read that maps such an album (its mapper takes the
        monitored release with SingleOrDefault): /queue, /album,
        /album?artistId=, /album/{id}, /wanted/missing. The pipeline goes blind
        (no queue, no wanted list) until the album is back to one monitored
        release. Lidarr's own RefreshAlbum command keeps the release holding
        the most files, so the repair is that command and nothing else.

        It runs at most every _HEAL_INTERVAL (the scan of the artists costs
        ~0.44 s each) and only when such a 500 was seen after the last heal
        finished (_send records it in _multi_release_seen_at). Runs in the
        reconcile thread."""
        seen = getattr(self, "_multi_release_seen_at", 0.0)
        last = getattr(self, "_heal_last_at", 0.0)
        if not seen or seen <= last:
            return []
        if last and time.time() - last < self._HEAL_INTERVAL:
            return []
        healed: List[int] = []
        try:
            # The probe: the unfiltered album list is what the failing reads
            # include, so it says whether anything is left to repair.
            try:
                r = self.session.get(self._url("/api/v1/album"), timeout=300)
            except Exception as exc:  # noqa: BLE001
                logger.warning("multi-release: album list probe failed: %s", exc)
                return healed
            if r.status_code < 400:
                logger.info("multi-release: Lidarr's album list reads again; "
                            "nothing to repair")
                return healed
            if not self._is_multi_release(r):
                return healed
            # Candidates: the artists refreshed most recently first (a switch
            # landing in a refresh is what leaves two releases monitored),
            # then the rest in Lidarr's order.
            ids: List[int] = []
            for a in self.artists():
                try:
                    ids.append(int(a["id"]))
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
            refreshed = dict(getattr(self, "_refresh_seen", None) or {})
            recent = sorted((i for i in ids if i in refreshed),
                            key=lambda i: refreshed[i][0], reverse=True)
            order: List[int] = []
            placed = set()
            for aid in recent + ids:
                if aid not in placed:
                    placed.add(aid)
                    order.append(aid)
            logger.info(
                "multi-release: Lidarr answered %r; looking for the album with "
                "more than one monitored release among %d artists",
                self._MULTI_RELEASE_MARK, len(order))
            for aid in order:
                try:
                    r = self.session.get(self._url("/api/v1/album"),
                                         params={"artistId": aid}, timeout=60)
                except Exception:  # noqa: BLE001
                    continue
                if r.status_code < 400 or not self._is_multi_release(r):
                    continue
                # This artist has the album. Its tracks name its albums.
                try:
                    tracks = self._get("/api/v1/track", artistId=aid)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("multi-release: tracks of artist %s "
                                   "unreadable: %s", aid, exc)
                    continue
                album_ids = set()
                for t in (tracks if isinstance(tracks, list) else []):
                    try:
                        album_ids.add(int(t["albumId"]))
                    except (KeyError, TypeError, ValueError, OverflowError):
                        continue
                found = False
                for album_id in sorted(album_ids):
                    try:
                        ra = self.session.get(
                            self._url("/api/v1/album/%d" % album_id),
                            timeout=30)
                    except Exception:  # noqa: BLE001
                        continue
                    if ra.status_code >= 400 and self._is_multi_release(ra):
                        found = True
                        if self._repair_multi_release(album_id, aid):
                            healed.append(album_id)
                if not found:
                    continue
                try:
                    rp = self.session.get(self._url("/api/v1/album"),
                                          timeout=300)
                    reads = rp.status_code < 400
                except Exception:  # noqa: BLE001
                    reads = False
                if reads:
                    logger.info("multi-release: the album list reads again "
                                "after %d repair(s)", len(healed))
                    break
        finally:
            self._heal_last_at = time.time()
        return healed

    def _repair_multi_release(self, album_id: int, artist_id: int) -> bool:
        """Ask Lidarr to RefreshAlbum one album that has more than one
        monitored release, wait for the command, and say whether the album
        reads again. The one write of heal_multi_release_albums."""
        try:
            resp = self._post("/api/v1/command",
                              {"name": "RefreshAlbum", "albumId": int(album_id)})
        except Exception as exc:  # noqa: BLE001
            logger.error("multi-release: RefreshAlbum for album %s failed: %s",
                         album_id, exc)
            return False
        cmd_id = resp.get("id") if isinstance(resp, dict) else None
        rec = (self.wait_for_command(cmd_id, timeout_seconds=300,
                                     poll_interval=3.0) if cmd_id else {})
        try:
            ra = self.session.get(
                self._url("/api/v1/album/%d" % int(album_id)), timeout=30)
            ok = ra.status_code < 400
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            logger.info(
                "multi-release: album %s (artist %s) had more than one "
                "monitored release; Lidarr's RefreshAlbum (command %s) left "
                "one", album_id, artist_id, cmd_id)
        else:
            logger.error(
                "multi-release: album %s (artist %s) still has more than one "
                "monitored release after RefreshAlbum (command %s, status %s); "
                "every Lidarr read that includes it fails; next try in %.0f min",
                album_id, artist_id, cmd_id, (rec or {}).get("status"),
                self._HEAL_INTERVAL / 60)
        return ok

    _DEFAULT_METADATA_SOURCE = "https://api.lidarr.audio/api/v0.4/"

    def lookup_albums(self, term: str) -> List[Dict[str, Any]]:
        """Lidarr's album search (its metadata server, not the library):
        "<artist> <title>", or "lidarr:<release-group mbid>". A result Lidarr
        already holds carries its "id".

        A text search whose answer Lidarr cannot read (`_is_unreadable_search`)
        is read by us, and each album it names is looked up by id, which
        Lidarr reads. Lidarr 3.1.6 throws a whole answer away when ONE result
        has a track crediting an artist its album does not list
        (KeyNotFoundException in SkyHookProxy.MapTrack). 'VOCES8 A Choral
        Christmas' failed on its own record, whose tracks 10, 12 and 13
        credit an artist outside the album's nine. Read as "no records", that
        download stayed "no record of VOCES8 carries its songs (0 looked at)"
        on 8 Nov 2026. Raises SearchUnread when the answer could not be read
        at all, or one of its records could not."""
        try:
            return self._get("/api/v1/album/lookup", term=term) or []
        except requests.HTTPError as exc:
            if exc.response is None or not self._is_unreadable_search(exc.response):
                raise
        if term.lower().startswith("lidarr:"):
            raise SearchUnread("Lidarr cannot read the record %s" % term)
        ids = self._metadata_search_ids(term)
        if ids is None:
            raise SearchUnread("album search %r: neither Lidarr nor its "
                               "metadata server could be read" % term)
        out: List[Dict[str, Any]] = []
        for i in ids:
            try:
                out.extend(self._get("/api/v1/album/lookup", term="lidarr:%s" % i) or [])
            except requests.HTTPError as exc:
                if exc.response is None or not self._is_unreadable_search(exc.response):
                    raise
                # One record of the answer unread: the answer is not whole,
                # and the record left out may be the one.
                raise SearchUnread("album search %r: Lidarr cannot read its "
                                   "record %s" % (term, i)) from exc
        logger.info("album search %r: Lidarr cannot read its metadata server's "
                    "answer; read by us, %d record(s) looked up by id",
                    term, len(out))
        return out

    def _metadata_search_ids(self, term: str, limit: int = 5) -> Optional[List[str]]:
        """The album ids Lidarr's metadata server answers for a text search,
        read by us, in its order (at most `limit`). The server is Lidarr's own
        setting ("metadataSource"; empty means its built-in one). None: not
        read."""
        src = getattr(self, "_meta_source_url", None)
        if not src:
            try:
                cfg = self._get("/api/v1/config/metadataprovider") or {}
            except Exception as exc:  # noqa: BLE001
                logger.info("Lidarr's metadata source setting not read: %s", exc)
                return None
            src = (str(cfg.get("metadataSource") or "").strip()
                   or self._DEFAULT_METADATA_SOURCE)
            self._meta_source_url = src
        try:
            r = requests.get(src.rstrip("/") + "/search",
                             params={"type": "album", "query": term}, timeout=30)
            r.raise_for_status()
            data = r.json()
        except Exception as exc:  # noqa: BLE001
            logger.info("album search %r on the metadata server failed: %s", term, exc)
            return None
        if not isinstance(data, list):
            return None
        ids: List[str] = []
        for x in data:
            i = str(x.get("id") or "") if isinstance(x, dict) else ""
            if i and i not in ids:
                ids.append(i)
        return ids[:limit]

    def add_album_unmonitored(self, resource: Dict[str, Any],
                              artist_id: int,
                              new_artist_ok: bool = False) -> Optional[Dict[str, Any]]:
        """Add ONE record (a lookup result) to an artist Lidarr has, outside
        the metadata profile. addType "manual" is what keeps it through the
        next refresh; unmonitored and with no search, so nothing is wanted or
        downloaded for it -- the files on disk make it owned.

        `new_artist_ok`: a record whose own artist Lidarr does not have is
        added with that artist, given the profiles and root folder of
        `artist_id`'s artist, unmonitored, with no albums monitored and no
        search. 'A Choral Christmas' is VOCES8 Foundation Choir's, not
        VOCES8's. Lidarr refused the record with a lookup's artist block
        (no profiles, no root folder). The answer's "artistId" is then the
        new artist."""
        body = dict(resource)
        body.pop("id", None)
        art = body.get("artist") if isinstance(body.get("artist"), dict) else None
        if (new_artist_ok and art is not None and not art.get("id")
                and art.get("foreignArtistId")):
            try:
                tpl = self._get(f"/api/v1/artist/{int(artist_id)}") or {}
            except Exception as exc:  # noqa: BLE001
                logger.warning("adding album %r: artist %s not read: %s",
                               resource.get("title"), artist_id, exc)
                return None
            root = str(tpl.get("rootFolderPath") or "")
            if not root and tpl.get("path"):
                root = str(tpl["path"]).rstrip("/").rsplit("/", 1)[0]
            if not (root and tpl.get("qualityProfileId") and tpl.get("metadataProfileId")):
                logger.warning("adding album %r: artist %s has no root folder "
                               "or profiles to give its artist", resource.get("title"),
                               artist_id)
                return None
            art = dict(art)
            art.pop("path", None)
            art.update({"qualityProfileId": tpl["qualityProfileId"],
                        "metadataProfileId": tpl["metadataProfileId"],
                        "rootFolderPath": root, "monitored": False,
                        "monitorNewItems": "none",
                        "addOptions": {"monitor": "none",
                                       "searchForMissingAlbums": False}})
            body["artist"] = art
        body.update({"artistId": int(artist_id), "monitored": False,
                     "anyReleaseOk": True,
                     "addOptions": {"addType": "manual",
                                    "searchForNewAlbum": False}})
        try:
            return self._post("/api/v1/album", body)
        except Exception as exc:  # noqa: BLE001
            logger.warning("adding album %r failed: %s", resource.get("title"), exc)
            return None

    def remove_empty_artist(self, artist_id: int) -> bool:
        """Take back an artist add_album_unmonitored added that holds no
        file. Never deletes files, and refuses an artist that has any."""
        try:
            if self._get("/api/v1/trackfile", artistId=int(artist_id)):
                return False
            r = self.session.delete(self._url(f"/api/v1/artist/{int(artist_id)}"),
                                    params={"deleteFiles": "false",
                                            "addImportListExclusion": "false"},
                                    timeout=30)
            r.raise_for_status()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("removing added artist %s failed: %s", artist_id, exc)
            return False

    def remove_added_album(self, album_id: int) -> bool:
        """Take back an album add_album_unmonitored made that holds no file.
        Never deletes files (deleteFiles=false), and refuses an album that
        has any."""
        try:
            tracks = self.list_tracks_for_album(int(album_id)) or []
            if any(t.get("hasFile") for t in tracks):
                return False
            r = self.session.delete(self._url(f"/api/v1/album/{int(album_id)}"),
                                    params={"deleteFiles": "false",
                                            "addImportListExclusion": "false"},
                                    timeout=30)
            r.raise_for_status()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("removing added album %s failed: %s", album_id, exc)
            return False

    def set_album_monitored(self, album_id: int, monitored: bool) -> bool:
        """
        PUT /api/v1/album/{id} with the album's `monitored` flag set.
        Unmonitoring stops Lidarr's auto-search AND the pipeline's interactive
        search (which only targets monitored-missing albums) from grabbing it
        again -- used when the user resolves an item in the WebUI and wants it
        left alone ("complete, no more downloads").
        """
        album = self.get_album(album_id)
        if not album:
            return False
        album["monitored"] = bool(monitored)
        try:
            self._put(f"/api/v1/album/{album_id}", album)
            logger.info("Set album %s monitored=%s", album_id, monitored)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error("set_album_monitored failed: %s", exc)
            return False

    def find_release_matching_track_count(
        self, album_id: int, desired_track_count: int
    ) -> Optional[int]:
        """
        Return the release id whose track count most closely matches the
        desired count (disk file count). Returns None if nothing is within
        +/- 1 of the desired count.
        """
        album = self.get_album(album_id)
        if not album:
            return None
        best_id, best_delta = None, 9999
        for r in album.get("releases") or []:
            tc = r.get("trackCount") or 0
            delta = abs(tc - desired_track_count)
            if delta < best_delta:
                best_id, best_delta = r.get("id"), delta
        if best_id is not None and best_delta <= 1:
            return best_id
        return None

    # ---- Interactive search + grab (backlog #10) -------------------------

    def wanted_missing(self, page_size: int = 1000,
                       max_pages: int = 50) -> List[Dict[str, Any]]:
        """
        EVERY monitored album that is missing tracks, via
        GET /api/v1/wanted/missing. Each record carries id/title/artistId/artist
        and a `statistics` block ({trackCount, trackFileCount,
        percentOfTracks}); an album is "missing" when
        trackFileCount < trackCount.

        PAGINATED, and it must stay that way. This used to request page 1 only,
        which silently capped the caller at `page_size` records -- with 2557
        missing albums and the endpoint's fixed `albums.title ascending` order,
        the interactive search pass only ever saw titles from "$" to "Inside
        You". Everything from J to Z was invisible to it, deterministically, so
        those albums were never searched even once: `Janis Joplin / Pearl` (5/14,
        monitored, missing for months) had no entry in the search state file at
        all, because the pass never reached it to start its clock.

        `max_pages` is a runaway guard, not a limit anyone should hit; a short
        page ends the walk. Raises LidarrUnavailable when the walk could not
        be completed -- a failed or malformed page, or fewer records than
        Lidarr's own totalRecords. It used to return the part it had, and the
        caller took that as EVERY missing album and pruned the search state of
        the rest (clients CLI-03).
        """
        out: List[Dict[str, Any]] = []
        page, total = 1, 0
        while page <= max(1, int(max_pages)):
            try:
                data = self._get(
                    "/api/v1/wanted/missing",
                    pageSize=page_size,
                    page=page,
                    sortKey="albums.title",
                    sortDirection="ascending",
                    monitored="true",
                    includeArtist="true",
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("wanted/missing page %d failed: %s", page, exc)
                raise LidarrUnavailable(
                    "wanted/missing page %d failed: %s" % (page, exc)) from exc
            if isinstance(data, list):
                # Older/odd responses come back unpaged -- take them as final.
                return data
            if not isinstance(data, dict):
                raise LidarrUnavailable(
                    "wanted/missing page %d: unexpected answer %r"
                    % (page, type(data).__name__))
            records = data.get("records") or []
            out.extend(records)
            total = int(data.get("totalRecords") or 0)
            if len(records) < page_size or (total and len(out) >= total):
                break
            page += 1
        if total and len(out) < total:
            logger.warning(
                "wanted/missing: %d of %d album(s) collected -- not a complete "
                "answer", len(out), total)
            raise LidarrUnavailable("wanted/missing incomplete: %d of %d"
                                    % (len(out), total))
        return out

    def release_search(self, album_id: int) -> List[Dict[str, Any]]:
        """
        Run Lidarr's INTERACTIVE indexer search for an album and return the
        candidate releases (GET /api/v1/release?albumId=). This is the same call
        the Lidarr UI makes when you click Interactive Search; it blocks while
        the indexers are queried. Release dicts carry guid, indexerId, title,
        seeders, size, protocol, quality, rejections, downloadUrl. [] on error.
        """
        try:
            # Interactive search can take a while (indexers) -- use a longer
            # timeout than the shared 30s _get helper.
            r = self.session.get(
                self._url(f"/api/v1/release?albumId={int(album_id)}"),
                timeout=120,
            )
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else []
        except Exception as exc:  # noqa: BLE001
            logger.warning("release search failed for album %s: %s", album_id, exc)
            return []

    def release_search_artist(self, artist_id: int) -> List[Dict[str, Any]]:
        """
        Artist-scope interactive search (GET /api/v1/release?artistId=) -- the
        same call the artist page's top 'Interactive Search' button makes.
        Surfaces whole-artist releases (discography/collection torrents that a
        single-album search never returns). Same release dict shape as
        release_search. [] on error.
        """
        try:
            r = self.session.get(
                self._url(f"/api/v1/release?artistId={int(artist_id)}"),
                timeout=120,
            )
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else []
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "artist release search failed for artist %s: %s", artist_id, exc)
            return []

    def _target_monitored(
        self, album_id: Optional[int], artist_id: Optional[int],
    ) -> Tuple[bool, str]:
        """Is the thing we are about to grab actually wanted?

        Returns (ok, why-not). False ONLY when Lidarr positively says the
        album or its artist is unmonitored -- if the lookup fails or there is
        no id to check, the answer is yes, because a grab must not be blocked
        by a hiccup. Cached briefly so a loop over candidates for one album
        costs a single lookup.
        """
        now = time.time()
        for kind, ident in (("album", album_id), ("artist", artist_id)):
            if ident is None:
                continue
            try:
                key = (kind, int(ident))
            except (TypeError, ValueError):
                continue
            hit = self._monitored_seen.get(key)
            if hit and (now - hit[0]) < self._MONITORED_TTL:
                if not hit[1]:
                    return False, hit[2]
                return True, ""
            try:
                if kind == "album":
                    rec = self.get_album(int(ident)) or {}
                    art = rec.get("artist") or {}
                    if rec.get("monitored") is False:
                        why = "album %s (%r) is not monitored" % (
                            ident, rec.get("title"))
                        self._monitored_seen[key] = (now, False, why)
                        return False, why
                    if art.get("monitored") is False:
                        why = "artist %r is not monitored" % art.get("artistName")
                        self._monitored_seen[key] = (now, False, why)
                        return False, why
                    if rec:
                        self._monitored_seen[key] = (now, True, "")
                        return True, ""
                else:
                    rec = self.get_artist(int(ident)) or {}
                    if rec.get("monitored") is False:
                        why = "artist %r is not monitored" % rec.get("artistName")
                        self._monitored_seen[key] = (now, False, why)
                        return False, why
                    if rec:
                        self._monitored_seen[key] = (now, True, "")
                        return True, ""
            except Exception as exc:  # noqa: BLE001
                logger.debug("monitored check failed for %s %s: %s",
                             kind, ident, exc)
                return True, ""
        return True, ""

    def release_grab(
        self,
        guid: str,
        indexer_id: int,
        album_id: Optional[int] = None,
        artist_id: Optional[int] = None,
        allow_unmonitored: bool = False,
    ) -> bool:
        """
        Grab one specific release (interactive push): POST /api/v1/release
        {guid, indexerId}. Lidarr sends it to its download client (qBittorrent)
        and creates a queue item whose `downloadId` is the torrent hash. Returns
        True on success.

        `album_id` / `artist_id` are the FORCED attribution the Lidarr UI sends
        when you confirm its "Grab Release" dialog. Lidarr's interactive search
        returns plenty of releases it could not parse to a library artist --
        they show the red (!) with rejection `Unknown Artist` and
        `downloadAllowed: false` (RuTracker's `(Rock) [LP] [24/192] Artist -
        Album ...` naming is the usual case). A bare {guid, indexerId} POST for
        those hits `remoteAlbum.Artist == null` server-side and comes back 404,
        which is why the pipeline used to skip exactly the releases the user
        would have grabbed by hand. Passing the ids we already know makes Lidarr
        attribute the release to that album instead of re-parsing the title --
        the same thing clicking "Grab" does.
        """
        if not allow_unmonitored:
            ok, why = self._target_monitored(album_id, artist_id)
            if not ok:
                logger.warning(
                    "Grab REFUSED -- %s. Lidarr does not import into an "
                    "unmonitored album, so the download would be paid for and "
                    "then sit there: an unmonitored ABBA took a 6 GB Waterloo "
                    "DSD this way.", why,
                )
                return False
        payload: Dict[str, Any] = {"guid": guid, "indexerId": int(indexer_id)}
        if album_id is not None:
            payload["albumId"] = int(album_id)
        if artist_id is not None:
            payload["artistId"] = int(artist_id)
        try:
            self._post("/api/v1/release", payload)
            return True
        except Exception as exc:  # noqa: BLE001
            # A 404 here is the EXPECTED answer for any release Lidarr cannot
            # attribute to a library artist -- every cross-artist compilation --
            # and the caller handles it by adding the magnet itself. Logging it
            # as a WARNING with the full guid dumped a 2KB magnet (every tracker
            # URL) per attempt and read like a fault, so an ordinary, handled
            # outcome looked like the pipeline breaking. Anything that is NOT a
            # 404 is still a real problem and still warns.
            resp = getattr(exc, "response", None)
            status = getattr(resp, "status_code", None)
            if resp is not None and self._is_client_conflict(resp):
                logger.info(
                    "release grab declined: qBittorrent already holds this "
                    "torrent (409 Conflict) -- a copy the pipeline leaves "
                    "alone; next candidate")
            elif status == 404:
                logger.info(
                    "release grab declined by Lidarr (404 -- it cannot match "
                    "this release to a library artist/album%s); caller will add "
                    "it directly if it has a magnet",
                    "" if album_id is None
                    else f", even with albumId={album_id} forced")
            else:
                logger.warning("release grab failed (guid=%s): %s",
                               str(guid)[:80], exc)
            return False

    # ---- Public API ------------------------------------------------------

    def ping(self) -> bool:
        try:
            self._get("/api/v1/system/status")
            return True
        except Exception as exc:
            logger.error("Lidarr ping failed: %s", exc)
            return False

    def downloaded_albums_scan(
        self,
        staging_dir: Path,
        download_client_id: Optional[str] = None,
    ) -> Optional[int]:
        """
        Ask Lidarr to import a completed download from `staging_dir`.

        If `download_client_id` is given, Lidarr ties the scan to the
        matching queue entry -- so on success it removes the queue row
        and marks that specific download as grabbed-and-imported (exactly
        what unpackerr does for stuck entries).

        Returns the command id on success, None on failure.
        """
        try:
            lidarr_path = self.windows_to_lidarr(staging_dir)
        except UnmappedPath as exc:
            logger.error("DownloadedAlbumsScan not sent: %s", exc)
            return None
        payload: Dict[str, Any] = {
            "name": "DownloadedAlbumsScan",
            "path": lidarr_path,
            "importMode": "Move",
        }
        if download_client_id:
            payload["downloadClientId"] = download_client_id
        try:
            resp = self._post("/api/v1/command", payload)
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info(
                "Triggered DownloadedAlbumsScan id=%s on %s (dl_id=%s)",
                cmd_id, lidarr_path, download_client_id or "<none>",
            )
            return cmd_id
        except Exception as exc:
            logger.error("DownloadedAlbumsScan failed: %s", exc)
            return None

    def queue_find_for(
        self, artist_name: str, album_name: str
    ) -> Optional[Dict[str, Any]]:
        """
        Look up the download-client queue entry matching this artist/album:
        the artist exactly, and the album in its title. Returns the full
        queue record (its `downloadId` correlates a scan). There is no
        artist-less fallback: "album name appears in any title" matched
        Confidence Man's '5AM (LA LA LA)' for Priscilla Ahn's 'La La La'.
        """
        entries = self.queue_list()
        if not entries:
            return None
        tgt_artist = (artist_name or "").strip().lower()
        tgt_album = (album_name or "").strip().lower()
        # Pass 1: exact artist + album-in-title.
        for e in entries:
            e_artist = ((e.get("artist") or {}).get("artistName") or "").lower()
            title = (e.get("title") or "").lower()
            if tgt_artist and e_artist == tgt_artist and (
                not tgt_album or tgt_album in title
            ):
                return e
        return None

    def process_monitored_downloads(self) -> Optional[int]:
        """
        Nudge Lidarr to re-examine its download-client queue right now
        instead of waiting for its next scheduled sweep. Equivalent to
        clicking 'Interactive Search' / 'Refresh' on the Activity page.
        """
        try:
            resp = self._post(
                "/api/v1/command", {"name": "ProcessMonitoredDownloads"}
            )
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info("Triggered ProcessMonitoredDownloads id=%s", cmd_id)
            return cmd_id
        except Exception as exc:
            logger.warning("ProcessMonitoredDownloads failed: %s", exc)
            return None

    def command_status(self, command_id: int) -> Optional[str]:
        """queued | started | completed | failed | aborted ...; "gone" when
        Lidarr answers 404 -- it no longer holds the command (its command
        records live in memory: a restart or its housekeeping drops them), so
        it will never report again; None when Lidarr gave no answer. A 404
        read as "no answer" kept three harvest purges pending for good and
        asked about them every pass (192 warnings in 72 h, Dec 2026)."""
        try:
            resp = self._get(f"/api/v1/command/{command_id}")
            return resp.get("status")  # queued | started | completed | failed
        except requests.HTTPError as exc:
            if getattr(exc.response, "status_code", None) == 404:
                logger.info("command_status(%s): Lidarr no longer holds this "
                            "command", command_id)
                return "gone"
            logger.warning("command_status(%s) failed: %s", command_id, exc)
            return None
        except Exception as exc:
            logger.warning("command_status(%s) failed: %s", command_id, exc)
            return None

    def command_record(self, command_id: int) -> Optional[Dict[str, Any]]:
        """Full command record including message/exception/result fields."""
        try:
            return self._get(f"/api/v1/command/{command_id}")
        except Exception as exc:
            logger.warning("command_record(%s) failed: %s", command_id, exc)
            return None

    @staticmethod
    def command_succeeded(record: Optional[Dict[str, Any]]) -> bool:
        """True only for a record Lidarr reports as completed. The record
        wait_for_command returns is not a verdict: it is also returned for
        failed, aborted, and a wait that timed out while still running."""
        return str((record or {}).get("status") or "").lower() == "completed"

    def import_failed_on_long_name(self, since: float,
                                   paths: List[str]) -> Optional[bool]:
        """Did Lidarr fail to import one of `paths` (its own paths) after the
        epoch `since` because a folder or file name it builds is longer than
        the file system takes? Such a ManualImport still reads "completed";
        only Lidarr's log says why: "Couldn't import track <path>" with a
        PathTooLongException. None when the log cannot be read -- an outage
        is not an answer."""
        from datetime import datetime
        want = [str(p).replace("\\", "/") for p in paths if p]
        if not want:
            return False
        try:
            recs = (self._get("/api/v1/log", page=1, pageSize=500,
                              sortKey="time", sortDirection="descending",
                              level="warn") or {}).get("records") or []
        except Exception as exc:  # noqa: BLE001
            logger.warning("Lidarr's log could not be read: %s", exc)
            return None
        for r in recs:
            try:
                t = datetime.fromisoformat(
                    str(r.get("time") or "").replace("Z", "+00:00")).timestamp()
            except ValueError:
                t = None
            if t is not None and t < since - 5:
                break                       # newest first: the rest is older
            kind = "%s %s" % (r.get("exceptionType") or "", r.get("exception") or "")
            msg = str(r.get("message") or "")
            if "PathTooLongException" in kind and any(w in msg for w in want):
                return True
        return False

    def wait_for_command(
        self,
        command_id: int,
        timeout_seconds: int = 60,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """
        Poll /api/v1/command/{id} until it reaches a terminal state
        (completed / failed / aborted) or `timeout_seconds` elapses.
        Returns the final record (or last partial if timed out).
        """
        terminal = {"completed", "failed", "aborted"}
        deadline = time.monotonic() + timeout_seconds
        last: Dict[str, Any] = {}
        while time.monotonic() < deadline:
            rec = self.command_record(command_id)
            if rec:
                last = rec
                status = (rec.get("status") or "").lower()
                if status in terminal:
                    return rec
            time.sleep(poll_interval)
        return last

    # ---- manual-import probe cache ---------------------------------------

    def _folder_signature(self, folder_path: str) -> Optional[str]:
        """File count, total size and newest mtime for a folder: ~10ms
        against an album folder, versus a ~20s /manualimport probe. Returns
        None when the path is not visible from here (then nothing is cached,
        which is the safe answer).
        """
        root = Path(folder_path)
        try:
            if not root.is_dir():
                return None
        except OSError:
            return None
        count = 0
        total = 0
        newest = 0.0
        stack = [str(root)]
        try:
            while stack:
                with os.scandir(stack.pop()) as it:
                    for entry in it:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                            continue
                        st = entry.stat(follow_symlinks=False)
                        count += 1
                        total += st.st_size
                        if st.st_mtime > newest:
                            newest = st.st_mtime
        except OSError:
            return None
        return "%d:%d:%.0f" % (count, total, newest)

    def _load_mi_cache(self) -> None:
        """Load at startup and drop anything already expired, so a
        restart mid-pass does not re-pay for probes it already made.
        """
        if self.manualimport_cache_seconds <= 0:
            return
        try:
            raw = json.loads(self._mi_cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        now = time.time()
        kept = {k: v for k, v in (raw or {}).items()
                if isinstance(v, dict)
                and now - float(v.get("at") or 0) < self.manualimport_cache_seconds}
        self._mi_cache = kept
        if kept:
            logger.info("manualimport cache: %d live entry(ies) restored",
                        len(kept))

    def flush(self) -> None:
        """Write what the debounce left in memory (pass end, shutdown)."""
        self._save_mi_cache(force=True)

    def _save_mi_cache(self, force: bool = False) -> None:
        """Checkpoint during the pass (temp file + replace, so a kill
        cannot truncate it), pruned by age and bounded by BYTES: one probe of
        a 47-file folder serialises to ~270 KB, so an unbounded file would
        reach tens of MB in a pass and be rewritten on every probe. Newest
        entries are kept up to the budget; the rest stay in memory only.
        Writes are debounced so a burst of probes costs one write.
        """
        if self.manualimport_cache_seconds <= 0:
            return
        now = time.time()
        self._mi_cache = {
            k: v for k, v in self._mi_cache.items()
            if now - float(v.get("at") or 0) < self.manualimport_cache_seconds
        }
        if not force and (now - self._mi_last_save) < self._MI_SAVE_EVERY:
            return
        budget = self._MI_FILE_BUDGET
        keep: Dict[str, Any] = {}
        for k, v in sorted(self._mi_cache.items(),
                           key=lambda kv: -float(kv[1].get("at") or 0)):
            blob = json.dumps({k: v})
            if len(blob) > budget:
                continue
            budget -= len(blob)
            keep[k] = v
        try:
            tmp = self._mi_cache_file.with_suffix(
                self._mi_cache_file.suffix + ".tmp")
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(keep), encoding="utf-8")
            tmp.replace(self._mi_cache_file)
            self._mi_last_save = now
        except OSError as exc:
            logger.debug("manualimport cache: could not save: %s", exc)

    def grabbed_download(self, download_id: str) -> Optional[bool]:
        """Did Lidarr itself grab the download with this id (a torrent's
        infohash)? Its history holds a Grabbed event (eventType 1) whose
        downloadId is the hash in UPPER case. True / False; None when Lidarr
        could not be asked -- which is neither."""
        try:
            d = self._get("/api/v1/history", downloadId=str(download_id).upper(),
                          eventType=1, page=1, pageSize=1)
        except Exception as exc:  # noqa: BLE001
            logger.debug("grabbed_download(%s) failed: %s", download_id, exc)
            return None
        if not isinstance(d, dict):
            return None
        try:
            return int(d.get("totalRecords") or 0) > 0
        except (TypeError, ValueError):
            return None

    def grabbed_for(self, download_id: str) -> Optional[Set[int]]:
        """The albums Lidarr's history says this download (a torrent's
        infohash) was ever grabbed for; None when it could not be asked. The
        queue names one album of a discography, or the last one."""
        try:
            d = self._get("/api/v1/history", downloadId=str(download_id).upper(),
                          eventType=1, page=1, pageSize=500)
            return {int(r["albumId"]) for r in d["records"] if r.get("albumId")}
        except Exception as exc:  # noqa: BLE001
            logger.debug("grabbed_for(%s) failed: %s", download_id, exc)
            return None

    def trackfile_qualities(self, ids) -> Dict[int, int]:
        """{track file id: quality id} for the library files with these ids.
        {} when there is nothing to ask or Lidarr could not be asked (a
        partial answer is never returned)."""
        uniq: List[int] = []
        for i in ids or []:
            try:
                n = int(i)
            except (TypeError, ValueError):
                continue
            if n > 0 and n not in uniq:
                uniq.append(n)
        if not uniq:
            return {}
        out: Dict[int, int] = {}
        try:
            for k in range(0, len(uniq), 100):
                rows = self._get("/api/v1/trackfile", trackFileIds=uniq[k:k + 100])
                for r in rows or []:
                    qid = ((r.get("quality") or {}).get("quality") or {}).get("id")
                    if r.get("id") is not None and qid is not None:
                        out[int(r["id"])] = int(qid)
        except Exception as exc:  # noqa: BLE001
            logger.debug("trackfile_qualities failed: %s", exc)
            return {}
        return out

    @staticmethod
    def _media_of(row) -> Tuple[int, str]:
        """(audio channels, quality name) of one track file resource: 0 and ""
        for what Lidarr does not carry -- unknown, which is never "fewer"."""
        try:
            ch = int(float(((row.get("mediaInfo") or {}).get("audioChannels"))
                           or 0))
        except (AttributeError, TypeError, ValueError):
            ch = 0
        try:
            name = str((((row.get("quality") or {}).get("quality") or {})
                        .get("name")) or "")
        except AttributeError:
            name = ""
        return max(ch, 0), name

    def trackfile_media(self, ids) -> Dict[int, Tuple[int, str]]:
        """{track file id: (audio channels, quality name)} for the library
        files with these ids. {} when there is nothing to ask or Lidarr could
        not be asked (a partial answer is never returned), like
        trackfile_qualities. What multichannel precedence compares: Lara
        Fabian's '9' arrives from its SACD as 6-channel FLAC while the library
        holds it as 2-channel AAC, and Lidarr's quality profile alone calls
        such a file "not an upgrade" (it never counts channels)."""
        uniq: List[int] = []
        for i in ids or []:
            try:
                n = int(i)
            except (TypeError, ValueError):
                continue
            if n > 0 and n not in uniq:
                uniq.append(n)
        if not uniq:
            return {}
        out: Dict[int, Tuple[int, str]] = {}
        try:
            for k in range(0, len(uniq), 100):
                rows = self._get("/api/v1/trackfile", trackFileIds=uniq[k:k + 100])
                for r in rows or []:
                    if r.get("id") is not None:
                        out[int(r["id"])] = self._media_of(r)
        except Exception as exc:  # noqa: BLE001
            logger.debug("trackfile_media failed: %s", exc)
            return {}
        return out

    def album_trackfile_media(self, album_id) -> List[Tuple[int, str]]:
        """[(audio channels, quality name)] of every library file of this
        album. [] when it has none or Lidarr could not be asked: an empty
        answer is no evidence, and the caller keeps what it did before."""
        try:
            rows = self._get("/api/v1/trackfile", albumId=int(album_id)) or []
            return [self._media_of(r) for r in rows if isinstance(r, dict)]
        except Exception as exc:  # noqa: BLE001
            logger.debug("album_trackfile_media(%s) failed: %s", album_id, exc)
            return []

    def quality_profile_index(self, profile_id) -> Dict[int, int]:
        """{quality id: position} in a quality profile; a higher position is a
        better quality (Lidarr lists a profile's items in ASCENDING order, and
        every quality of a group shares the group's position). {} when the
        profile could not be read."""
        try:
            pid = int(profile_id)
            if pid <= 0:
                return {}
            d = self._get("/api/v1/qualityprofile/%d" % pid)
            out: Dict[int, int] = {}
            for i, item in enumerate((d or {}).get("items") or []):
                qid = (item.get("quality") or {}).get("id")
                if qid is not None:
                    out[int(qid)] = i
                for sub in item.get("items") or []:
                    sid = (sub.get("quality") or {}).get("id")
                    if sid is not None:
                        out[int(sid)] = i
            return out
        except Exception as exc:  # noqa: BLE001
            logger.debug("quality_profile_index(%s) failed: %s", profile_id, exc)
            return {}

    def manual_import_candidates(
        self, folder_path: str, artist_id: Optional[int] = None,
        force: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Ask Lidarr what it would do with the given folder via its manual
        import endpoint. Returns the list of parsed track records, each
        with whatever match Lidarr found plus a `rejections` array that
        explains *why* a file wouldn't auto-import. Invaluable for
        diagnosing silent refusals.

        Pass `artist_id` whenever it's known (resolved from the audio TAGS):
        Lidarr's manual-import parses the FOLDER NAME to guess the artist, so a
        folder named without it -- e.g. "[1996] Infinite" -- yields ZERO
        candidates unless we hand Lidarr the artistId hint.
        """
        params = {"folder": folder_path, "filterExistingFiles": "false"}
        if artist_id:
            params["artistId"] = int(artist_id)

        key = "%s|%s" % (folder_path, artist_id or "")
        sig = (self._folder_signature(folder_path)
               if self.manualimport_cache_seconds > 0 and not force else None)
        if sig is not None:
            hit = self._mi_cache.get(key)
            if (hit and hit.get("sig") == sig
                    and (time.time() - float(hit.get("at") or 0))
                    < self.manualimport_cache_seconds):
                data = hit.get("data") or []
                logger.info(
                    "manualimport: %s -> %d candidates (cached %ds ago, "
                    "folder unchanged -- saved a ~20s probe)",
                    folder_path, len(data),
                    int(time.time() - float(hit.get("at") or 0)),
                )
                return data
        try:
            # Lidarr scans and match-parses EVERY file in the folder before it
            # answers, so a multi-disc box (Pet Shop Boys "SMASH", the Maria
            # Callas 60-CD set) routinely blows past the shared 30s _get
            # budget -- the read times out, we return [] and the album is
            # wrongly treated as having no import candidates. Give it the same
            # 120s+ headroom the interactive-search calls get, scaled up
            # because a 200-file box is the worst case.
            r = self.session.get(
                self._url("/api/v1/manualimport"),
                params=params,
                timeout=self.manualimport_timeout,
            )
            r.raise_for_status()
            data = r.json() or []
            logger.info(
                "manualimport: %s -> %d candidates",
                folder_path, len(data),
            )
            for c in data[:5]:
                logger.info(
                    "  path=%s artist=%s album=%s tracks=%d rejections=%s",
                    c.get("path"),
                    (c.get("artist") or {}).get("artistName"),
                    (c.get("album") or {}).get("title"),
                    len(c.get("tracks") or []),
                    [r.get("reason") for r in (c.get("rejections") or [])],
                )
            if sig is not None:
                self._mi_cache[key] = {"sig": sig, "at": time.time(),
                                       "data": data}
                self._save_mi_cache()
            return data
        except Exception as exc:
            logger.warning("manualimport query failed for %s: %s", folder_path, exc)
            return []

    def _no_orphaning_switch(
        self, files: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Drop the files whose import would orphan files already filed.

        Lidarr makes the release a ManualImport names the album's monitored
        release; tracks are per release and no file is carried over, so the
        files filed on the old one no longer count (_switch_orphans). On 30 Sep a compilation forced into 'ABBA'
        (1975) moved it from its 11-track release to an 18-track one, and 13
        of its files were orphaned; every later import onto their paths then
        failed on DestinationAlreadyExists. A file is sent only when its
        release is the monitored one, or the album holds no file yet. An album
        Lidarr cannot be asked about sends nothing."""
        targets: Dict[int, set] = {}
        for f in files:
            try:
                targets.setdefault(int(f.get("albumId")), set()).add(
                    int(f.get("albumReleaseId") or 0))
            except (TypeError, ValueError):
                continue
        refused: set = set()
        for album_id, rids in targets.items():
            gen = getattr(self, "failure_generation", 0)
            album = self.get_album(album_id)
            if album is None or getattr(self, "failure_generation", 0) != gen:
                refused |= {(album_id, r) for r in rids}
                continue
            monitored = {r.get("id") for r in (album.get("releases") or [])
                         if r.get("monitored")}
            held = None
            for rid in rids:
                if not rid or rid in monitored:
                    continue
                if held is None:
                    held = self._files_held(album_id)
                if not held:
                    continue
                refused.add((album_id, rid))
                if held < 0:
                    continue
                logger.warning(
                    "ManualImport: not sending file(s) for album %r (%s) on "
                    "release %s -- switching to it would orphan %d file(s) "
                    "already in the library", album.get("title"), album_id,
                    rid, held)
        if not refused:
            return files

        def _key(f):
            try:
                return (int(f.get("albumId")), int(f.get("albumReleaseId") or 0))
            except (TypeError, ValueError):
                return None
        return [f for f in files if _key(f) not in refused]

    def _no_worse_over_better(
        self, files: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Drop the files that would take the place of a better one.

        A ManualImport does not ask whether a file is an upgrade: the file a
        track has is deleted, for good without a recycle bin. Lidarr's own
        "Not an upgrade" stays unsaid when it turns the folder down as a whole
        ("Has unmatched tracks"), and those folders are imported anyway. On
        23 Dec 2026 an MP3 folder of 22 songs replaced the 18 FLACs of a
        complete album that way (Barry Manilow, The Greatest Songs of the
        Seventies).

        Better = higher in the artist's quality profile, Lidarr's own order.
        A file that lies in the artist's folder already is left to its caller:
        there a right song may take the place of a wrong one. An album Lidarr
        cannot be asked about sends nothing."""
        by_album: Dict[int, List[Dict[str, Any]]] = {}
        for f in files:
            try:
                by_album.setdefault(int(f.get("albumId")), []).append(f)
            except (TypeError, ValueError):
                continue
        refused: List[int] = []
        for album_id, group in by_album.items():
            gen = getattr(self, "failure_generation", 0)
            album = self.get_album(album_id) or {}
            artist = album.get("artist") or {}
            home = str(artist.get("path") or "").rstrip("/") + "/"
            coming = [f for f in group if home == "/"
                      or not str(f.get("path") or "").startswith(home)]
            held = {t.get("id"): t.get("trackFileId")
                    for t in self.list_tracks_for_album(album_id) or []
                    if t.get("trackFileId")}
            ids = {held[t] for f in coming for t in f.get("trackIds") or []
                   if t in held}
            have = self.trackfile_qualities(ids)
            rank = (self.quality_profile_index(artist.get("qualityProfileId"))
                    if ids else {})
            if (getattr(self, "failure_generation", 0) != gen
                    or (ids and not (rank and ids <= set(have)))):
                logger.warning(
                    "ManualImport: not sending %d file(s) for album %s -- "
                    "Lidarr did not say what the library holds",
                    len(group), album_id)
                refused += map(id, group)
                continue
            worse = []
            for f in coming:
                q = ((f.get("quality") or {}).get("quality") or {}).get("id")
                # A quality the profile does not know is no better than any.
                if any(rank.get(q, -1) < rank.get(have[held[t]], -1)
                       for t in f.get("trackIds") or [] if t in held):
                    worse.append(f)
            if worse:
                logger.warning(
                    "ManualImport: not sending %d of %d file(s) for album %r "
                    "(%s) -- the library holds the song in a better quality, "
                    "e.g. %s", len(worse), len(group), album.get("title"),
                    album_id, str(worse[0].get("path")).rsplit("/", 1)[-1])
                refused += map(id, worse)
        gone = set(refused)
        return [f for f in files if id(f) not in gone]

    def manual_import_positional(
        self,
        candidates: List[Dict[str, Any]],
        tracks: List[Dict[str, Any]],
        album_id: int,
        release_id: int,
        artist_id: int,
    ) -> Optional[int]:
        """
        Last-resort force-import: pair candidates (file paths) to tracks
        by POSITION. Used when Lidarr's fuzzy matcher refuses all files
        even though disk count == release trackCount -- the tracks and
        files name differently but live in the same order.

        We take candidates sorted by path (natural filename order) and
        tracks sorted by (mediumNumber, absoluteTrackNumber) and zip them.
        Each item is sent with disableReleaseSwitching=True so Lidarr
        doesn't second-guess us.

        Returns the command id or None if the counts don't align or the
        ManualImport fails.
        """
        if not candidates or not tracks:
            logger.warning(
                "manual_import_positional: no candidates (%d) or tracks (%d)",
                len(candidates), len(tracks),
            )
            return None
        usable_cands = [c for c in candidates if c.get("path")]
        if len(usable_cands) != len(tracks):
            logger.warning(
                "manual_import_positional: count mismatch "
                "(candidates=%d tracks=%d); refusing to force-match",
                len(usable_cands), len(tracks),
            )
            return None
        usable_cands.sort(key=lambda c: (c.get("path") or "").lower())
        tracks_sorted = sorted(
            tracks,
            key=lambda t: (
                t.get("mediumNumber") or 1,
                t.get("absoluteTrackNumber")
                or t.get("trackNumber")
                or 0,
            ),
        )
        files = []
        for cand, trk in zip(usable_cands, tracks_sorted):
            tid = trk.get("id")
            if not tid:
                continue
            files.append({
                "path": cand.get("path"),
                "artistId": artist_id,
                "albumId": album_id,
                "albumReleaseId": release_id,
                "trackIds": [tid],
                "quality": cand.get("quality"),
                "releaseGroup": cand.get("releaseGroup") or "",
                "disableReleaseSwitching": True,
                "additionalFile": False,
                "replaceExistingFiles": False,
            })
        files = self._no_worse_over_better(
            self._no_orphaning_switch(files))
        if not files:
            logger.warning("manual_import_positional: no usable file/track pairs")
            return None
        payload = {
            "name": "ManualImport",
            "files": files,
            "importMode": "move",
            "replaceExistingFiles": False,
        }
        try:
            resp = self._post("/api/v1/command", payload)
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info(
                "Triggered positional ManualImport id=%s with %d files "
                "(album=%s release=%s)",
                cmd_id, len(files), album_id, release_id,
            )
            return cmd_id
        except Exception as exc:
            body = ""
            resp_obj = getattr(exc, "response", None)
            if resp_obj is not None:
                try:
                    body = resp_obj.text[:500]
                except Exception:
                    body = "(body unreadable)"
            logger.error(
                "positional ManualImport failed: %s | body=%s | first=%s",
                exc, body, (files[0] if files else None),
            )
            return None

    def manual_import_apply_files(
        self, files: List[Dict[str, Any]], import_mode: str = "move",
    ) -> Optional[int]:
        """
        Commit a ManualImport from ALREADY-BUILT file entries (path, artistId,
        albumId, albumReleaseId, trackIds, quality...). Used by album assembly,
        which knows the exact track id for every file it gathered, so Lidarr must
        not be left to guess the mapping. Returns the command id or None.
        """
        payload = [f for f in (files or [])
                   if f.get("path") and f.get("albumId") and f.get("trackIds")]
        payload = self._no_worse_over_better(
            self._no_orphaning_switch(payload))
        if not payload:
            logger.warning("manual_import_apply_files: nothing importable")
            return None
        try:
            resp = self._post("/api/v1/command", {
                "name": "ManualImport", "files": payload,
                "importMode": import_mode,
                # Never True. Combined with importMode="move" on a file that is
                # already inside the library, Lidarr moves the file onto itself
                # and deletes the "existing" copy -- with the recycle bin off
                # that is permanent, and it destroyed every audio file in
                # Frida / Shine (1984). The prefer-lossless path moves the
                # redundant file aside and rescans instead.
                "replaceExistingFiles": False,
            })
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info("assembly ManualImport id=%s with %d file(s) (mode=%s)",
                        cmd_id, len(payload), import_mode)
            return cmd_id
        except Exception as exc:
            body = ""
            r = getattr(exc, "response", None)
            if r is not None:
                try:
                    body = r.text[:400]
                except Exception:
                    body = "(unreadable)"
            logger.error("assembly ManualImport failed: %s | body=%s", exc, body)
            return None

    def manual_import_apply(self, items: List[Dict[str, Any]]) -> Optional[int]:
        """
        Commit a ManualImport command. `items` is what you got back from
        manual_import_candidates() after filtering out anything with
        hard rejections. Returns the command id or None.

        We're conservative about what we send: Lidarr's ManualImport
        returns 500 when required fields (artistId / albumId /
        albumReleaseId / trackIds) are missing, so items without all of
        them are dropped here.
        """
        if not items:
            return None
        files = []
        for it in items:
            artist_id = (it.get("artist") or {}).get("id")
            album_id = (it.get("album") or {}).get("id")
            release_id = (it.get("albumRelease") or {}).get("id")
            track_ids = [t["id"] for t in (it.get("tracks") or []) if t.get("id")]
            if not all([it.get("path"), artist_id, album_id, release_id, track_ids]):
                logger.debug(
                    "Skipping ManualImport item with missing fields: "
                    "path=%r artistId=%r albumId=%r releaseId=%r tracks=%d",
                    it.get("path"), artist_id, album_id, release_id, len(track_ids),
                )
                continue
            files.append({
                "path": it.get("path"),
                "artistId": artist_id,
                "albumId": album_id,
                "albumReleaseId": release_id,
                "trackIds": track_ids,
                "quality": it.get("quality"),
                "releaseGroup": it.get("releaseGroup") or "",
                "disableReleaseSwitching": False,
                "additionalFile": False,
                "replaceExistingFiles": False,
            })
        files = self._no_worse_over_better(
            self._no_orphaning_switch(files))
        if not files:
            logger.warning("ManualImport: no items have the fields Lidarr requires")
            return None
        payload = {
            "name": "ManualImport",
            "files": files,
            "importMode": "move",
            "replaceExistingFiles": False,
        }
        try:
            resp = self._post("/api/v1/command", payload)
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info("Triggered ManualImport id=%s with %d files", cmd_id, len(files))
            return cmd_id
        except Exception as exc:
            # Surface the HTTP body (if any) so we can see Lidarr's reason.
            body = ""
            resp_obj = getattr(exc, "response", None)
            if resp_obj is not None:
                try:
                    body = resp_obj.text[:500]
                except Exception:
                    body = "(body unreadable)"
            logger.error(
                "ManualImport failed: %s | body=%s | first file=%s",
                exc, body, (files[0] if files else None),
            )
            return None

    # ---- Download-client queue management ----------------------------

    # Lidarr's QBittorrentState: what its qBittorrent client does to a grab.
    _QBIT_INITIAL_STATES = {0: "start", 1: "force", 2: "stop"}

    def qbit_initial_state(self, category: str = "") -> Optional[str]:
        """The Initial State of Lidarr's qBittorrent download client --
        'start', 'force' or 'stop' -- for the enabled client whose music
        category is `category` (else the first enabled one). None when Lidarr
        does not answer or has no such client. Read at most every 10 min."""
        now = time.time()
        cache = getattr(self, "_qbit_state_cache", None)
        if cache and cache[0] == category and now - cache[1] < 600:
            return cache[2]
        try:
            clients = self._get("/api/v1/downloadclient") or []
        except Exception:  # noqa: BLE001
            return cache[2] if cache and cache[0] == category else None
        pick = None
        for c in clients:
            if not c.get("enable") or str(c.get("implementation") or "") != "QBittorrent":
                continue
            fields = {f.get("name"): f.get("value") for f in c.get("fields") or []}
            if category and str(fields.get("musicCategory") or "") == category:
                pick = fields
                break
            if pick is None:
                pick = fields
        state = None
        if pick is not None:
            try:
                state = self._QBIT_INITIAL_STATES.get(int(pick.get("initialState")))
            except (TypeError, ValueError):
                state = None
        self._qbit_state_cache = (category, now, state)
        return state

    def queue_list(self) -> List[Dict[str, Any]]:
        """Return all items currently in Lidarr's download-client queue."""
        try:
            resp = self._get(
                "/api/v1/queue",
                pageSize=1000,
                includeUnknownArtistItems="true",
            )
        except LidarrUnavailable as exc:
            # The outage was logged once when the breaker opened.
            logger.debug("queue list fetch failed: %s", exc)
            return []
        except Exception as exc:
            logger.warning("queue list fetch failed: %s", exc)
            return []
        if isinstance(resp, dict) and "records" in resp:
            return resp.get("records") or []
        return resp if isinstance(resp, list) else []

    def import_open(self, album_id: int, artist_id: int) -> bool:
        """True while something may still be filed into this album: a row of
        Lidarr's queue for it (or for its artist, no album named), a
        ManualImport of it queued or running -- or when Lidarr cannot say."""
        gen = self.failure_generation
        rows = self.queue_list()
        try:
            commands = self._get("/api/v1/command")
        except Exception:  # noqa: BLE001
            return True
        if self.failure_generation != gen or not isinstance(commands, list):
            return True
        for r in rows:
            if r.get("albumId") == album_id or (
                    not r.get("albumId") and r.get("artistId") == artist_id):
                return True
        return any(
            f.get("albumId") == album_id
            for c in commands
            if str(c.get("name") or "") == "ManualImport"
            and str(c.get("status") or "").lower() in ("queued", "started")
            for f in (c.get("body") or {}).get("files") or [])

    def queue_remove(
        self,
        queue_id: int,
        remove_from_client: bool = False,
        blocklist: bool = False,
    ) -> bool:
        """DELETE /api/v1/queue/{id}. Returns True on success.

        A row Lidarr answers NotFound for is remembered and not asked about
        again: it stays in the queue list, and every pass re-sent the DELETE
        (and Lidarr logged a Fatal each time). So is a row Lidarr cannot
        drop without touching the client (`_is_unignorable_row`)."""
        gone = self.__dict__.setdefault("_queue_gone", set())
        if queue_id in gone:
            return False
        url = self._url(f"/api/v1/queue/{queue_id}")
        params = {
            "removeFromClient": "true" if remove_from_client else "false",
            "blocklist": "true" if blocklist else "false",
        }
        try:
            r = self.session.delete(url, params=params, timeout=30)
            if r.status_code == 404 or (r.status_code >= 500
                                        and self._is_not_found(r)):
                # Row already gone -- common with grouped downloads where
                # removing one entry collapses the whole download's grouping
                # -- or listed but not removable by id.
                logger.debug("queue_remove(%s): not found -- not asked again",
                             queue_id)
                gone.add(queue_id)
                return False
            if (r.status_code >= 500 and not remove_from_client
                    and not blocklist and self._is_unignorable_row(r)):
                logger.info("queue_remove(%s): Lidarr cannot drop a row with no "
                            "artist/album unless it is removed from the client "
                            "-- left to Lidarr, not asked again", queue_id)
                gone.add(queue_id)
                return False
            r.raise_for_status()
            return True
        except Exception as exc:
            logger.warning("queue_remove(%s) failed: %s", queue_id, exc)
            return False

    def list_artists(self) -> List[Dict[str, Any]]:
        """Every artist in Lidarr's library (each carries `foreignArtistId`, the
        MusicBrainz artist id, used by the external album audit)."""
        # Same list, same cache: song_harvest and the external audit both
        # ask for it, and it is 8.1 MB of JSON.
        return self.artists()

    def get_artist(self, artist_id: int) -> Optional[Dict[str, Any]]:
        """One artist record by Lidarr id. Wanted for `foreignArtistId` -- the
        MusicBrainz artist id -- without pulling the whole library, which
        `list_artists` would."""
        try:
            return self._get(f"/api/v1/artist/{int(artist_id)}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("get_artist(%s) failed: %s", artist_id, exc)
            return None

    # ---- failure accounting (see __init__) ------------------------------

    _BACKOFF_FIRST = 5.0
    _BACKOFF_MAX = 60.0

    def _send(self, fn, method, url, **kw):
        """One request. While Lidarr is known down, fail at once -- the first
        call after the backoff is the probe (no timer). A connection failure
        or 5xx opens the breaker; a read timeout only counts (Lidarr is slow,
        not gone -- a ManualImport can take minutes)."""
        now = time.monotonic()
        with self._down_lock:
            down = now < self._down_until
            if down:
                self.failure_generation += 1
                self._count_thread_failure()
        if down:
            raise LidarrUnavailable("Lidarr is not answering (breaker open)")
        try:
            r = fn(method, url, **kw)
        except requests.exceptions.ReadTimeout:
            with self._down_lock:
                self.failure_generation += 1
                self._count_thread_failure()
            raise
        except (requests.ConnectionError, requests.Timeout) as exc:
            self._went_down(exc)
            raise
        if (r.status_code >= 500 and not self._is_not_found(r)
                and not self._is_client_conflict(r)
                and not self._is_unreadable_search(r)
                and not self._is_unignorable_row(r)):
            if self._is_lidarr_error(r):
                # Lidarr answered, with its own error ("Failed to connect to
                # qBittorrent", "database is locked"): this call failed, so
                # it is counted, but Lidarr is up and the rest may go on.
                with self._down_lock:
                    self.failure_generation += 1
                    self._count_thread_failure()
                if self._is_multi_release(r):
                    self._multi_release_seen_at = time.time()
                self._answered()
            else:
                self._went_down("HTTP %d" % r.status_code)
        else:
            self._answered()
        return r

    @staticmethod
    def _is_lidarr_error(r) -> bool:
        """A 5xx carrying Lidarr's error body ({"message": ...}) -- Lidarr's
        error pipeline speaking, not a proxy or a dead process. 114 release
        grabs refused with "Failed to connect to qBittorrent" each opened
        the breaker for every thread."""
        try:
            body = r.json()
        except Exception:  # noqa: BLE001
            return False
        return isinstance(body, dict) and "message" in body

    @staticmethod
    def _is_multi_release(r) -> bool:
        """Lidarr's error body for an album with more than one monitored
        release ({"message": "Sequence contains more than one matching
        element"}, HTTP 500): every read that maps such an album fails with
        it. Lidarr is up; heal_multi_release_albums repairs the album."""
        try:
            body = r.json()
            return (isinstance(body, dict) and LidarrClient._MULTI_RELEASE_MARK
                    in str(body.get("message") or ""))
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _is_not_found(r) -> bool:
        """Lidarr's answer "no such thing", sent as HTTP 500: a DELETE of a
        queue row it lists but cannot look up (QueueController
        .GetTrackedDownload -> NotFoundException). That is Lidarr answering,
        not Lidarr down. Counted as an outage, one stale row (575591606,
        retried every 10 minutes) opened the breaker for every thread and
        threw away whatever they had in flight."""
        try:
            return "NotFound" in (r.text or "")[:4000]
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _is_client_conflict(r) -> bool:
        """qBittorrent's 409 Conflict to Lidarr's torrents/add, passed on as
        HTTP 500 "Failed to connect to qBittorrent": the torrent is already
        in qBittorrent. That is an answer about one release. Counted as a
        failure, one such release (Fehlfarben - Monarchie und Alltag, held
        uncategorised) ended every interactive-search pass at the album it
        reached -- all 232 such refusals in Lidarr's logs were 409s."""
        try:
            return "[409:Conflict]" in (r.text or "")[:8000]
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _is_unreadable_search(r) -> bool:
        """Lidarr's metadata server answered a search and Lidarr could not
        read the answer: HTTP 503 "Search for '...' failed. Invalid response
        received from LidarrAPI" (an artist the reply names is missing from
        it -- all 42 in Lidarr's logs). The same every time for that search:
        every 'James Blake ...' album search since 12:50 on 1 Oct, while
        'Enya Watermark' and 'lidarr:<id>' answered. Counted as a failure,
        James Blake's '200 Press' was "not judged" on every audit pass.
        "Unable to communicate with LidarrAPI" (the metadata server erroring
        or out of reach) still counts."""
        try:
            return "Invalid response received from LidarrAPI" in (r.text or "")[:4000]
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _is_unignorable_row(r) -> bool:
        """Lidarr's answer to a DELETE of a queue row it matched to no artist
        or album, without removeFromClient/blocklist: QueueController.Remove
        asks IgnoredDownloadService.IgnoreDownload, which reads
        trackedDownload.RemoteAlbum.Artist with RemoteAlbum null and throws a
        NullReferenceException (Lidarr 3.1.6.5079: HTTP 500). Lidarr is up;
        the row just cannot be dropped this way. Rows 861852112 and 812171111
        got it on 1 Oct, 468890554 every 10 minutes from 31 Oct 13:13; each
        answer counted against Lidarr, so work running meanwhile saw
        "Lidarr failed meanwhile".
        The rows-only reaper never removes from the client, so it is an
        answer about one row."""
        try:
            text = (r.text or "")[:8000]
        except Exception:  # noqa: BLE001
            return False
        return "NullReferenceException" in text and "IgnoreDownload" in text

    def thread_failures(self) -> int:
        """Lidarr failures counted on the calling thread alone (what
        failure_generation counts for every thread together)."""
        tl = getattr(self, "_thread_fail", None)
        return int(getattr(tl, "n", 0) or 0) if tl is not None else 0

    def _count_thread_failure(self) -> None:
        tl = getattr(self, "_thread_fail", None)
        if tl is not None:
            tl.n = int(getattr(tl, "n", 0) or 0) + 1

    def _went_down(self, why) -> None:
        with self._down_lock:
            self.failure_generation += 1
            self._count_thread_failure()
            first = self._down_backoff == 0.0
            self._down_backoff = (self._BACKOFF_FIRST if first
                                  else min(self._BACKOFF_MAX, self._down_backoff * 2))
            self._down_until = time.monotonic() + self._down_backoff
        if first:
            logger.warning("Lidarr is not answering (%s) -- Lidarr work waits, and "
                           "nothing decided while it fails is recorded", why)

    def _answered(self) -> None:
        with self._down_lock:
            was_down = self._down_backoff != 0.0
            self._down_backoff = 0.0
            self._down_until = 0.0
        if was_down:
            logger.info("Lidarr is answering again")

    def available(self) -> bool:
        """False while the breaker is open. Never probes."""
        return time.monotonic() >= self._down_until

    def artists(self, force: bool = False) -> List[Dict[str, Any]]:
        """Lidarr's artist list, cached briefly.

        It is 761 artists / 8.1 MB of JSON here, about 1.3s to fetch and parse,
        and `find_artist` asked for the whole thing on every single call --
        py-spy caught it in 6 of 10 samples of active threads. The list only
        changes when an artist is added or removed, so a short TTL collapses a
        burst of lookups into one fetch. force=True when freshness matters.
        """
        now = time.time()
        if (not force and self._artists
                and (now - self._artists_at) < self._ARTISTS_TTL):
            return self._artists
        try:
            fetched = self._get("/api/v1/artist")
        except Exception as exc:  # noqa: BLE001
            # One line per outage (from _went_down), not one per lookup: the
            # 27 Sep outage wrote 25,427 of these.
            (logger.debug
             if isinstance(exc, (requests.ConnectionError, requests.Timeout))
             else logger.error)("Artist list fetch failed: %s", exc)
            return self._artists or []
        if isinstance(fetched, list):
            self._artists = fetched
            self._artists_at = now
        return self._artists or []

    def find_artist(self, name: str) -> Optional[Dict[str, Any]]:
        """Search Lidarr's local library for an artist by (fuzzy) name match."""
        if not name:
            return None
        results = self.artists()
        if not results:
            return None

        target = name.strip().lower()
        # Exact-ish first.
        for a in results:
            if a.get("artistName", "").strip().lower() == target:
                return a
        # Normalized-exact (accent/&/article tolerant) -- precise, so it only
        # adds correct matches ("Sigur Rós", "Motörhead", "AC & DC").
        ntarget = _norm_artist(name)
        if ntarget:
            for a in results:
                if _norm_artist(a.get("artistName", "")) == ntarget:
                    return a
        # Stage prefix. Trackers and tags routinely carry a performer prefix
        # Lidarr's canonical name does not: the torrent, the folder AND the
        # file tags all said "DJ Tiesto" for an album Lidarr holds under
        # "Tiësto", so every test here failed and an 11-of-11 track match was
        # never even attempted. Only a NORMALIZED-EXACT match on the stripped
        # name is accepted -- never a fuzzy one -- so this can add a correct
        # match but not invent a wrong one.
        stripped = _PERFORMER_PREFIX_RE.sub("", name).strip()
        nstripped = _norm_artist(stripped) if stripped else ""
        if nstripped and nstripped != ntarget:
            for a in results:
                if _norm_artist(a.get("artistName", "")) == nstripped:
                    logger.info(
                        "find_artist: %r matched %r after dropping the "
                        "performer prefix", name, a.get("artistName"))
                    return a
        # Substring fallback.
        for a in results:
            if target in a.get("artistName", "").strip().lower():
                return a
        # Last resort: a very close spelling. Romanization of a non-Latin name
        # is not standardized, so the tag on disk and Lidarr's canonical name
        # legitimately differ by a letter or two -- "Dimash Kudaibergen" (tags,
        # cue sheets, trackers) vs "Dimash Qudaibergen" (Lidarr/MusicBrainz).
        # None of the tests above can bridge that, so the pre-flight kept
        # missing and the album was re-split on every restart for an album
        # already sitting complete in the library.
        #
        # Kept deliberately tight, because callers act destructively on a hit:
        # >= 0.90 similarity AND a clear margin over the runner-up, so an
        # ambiguous field never resolves to a guess. Logged, because a fuzzy
        # identity match should never be silent.
        #
        # A spelling variant spells the SAME words: one with a word more or
        # fewer is another name. 'J. D. Blackfoot' scored 0.90 against the
        # band 'Blackfoot' (the initials are two letters of eleven) and was
        # taken for it 49 times.
        if ntarget and len(ntarget) >= 6:
            nwords = _name_words(name)
            scored = sorted(
                ((difflib.SequenceMatcher(
                    None, ntarget, _norm_artist(a.get("artistName", ""))).ratio(), a)
                 for a in results
                 if _name_words(a.get("artistName", "")) == nwords),
                key=lambda x: x[0], reverse=True)
            if scored and scored[0][0] >= 0.90:
                runner_up = scored[1][0] if len(scored) > 1 else 0.0
                if scored[0][0] - runner_up >= 0.05:
                    best = scored[0][1]
                    logger.info(
                        "find_artist: '%s' matched '%s' on spelling (%.2f, next "
                        "best %.2f) -- romanization variant",
                        name, best.get("artistName"), scored[0][0], runner_up)
                    return best
        # LAST RESORT: ask MusicBrainz. It carries the artist's ALIASES, and
        # Lidarr stores the same MusicBrainz id, so the two can be tied
        # together without guessing at prefixes or spellings -- 'Lauryn Hill'
        # -> e8414012-... -> the artist Lidarr calls 'Ms. Lauryn Hill'. Also
        # covers stage names and misspellings, which no rule of mine would.
        return self._find_artist_via_musicbrainz(name, results)

    def _find_artist_via_musicbrainz(
        self, name: str, results: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """Resolve `name` through MusicBrainz aliases to a library artist."""
        mb = getattr(self, "mb", None)
        if mb is None:
            return None
        key = _norm_artist(name)
        cache = getattr(self, "_mb_artist_cache", None)
        if cache is None:
            cache = self._mb_artist_cache = {}
        if key in cache:                      # a real "no match" is cached too:
            mbid = cache[key]                 # MusicBrainz is ~1 req/sec
        else:
            try:
                mbid = mb.artist_mbid_for_name(name)
                cache[key] = mbid
            except Exception as exc:  # noqa: BLE001
                # Could not ask (503, timeout): not remembered, the next
                # lookup asks again -- an outage is not "no such artist".
                logger.debug("musicbrainz artist lookup failed for %r: %s",
                             name, exc)
                mbid = None
        if not mbid:
            return None
        for a in results:
            if str(a.get("foreignArtistId") or "").lower() == str(mbid).lower():
                logger.info(
                    "find_artist: '%s' resolved to '%s' via a MusicBrainz "
                    "alias (%s)", name, a.get("artistName"), mbid)
                return a
        return None

    def list_albums_for_artist(self, artist_id: int) -> List[Dict[str, Any]]:
        """Return every album Lidarr has under this artist."""
        try:
            return self._get("/api/v1/album", artistId=artist_id) or []
        except LidarrUnavailable as exc:
            # The outage was logged once when the breaker opened (_went_down);
            # a walk over every artist meanwhile wrote this line per artist --
            # 1,302 times in one library audit pass on 2026-12-20.
            logger.debug("list_albums_for_artist(%s) failed: %s", artist_id, exc)
            return []
        except Exception as exc:
            logger.warning("list_albums_for_artist(%s) failed: %s", artist_id, exc)
            return []

    def list_all_albums(self) -> List[Dict[str, Any]]:
        """
        Return EVERY album Lidarr knows, across all artists, each with its
        `statistics` (trackFileCount/totalTrackCount) and `artist` record.
        Used by the reconcile pass to derive Lidarr's own live list of
        monitored-but-incomplete albums (the authoritative "still missing"
        set) without per-artist round trips.
        """
        try:
            return self._get("/api/v1/album") or []
        except LidarrUnavailable as exc:
            logger.debug("list_all_albums failed: %s", exc)
            return []
        except Exception as exc:
            logger.warning("list_all_albums failed: %s", exc)
            return []

    def manual_import_folder(
        self,
        folder_path: str,
        allowed_album_ids: Optional[set] = None,
        import_mode: str = "copy",
        album_track_totals: Optional[Dict[int, int]] = None,
        require_full_album: bool = True,
        artist_id: Optional[int] = None,
    ) -> Tuple[Optional[int], int, List[str]]:
        """
        Let Lidarr's OWN manual-import matcher decide what in `folder_path`
        belongs to a library album, then import every file it accepts with
        ZERO rejections. This is the authority-driven counterpart to the
        pipeline's title-heuristic handoff: it merges albums the heuristic
        skips or mis-titles (e.g. a parenthetical "(Original Music from the
        Film)") as long as Lidarr itself matches them cleanly.

        `allowed_album_ids`, when given, restricts imports to those album ids
        (the reconcile pass passes Lidarr's monitored-incomplete set, so a
        folder can only ever FILL A GAP, never touch a complete album).

        ACCURACY -- track-level, source vs destination (NOT just the folder):
        matching is per FILE -> per TRACK (Lidarr assigns each file a specific
        track and lists a `rejection` when it doesn't fit; we drop any file
        with a rejection). On top of that, when `require_full_album` is set
        (the default) and `album_track_totals` gives the destination album's
        real track count, an album is imported ONLY when the source cleanly
        supplies EVERY track (distinct matched tracks == the album's total).
        This is the source↔destination track comparison: a folder that maps to
        the wrong album, or only partially overlaps one, provides fewer
        distinct tracks than the album has and is refused rather than polluting
        the library with a mismatched subset.

        `import_mode` is "copy" (default, leaves the download in place) or
        "move". `artist_id`, when known, is Lidarr's hint for a folder whose
        name does not carry the artist (see manual_import_candidates).
        Returns (command_id, files_imported, [album titles]).
        """
        cands = self.manual_import_candidates(folder_path, artist_id=artist_id)
        # Group cleanly-matched files by destination album so we can compare
        # each album's source tracks against its destination track count.
        by_album: Dict[int, Dict[str, Any]] = {}
        for c in cands:
            if c.get("rejections"):
                continue
            album = c.get("album") or {}
            album_id = album.get("id")
            artist_id = album.get("artistId") or (c.get("artist") or {}).get("id")
            release_id = c.get("albumReleaseId")
            track_ids = [t["id"] for t in (c.get("tracks") or []) if t.get("id")]
            path = c.get("path")
            if not all([path, artist_id, album_id, release_id, track_ids]):
                continue
            if allowed_album_ids is not None and album_id not in allowed_album_ids:
                continue
            grp = by_album.setdefault(album_id, {
                "title": album.get("title"), "files": [], "tracks": set(),
            })
            grp["files"].append({
                "path": path,
                "artistId": artist_id,
                "albumId": album_id,
                "albumReleaseId": release_id,
                "trackIds": track_ids,
                "quality": c.get("quality"),
                "indexerFlags": c.get("indexerFlags", 0),
                "disableReleaseSwitching": False,
                "additionalFile": False,
                "replaceExistingFiles": False,
            })
            grp["tracks"].update(track_ids)

        files: List[Dict[str, Any]] = []
        titles: List[str] = []
        totals = album_track_totals or {}
        for album_id, grp in by_album.items():
            n_src = len(grp["tracks"])          # distinct source tracks matched
            total = int(totals.get(album_id) or 0)  # destination album tracks
            if require_full_album and total > 0 and n_src != total:
                logger.info(
                    "reconcile: %r matches %d/%d tracks of album %r -- not a "
                    "complete album, refusing (accuracy). Source folder: %s",
                    grp["title"], n_src, total, grp["title"], folder_path,
                )
                continue
            files.extend(grp["files"])
            if grp["title"] and grp["title"] not in titles:
                titles.append(grp["title"])
        files = self._no_worse_over_better(
            self._no_orphaning_switch(files))
        if not files:
            return (None, 0, [])
        payload = {
            "name": "ManualImport",
            "files": files,
            "importMode": import_mode,
            "replaceExistingFiles": False,
        }
        try:
            resp = self._post("/api/v1/command", payload)
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info(
                "reconcile ManualImport id=%s: %d file(s) -> %s (mode=%s) from %s",
                cmd_id, len(files), ", ".join(titles), import_mode, folder_path,
            )
            return (cmd_id, len(files), titles)
        except Exception as exc:
            body = ""
            resp_obj = getattr(exc, "response", None)
            if resp_obj is not None:
                try:
                    body = resp_obj.text[:500]
                except Exception:
                    body = "(body unreadable)"
            logger.error(
                "reconcile ManualImport failed for %s: %s | body=%s",
                folder_path, exc, body,
            )
            return (None, 0, [])

    def find_album(
        self, artist_id: int, album_title: str,
        track_count: int = 0, year: int = 0,
    ) -> Optional[Dict[str, Any]]:
        """
        Fuzzy lookup of an album record by title under a given artist.

        DISAMBIGUATES same-titled albums, which is not an edge case: Weezer has
        SEVEN albums called "Weezer" in this library (Blue 1994, Green 2001, Red
        2008, White 2016, two 2019s, one unreleased). Returning the first title
        match meant every self-titled folder resolved to the same record -- so the
        Red Album's files were re-imported into an album already complete at
        16/16 (failing with "destination already exists") while the Blue Album
        sat at 0/10 with its folder sitting right there on disk.

        `track_count` (audio files in the source folder) and `year` (parsed from
        the folder name) are the discriminators when several albums share a
        title. Both optional: with neither, the only change from the old
        behaviour is that an INCOMPLETE album wins over a complete one, which is
        always the better guess for something we are trying to import.
        """
        target = (album_title or "").strip().lower()
        if not target:
            return None
        albums = self.list_albums_for_artist(artist_id)

        def _score(a: Dict[str, Any]) -> tuple:
            st = a.get("statistics") or {}
            have = int(st.get("trackFileCount") or 0)
            total = int(st.get("totalTrackCount") or 0)
            # Exact track-count agreement is the strongest signal available.
            tc = 2 if (track_count and total == track_count) else (
                1 if (track_count and abs(total - track_count) <= 1) else 0)
            ay = str(a.get("releaseDate") or "")[:4]
            yr = 1 if (year and ay.isdigit() and int(ay) == year) else 0
            incomplete = 1 if (total == 0 or have < total) else 0
            return (tc, yr, incomplete, -abs(total - (track_count or total)))

        exact = [a for a in albums
                 if (a.get("title") or "").strip().lower() == target]
        if exact:
            if len(exact) > 1:
                best = max(exact, key=_score)
                logger.info(
                    "find_album: %d albums titled %r -- chose id=%s (%s, %s/%s "
                    "tracks) using track_count=%s year=%s",
                    len(exact), album_title, best.get("id"),
                    str(best.get("releaseDate") or "")[:4],
                    (best.get("statistics") or {}).get("trackFileCount"),
                    (best.get("statistics") or {}).get("totalTrackCount"),
                    track_count or "?", year or "?")
                return best
            return exact[0]
        # Substring either direction (handles "Ebbhead" vs "Ebbhead (2CD)").
        near = [a for a in albums
                if (a.get("title") or "").strip().lower()
                and (target in (a.get("title") or "").strip().lower()
                     or (a.get("title") or "").strip().lower() in target)]
        if near:
            return max(near, key=_score) if len(near) > 1 else near[0]
        return None

    def get_album(self, album_id: int) -> Optional[Dict[str, Any]]:
        """Fetch a single album record, including its releases."""
        try:
            return self._get(f"/api/v1/album/{album_id}")
        except Exception as exc:
            logger.warning("get_album(%s) failed: %s", album_id, exc)
            return None

    def grab_download_id(self, artist_id: int, guid: str,
                         since_epoch: float) -> Optional[str]:
        """The downloadId Lidarr recorded when it grabbed release `guid` (the
        newest grab at or after `since_epoch`), read from the ARTIST's grab
        history -- filtered by artist and event type, never the whole
        history. The exact binding for a guid with no infohash (a RuTracker
        topic link), whose queue row carries the torrent's own name rather
        than the release title."""
        if not artist_id or not guid:
            return None
        try:
            rows = self._get("/api/v1/history/artist",
                             artistId=int(artist_id), eventType=1) or []
        except Exception as exc:  # noqa: BLE001
            logger.debug("grab history for artist %s failed: %s", artist_id, exc)
            return None
        from datetime import datetime
        best = None
        for e in rows if isinstance(rows, list) else []:
            if str((e.get("data") or {}).get("guid") or "") != str(guid):
                continue
            did = str(e.get("downloadId") or "")
            try:
                ts = datetime.fromisoformat(
                    str(e.get("date") or "").replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
            if did and ts >= since_epoch and (best is None or ts > best[0]):
                best = (ts, did)
        return best[1].lower() if best else None

    def list_trackfiles_for_album(self, album_id: int) -> List[Dict[str, Any]]:
        """Every imported file Lidarr has for this album (id + path). Used to
        target a RenameFiles command at exactly one album."""
        try:
            return self._get("/api/v1/trackfile", albumId=int(album_id)) or []
        except Exception as exc:  # noqa: BLE001
            logger.warning("list_trackfiles_for_album(%s) failed: %s",
                           album_id, exc)
            return []

    def list_trackfiles_for_artist(self, artist_id: int) -> Optional[List[Dict[str, Any]]]:
        """Every imported file Lidarr has for this artist (path + albumId);
        None when Lidarr could not be asked."""
        try:
            return self._get("/api/v1/trackfile", artistId=int(artist_id)) or []
        except Exception as exc:  # noqa: BLE001
            logger.warning("list_trackfiles_for_artist(%s) failed: %s",
                           artist_id, exc)
            return None

    def unmapped_files(self) -> Optional[Dict[str, Any]]:
        """{path: quality} of the files Lidarr knows and has for no song of
        any album or release; None when it could not be asked."""
        try:
            rows = self._get("/api/v1/trackfile", unmapped="true") or []
        except Exception as exc:  # noqa: BLE001
            logger.warning("unmapped_files failed: %s", exc)
            return None
        return {str(f["path"]): f.get("quality") for f in rows if f.get("path")}

    def files_on_other_releases(self, album: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """{path: quality} of the files Lidarr has on the releases of `album`
        that are NOT monitored. No other list names them: the ones by artist
        and by album show the monitored release's, unmapped_files those of no
        release. None when it could not be asked."""
        ids: Set[int] = set()
        gen, out = self.failure_generation, {}
        for r in album.get("releases") or []:
            if not r.get("monitored") and r.get("id"):
                ids |= {int(t["trackFileId"]) for t in self.list_tracks_for_release(
                    int(album["id"]), int(r["id"])) if t.get("trackFileId")}
        todo = sorted(ids)
        try:
            while todo:
                for f in self._get("/api/v1/trackfile", trackFileIds=todo[:100]) or []:
                    if f.get("path") and f.get("albumId") == album["id"]:
                        out[str(f["path"])] = f.get("quality")
                todo = todo[100:]
        except Exception as exc:  # noqa: BLE001
            logger.warning("files_on_other_releases(%s) failed: %s",
                           album.get("id"), exc)
            return None
        return out if self.failure_generation == gen else None

    def rename_files(self, artist_id: int, file_ids: List[int]) -> Optional[int]:
        """Lidarr moves files of its own to the names it gives them; the
        records go along. The command id, None when it did not take it."""
        try:
            resp = self._post("/api/v1/command", {
                "name": "RenameFiles", "artistId": int(artist_id),
                "files": list(file_ids)})
        except Exception as exc:  # noqa: BLE001
            logger.warning("RenameFiles of %d file(s) failed: %s",
                           len(file_ids), exc)
            return None
        return resp.get("id") if isinstance(resp, dict) else None

    def list_tracks_for_album(self, album_id: int) -> List[Dict[str, Any]]:
        """Return the track list for an album (SELECTED release only)."""
        try:
            return self._get("/api/v1/track", albumId=album_id) or []
        except Exception as exc:
            logger.warning("list_tracks_for_album(%s) failed: %s", album_id, exc)
            return []

    def list_tracks_for_release(
        self, album_id: int, release_id: int,
    ) -> List[Dict[str, Any]]:
        """Track list of a SPECIFIC release of an album -- the plain /track
        call returns only the SELECTED release's tracks, which hides every
        other pressing (e.g. the classic 17-track OST behind a selected
        64-track anniversary edition)."""
        try:
            return self._get(
                "/api/v1/track", albumId=album_id, albumReleaseId=release_id,
            ) or []
        except Exception as exc:
            logger.warning(
                "list_tracks_for_release(%s, %s) failed: %s",
                album_id, release_id, exc)
            return []

    def _command_active(self, cmd_id: Optional[int]) -> bool:
        """True while a Lidarr command is still queued or running. One
        cheap GET, versus a POST that may start real work."""
        if not cmd_id:
            return False
        try:
            r = self.session.get(
                self._url("/api/v1/command/%d" % int(cmd_id)), timeout=10)
            r.raise_for_status()
            return (r.json() or {}).get("status") in ("queued", "started")
        except Exception:  # noqa: BLE001
            return False

    def _refresh_running(self, artist_id: Optional[int],
                         album_id: Optional[int]) -> bool:
        """True while Lidarr has a queued or started refresh that covers this
        artist (a RefreshArtist naming it, or naming no artist: that refreshes
        every one) or this album (a RefreshAlbum naming it). A switch of the
        monitored release landing in such a refresh can leave two releases
        monitored. False when Lidarr cannot say: a switch is never held up on
        a guess."""
        def as_int(v):
            try:
                return int(v)
            except (TypeError, ValueError, OverflowError):
                return None

        try:
            commands = self._get("/api/v1/command")
        except Exception:  # noqa: BLE001
            return False
        want_artist, want_album = as_int(artist_id), as_int(album_id)
        for c in (commands if isinstance(commands, list) else []):
            if not isinstance(c, dict):
                continue
            if str(c.get("status") or "").lower() not in ("queued", "started"):
                continue
            body = c.get("body")
            body = body if isinstance(body, dict) else {}
            name = c.get("name") or body.get("name")
            if name == "RefreshArtist":
                raw = body.get("artistIds")
                vals = list(raw) if isinstance(raw, (list, tuple, set)) else []
                if body.get("artistId") is not None:
                    vals.append(body["artistId"])
                ids = {i for i in map(as_int, vals) if i is not None}
                # No artist named: Lidarr refreshes every one of them.
                if not ids or (want_artist is not None and want_artist in ids):
                    return True
            elif name == "RefreshAlbum":
                got = as_int(body.get("albumId"))
                if got is not None and got == want_album:
                    return True
        return False

    def _wait_refresh_idle(self, artist_id: Optional[int],
                           album_id: Optional[int],
                           timeout: Optional[float] = None) -> bool:
        """Wait until no refresh covers this artist or album (_refresh_running),
        for up to `timeout` seconds (_REFRESH_IDLE_WAIT by default). True when
        none runs, False when one still does at the end of the wait."""
        deadline = time.monotonic() + (
            self._REFRESH_IDLE_WAIT if timeout is None else timeout)
        while True:
            if not self._refresh_running(artist_id, album_id):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(3.0)

    def refresh_artist(self, artist_id: int, force: bool = False) -> Optional[int]:
        """Ask Lidarr to reconcile an artist against disk.

        One refresh costs Lidarr ~2.5s (more for a big discography) and it
        serialises against everything else we ask of it -- including the
        10-20s /manualimport probes -- so redundant refreshes slow the whole
        pipeline, not just themselves. The log showed 566 calls covering 69
        artists: one refreshed 100 times, another four times inside eight
        seconds.

        The skip is deliberately narrow: only while the PREVIOUS refresh for
        that artist is still queued or running, which is exactly when Lidarr
        collapses the duplicate itself (the log shows one command id handed
        back to four calls). Once it has finished, a new request always goes
        through -- so an import that lands later still gets its own reconcile,
        and nothing is left stale. force=True skips the check entirely.
        """
        try:
            aid = int(artist_id)
        except (TypeError, ValueError):
            return None
        now = time.time()
        if not force:
            seen = self._refresh_seen.get(aid)
            if (seen and (now - seen[0]) < self._REFRESH_RECHECK
                    and self._command_active(seen[1])):
                self._refresh_skipped += 1
                logger.info(
                    "RefreshArtist for artistId=%s skipped: command %s from "
                    "%.0fs ago is still running (%d skipped so far)",
                    aid, seen[1], now - seen[0], self._refresh_skipped,
                )
                return seen[1]
        payload = {"name": "RefreshArtist", "artistId": aid}
        try:
            resp = self._post("/api/v1/command", payload)
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            self._refresh_seen[aid] = (now, cmd_id)
            logger.info("Triggered RefreshArtist id=%s for artistId=%s", cmd_id, aid)
            return cmd_id
        except Exception as exc:
            logger.error("RefreshArtist failed: %s", exc)
            return None

    def rescan_artist(self, artist_id: int) -> Optional[int]:
        """
        Lidarr does NOT have a RescanArtist command -- every payload
        variant we tried (artistId / artistIds) returns 500. Retained as
        a no-op so callers don't need to special-case it. Use
        refresh_artist() + rescan_folder() or downloaded_albums_scan_rescan()
        to actually trigger a re-scan.
        """
        logger.debug(
            "rescan_artist(%s): no-op (RescanArtist command doesn't exist "
            "in Lidarr); caller should use refresh_artist or "
            "downloaded_albums_scan_rescan instead",
            artist_id,
        )
        return None

    def rescan_folder(self, lidarr_path: str) -> Optional[int]:
        """
        Ask Lidarr to rescan a specific folder (by the path Lidarr sees,
        not the Windows path). Useful when we know files landed in the
        library but Lidarr's artist record isn't reflecting them yet --
        e.g. because Lidarr hasn't learned the artist, or an import
        completed but the release mapping didn't stick. RescanFolder
        walks the folder and imports whatever it finds.
        """
        payload = {"name": "RescanFolders", "folders": [lidarr_path]}
        try:
            resp = self._post("/api/v1/command", payload)
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info("Triggered RescanFolders id=%s on %s", cmd_id, lidarr_path)
            return cmd_id
        except Exception as exc:
            logger.warning("RescanFolders failed on %s: %s", lidarr_path, exc)
            return None

    def downloaded_albums_scan_rescan(
        self, lidarr_path: str
    ) -> Optional[int]:
        """
        DownloadedAlbumsScan without a `downloadClientId` -- used as a
        post-import reconciliation on the LIBRARY folder (not staging).
        Forces Lidarr to re-import whatever's sitting under that path,
        which is what finally makes the album show up when the initial
        ManualImport chose the wrong release or skipped a mapping.
        """
        payload: Dict[str, Any] = {
            "name": "DownloadedAlbumsScan",
            "path": lidarr_path,
            "importMode": "Move",
        }
        try:
            resp = self._post("/api/v1/command", payload)
            cmd_id = resp.get("id") if isinstance(resp, dict) else None
            logger.info(
                "Triggered post-import DownloadedAlbumsScan id=%s on %s",
                cmd_id, lidarr_path,
            )
            return cmd_id
        except Exception as exc:
            logger.warning(
                "Post-import DownloadedAlbumsScan failed on %s: %s",
                lidarr_path, exc,
            )
            return None

    def lidarr_to_windows(self, lidarr_path: str) -> str:
        """Inverse of `windows_to_lidarr`, through the same root pairs (longest
        of Lidarr's first). A path under none comes back unchanged."""
        norm = (lidarr_path or "").replace("\\", "/").rstrip("/")
        for ours, theirs in sorted(self._path_roots(),
                                   key=lambda p: len(p[1]), reverse=True):
            rest = self._below(norm, theirs)
            if rest is not None:
                return f"{ours}/{rest}" if rest else ours
        return norm
