#!/usr/bin/env python3
"""Plexamp request-gated discovery (prototype, stdlib only).

Modes:
  suggest [N]          read-only: similar artists of the listeners' liked artists that are not in the library
  build NAME           make one placeholder (needs espeak-ng + ffmpeg): ROOT/<artist>/<album dir>/01 ... .mp3 + cover.jpg + request.json
  scan                 partial scan of ROOT in the placeholder library section
  watch [--apply]      one pass: read ratings on placeholders; like -> request in Lidarr (only with --apply), dislike -> drop + blocklist,
                       requested + imported -> remove placeholder; refill up to CAP_VISIBLE
Env (set by the wrapper, never stored): PLEX_ADMIN, PLEX_USERS (comma list of user tokens: Eric, the admin, then every other shared user; the order is kept, standin.py stores ratings by index), LIDARR_URL, LIDARR_KEY,
  PLEX_URL, PH_SECTION (placeholder section), PH_ROOT_HOST (path as this process sees it), PH_ROOT_PLEX (same folder as Plex sees it),
  MUSIC_SECTION (default 10), STATE (state dir), CAP_VISIBLE (8), CAP_DAILY (3).
"""
import json, os, re, subprocess, sys, time, urllib.parse, urllib.request, shutil, datetime

E = os.environ.get
PLEX = E("PLEX_URL", "http://192.168.4.6:32400")
ADMIN = E("PLEX_ADMIN", "")
USERS = [t for t in E("PLEX_USERS", "").split(",") if t]
LID, LKEY = E("LIDARR_URL", ""), E("LIDARR_KEY", "")
MUSIC = E("MUSIC_SECTION", "10")
PHSEC = E("PH_SECTION", "")
ROOT_HOST, ROOT_PLEX = E("PH_ROOT_HOST", ""), E("PH_ROOT_PLEX", "")
STATE = E("STATE", "/state")
CAP_VISIBLE, CAP_DAILY = int(E("CAP_VISIBLE", "8")), int(E("CAP_DAILY", "3"))
STALE_DAYS = int(E("STALE_DAYS", "14"))
TEST = "--test" in sys.argv  # build NAME --test: a test placeholder; its like does not count toward CAP_DAILY
LIDARR_ROOT, QP, MP = E("LIDARR_ROOT", "/music/Music"), int(E("LIDARR_QP", "1")), int(E("LIDARR_MP", "3"))
PREVIEW, POOL = int(E("PREVIEW", "5")), int(E("PREVIEW_POOL", "8"))  # preview songs per suggested artist (0 = old spoken placeholder), candidates
VISIBLE_DAYS, PER_SEED, PL_SEEDS = int(E("VISIBLE_DAYS", "10")), int(E("PER_SEED", "4")), int(E("PL_SEEDS", "5"))
RECENT_N, INDEX_DAYS, INDEX_PER_TICK = int(E("RECENT_N", "6")), int(E("INDEX_DAYS", "7")), int(E("INDEX_PER_TICK", "12"))
UA = "plexamp-request/0.1"


def http(method, url, headers=None, data=None, timeout=30):
    h = {"Accept": "application/json", "User-Agent": UA}
    h.update(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        return json.loads(raw) if raw and raw[:1] in b"[{" else raw


def plex(_p, token=None, method="GET", **q):
    url = PLEX + _p + (("&" if "?" in _p else "?") + urllib.parse.urlencode(q) if q else "")
    return http(method, url, {"X-Plex-Token": token or ADMIN})


def lidarr(path, method="GET", data=None):
    if method != "GET" and "--apply" not in sys.argv:
        raise SystemExit(f"refusing {method} {path} without --apply")
    return http(method, LID + "/api/v1" + path, {"X-Api-Key": LKEY}, data, timeout=60)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("&", "and"))


def jload(name, default):
    p = os.path.join(STATE, name)
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsave(name, obj):
    os.makedirs(STATE, exist_ok=True)
    p = os.path.join(STATE, name)
    with open(p + ".tmp", "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def log(msg):
    line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, "log.txt"), "a") as f:
        f.write(line + "\n")


# ---------- suggestions ----------
def library_names():
    names = set()
    md = plex(f"/library/sections/{MUSIC}/all", type=8)["MediaContainer"].get("Metadata", [])
    names |= {norm(m["title"]) for m in md}
    mbids = set()
    for a in lidarr("/artist"):
        names.add(norm(a["artistName"]))
        mbids.add(a.get("foreignArtistId"))
    return names, mbids


def liked_artists(toks=None):
    w = {}
    for tok in (toks or USERS):
        md = plex(f"/library/sections/{MUSIC}/all", tok, type=10, **{"userRating>>": 7})["MediaContainer"].get("Metadata", [])
        for t in md:
            k = t.get("grandparentRatingKey")
            if k:
                w.setdefault(k, [t.get("grandparentTitle"), 0])[1] += 1
    return w


