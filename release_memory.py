"""
The releases this pipeline has rejected, remembered by the pipeline itself.

Every rejection used to be remembered in ONE place, Lidarr's blocklist, by
deleting the download's queue row with blocklist=true. Lidarr cannot hold all
of ours there:

  * a release the pipeline added to qBittorrent itself (the Prowlarr fallback,
    assembly magnets) was never grabbed by Lidarr. Its queue row takes the
    DELETE ...?blocklist=true with a 200 and blocklists nothing: Lidarr
    (3.1.6) marks a download failed only from its own grab history;
  * a queue row that is already gone -- clear_failed_queue_rows drops
    import-failed rows, which Lidarr records as "download ignored" -- leaves
    nothing to blocklist through.

Measured 19-21 Dec 2026: '(Blues) [CD] Lowell Fulson - Reconsider Baby - 1992,
FLAC (image+.cue)' was grabbed four times, split, refused and discarded each
time, and '(chanson) [CD] Edith Piaf - La vie en rose - 1998' four times --
each discard logged "blocklisted", and Lidarr's blocklist held neither. The
same days the search also re-grabbed six releases Lidarr HAD blocklisted
(Shaggy and Macy Gray discographies, 'Silk Degrees', 'This Desert Life', ...):
Lidarr marks them "Release is blocklisted" in its search answer, and a grab
through the API does not check that.

So a rejection is also written here, and every search ranking asks here. The
memory is keyed three ways because no single key exists on every path: the
infohash (exact, but a RuTracker search result carries none), the indexer guid
(Lidarr's and Prowlarr's differ for the same torrent), and the release title,
which both get from the tracker. `note_grab` keeps the guid and title of each
grab by infohash, so a rejection that knows only the hash (a discard days
later) still learns the other two.

Same meaning as Lidarr's blocklist -- never this release again -- but bounded:
an entry ages out after `ttl_days`, and the file keeps the newest entries only.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import titlematch

logger = logging.getLogger(__name__)

# A title key shorter than this says too little to stand for one release.
_MIN_TITLE_KEY = 8
_KINDS = ("hash", "guid", "title")


def title_key(title: Any) -> str:
    """The comparable form of a release title: its folded words, in order.
    Punctuation and spacing differ between Lidarr's and Prowlarr's copy of the
    same tracker title ("Macy Gray   Discography" / "Macy Gray - Discography");
    the words do not. '' when the title is too short to identify a release."""
    k = " ".join(titlematch.words(str(title or "")))
    return k if len(k.replace(" ", "")) >= _MIN_TITLE_KEY else ""


def release_hash(raw: Dict[str, Any]) -> str:
    """The infohash a search result carries, lowercased, or ''."""
    from qbittorrent_client import btih_from_magnet, magnet_from_guid
    h = str(raw.get("infoHash") or raw.get("infohash") or "").strip().lower()
    if len(h) == 40:
        return h
    for k in ("magnetUrl", "magnet"):
        h = btih_from_magnet(str(raw.get(k) or "")) or ""
        if h:
            return h
    return btih_from_magnet(
        magnet_from_guid(str(raw.get("guid") or "")) or "") or ""


class ReleaseMemory:
    """Rejected releases (and the grabs they came from) in one JSON file.
    Thread-safe; re-read when the file changed under it. `path=None` keeps
    everything in memory (tests, a config without a state folder)."""

    def __init__(self, path: Optional[str] = None, ttl_days: float = 365.0,
                 max_rejected: int = 5000, max_grabs: int = 2000,
                 now: Callable[[], float] = time.time) -> None:
        self.path = Path(path) if path else None
        self.ttl = max(1.0, float(ttl_days)) * 86400.0
        self.max_rejected = max(1, int(max_rejected))
        self.max_grabs = max(1, int(max_grabs))
        self._now = now
        self._lock = threading.Lock()
        self._sig: Optional[tuple] = None
        self._grabs: Dict[str, Dict[str, Any]] = {}
        self._rejected: List[Dict[str, Any]] = []
        # album id -> the releases that are another record than that album
        self._wrong: Dict[str, List[Dict[str, Any]]] = {}
        # kind -> key -> newest ts: rebuilt whenever _rejected changes, so a
        # ranking of hundreds of results costs dict lookups, not title folds.
        self._index: Dict[str, Dict[str, float]] = {k: {} for k in _KINDS}
        self._loaded = False

    # ---- storage -------------------------------------------------------

    def _file_sig(self) -> Optional[tuple]:
        if self.path is None:
            return None
        try:
            st = self.path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _load_locked(self) -> None:
        sig = self._file_sig()
        if self._loaded and sig == self._sig:
            return
        self._loaded, self._sig = True, sig
        if self.path is None or sig is None:
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("release memory: could not read %s (%s) -- "
                           "keeping what is in memory", self.path, exc)
            return
        if not isinstance(d, dict):
            return
        g, r = d.get("grabs"), d.get("rejected")
        self._grabs = g if isinstance(g, dict) else {}
        self._rejected = [x for x in (r if isinstance(r, list) else [])
                          if isinstance(x, dict)]
        w = d.get("wrong_for")
        self._wrong = {str(k): [x for x in v if isinstance(x, dict)]
                       for k, v in (w if isinstance(w, dict) else {}).items()
                       if isinstance(v, list)}
        self._reindex_locked()

    def _reindex_locked(self) -> None:
        idx: Dict[str, Dict[str, float]] = {k: {} for k in _KINDS}
        for r in self._rejected:
            ts = float(r.get("ts") or 0)
            if "tkey" not in r:
                r["tkey"] = title_key(r.get("title"))
            for kind, k in (("hash", r.get("hash")), ("guid", r.get("guid")),
                            ("title", r.get("tkey"))):
                if k and ts > idx[kind].get(k, -1.0):
                    idx[kind][k] = ts
        self._index = idx

    def _prune_locked(self) -> None:
        cut = self._now() - self.ttl
        self._rejected = [r for r in self._rejected
                          if float(r.get("ts") or 0) >= cut]
        if len(self._rejected) > self.max_rejected:
            self._rejected.sort(key=lambda r: float(r.get("ts") or 0))
            self._rejected = self._rejected[-self.max_rejected:]
        for k in [k for k, v in self._grabs.items()
                  if float((v or {}).get("ts") or 0) < cut]:
            self._grabs.pop(k, None)
        if len(self._grabs) > self.max_grabs:
            for k in sorted(self._grabs, key=lambda k: float(
                    (self._grabs[k] or {}).get("ts") or 0))[
                    :len(self._grabs) - self.max_grabs]:
                self._grabs.pop(k, None)
        for k in list(self._wrong):
            self._wrong[k] = [r for r in self._wrong[k]
                              if float(r.get("ts") or 0) >= cut][-200:]
            if not self._wrong[k]:
                self._wrong.pop(k)
        self._reindex_locked()

    def _save_locked(self) -> None:
        self._prune_locked()
        if self.path is None:
            return
        try:
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps({"version": 1, "grabs": self._grabs,
                                       "rejected": self._rejected,
                                       "wrong_for": self._wrong}),
                           encoding="utf-8")
            os.replace(tmp, self.path)
            self._sig = self._file_sig()
        except OSError as exc:
            logger.warning("release memory: could not save %s: %s",
                           self.path, exc)

    # ---- grabs ---------------------------------------------------------

    def note_grab(self, thash: Any, guid: Any = "", title: Any = "") -> None:
        """Remember which release (guid, title) infohash `thash` came from."""
        h = str(thash or "").strip().lower()
        if not h:
            return
        with self._lock:
            self._load_locked()
            self._grabs[h] = {"guid": str(guid or "")[:500],
                              "title": str(title or "")[:300],
                              "ts": self._now()}
            self._save_locked()

    def grab_info(self, thash: Any) -> Dict[str, Any]:
        h = str(thash or "").strip().lower()
        with self._lock:
            self._load_locked()
            return dict(self._grabs.get(h) or {})

    # ---- rejections ----------------------------------------------------

    def reject(self, thash: Any = "", guid: Any = "", title: Any = "",
               why: Any = "", lidarr: Optional[bool] = None) -> bool:
        """Remember a rejected release. Missing guid/title are filled from the
        grab of the same infohash. True when there was something to remember.
        `lidarr`: whether Lidarr's own blocklist took it too."""
        h = str(thash or "").strip().lower()
        with self._lock:
            self._load_locked()
            g = (self._grabs.get(h) or {}) if h else {}
            guid = str(guid or g.get("guid") or "")[:500]
            title = str(title or g.get("title") or "")[:300]
            tkey = title_key(title)
            if not (h or guid or tkey):
                return False
            self._rejected.append({"hash": h, "guid": guid, "title": title,
                                   "tkey": tkey,
                                   "why": str(why or "").strip()[:200],
                                   "lidarr": lidarr, "ts": self._now()})
            self._save_locked()
            return True

    # ---- another record than the album it was taken for -------------------

    def is_wrong_for(self, album_id: Any, thash: Any = "", guid: Any = "",
                     title: Any = "", why: Any = "") -> bool:
        """Remember that a release is another record than album `album_id`:
        it is never taken for THAT album again, for any other it may be. The
        'Jagged Little Pill' of 1995 was fetched 38 times for the cast
        recording of 2019; for the album of 1995 it is the right one. True
        when it was not known yet."""
        h, aid = str(thash or "").strip().lower(), str(album_id or "")
        with self._lock:
            self._load_locked()
            g = (self._grabs.get(h) or {}) if h else {}
            guid = str(guid or g.get("guid") or "")[:500]
            title = str(title or g.get("title") or "")[:300]
            tkey = title_key(title)
            if not aid or not (h or guid or tkey):
                return False
            rows = self._wrong.setdefault(aid, [])
            known = [r for r in rows if (h and r.get("hash") == h)
                     or (tkey and r.get("tkey") == tkey)]
            for r in known:
                rows.remove(r)
            rows.append({"hash": h, "guid": guid, "title": title, "tkey": tkey,
                         "why": str(why or "").strip()[:200], "ts": self._now()})
            self._save_locked()
            return not known

    def wrong_for(self, album_id: Any, raw: Dict[str, Any]) -> str:
        """Why search result `raw` is not album `album_id`, or ''."""
        h, g = release_hash(raw), str(raw.get("guid") or "")
        t, cut = title_key(raw.get("title") or ""), self._now() - self.ttl
        with self._lock:
            self._load_locked()
            for r in self._wrong.get(str(album_id or ""), ()):
                if float(r.get("ts") or 0) >= cut and (
                        (h and r.get("hash") == h) or (g and r.get("guid") == g)
                        or (t and r.get("tkey") == t)):
                    return str(r.get("why") or "another record")
        return ""

    def rejected_since(self, thash: Any, when: float) -> str:
        """The day and reason infohash `thash` was rejected after `when` (its
        torrent was added), or ''. One added again after that is the owner's."""
        h = str(thash or "").strip().lower()
        with self._lock:
            self._load_locked()
            for r in reversed(self._rejected):
                if h and r.get("hash") == h and float(r.get("ts") or 0) > when > 0:
                    return "%s %s" % (time.strftime(
                        "%d %b %H:%M", time.localtime(float(r["ts"]))),
                        r.get("why") or "")
        return ""

    def lidarr_took(self, thash: Any) -> Optional[bool]:
        """What the newest rejection of `thash` recorded about Lidarr's own
        blocklist: True, False, or None (unknown / never rejected)."""
        h = str(thash or "").strip().lower()
        if not h:
            return None
        with self._lock:
            self._load_locked()
            for r in reversed(self._rejected):
                if r.get("hash") == h:
                    return r.get("lidarr")
        return None

    def rejected(self, raw: Optional[Dict[str, Any]] = None, *,
                 thash: Any = "", guid: Any = "", title: Any = "") -> str:
        """Which key of this release was rejected before: 'hash', 'guid' or
        'title' -- '' when none. `raw` is a search result (Lidarr's or
        Prowlarr's); the keyword arguments name the keys directly."""
        raw = raw or {}
        h = str(thash or "").strip().lower() or release_hash(raw)
        g = str(guid or raw.get("guid") or "")
        t = title_key(title or raw.get("title") or "")
        if not (h or g or t):
            return ""
        with self._lock:
            self._load_locked()
            cut = self._now() - self.ttl
            for kind, k in (("hash", h), ("guid", g), ("title", t)):
                if k and self._index[kind].get(k, -1.0) >= cut:
                    return kind
        return ""
