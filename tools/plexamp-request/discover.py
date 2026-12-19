#!/usr/bin/env python3
"""Plexamp request-gated discovery (prototype, stdlib only).

Modes:
  suggest [N]          read-only: similar artists of the listeners' liked artists that are not in the library
  build NAME           make one placeholder (needs espeak-ng + ffmpeg): ROOT/<artist>/<album dir>/01 ... .mp3 + cover.jpg + request.json
  scan                 partial scan of ROOT in the placeholder library section
  watch [--apply]      one pass: read ratings on placeholders; like -> request in Lidarr (only with --apply), dislike -> drop + blocklist,
                       requested + imported -> remove placeholder; refill up to CAP_VISIBLE
Env (set by the wrapper, never stored): PLEX_ADMIN, PLEX_USERS (comma list of user tokens, Eric first), LIDARR_URL, LIDARR_KEY,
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


def liked_artists():
    w = {}
    for tok in USERS[:1] + USERS[1:]:
        md = plex(f"/library/sections/{MUSIC}/all", tok, type=10, **{"userRating>>": 7})["MediaContainer"].get("Metadata", [])
        for t in md:
            k = t.get("grandparentRatingKey")
            if k:
                w.setdefault(k, [t.get("grandparentTitle"), 0])[1] += 1
    return w


def suggest(n=10, quiet=False):
    names, _ = library_names()
    block = {norm(x) for x in jload("blocklist.json", [])}
    shown = {norm(p["artist"]) for p in jload("placeholders.json", {}).values()}
    score, why = {}, {}
    for rk, (seed, cnt) in liked_artists().items():
        try:
            m = plex(f"/library/metadata/{rk}")["MediaContainer"]["Metadata"][0]
        except Exception:
            continue
        sim = [s["tag"] for s in m.get("Similar", [])]
        for i, s in enumerate(sim):
            k = norm(s)
            if k in names or k in block or k in shown:
                continue
            score[k] = score.get(k, 0) + cnt * (1 - i / (len(sim) + 1))
            why.setdefault(k, [s, []])[1].append(seed)
    out = sorted(score, key=lambda k: -score[k])[:n]
    res = [{"artist": why[k][0], "score": round(score[k], 1), "seeds": why[k][1][:3]} for k in out]
    if not quiet:
        for r in res:
            print(f"{r['score']:7.1f}  {r['artist']}  (like {', '.join(r['seeds'])})")
    return res


LMD = "https://api.lidarr.audio/api/v0.4"


def pick_album(artist):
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
    score = {x["Id"]: 0.0 for x in studio}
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
            "score": score[best["Id"]]}


# ---------- placeholders ----------
def safe(s):
    return re.sub(r'[\\/:*?"<>|]', "_", s).strip(" .")[:120]


def build(artist, seeds=None):
    info = pick_album(artist)
    if not info:
        log(f"build: no album found for {artist}")
        return None
    adir = os.path.join(ROOT_HOST, safe(info["artist"]), safe(f"Request - {info['album']}"))
    os.makedirs(adir, exist_ok=True)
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


def scan(sub=""):
    path = ROOT_PLEX + ("/" + sub if sub else "")
    plex(f"/library/sections/{PHSEC}/refresh", path=path)
    log(f"scan: partial scan of {path}")


def find_item(p):
    """The placeholder's Plex track (ratingKey, its album and artist keys), found by file path."""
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


def placeholder_disliked(p):
    """A requested placeholder's own track or album rated <= 2 by any listener (stand-in tracks do not count)."""
    k = str(p["ratingKey"])
    try:
        keys = [k, plex(f"/library/metadata/{k}")["MediaContainer"]["Metadata"][0]["parentRatingKey"]]
    except Exception:
        return False
    return any(r is not None and r <= 2 for r in (rating(keys, tok) for tok in USERS + [ADMIN]))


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