def recent_artists(days=60, toks=None):
    """Artists each listener played lately (Plex lastViewedAt), newest first; weight falls with the rank."""
    w = {}
    for tok in (toks or USERS):
        try:
            md = plex(f"/library/sections/{MUSIC}/all", tok, type=8, sort="lastViewedAt:desc",
                      **{"X-Plex-Container-Start": 0, "X-Plex-Container-Size": RECENT_N})["MediaContainer"].get("Metadata", [])
        except Exception:
            continue
        for i, a in enumerate(md):
            if a.get("lastViewedAt") and time.time() - a["lastViewedAt"] < days * 86400:
                w.setdefault(a["ratingKey"], [a["title"], 0])[1] += 3 * (1 - i / (RECENT_N + 1))
    return w


def seeds(toks=None):
    """Artists the listeners (all, or only the user tokens TOKS) like or play: {ratingKey: [name, weight]}, strongest first."""
    out = {}
    for src in (liked_artists(toks=toks), recent_artists(toks=toks)):
        for k, (n, c) in src.items():
            out.setdefault(k, [n, 0])[1] += c
    return dict(sorted(out.items(), key=lambda kv: -kv[1][1]))


def deezer_related(name):
    try:
        dz = http("GET", "https://api.deezer.com/search/artist?limit=5&q=" + urllib.parse.quote(name))["data"]
        dz = next((d for d in dz if norm(d["name"]) == norm(name)), None)
        if not dz:
            return []
        return [d["name"] for d in http("GET", f"https://api.deezer.com/artist/{dz['id']}/related?limit=15")["data"]]
    except Exception as e:
        log(f"index: deezer related failed for {name}: {e}")
        return []


def related_of(rk, title, index, force=False):
    """The related-artist index entry of one library artist: Plex's own Similar + Deezer related (both keyless);
    refreshed after INDEX_DAYS. Returns the ordered name list (Plex first, then Deezer ones not yet named)."""
    e = index.get(str(rk))
    if e and not force and time.time() - e["ts"] < INDEX_DAYS * 86400:
        return e["names"]
    try:
        m = plex(f"/library/metadata/{rk}")["MediaContainer"]["Metadata"][0]
        names = [s["tag"] for s in m.get("Similar", [])]
    except Exception:
        return e["names"] if e else []
    for n in deezer_related(title):
        if norm(n) not in {norm(x) for x in names}:
            names.append(n)
    index[str(rk)] = {"title": title, "ts": time.time(), "names": names}
    return names


def index_library(index, budget=INDEX_PER_TICK):
    """Widen the index toward the whole library, most played artists first, a few per tick (no downloads)."""
    done = 0
    try:
        md = plex(f"/library/sections/{MUSIC}/all", type=8, sort="viewCount:desc",
                  **{"X-Plex-Container-Start": 0, "X-Plex-Container-Size": 400})["MediaContainer"].get("Metadata", [])
    except Exception:
        return 0
    for a in md:
        if done >= budget:
            break
        e = index.get(str(a["ratingKey"]))
        if e and time.time() - e["ts"] < INDEX_DAYS * 86400:
            continue
        related_of(a["ratingKey"], a["title"], index)
        done += 1
    return done


def suggest(n=10, quiet=False):
    names, _ = library_names()
    block = {norm(x) for x in jload("blocklist.json", [])}
    now = time.time()
    snooze = {norm(k) for k, v in jload("snooze.json", {}).items() if v > now}
    ph = jload("placeholders.json", {})
    shown = {norm(p["artist"]) for p in ph.values() if p["state"] in ("visible", "requested")}
    index = jload("related-index.json", {})
    score, why, per_seed = {}, {}, {}
    for rk, (seed, cnt) in seeds().items():
        sim = related_of(rk, seed, index)
        taken = 0
        for i, s in enumerate(sim):
            k = norm(s)
            if k in names or k in block or k in shown or k in snooze:
                continue
            if taken >= PER_SEED * 3:  # a seed nominates at most 3x PER_SEED names so the next seeds get their turn
                break
            taken += 1
            score[k] = score.get(k, 0) + cnt * (1 - i / (len(sim) + 1))
            why.setdefault(k, [s, []])[1].append(seed)
    jsave("related-index.json", index)
    out = sorted(score, key=lambda k: -score[k])[:n]
    res = [{"artist": why[k][0], "score": round(score[k], 1), "seeds": why[k][1][:3]} for k in out]
    if not quiet:
        for r in res:
            print(f"{r['score']:7.1f}  {r['artist']}  (like {', '.join(r['seeds'])})")
    return res


LMD = "https://api.lidarr.audio/api/v0.4"


def pick_album(artist, skip=()):
    """Most popular studio album: Deezer top-track ranks (keyless API) + Lidarr metadata ratings; Christmas albums skipped."""
    look = lidarr("/artist/lookup?term=" + urllib.parse.quote(artist))
    a = next((x for x in look if norm(x["artistName"]) == norm(artist)), None)
    if not a:
        return None
    meta = http("GET", f"{LMD}/artist/{a['foreignArtistId']}")
    studio = [x for x in meta.get("Albums", []) if x.get("Type") == "Album" and not x.get("SecondaryTypes")
              and "Official" in (x.get("ReleaseStatuses") or ["Official"])]
    if not studio:
        return None
    studio = [x for x in studio if x["Id"] not in skip] or []
    if not studio:
        return None
    score = {x["Id"]: 0.0 for x in studio}
    tops = {x["Id"]: [] for x in studio}  # Deezer top-track titles per album, best first = the preview songs
    try:
        dz = http("GET", "https://api.deezer.com/search/artist?limit=5&q=" + urllib.parse.quote(artist))["data"]
        dz = next((d for d in dz if norm(d["name"]) == norm(artist)), None)
        if dz:
            top = http("GET", f"https://api.deezer.com/artist/{dz['id']}/top?limit=25")["data"]
            for i, t in enumerate(top):
                at = norm(re.sub(r"\s*[\(\[].*$", "", t["album"]["title"]))
                for x in studio:
                    if norm(x["Title"]) == at:
                        score[x["Id"]] += 25 - i
                        tops[x["Id"]].append(t["title"])
    except Exception as e:
        log(f"pick: deezer failed for {artist}: {e}")
    info = {}
    for x in studio:
        try:
            d = http("GET", f"{LMD}/album/{x['Id']}")
        except Exception:
            continue
        if any("christmas" in g.lower() or "holiday" in g.lower() for g in d.get("genres", [])):
            score[x["Id"]] = -1
            continue
        r = d.get("rating") or {}
        score[x["Id"]] += (r.get("Count") or 0) * (r.get("Value") or 0) / 2
        info[x["Id"]] = d
    best = max((x for x in studio if x["Id"] in info), key=lambda x: (score[x["Id"]], x.get("ReleaseDate") or ""), default=None)
    if not best:
        return None
    d = info[best["Id"]]
    cover = next((i.get("Url") for i in d.get("images", []) if i.get("CoverType") == "Cover"), None)
    return {"artist": a["artistName"], "artistMbid": a["foreignArtistId"], "album": best["Title"],
            "albumMbid": best["Id"], "year": (best.get("ReleaseDate") or "")[:4], "cover": cover,
            "score": score[best["Id"]], "top": tops[best["Id"]]}


# ---------- placeholders ----------
def safe(s):
    return re.sub(r'[\\/:*?"<>|]', "_", s).strip(" .")[:120]


def build(artist, seeds=None):
    skip = set(jload("skipped-albums.json", {}).get(artist, []))
    info = pick_album(artist, skip)
    if not info:
        log(f"build: no album found for {artist}")
        return None
    adir = os.path.join(ROOT_HOST, safe(info["artist"]), safe(f"Request - {info['album']}"))
    os.makedirs(adir, exist_ok=True)
    if PREVIEW:
        # Spotify-style suggestion: no spoken track. The folder gets the artist's top songs as checked stand-ins
        # (standin.py, YouTube first, Soulseek fallback); a like on any of them, the album or the artist requests the album.
        cover = os.path.join(adir, "cover.jpg")
        if info["cover"]:
            try:
                with open(cover, "wb") as f:
                    f.write(http("GET", info["cover"], {"Accept": "image/*"}))
            except Exception as e:
                log(f"build: cover fetch failed for {artist}: {e}")
        info.update({"dir": adir, "file": None, "seeds": seeds or [], "state": "visible", "created": time.time(),
                     "preview": True, "pool": info.pop("top", [])[:POOL], "dropped_tracks": []})
        with open(os.path.join(adir, "request.json"), "w") as f:
            json.dump(info, f, indent=1, ensure_ascii=False)
        ph = jload("placeholders.json", {})
        ph[info["artistMbid"]] = info
        jsave("placeholders.json", ph)
        wake_standin()
        log(f"build: suggestion {info['artist']} / {info['album']} ({info['albumMbid']}), preview pool {len(info['pool'])}")
        return info
    like = f", like {', '.join(seeds)}" if seeds else ""
    text = (f"Suggested for you: {info['artist']}{like}. The album would be {info['album']}"
            f"{', from ' + info['year'] if info['year'] else ''}. Like this track to download it. Dislike it to hide this suggestion.")
    wav, mp3 = os.path.join(adir, ".tts.wav"), os.path.join(adir, f"01 - Like to get {safe(info['album'])}.mp3")
    subprocess.run(["espeak-ng", "-v", "en-us", "-s", "150", "-w", wav, text], check=True)
    cover = os.path.join(adir, "cover.jpg")
    if info["cover"]:
        try:
            with open(cover, "wb") as f:
                f.write(http("GET", info["cover"], {"Accept": "image/*"}))
        except Exception as e:
            log(f"build: cover fetch failed for {artist}: {e}")
            cover = None
    else:
        cover = None
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-i", wav]
    if cover and os.path.getsize(cover) > 0:
        cmd += ["-i", cover, "-map", "0:a", "-map", "1:v", "-c:v", "copy", "-disposition:v", "attached_pic"]
    cmd += ["-c:a", "libmp3lame", "-b:a", "96k", "-id3v2_version", "3",
            "-metadata", f"artist={info['artist']}", "-metadata", f"album_artist={info['artist']}",
            "-metadata", f"album=Request - {info['album']}", "-metadata", f"title=Like to get {info['album']}",
            "-metadata", "genre=Discover", "-metadata", "track=1",
            "-metadata", f"comment=plexamp-request {info['artistMbid']} {info['albumMbid']}", mp3]
    subprocess.run(cmd, check=True)
    os.remove(wav)
    info.update({"dir": adir, "file": os.path.basename(mp3), "seeds": seeds or [], "state": "visible",
                 "created": time.time()})
    if TEST:
        info["test"] = True
    with open(os.path.join(adir, "request.json"), "w") as f:
        json.dump(info, f, indent=1, ensure_ascii=False)
    ph = jload("placeholders.json", {})
    ph[info["artistMbid"]] = info
    jsave("placeholders.json", ph)
    log(f"build: placeholder {info['artist']} / {info['album']} ({info['albumMbid']})")
    return info