def sync_playlist():
    """Keep the listener's (USERS[0]) plain playlist = the visible placeholders; when the placeholders live in another
    library than Music, one anchor track (the listener's newest liked track) keeps the playlist visible in Music."""
    if "--apply" not in sys.argv or not USERS:
        return
    tok = USERS[0]
    ph = jload("placeholders.json", {})
    want = []
    for p in ph.values():
        if p["state"] in ("visible", "requested"):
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
                for x in [str(k)] + [c for c in kids if c != str(k)]:
                    if x not in want:
                        want.append(x)
    jsave("placeholders.json", ph)
    if PHSEC != MUSIC:
        liked = plex(f"/library/sections/{MUSIC}/all", tok, type=10, sort="lastRatedAt:desc",
                     **{"userRating>>": 7, "X-Plex-Container-Size": 1})["MediaContainer"].get("Metadata", [])
        if liked:
            want.append(str(liked[0]["ratingKey"]))
    pls = plex("/playlists", tok, playlistType="audio")["MediaContainer"].get("Metadata", [])
    pl = next((x for x in pls if x["title"] == PL_TITLE and not x.get("smart")), None)
    uri = lambda keys: f"server://{MACHINE}/com.plexapp.plugins.library/library/metadata/" + ",".join(keys)
    if not pl:
        if want:
            plex("/playlists", tok, "POST", type="audio", smart=0, title=PL_TITLE, uri=uri(want))
            log(f"playlist: created {PL_TITLE} with {len(want)} items")
        return
    items = plex(f"/playlists/{pl['ratingKey']}/items", tok)["MediaContainer"].get("Metadata", [])
    have = {str(i["ratingKey"]): i["playlistItemID"] for i in items}
    for k, iid in have.items():
        if k not in want:
            plex(f"/playlists/{pl['ratingKey']}/items/{iid}", tok, "DELETE")
    add = [k for k in want if k not in have]
    if add:
        plex(f"/playlists/{pl['ratingKey']}/items", tok, "PUT", uri=uri(add))
    if add or set(have) - set(want):
        log(f"playlist: {PL_TITLE} +{len(add)} -{len(set(have) - set(want))}")
    items = plex(f"/playlists/{pl['ratingKey']}/items", tok)["MediaContainer"].get("Metadata", []) if (add or set(have) - set(want)) else items
    order = [str(i["ratingKey"]) for i in items]
    if order != [k for k in want if k in order]:
        iid = {str(i["ratingKey"]): i["playlistItemID"] for i in items}
        prev = None
        for k in want:
            if k in iid:
                plex(f"/playlists/{pl['ratingKey']}/items/{iid[k]}/move", tok, "PUT", **({"after": prev} if prev else {}))
                prev = iid[k]
        log(f"playlist: {PL_TITLE} reordered")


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
        if p["state"] == "visible":
            t = find_item(p)
            if not t:
                continue
            keys = [t["ratingKey"], t.get("parentRatingKey"), t.get("grandparentRatingKey")]
            rs = [rating(keys, tok) for tok in USERS + [ADMIN]]
            liked = any(r is not None and r >= 8 for r in rs)
            disliked = any(r is not None and r <= 2 for r in rs)
            if liked:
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
                jsave("placeholders.json", ph); jsave("daily.json", daily)  # saved before anything else can fail: no second add
                did("requested")
                log(f"watch: {p['artist']} liked -> {msg}" + (" (test placeholder, not counted)" if p.get("test") else ""))
                try:
                    retitle(t["ratingKey"], f"Downloading {p['album']}...")
                    p["retitled"] = True
                except Exception as e:  # F4: retried on the next passes (below)
                    log(f"watch: {p['artist']} retitle failed, retried next pass: {e}")
            elif disliked:
                if not apply:
                    log(f"watch: {p['artist']} disliked -> would drop + blocklist (dry run)")
                    continue
                block.append(p["artist"])
                p["state"] = "dropped"
                remove(p, "disliked")
                did("disliked")
            elif libcheck and (why := libcheck(p)):
                # F2: added to Lidarr/Plex by hand meanwhile: same cleanup as a dislike (folder, Plex item, playlist
                # entry), no blocklist (suggest() skips library artists anyway), no request
                if not apply:
                    log(f"watch: {p['artist']} {why} -> would drop the placeholder (dry run)")
                    continue
                p["state"], p["dropped_why"] = "dropped", why
                remove(p, f"{why}; placeholder no longer needed")
                did("in library")
        elif p["state"] == "requested" and apply and p.get("ratingKey") and placeholder_disliked(p):
            # a dislike on the "Downloading" track or its album after the like: stand-ins and placeholder go, the
            # artist is blocklisted; Lidarr is left as it is (no deletes from here)
            block.append(p["artist"])
            p["state"] = "dropped"
            remove(p, "disliked after the request; Lidarr keeps the album monitored")
            did("disliked")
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
            if visible + built >= CAP_VISIBLE:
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