def wake_standin():
    try:
        os.remove(os.path.join(STATE, "standin.idle"))
    except OSError:
        pass


def scan(sub=""):
    path = ROOT_PLEX + ("/" + sub if sub else "")
    plex(f"/library/sections/{PHSEC}/refresh", path=path)
    log(f"scan: partial scan of {path}")


def preview_tracks(p, tok=None):
    """The suggestion album's Plex tracks (with this listener's userRating), found by file path: (album, [tracks])."""
    prefix = p["dir"].replace(ROOT_HOST, ROOT_PLEX, 1) + "/"
    albums = plex(f"/library/sections/{PHSEC}/all", tok, type=9, title=f"Request - {p['album']}")["MediaContainer"].get("Metadata", [])
    for a in albums:
        kids = plex(f"/library/metadata/{a['ratingKey']}/children", tok)["MediaContainer"].get("Metadata", [])
        ok = [k for k in kids if any(pt.get("file", "").startswith(prefix) for m in k.get("Media", []) for pt in m.get("Part", []))]
        if ok:
            return a, sorted(ok, key=lambda k: (k.get("parentIndex", 1), k.get("index", 0)))
    return None, []


def find_item(p):
    """The placeholder's Plex track (ratingKey, its album and artist keys), found by file path (a preview: its first song)."""
    if p.get("preview"):
        return (preview_tracks(p)[1] or [None])[0]
    plexfile = p["dir"].replace(ROOT_HOST, ROOT_PLEX, 1) + "/" + p["file"]
    md = plex(f"/library/sections/{PHSEC}/all", type=10, **{"track.title": f"Like to get {p['album']}"})["MediaContainer"].get("Metadata", [])
    for t in md:
        for m in t.get("Media", []):
            for part in m.get("Part", []):
                if part.get("file") == plexfile:
                    return t
    return None


def rating(keys, tok):
    best = None
    for k in keys:
        try:
            m = plex(f"/library/metadata/{k}", tok)["MediaContainer"]["Metadata"][0]
        except Exception:
            continue
        r = m.get("userRating")
        if r is not None:
            best = r if best is None else (max(best, r) if r >= 8 else min(best, r))
    return best


def verdict(p, t):
    """What the listeners did with a visible suggestion (Dan 2026-12-19: a disliked SONG must not cost the artist).
    Likes at any level (track, album, artist) win. Dislikes (<= 2 = 0.5-1 star, or Plexamp's one-star "dislike"):
    artist item -> artist is dropped + blocklisted; album -> that album is dropped (another album of the artist may
    come); a single song -> only that song is dropped (a replacement song is fetched). Legacy spoken placeholders have
    one track: a dislike on it counts as an album dislike."""
    out = {"like": False, "artist": False, "album": False, "tracks": {}}
    for tok in dict.fromkeys(USERS + [ADMIN]):
        ra, rb = rating([t.get("grandparentRatingKey")], tok), rating([t.get("parentRatingKey")], tok)
        if p.get("preview"):
            kids = preview_tracks(p, tok)[1]
            rs = [(k, k.get("userRating")) for k in kids]
        else:
            rs = [(t, rating([t["ratingKey"]], tok))]
        out["like"] |= any(r is not None and r >= 8 for r in [ra, rb] + [r for _, r in rs])
        out["artist"] |= ra is not None and ra <= 2
        out["album"] |= rb is not None and rb <= 2
        for k, r in rs:
            if r is not None and r <= 2:
                out["tracks"][str(k["ratingKey"])] = k
    if not p.get("preview") and out["tracks"]:
        out["album"], out["tracks"] = True, {}
    return out


def drop_tracks(p, bad):
    """Remove only the disliked songs of a suggestion; the album and artist stay, standin.py fetches replacements."""
    prefix = p["dir"].replace(ROOT_HOST, ROOT_PLEX, 1) + "/"
    for k in bad.values():
        for m in k.get("Media", []):
            for pt in m.get("Part", []):
                f = pt.get("file", "")
                if f.startswith(prefix):
                    try:
                        os.remove(os.path.join(p["dir"], f[len(prefix):]))
                    except OSError:
                        pass
        p.setdefault("dropped_tracks", []).append(k["title"])
        log(f"watch: {p['artist']} song disliked -> only '{k['title']}' dropped, artist and album stay")
    wake_standin()
    scan(os.path.relpath(p["dir"], ROOT_HOST))


def skip_album(p):
    sk = jload("skipped-albums.json", {})
    if p["albumMbid"] not in sk.setdefault(p["artist"], []):
        sk[p["artist"]].append(p["albumMbid"])
    jsave("skipped-albums.json", sk)


def snooze_artist(name, days=30):
    z = jload("snooze.json", {})
    z[name] = time.time() + days * 86400
    jsave("snooze.json", z)


def in_library_check():
    """F2: a function telling whether a visible placeholder's artist/album is now in Lidarr or in Plex (outside the
    placeholders' own "Request - " albums), e.g. added by hand after the placeholder was built. One Lidarr + one Plex
    read per tick."""
    lid = lidarr("/artist")
    mbids = {a.get("foreignArtistId") for a in lid}
    names = {norm(a["artistName"]) for a in lid}
    pa = {}
    for m in plex(f"/library/sections/{MUSIC}/all", type=8)["MediaContainer"].get("Metadata", []):
        pa.setdefault(norm(m["title"]), []).append(m["ratingKey"])

    def check(p):
        if p.get("artistMbid") in mbids:
            return "artist in Lidarr"
        if norm(p["artist"]) in names:
            return "artist name in Lidarr"
        for rk in pa.get(norm(p["artist"]), []):
            albums = plex(f"/library/metadata/{rk}/children")["MediaContainer"].get("Metadata", [])
            real = [a["title"] for a in albums if not a.get("title", "").startswith("Request - ")]
            if real:
                return f"in Plex ({real[0]})"
        return None
    return check


def retitle(rk, title):
    plex(f"/library/sections/{PHSEC}/all", method="PUT", type=10, id=rk, **{"title.value": title, "title.locked": 1})


def requested_verdict(p):
    """After the request: the "Downloading" track (legacy) or the album rated <= 2 -> "album" (suggestion dropped, Lidarr keeps
    the album, artist stays); the artist item rated <= 2 -> "artist" (blocklisted). Stand-in songs are not judged here:
    their ratings are carried onto the real tracks."""
    k = str(p["ratingKey"])
    try:
        m = plex(f"/library/metadata/{k}")["MediaContainer"]["Metadata"][0]
    except Exception:
        return None
    res = None
    for tok in dict.fromkeys(USERS + [ADMIN]):
        ra, rb = rating([m.get("grandparentRatingKey")], tok), rating([m.get("parentRatingKey")], tok)
        rt = None if p.get("preview") else rating([k], tok)
        if ra is not None and ra <= 2:
            return "artist"
        if any(r is not None and r <= 2 for r in (rb, rt)):
            res = "album"
    return res


def request_album(p):
    existing = [a for a in lidarr("/artist") if a.get("foreignArtistId") == p["artistMbid"]]
    if existing:
        msg = ensure_monitored(p, search=True)
        if msg.startswith("wait"):
            raise RuntimeError("album not in Lidarr's list for the existing artist")
        p["monitored_ok"] = True
        return "existing " + msg
    body = {"artistName": p["artist"], "foreignArtistId": p["artistMbid"], "qualityProfileId": QP, "metadataProfileId": MP,
            "rootFolderPath": LIDARR_ROOT, "monitored": True, "monitorNewItems": "none", "tags": [],
            "addOptions": {"monitor": "none", "albumsToMonitor": [p["albumMbid"]], "searchForMissingAlbums": True}}
    r = lidarr("/artist", "POST", body)
    return f"artist added id {r.get('id')}; the next pass monitors {p['album']} and searches it"


def ensure_monitored(p, search=False):
    """Lidarr's add (monitor none + albumsToMonitor) left artist and album unmonitored (artist 898, 2026-12-19), so
    nothing was searched: monitor the artist (monitorNewItems stays none) and the requested album, then search once."""
    for a in lidarr("/artist"):
        if a.get("foreignArtistId") != p["artistMbid"]:
            continue
        alb = next((x for x in lidarr(f"/album?artistId={a['id']}") if x.get("foreignAlbumId") == p["albumMbid"]), None)
        if not alb:
            return "wait: album not listed yet"
        if a.get("monitored") and alb.get("monitored") and not search:
            return None
        if not a.get("monitored"):
            full = lidarr(f"/artist/{a['id']}")
            full["monitored"] = True
            lidarr(f"/artist/{a['id']}", "PUT", full)
        if not alb.get("monitored"):
            lidarr("/album/monitor", "PUT", {"albumIds": [alb["id"]], "monitored": True})
        lidarr("/command", "POST", {"name": "AlbumSearch", "albumIds": [alb["id"]]})
        return f"artist {a['id']} + album {alb['id']} monitored, album search started"
    return "wait: artist not in Lidarr yet"


def album_imported(p):
    for a in lidarr("/artist"):
        if a.get("foreignArtistId") == p["artistMbid"]:
            for x in lidarr(f"/album?artistId={a['id']}"):
                if x.get("foreignAlbumId") == p["albumMbid"]:
                    return (x.get("statistics") or {}).get("trackFileCount", 0) > 0
    return False


def remove(p, why):
    shutil.rmtree(p["dir"], ignore_errors=True)
    parent = os.path.dirname(p["dir"])
    if os.path.isdir(parent) and not os.listdir(parent):
        os.rmdir(parent)
    scan()
    log(f"remove: {p['artist']} ({why})")


MACHINE = E("PLEX_MACHINE", "d04a0e63012183114bf601942b418b415b7f6258")
PL_TITLE = E("PL_TITLE", "\U0001F50E Discover")


def sync_one(tok, title, want, keep=False):
    """Make the listener's plain audio playlist TITLE hold exactly the ratingKeys WANT, in that order.
    KEEP: a playlist that exists is never deleted (nor emptied below one item) when WANT is empty (F5: pins survive)."""
    pls = plex("/playlists", tok, playlistType="audio")["MediaContainer"].get("Metadata", [])
    pl = next((x for x in pls if x["title"] == title and not x.get("smart")), None)
    uri = lambda keys: f"server://{MACHINE}/com.plexapp.plugins.library/library/metadata/" + ",".join(keys)
    if not pl:
        if want:
            plex("/playlists", tok, "POST", type="audio", smart=0, title=title, uri=uri(want))
            log(f"playlist: created {title} with {len(want)} items")
        return
    items = plex(f"/playlists/{pl['ratingKey']}/items", tok)["MediaContainer"].get("Metadata", [])
    have = {str(i["ratingKey"]): i["playlistItemID"] for i in items}
    if not want:
        if not keep:
            plex(f"/playlists/{pl['ratingKey']}", tok, "DELETE")
            log(f"playlist: {title} deleted (nothing to show)")
        return
    for k, iid in have.items():
        if k not in want:
            plex(f"/playlists/{pl['ratingKey']}/items/{iid}", tok, "DELETE")
    add = [k for k in want if k not in have]
    if add:
        plex(f"/playlists/{pl['ratingKey']}/items", tok, "PUT", uri=uri(add))
    if add or set(have) - set(want):
        log(f"playlist: {title} +{len(add)} -{len(set(have) - set(want))}")
    items = plex(f"/playlists/{pl['ratingKey']}/items", tok)["MediaContainer"].get("Metadata", []) if (add or set(have) - set(want)) else items
    order = [str(i["ratingKey"]) for i in items]
    if order != [k for k in want if k in order]:
        iid = {str(i["ratingKey"]): i["playlistItemID"] for i in items}
        prev = None
        for k in want:
            if k in iid:
                plex(f"/playlists/{pl['ratingKey']}/items/{iid[k]}/move", tok, "PUT", **({"after": prev} if prev else {}))
                prev = iid[k]
        log(f"playlist: {title} reordered")


SEED_PL = "\U0001F3A7 Fans also like "


PL_MAX = int(E("PL_MAX", "12"))  # most "Fans also like" playlists one listener keeps


def user_playlists(tok, ui, want, per):
    """One listener's playlists, updated in place (F5): PL_TITLE always stays; a "Fans also like SEED" playlist is
    created for the PL_SEEDS strongest seeds of THIS listener and kept while the seed is still one of theirs; it is
    retired only when the seed has truly left their likes/plays (or the PL_MAX cap pushes out the weakest)."""
    sync_one(tok, PL_TITLE, want, keep=True)
    if not PREVIEW:
        return
    order = [n for _, (n, _w) in seeds([tok]).items()]
    top = [n for n in order if per.get(n)][:PL_SEEDS]
    mine = [x for x in plex("/playlists", tok, playlistType="audio")["MediaContainer"].get("Metadata", [])
            if x["title"].startswith(SEED_PL) and not x.get("smart")]
    have = {x["title"][len(SEED_PL):]: x for x in mine}
    keep = list(top)
    for n in have:  # existing ones stay while the seed is still the listener's
        if n not in keep and n in order:
            keep.append(n)
    keep = keep[:max(PL_MAX, len(top))]
    for n in keep:
        if per.get(n):
            sync_one(tok, SEED_PL + n, per[n], keep=True)
    for n, x in have.items():
        if n not in keep:
            plex(f"/playlists/{x['ratingKey']}", tok, "DELETE")
            log(f"playlist[user {ui}]: {x['title']} retired (seed left the listener's likes/plays)")


def sync_playlist():
    """Every user's own plain playlists (the tokens of PLEX_USERS = admin + all shared users): PL_TITLE = all
    visible/requested suggestions; "Fans also like SEED" = the suggested artists a seed of THAT user brought in."""
    if "--apply" not in sys.argv or not USERS:
        return
    ph = jload("placeholders.json", {})
    want, per = [], {}
    for p in ph.values():
        if p["state"] in ("visible", "requested"):
            mine = []
            if p.get("preview"):
                mine = [str(k["ratingKey"]) for k in preview_tracks(p)[1]]
                if mine:
                    p["ratingKey"] = p.get("ratingKey") or mine[0]
            else:
                t = find_item(p) if p["state"] == "visible" or not p.get("ratingKey") else None
                k = (t or {}).get("ratingKey") or p.get("ratingKey")
                if k:
                    p["ratingKey"] = k
                    kids = []
                    if p["state"] == "requested":  # the "Downloading" track first, then its stand-ins in album order
                        try:
                            par = plex(f"/library/metadata/{k}")["MediaContainer"]["Metadata"][0]["parentRatingKey"]
                            kids = plex(f"/library/metadata/{par}/children")["MediaContainer"].get("Metadata", [])
                            kids = [str(c["ratingKey"]) for c in sorted(kids, key=lambda c: (c.get("parentIndex", 1), c.get("index", 0)))]
                        except Exception:
                            kids = []
                    mine = [str(k)] + [c for c in kids if c != str(k)]
            for x in mine:
                if x not in want:
                    want.append(x)
            for sd in p.get("seeds", []):
                per.setdefault(sd, []).extend(x for x in mine if x not in per.get(sd, []))
    jsave("placeholders.json", ph)
    for ui, tok in enumerate(USERS):
        try:
            w = list(want)
            if PHSEC != MUSIC:
                liked = plex(f"/library/sections/{MUSIC}/all", tok, type=10, sort="lastRatedAt:desc",
                             **{"userRating>>": 7, "X-Plex-Container-Size": 1})["MediaContainer"].get("Metadata", [])
                if liked:
                    w.append(str(liked[0]["ratingKey"]))
            user_playlists(tok, ui, w, per)
        except Exception as e:  # one listener's failure never stops the others
            log(f"playlist: user {ui} failed this pass: {e}")


def watch():
    apply = "--apply" in sys.argv
    ph, block = jload("placeholders.json", {}), jload("blocklist.json", [])
    day = datetime.date.today().isoformat()
    daily = jload("daily.json", {})
    act = {}  # F5: actions of this tick, one summary line in log.txt at the end

    def did(k):
        act[k] = act.get(k, 0) + 1
    libcheck = None
    if any(p["state"] == "visible" for p in ph.values()):
        try:
            libcheck = in_library_check()
        except Exception as e:
            log(f"watch: library check skipped this pass: {e}")
            did("failed")
    for mbid, p in list(ph.items()):
      try:
        if p["state"] == "requested" and time.time() - p.get("requested", time.time()) > STALE_DAYS * 86400 and not album_imported(p):
            if apply:
                p["state"] = "stale"
                remove(p, f"not imported after {STALE_DAYS} days; Lidarr keeps the album monitored")
                did("stale")
            continue
        if p["state"] == "visible" and apply and time.time() - p.get("created", time.time()) > VISIBLE_DAYS * 86400:
            # refresh: a suggestion nobody touched for VISIBLE_DAYS makes room for a fresh one from current plays/likes
            p["state"] = "dropped"
            snooze_artist(p["artist"])
            remove(p, f"not touched for {VISIBLE_DAYS} days; artist snoozed 30 days, no blocklist")
            did("aged out")
            continue
        if p["state"] == "visible":
            t = find_item(p)
            if not t:
                continue
            v = verdict(p, t)
            if v["like"]:
                if not p.get("test") and daily.get(day, 0) >= CAP_DAILY:
                    log(f"watch: {p['artist']} liked, daily cap {CAP_DAILY} reached; waits for tomorrow")
                    continue
                if not apply:
                    log(f"watch: {p['artist']} liked -> would request {p['album']} (dry run)")
                    continue
                msg = request_album(p)
                if not p.get("test"):
                    daily[day] = daily.get(day, 0) + 1
                p["state"], p["requested"], p["ratingKey"] = "requested", time.time(), str(t["ratingKey"])
                if p.get("preview"):
                    p["retitled"] = True  # no spoken track to retitle; stand-ins now fill the album
                    wake_standin()
                jsave("placeholders.json", ph); jsave("daily.json", daily)  # saved before anything else can fail: no second add
                did("requested")
                log(f"watch: {p['artist']} liked -> {msg}" + (" (test placeholder, not counted)" if p.get("test") else ""))
                if not p.get("preview"):
                    try:
                        retitle(t["ratingKey"], f"Downloading {p['album']}...")
                        p["retitled"] = True
                    except Exception as e:  # F4: retried on the next passes (below)
                        log(f"watch: {p['artist']} retitle failed, retried next pass: {e}")
            elif v["artist"]:
                if not apply:
                    log(f"watch: {p['artist']} artist disliked -> would drop + blocklist (dry run)")
                    continue
                block.append(p["artist"])
                p["state"] = "dropped"
                remove(p, "artist rated 0.5-1 star: blocklisted")
                did("artist disliked")
            elif v["album"]:
                if not apply:
                    log(f"watch: {p['artist']} album disliked -> would drop only the album (dry run)")
                    continue
                skip_album(p)
                p["state"] = "dropped"
                remove(p, "album/song disliked: only this suggestion; the artist stays eligible with another album")
                did("album disliked")
            elif v["tracks"]:
                if not apply:
                    log(f"watch: {p['artist']} song disliked -> would drop only that song (dry run)")
                    continue
                drop_tracks(p, v["tracks"])
                did("song disliked")
            elif libcheck and (why := libcheck(p)):
                # F2: added to Lidarr/Plex by hand meanwhile: same cleanup as a dislike (folder, Plex item, playlist
                # entry), no blocklist (suggest() skips library artists anyway), no request
                if not apply:
                    log(f"watch: {p['artist']} {why} -> would drop the placeholder (dry run)")
                    continue
                p["state"], p["dropped_why"] = "dropped", why
                remove(p, f"{why}; placeholder no longer needed")
                did("in library")
        elif p["state"] == "requested" and apply and p.get("ratingKey") and (rv := requested_verdict(p)):
            # a dislike after the request: "artist" -> blocklisted; "album" (or the legacy spoken track) -> only this
            # suggestion goes; Lidarr is left as it is (no deletes from here)
            if rv == "artist":
                block.append(p["artist"])
            else:
                skip_album(p)
            p["state"] = "dropped"
            remove(p, f"{rv} disliked after the request; Lidarr keeps the album monitored")
            did("artist disliked" if rv == "artist" else "album disliked")
            continue
        elif p["state"] == "requested" and apply and not p.get("monitored_ok"):
            msg = ensure_monitored(p)
            if msg is None or not msg.startswith("wait"):
                p["monitored_ok"] = True
                jsave("placeholders.json", ph)
            if msg:
                log(f"watch: {p['artist']} request check: {msg}")
        if p["state"] == "requested" and apply and p.get("ratingKey") and not p.get("retitled"):
            # F4: the "Downloading" retitle after the like failed (or predates this flag): retry while the title still
            # reads "Like to get"; one read per requested placeholder until it is confirmed
            try:
                title = plex(f"/library/metadata/{p['ratingKey']}")["MediaContainer"]["Metadata"][0].get("title", "")
                if title.startswith("Like to get"):
                    retitle(p["ratingKey"], f"Downloading {p['album']}...")
                    log(f"watch: {p['artist']} retitle retried -> Downloading {p['album']}...")
                    did("retitled")
                p["retitled"] = True
            except Exception as e:
                log(f"watch: {p['artist']} retitle retry failed: {e}")
                did("failed")
        if p["state"] == "requested" and album_imported(p):
            if not apply:
                log(f"watch: {p['artist']} imported -> would remove placeholder (dry run)")
                continue
            p["state"] = "done"
            remove(p, "album imported")
            did("imported")
      except Exception as e:
        log(f"watch: {p.get('artist')} failed this pass: {e}")
        did("failed")
    jsave("placeholders.json", ph)
    jsave("blocklist.json", block)
    jsave("daily.json", daily)
    visible = sum(1 for p in ph.values() if p["state"] in ("visible", "requested"))
    if apply and visible < CAP_VISIBLE:
        built = 0
        try:
            sugg = suggest(CAP_VISIBLE - visible + 3, quiet=True)
        except Exception as e:  # F3: a Lidarr/Plex outage here costs the refill, not the playlist sync
            log(f"watch: suggestions failed this pass: {e}")
            did("failed")
            sugg = []
        for s in sugg:
            if visible + built >= CAP_VISIBLE or built >= int(E("BUILD_PER_TICK", "6")):
                break
            try:
                if build(s["artist"], s["seeds"]):
                    built += 1
            except Exception as e:
                log(f"build: {s['artist']} failed: {e}")
                did("failed")
        if built:
            act["built"] = built
            try:
                scan()
            except Exception as e:
                log(f"scan: failed this pass: {e}")
                did("failed")
            time.sleep(30)
    if apply:
        try:
            idx = jload("related-index.json", {})
            n = index_library(idx)
            if n:
                jsave("related-index.json", idx)
                act["indexed"] = n
        except Exception as e:
            log(f"index: failed this pass: {e}")
    try:
        sync_playlist()
    except Exception as e:
        log(f"playlist: sync failed this pass: {e}")
        did("failed")
    now = jload("placeholders.json", ph)  # includes this tick's builds
    shown = sum(1 for p in now.values() if p["state"] in ("visible", "requested"))
    req = sum(1 for p in now.values() if p["state"] == "requested")
    acts = ", ".join(f"{k} {v}" for k, v in act.items()) or "none"
    log(f"tick: {shown} shown ({req} requested), {daily.get(day, 0)}/{CAP_DAILY} requests today, actions: {acts}"
        + ("" if apply else " (dry run)"))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "suggest"
    if mode == "suggest":
        suggest(int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 10)
    elif mode == "pick":
        print(json.dumps(pick_album(sys.argv[2]), indent=1))
    elif mode == "build":
        build(sys.argv[2], [a for a in sys.argv[3:] if a != "--test"] or None)
    elif mode == "scan":
        scan()
    elif mode == "retitle":
        retitle(sys.argv[2], sys.argv[3])
    elif mode == "playlist":
        sync_playlist()
    elif mode == "watch":
        watch()
    elif mode == "migrate-legacy":
        # one-off: the old spoken placeholders (visible, not liked) give way to preview suggestions; no blocklist
        ph = jload("placeholders.json", {})
        for p in ph.values():
            if p["state"] == "visible" and not p.get("preview"):
                p["state"] = "dropped"
                remove(p, "replaced by preview suggestions (no blocklist)")
        jsave("placeholders.json", ph)
