#!/usr/bin/env python3
"""Full-song stand-ins for a requested Discover album until Lidarr imports it (Dan 2026-12-19 12:0x-12:1x).

Primary YouTube (YouTube Music album audio, "ARTIST - Topic" uploads), fallback Soulseek (slskd) per track. Every file is
checked before it goes live: duration within max(3 s, 2 %) of the MusicBrainz length, title + artist match, and an
AcoustID fingerprint lookup that must point at the same recording (or same title + artist). Verdicts go to state.

Modes:
  standin [--apply]           one pass with a time budget over the requested placeholders (one album at a time)
  test ARTIST_MBID [--apply]  fetch the stand-ins of one placeholder's album into STATE/standin-test/ (outside Plex),
                              whatever its state; never touches Lidarr or Plex. FORCE_YT_BAD=1,3 makes the YouTube check
                              of those positions expect a wrong duration (+60 s) to prove the Soulseek fallback.
Env (set by run.sh, never stored): as discover.py + SLSKD_URL, SLSKD_KEY, ACOUSTID_KEY, SLSKD_DL (downloads dir as seen
here), STANDIN_BUDGET (s, 600), STANDIN_DAILY (tracks a day, 80).
"""
import sys
sys.path.insert(0, "/app")
import concurrent.futures, datetime, glob, json, threading, os, re, shutil, subprocess, time, urllib.parse, urllib.request, uuid  # noqa: E402
import discover as dv  # noqa: E402

E = os.environ.get
SLSKD, SKEY = E("SLSKD_URL", "http://127.0.0.1:5030"), E("SLSKD_KEY", "")
AKEY = E("ACOUSTID_KEY", "")
SLSKD_DL = E("SLSKD_DL", "/slskd/downloads")
BUDGET, DAILY = int(E("STANDIN_BUDGET", "600")), int(E("STANDIN_DAILY", "300"))  # DAILY: songs a day of REQUESTED albums (full fills)
# Preview songs (5 per suggested artist, max CAP_VISIBLE*5 live) never wait for the day cap (Dan 12-19: "I want it done quickly");
# only safety limits: PV_PASS songs per pass, PV_DAILY songs a day (churn: replacements, new suggestions).
PV_PASS, PV_DAILY = int(E("STANDIN_PV_PASS", "60")), int(E("STANDIN_PV_DAILY", "400"))
FORCE_BAD = {int(x) for x in E("FORCE_YT_BAD", "").split(",") if x.strip().isdigit()}
SLSK_WAIT = int(E("SLSK_WAIT", "1200"))  # s a queued Soulseek download may take before the next candidate
APPLY = "--apply" in sys.argv
T0 = time.time()
BADWORDS = ["live", "remix", "karaoke", "cover", "sped up", "slowed", "instrumental", "acoustic", "demo", "lyric", "lyrics",
            "reverb", "8d", "nightcore", "tribute", "originally performed", "in the style of", "reprise", "bass boosted",
            "piano version", "a cappella", "acapella"]
ALBUM_BAD = ["live", "karaoke", "tribute", "originally performed", "in the style of", "remixes", "remixed", "covers",
             "sped up", "slowed", "instrumental", "instrumentals", "8d", "nightcore", "lullaby"]
AUDIO_EXT = (".mp3", ".flac", ".m4a")


DL = [None]  # optional earlier deadline for the part of the pass that is running


def left():
    r = BUDGET - (time.time() - T0)
    return min(r, DL[0] - time.time()) if DL[0] else r


def log(msg):
    dv.log("standin: " + msg)


# ---------- text checks ----------
def core(s):
    """Title without bracketed parts and feat. credits, normalized."""
    s = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", s or "")
    s = re.sub(r"\s+(feat\.?|ft\.?|featuring|with)\s.*$", "", s, flags=re.I)
    return dv.norm(s)


def title_ok(want, got):
    a, b = core(want), core(got)
    if not a or not b:
        return False
    return a == b or (len(a) >= 6 and (a in b or b in a) and abs(len(a) - len(b)) <= 4)


def bad_word(want, got, words=None):
    w, g = (want or "").lower(), (got or "").lower()
    return next((x for x in (words or BADWORDS) if re.search(r"\b" + re.escape(x) + r"\b", g) and not re.search(r"\b" + re.escape(x) + r"\b", w)), None)


def artist_ok(want, names):
    a = dv.norm(want)
    return any(a and (a == dv.norm(n) or a in dv.norm(n)) for n in names if n)


def dur_tol(ms):
    return max(3.0, ms / 1000 * 0.02)


# ---------- tracklist ----------
def choose_release(rels):
    off = [r for r in rels if r.get("Status") == "Official" and r.get("Media")]
    if not off:
        off = [r for r in rels if r.get("Tracks")]
    counts = {}
    for r in off:
        counts[r.get("TrackCount")] = counts.get(r.get("TrackCount"), 0) + 1
    mode = max(counts, key=lambda c: (counts[c], -(c or 0))) if counts else None

    def score(r):
        fm = [m.get("Format") or "" for m in r.get("Media", [])]
        s = 0
        if any(x in f for f in fm for x in ("DVD", "Blu-ray", "Video")):
            s -= 50
        if r.get("Disambiguation"):
            s -= 20
        if r.get("TrackCount") == mode:
            s += 30
        if fm and all(f == "Digital Media" for f in fm):
            s += 10
        if "[Worldwide]" in (r.get("Country") or []):
            s += 5
        return (s, -int((r.get("ReleaseDate") or "9999")[:4] or 9999))
    return max(off, key=score) if off else None


def tracklist(album_mbid):
    d = dv.http("GET", f"{dv.LMD}/album/{album_mbid}")
    rel = choose_release(d.get("Releases", []))
    if not rel:
        return None, []
    tr = sorted(rel.get("Tracks", []), key=lambda t: (t.get("MediumNumber") or 1, t.get("TrackPosition") or 0))
    out = []
    for i, t in enumerate(tr, 1):
        out.append({"pos": i, "disc": t.get("MediumNumber") or 1, "num": t.get("TrackPosition"), "title": t["TrackName"],
                    "rec": t.get("RecordingId"), "recs": [t.get("RecordingId")] + (t.get("OldRecordingIds") or []),
                    "ms": t.get("DurationMs") or 0, "state": "pending", "verdicts": []})
    return rel["Id"], out


# ---------- YouTube ----------
_YT = {}


def ytm():
    if "yt" not in _YT:
        from ytmusicapi import YTMusic
        _YT["yt"] = YTMusic()
    return _YT["yt"]


def yt_album_tracks(artist, album):
    key = (artist, album)
    if key in _YT:
        return _YT[key]
    res = []
    try:
        for x in ytm().search(f"{artist} {album}", filter="albums")[:8]:
            if core(x.get("title")) == core(album) and artist_ok(artist, [a.get("name") for a in x.get("artists", [])]):
                a = ytm().get_album(x["browseId"])
                tracks = a.get("tracks", [])
                if a.get("audioPlaylistId"):
                    try:
                        pl = ytm().get_playlist(a["audioPlaylistId"], limit=None).get("tracks", [])
                        if pl:
                            tracks = pl + tracks
                    except Exception as e:
                        log(f"yt: audio playlist of {album} failed: {e}")
                for t in tracks:
                    if t.get("videoId"):
                        res.append({"vid": t["videoId"], "title": t.get("title"), "sec": t.get("duration_seconds"),
                                    "artists": [y.get("name") for y in t.get("artists") or []] or [artist],
                                    "atv": t.get("videoType") == "MUSIC_VIDEO_TYPE_ATV", "album": album, "src": "album"})
                break
    except Exception as e:
        log(f"yt: album search {artist} / {album} failed: {e}")
    _YT[key] = res
    return res


def yt_candidates(artist, album, t):
    c = [x for x in yt_album_tracks(artist, album) if title_ok(t["title"], x["title"])]
    try:
        for x in ytm().search(f"{artist} {t['title']}", filter="songs")[:6]:
            if x.get("videoId"):
                c.append({"vid": x["videoId"], "title": x.get("title"), "sec": x.get("duration_seconds"),
                          "artists": [y.get("name") for y in x.get("artists") or []],
                          "atv": x.get("videoType") == "MUSIC_VIDEO_TYPE_ATV", "album": (x.get("album") or {}).get("name") or "",
                          "src": "song"})
    except Exception as e:
        log(f"yt: song search {t['title']} failed: {e}")
    ok, seen = [], set()
    for x in c:
        if x["vid"] in seen or not title_ok(t["title"], x["title"]) or not artist_ok(artist, x["artists"]):
            continue
        if bad_word(t["title"], x["title"]) or bad_word(album, x["album"], ALBUM_BAD):
            continue
        if t["ms"] and x["sec"] and abs(x["sec"] - t["ms"] / 1000) > dur_tol(t["ms"]) + 1:
            continue
        seen.add(x["vid"])
        ok.append(x)
    ok.sort(key=lambda x: (not x["atv"], core(x["album"]) != core(album), abs((x["sec"] or 0) - t["ms"] / 1000)))
    return ok[:2]


YTDLP_DIR = E("YTDLP_DIR", "/ytdlp")  # host dir mounted by run.sh; PYTHONPATH=$YTDLP_DIR/lib puts its yt_dlp before the image's
_ULOCK = threading.Lock()
_UPD = {"checked": False, "upgraded": False}
EXTRACTOR_ERR = re.compile(r"unable to extract|extractor|sign in|nsig|player response|HTTP Error 403|HTTP Error 400|unable to download", re.I)


def ytdlp_version():
    p = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True)
    return p.stdout.strip()


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def ytdlp_update(force=False):
    with _ULOCK:  # parallel song threads wait here while one of them checks/upgrades
        return _ytdlp_update(force)


def _ytdlp_update(force=False):
    """Trigger-based yt-dlp upgrade, called when a download run is about to start (once per run) and after an extractor
    error (once, forced): compare the installed version with GitHub's latest release (one API call) and pip-install into
    YTDLP_DIR/lib (persists across container recreation); the previous lib is kept in YTDLP_DIR/prev. Returns True if upgraded."""
    if _UPD["upgraded"] or (_UPD["checked"] and not force):
        return False
    _UPD["checked"] = True
    try:
        cur = ytdlp_version()
        latest = dv.http("GET", "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest", timeout=15)["tag_name"]
    except Exception as e:
        log(f"yt-dlp: version check failed: {e}")
        return False
    if not force and vtuple(latest) <= vtuple(cur):
        log(f"yt-dlp: {cur} is current (latest {latest})")
        return False
    lib, new, prev = (os.path.join(YTDLP_DIR, x) for x in ("lib", "lib.new", "prev"))
    shutil.rmtree(new, ignore_errors=True)
    p = subprocess.run(["pip", "install", "--no-cache-dir", "--quiet", "--target", new, "-U", "yt-dlp[default]"],
                       capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        log(f"yt-dlp: upgrade failed: {(p.stderr.strip().splitlines() or ['pip error'])[-1][:200]}")
        shutil.rmtree(new, ignore_errors=True)
        return False
    shutil.rmtree(prev, ignore_errors=True)
    if os.path.isdir(lib):
        os.replace(lib, prev)
    os.replace(new, lib)
    now = ytdlp_version()
    with open(os.path.join(YTDLP_DIR, "updates.log"), "a") as f:
        f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {cur} -> {now} (latest release {latest}{', forced after an error' if force else ''})\n")
    log(f"yt-dlp: upgraded {cur} -> {now} (previous kept in {prev})")
    if vtuple(now) < vtuple(cur):  # never go backwards
        shutil.rmtree(lib, ignore_errors=True)
        os.replace(prev, lib)
        log("yt-dlp: new version older than the installed one, rolled back")
        return False
    _UPD["upgraded"] = True
    return True


def yt_fetch(vid, outdir):
    ytdlp_update()
    try:
        return _yt_fetch(vid, outdir)
    except RuntimeError as e:
        if EXTRACTOR_ERR.search(str(e)) and ytdlp_update(force=True):
            log(f"yt-dlp: extractor error ({str(e)[:80]}), upgraded, retrying once")
            return _yt_fetch(vid, outdir)
        raise


def _yt_fetch(vid, outdir):
    os.makedirs(outdir, exist_ok=True)
    for f in glob.glob(os.path.join(outdir, vid + ".*")):
        os.remove(f)
    p = subprocess.run(["yt-dlp", "--js-runtimes", "node", "-4", "-f", "140/bestaudio[ext=m4a]", "--no-playlist", "-q",
                        "--no-warnings", "--no-progress", "-o", os.path.join(outdir, "%(id)s.%(ext)s"),
                        "--print", "after_move:%(filepath)s\t%(channel)s\t%(title)s",
                        "https://music.youtube.com/watch?v=" + vid], capture_output=True, text=True, timeout=300)
    if p.returncode != 0 or not p.stdout.strip():
        raise RuntimeError((p.stderr.strip().splitlines() or ["yt-dlp failed"])[-1][:200])
    path, channel, title = (p.stdout.strip().splitlines()[-1].split("\t") + ["", ""])[:3]
    return path, channel, title


# ---------- check ----------
def audio_len(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


def file_tags(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=title,artist", "-of", "json", path],
                       capture_output=True, text=True)
    try:
        tg = {k.lower(): v for k, v in json.loads(p.stdout).get("format", {}).get("tags", {}).items()}
    except ValueError:
        tg = {}
    return tg.get("title", ""), tg.get("artist", "")


def acoustid(path, artist, t):
    if not AKEY:
        return {"acoustid": "error", "why": "no key"}
    p = subprocess.run(["fpcalc", "-json", path], capture_output=True, text=True, timeout=120)
    try:
        fp = json.loads(p.stdout)
    except ValueError:
        return {"acoustid": "error", "why": "fpcalc failed"}
    body = urllib.parse.urlencode({"client": AKEY, "meta": "recordings", "duration": int(fp["duration"]),
                                   "fingerprint": fp["fingerprint"], "format": "json"}).encode()
    time.sleep(0.4)  # AcoustID: max 3 requests a second
    try:
        req = urllib.request.Request("https://api.acoustid.org/v2/lookup", data=body, headers={"User-Agent": dv.UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read())
    except Exception as e:
        return {"acoustid": "error", "why": str(e)[:120]}
    if res.get("status") != "ok":
        return {"acoustid": "error", "why": str(res.get("error"))[:120]}
    recs = [(x.get("score", 0), rec) for x in res.get("results", []) if x.get("score", 0) >= 0.5 for rec in x.get("recordings") or []]
    if not recs:
        return {"acoustid": "nodata", "results": len(res.get("results", []))}
    for sc, rec in recs:
        if rec.get("id") in t["recs"]:
            return {"acoustid": "match", "score": round(sc, 2), "rec": rec["id"], "by": "recording id"}
    for sc, rec in recs:
        if rec.get("title") and title_ok(t["title"], rec["title"]) and artist_ok(artist, [a.get("name") for a in rec.get("artists") or []]):
            return {"acoustid": "match", "score": round(sc, 2), "rec": rec.get("id"), "by": "title+artist"}
    named = [r for _, r in recs if r.get("title")]
    if not named:
        return {"acoustid": "nodata", "results": len(recs)}
    return {"acoustid": "mismatch", "score": round(recs[0][0], 2), "got": named[0].get("title", "")[:80]}


def check(path, artist, t, src_title, src_artists, expect_ms=None):
    ms = expect_ms if expect_ms is not None else t["ms"]
    got = audio_len(path)
    v = {"len": round(got, 1), "want": round(ms / 1000, 1) if ms else None}
    v["dur_ok"] = bool(ms) and abs(got - ms / 1000) <= dur_tol(ms)
    v["title_ok"] = title_ok(t["title"], src_title)
    v["artist_ok"] = artist_ok(artist, src_artists)
    v.update(acoustid(path, artist, t))
    base = (v["dur_ok"] or not ms) and v["title_ok"] and v["artist_ok"]
    v["verdict"] = "pass" if base and v["acoustid"] == "match" else ("weak" if base and v["acoustid"] in ("nodata", "error") and ms else "fail")
    return v


# ---------- tagging ----------
def tag(path, artist, album_tag, t, total, comment, cover):
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.flac import FLAC, Picture
    from mutagen.id3 import ID3, TIT2, TPE1, TPE2, TALB, TRCK, TPOS, COMM, APIC
    num = t["pos"] + 1
    img = open(cover, "rb").read() if cover and os.path.isfile(cover) and os.path.getsize(cover) else None
    ext = os.path.splitext(path)[1].lower()
    if ext == ".m4a":
        f = MP4(path)
        if f.tags is None:
            f.add_tags()
        else:
            f.tags.clear()
        f.tags.update({"\xa9nam": [t["title"]], "\xa9ART": [artist], "aART": [artist], "\xa9alb": [album_tag],
                       "trkn": [(num, total)], "disk": [(1, 1)], "\xa9cmt": [comment]})
        if img:
            f.tags["covr"] = [MP4Cover(img, imageformat=MP4Cover.FORMAT_JPEG)]
        f.save()
    elif ext == ".flac":
        f = FLAC(path)
        f.delete()
        f.clear_pictures()
        for k, val in {"TITLE": t["title"], "ARTIST": artist, "ALBUMARTIST": artist, "ALBUM": album_tag,
                       "TRACKNUMBER": str(num), "TRACKTOTAL": str(total), "DISCNUMBER": "1", "COMMENT": comment}.items():
            f[k] = val
        if img:
            pic = Picture()
            pic.type, pic.mime, pic.data = 3, "image/jpeg", img
            f.add_picture(pic)
        f.save()
    elif ext == ".mp3":
        try:
            ID3(path).delete()
        except Exception:
            pass
        f = ID3()
        f.add(TIT2(encoding=3, text=t["title"])); f.add(TPE1(encoding=3, text=artist)); f.add(TPE2(encoding=3, text=artist))
        f.add(TALB(encoding=3, text=album_tag)); f.add(TRCK(encoding=3, text=f"{num}/{total}")); f.add(TPOS(encoding=3, text="1/1"))
        f.add(COMM(encoding=3, lang="eng", desc="", text=comment))
        if img:
            f.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=img))
        f.save(path, v2_version=3)
    else:
        raise RuntimeError("unsupported file type " + ext)


# ---------- Soulseek ----------
def slskd(path, method="GET", data=None):
    return dv.http(method, SLSKD + "/api/v0" + path, {"X-API-Key": SKEY}, data, timeout=30)


def slsk_candidates(artist, album, t, skip):
    sid = str(uuid.uuid4())
    q = re.sub(r"[^\w\s']", " ", f"{artist} {t['title']}")
    q = re.sub(r"\s+", " ", q).strip()
    slskd("/searches", "POST", {"id": sid, "searchText": q, "searchTimeout": 12000, "responseLimit": 80, "fileLimit": 800})
    for _ in range(12):
        time.sleep(5)
        if "Completed" in (slskd(f"/searches/{sid}").get("state") or ""):
            break
    resp = slskd(f"/searches/{sid}/responses") or []
    try:
        slskd(f"/searches/{sid}", "DELETE")
    except Exception:
        pass
    out = []
    for r in resp:
        for f in r.get("files", []):
            fn = f.get("filename") or ""
            base = re.split(r"[\\/]", fn)[-1]
            ext = os.path.splitext(base)[1].lower()
            if ext not in AUDIO_EXT or f.get("isLocked") or (r["username"], fn) in skip:
                continue
            stem = re.sub(r"^[\d\s.\-_]+", "", os.path.splitext(base)[0])
            stem = re.sub(r"^" + re.escape(artist) + r"\s*-\s*", "", stem, flags=re.I)
            if not title_ok(t["title"], stem) or bad_word(t["title"], stem) or bad_word(album, fn, ALBUM_BAD):
                continue
            if not artist_ok(artist, [fn]):
                continue
            ln = f.get("length")
            if t["ms"] and ln and abs(ln - t["ms"] / 1000) > dur_tol(t["ms"]):
                continue
            br = f.get("bitRate") or 0
            if ext == ".mp3" and br and br < 192:
                continue
            q_score = (2 if ext == ".flac" else 3 if (ext == ".mp3" and br >= 256) else 1)
            out.append({"user": r["username"], "file": fn, "size": f.get("size"), "len": ln, "ext": ext, "br": br,
                        "free": r.get("hasFreeUploadSlot"), "queue": r.get("queueLength") or 0, "speed": r.get("uploadSpeed") or 0,
                        "albumdir": core(album) in dv.norm(fn), "q": q_score})
    out.sort(key=lambda c: (not c["free"], c["queue"] > 0, not c["albumdir"], -c["q"], -(c["speed"] or 0)))
    return out[:4]


def fbase(fn):
    """Last part of a Soulseek path (peers use Windows separators)."""
    return re.split(r"[\\/]", fn or "")[-1]


def slsk_enqueue(c):
    slskd(f"/transfers/downloads/{urllib.parse.quote(c['user'])}", "POST", [{"filename": c["file"], "size": c["size"]}])


def slsk_state(c):
    try:
        d = slskd(f"/transfers/downloads/{urllib.parse.quote(c['user'])}")
    except Exception:
        return "unknown"
    for dr in (d or {}).get("directories", []):
        for f in dr.get("files", []):
            if f.get("filename") == c["file"]:
                return f.get("state") or "unknown"
    return "unknown"


def slsk_tidy():
    """Clear finished transfers in slskd and empty download folders."""
    if not SKEY:
        return
    try:
        slskd("/transfers/downloads/all/completed", "DELETE")
    except Exception:
        pass
    for dp, dn, fn in sorted(os.walk(SLSKD_DL), key=lambda x: -len(x[0])):
        if dp != SLSKD_DL and not dn and not fn:
            try:
                os.rmdir(dp)
            except OSError:
                pass


def slsk_local(c):
    base = re.split(r"[\\/]", c["file"])[-1]
    hits = [p for p in glob.glob(os.path.join(SLSKD_DL, "**", "*"), recursive=True)
            if os.path.basename(p) == base or re.sub(r"_\d{18,}(\.\w+)$", r"\1", os.path.basename(p)) == base]
    hits.sort(key=os.path.getmtime, reverse=True)
    return hits[0] if hits else None


# ---------- one album ----------
def placeholders():
    return dv.jload("placeholders.json", {})


def album_dir_ok(mbid):
    p = placeholders().get(mbid)
    return p and p.get("state") in ("requested", "visible") and os.path.isdir(p["dir"]), p


def place(st, t, src_path, ext, target_dir, test):
    work = os.path.join(dv.STATE, "standin-work", st["albumMbid"])
    os.makedirs(work, exist_ok=True)
    name = f"{t['pos'] + 1:02d} - {dv.safe(t['title'])}{ext}"
    tmp = os.path.join(work, name)
    shutil.copyfile(src_path, tmp) if not src_path.startswith(work) else os.replace(src_path, tmp)
    comment = f"plexamp-request stand-in {t['source']} {t.get('srcid', '')} recording {t['rec']}"
    tag(tmp, st["artist"], f"Request - {st['album']}", t, len(st["tracks"]) + 1, comment, os.path.join(target_dir, "cover.jpg"))
    if not test:
        ok, _ = album_dir_ok(st["artistMbid"])
        if not ok:
            os.remove(tmp)
            return None
    os.makedirs(target_dir, exist_ok=True)
    dst = os.path.join(target_dir, name)
    shutil.move(tmp, dst)
    return dst


def do_track(st, t, target_dir, test, daily):
    """One step for one track; returns True when the track reached a final state this pass."""
    artist, album = st["artist"], st["album"]
    work = os.path.join(dv.STATE, "standin-work", st["albumMbid"])
    if t["state"] == "pending":
        for c in yt_candidates(artist, album, t):
            if left() < 60:
                return False
            try:
                path, channel, ytitle = yt_fetch(c["vid"], work)
            except Exception as e:
                t["verdicts"].append({"src": "youtube", "id": c["vid"], "verdict": "fetch-failed", "why": str(e)[:160]})
                log(f"{artist} / {t['title']}: youtube {c['vid']} fetch failed: {e}")
                continue
            names = c["artists"] + [re.sub(r"\s*-\s*Topic$", "", channel or "")]
            v = check(path, artist, t, c["title"] or ytitle, names, expect_ms=(t["ms"] + 60000) if t["pos"] in FORCE_BAD else None)
            v.update({"src": "youtube", "id": c["vid"], "atv": c["atv"], "forced_bad": t["pos"] in FORCE_BAD})
            t["verdicts"].append(v)
            log(f"{artist} / {t['title']}: youtube {c['vid']} {v['verdict']} (len {v['len']}/{v['want']}, acoustid {v['acoustid']})")
            if v["verdict"] == "pass":
                t.update({"source": "youtube", "srcid": c["vid"]})
                dst = place(st, t, path, ".m4a", target_dir, test)
                t["state"], t["file"] = ("ok", dst) if dst else ("cancelled", None)
                daily[0] += 1
                return True
            if v["verdict"] == "weak" and not t.get("weak"):
                keep = os.path.join(work, f"weak-{t['pos']}.m4a")
                os.replace(path, keep)
                t["weak"] = {"path": keep, "id": c["vid"]}
            elif os.path.exists(path):
                os.remove(path)
        t["state"], t["slsk"] = "slsk", {"tried": []}
    if t["state"] == "slsk":
        s = t["slsk"]
        if s.get("cur"):
            c = s["cur"]
            stt = slsk_state(c)
            if "Succeeded" in stt:
                path = slsk_local(c)
                if not path:
                    stt = "Completed, missing file"
                else:
                    srcname = re.sub(r"^[\d\s.\-_]+", "", os.path.splitext(fbase(c["file"]))[0])
                    srcname = re.sub(r"^" + re.escape(artist) + r"\s*-\s*", "", srcname, flags=re.I)
                    tt, ta = file_tags(path)
                    if not title_ok(t["title"], srcname) and tt:
                        srcname = tt  # the file's own title tag when the file name is unusual
                    v = check(path, artist, t, srcname, [c["file"], ta])
                    v.update({"src": "soulseek", "id": fbase(c["file"])[:100], "ext": c["ext"], "br": c["br"]})
                    t["verdicts"].append(v)
                    log(f"{artist} / {t['title']}: soulseek {v['verdict']} (len {v['len']}/{v['want']}, acoustid {v['acoustid']})")
                    if v["verdict"] == "pass":
                        t.update({"source": "soulseek", "srcid": fbase(c["file"])[:80]})
                        dst = place(st, t, path, c["ext"], target_dir, test)
                        os.path.exists(path) and os.remove(path)
                        t["state"], t["file"] = ("ok", dst) if dst else ("cancelled", None)
                        daily[0] += 1
                        return True
                    os.path.exists(path) and os.remove(path)
                    s["cur"] = None
            if s.get("cur") and ("Completed" in stt or (stt == "unknown" and time.time() - c["since"] > 90)
                                 or time.time() - c["since"] > SLSK_WAIT):
                t["verdicts"].append({"src": "soulseek", "id": fbase(c["file"])[:100], "verdict": "fetch-failed", "why": stt})
                log(f"{artist} / {t['title']}: soulseek download ended {stt}")
                s["cur"] = None
            if s.get("cur"):
                return False  # still downloading; look again next pass
        if len(s["tried"]) >= 3 or not SKEY:
            return finish_weak(st, t, target_dir, test, daily)
        try:
            cands = slsk_candidates(artist, album, t, {tuple(x) for x in s["tried"]})
        except Exception as e:
            log(f"{artist} / {t['title']}: soulseek search failed: {e}")
            cands = []
        if not cands:
            t["verdicts"].append({"src": "soulseek", "verdict": "no-candidate"})
            return finish_weak(st, t, target_dir, test, daily)
        c = cands[0]
        c["since"] = time.time()
        s["tried"].append([c["user"], c["file"]])
        try:
            slsk_enqueue(c)
            s["cur"] = c
            log(f"{artist} / {t['title']}: soulseek queued {c['ext']} {c['br']} kbps (free slot {c['free']}, queue {c['queue']})")
        except Exception as e:
            log(f"{artist} / {t['title']}: soulseek enqueue failed: {e}")
        return False
    return t["state"] in ("ok", "failed", "cancelled")


def finish_weak(st, t, target_dir, test, daily):
    w = t.get("weak")
    if w and os.path.exists(w["path"]):
        t.update({"source": "youtube", "srcid": w["id"]})
        dst = place(st, t, w["path"], ".m4a", target_dir, test)
        t["state"], t["file"], t["accepted"] = ("ok", dst, "weak: duration+title+artist ok, AcoustID has no data") if dst else ("cancelled", None, None)
        log(f"{artist_of(st)} / {t['title']}: accepted weak YouTube {w['id']} (AcoustID no data, Soulseek no pass)")
        daily[0] += 1 if dst else 0
    else:
        t["state"] = "failed"
        log(f"{artist_of(st)} / {t['title']}: no source passed the check")
    return True


def artist_of(st):
    return st["artist"]


def ensure_state(all_st, p):
    st = all_st.get(p["albumMbid"])
    if st and st.get("closed") and p["state"] == "visible":
        st = None  # the same album suggested again later: its old files are gone, start clean
    if not st:
        rel, tracks = tracklist(p["albumMbid"])
        st = {"artist": p["artist"], "artistMbid": p["artistMbid"], "album": p["album"], "albumMbid": p["albumMbid"],
              "release": rel, "tracks": tracks, "started": time.time(), "ratings": {}}
        if p.get("preview") and p["state"] == "visible":
            st["preview_only"] = True
        all_st[p["albumMbid"]] = st
        log(f"{p['artist']} / {p['album']}: {len(tracks)} tracks from release {rel}")
    dropped = p.get("dropped_tracks") or []
    for t in st["tracks"]:
        if any(title_ok(d, t["title"]) for d in dropped):
            if t["state"] != "cancelled":  # a disliked song: file gone (watcher), never fetched again
                t["state"], t["file"] = "cancelled", None
    if st.get("preview_only"):
        if p["state"] == "requested":  # liked: the whole album now (the preview songs stay, the rest is fetched)
            st["preview_only"] = False
            for t in st["tracks"]:
                if t["state"] == "skipped":
                    t["state"] = "pending"
        else:
            select_preview(st, p)
    return st


def select_preview(st, p):
    """Only PREVIEW songs of the album are fetched while it is a suggestion: Deezer's top tracks of it, in order
    (a disliked one is replaced by the next), else the first tracks."""
    n = dv.PREVIEW
    live = [t for t in st["tracks"] if t["state"] not in ("cancelled", "failed")]  # a song no source could supply is replaced by the next one
    order = []
    for title in p.get("pool") or []:
        m = next((t for t in live if title_ok(title, t["title"]) and t not in order), None)
        if m:
            order.append(m)
    for t in live:
        if t not in order:
            order.append(t)
    want = order[:n]
    for t in live:
        if t in want:
            if t["state"] == "skipped":
                t["state"] = "pending"
        elif t["state"] == "pending":
            t["state"] = "skipped"


PAR = int(E("STANDIN_PAR", "3"))  # songs of one album fetched at the same time (small, Park stays quiet)
_LOCK = threading.Lock()


def run_album(all_st, st, target_dir, test, daily, save, cap=None):
    cap = DAILY if cap is None else cap
    final = ("ok", "failed", "cancelled", "skipped")

    def locked_save():
        with _LOCK:
            save()

    def one(t):
        if left() < 60 or daily[0] >= cap:
            return False
        before = (t["state"], json.dumps((t.get("slsk") or {}).get("cur"), sort_keys=True))
        try:
            do_track(st, t, target_dir, test, daily)
        except Exception as e:
            log(f"{st['artist']} / {t['title']}: failed this pass: {e}")
        locked_save()
        return (t["state"], json.dumps((t.get("slsk") or {}).get("cur"), sort_keys=True)) != before

    while left() > 60 and daily[0] < cap:
        open_ = [t for t in st["tracks"] if t["state"] not in final]
        if not open_ or (not test and not album_dir_ok(st["artistMbid"])[0]):
            break
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, PAR)) as ex:
            progressed = any(ex.map(one, open_))
        if not progressed:
            time.sleep(10)  # only Soulseek downloads in flight


# ---------- ratings carry-over ----------
def collect_ratings(st, p):
    """Remember each listener's rating on the stand-ins (they vanish with the folder)."""
    k = p.get("ratingKey")
    if not k:
        return
    try:
        parent = dv.plex(f"/library/metadata/{k}")["MediaContainer"]["Metadata"][0]["parentRatingKey"]
    except Exception:
        return
    for ui, tok in enumerate(dv.USERS):
        try:
            kids = dv.plex(f"/library/metadata/{parent}/children", tok)["MediaContainer"].get("Metadata", [])
        except Exception:
            continue
        for c in kids:
            if c.get("userRating") is not None and not c.get("title", "").startswith(("Like to get", "Downloading")):
                st["ratings"].setdefault(c["title"], {})[str(ui)] = c["userRating"]


def carry_ratings(st):
    """After import: the same listener's rating goes onto the real track (matched by title in the real album)."""
    if not st.get("ratings") or st.get("carried"):
        return
    try:
        albums = dv.plex(f"/library/sections/{dv.MUSIC}/all", type=9, title=st["album"])["MediaContainer"].get("Metadata", [])
    except Exception:
        return
    real = next((a for a in albums if not a["title"].startswith("Request - ") and artist_ok(st["artist"], [a.get("parentTitle")])), None)
    if not real:
        if time.time() - st.get("done_at", time.time()) > 86400:
            st["carried"] = "real album not found in Plex within a day"
        return
    kids = dv.plex(f"/library/metadata/{real['ratingKey']}/children")["MediaContainer"].get("Metadata", [])
    n = 0
    for title, per in st["ratings"].items():
        tr = next((c for c in kids if title_ok(title, c["title"])), None)
        if not tr:
            continue
        for ui, r in per.items():
            tok = dv.USERS[int(ui)] if int(ui) < len(dv.USERS) else None
            if tok:
                dv.plex("/:/rate", tok, "PUT", key=tr["ratingKey"], identifier="com.plexapp.plugins.library", rating=r)
                n += 1
    st["carried"] = f"{n} ratings onto {real['ratingKey']}"
    log(f"{st['artist']} / {st['album']}: carried {n} stand-in ratings onto the imported album")


# ---------- passes ----------
def pass_apply():
    all_st = dv.jload("standin.json", {})
    daily_map = all_st.setdefault("_daily", {})
    day = datetime.date.today().isoformat()
    daily = [daily_map.get(day, 0)]

    def save():
        daily_map.clear(); daily_map[day] = daily[0]
        dv.jsave("standin.json", all_st)
    ph = placeholders()
    # cleanup: stand-ins never outlive their request (import, stale, dislike); ratings carried after import
    for mbid, p in ph.items():
        st = all_st.get(p["albumMbid"])
        if p["state"] in ("done", "stale", "dropped"):
            if os.path.isdir(p["dir"]):
                shutil.rmtree(p["dir"], ignore_errors=True)
                par = os.path.dirname(p["dir"])
                if os.path.isdir(par) and not os.listdir(par):
                    os.rmdir(par)
                dv.scan()
                log(f"{p['artist']}: leftover folder removed ({p['state']})")
            shutil.rmtree(os.path.join(dv.STATE, "standin-work", p["albumMbid"]), ignore_errors=True)
            if st and not st.get("closed"):
                st["closed"], st["done_at"] = p["state"], time.time()
            if st and p["state"] == "done":
                try:
                    carry_ratings(st)
                except Exception as e:
                    log(f"{p['artist']}: rating carry-over failed this pass: {e}")
    save()
    req = sorted((p for p in ph.values() if p["state"] == "requested"), key=lambda p: p.get("requested", 0))
    DL[0] = T0 + max(120, BUDGET - 240)  # requested albums first, but they leave the preview songs a share of the pass
    for p in req:
        st = ensure_state(all_st, p)
        save()
        try:
            collect_ratings(st, p)
        except Exception as e:
            log(f"{p['artist']}: rating read failed: {e}")
        before = sum(1 for t in st["tracks"] if t["state"] == "ok")
        run_album(all_st, st, p["dir"], False, daily, save)
        after = sum(1 for t in st["tracks"] if t["state"] == "ok")
        if after > before:
            dv.scan(os.path.relpath(p["dir"], dv.ROOT_HOST))
            log(f"{p['artist']} / {p['album']}: {after}/{len(st['tracks'])} stand-ins live")
        if any(t["state"] not in ("ok", "failed", "cancelled", "skipped") for t in st["tracks"]):
            break  # one album at a time
        if left() < 60:
            break
    save()
    # preview songs of the visible suggestions (a few top songs per suggested artist, never whole albums)
    DL[0] = None
    work_left = False
    pv_map = all_st.setdefault("_daily_pv", {})
    pv_day = pv_map.get(day, 0)
    pv = [0]  # preview songs placed in this pass
    pv_cap = min(PV_PASS, max(0, PV_DAILY - pv_day))
    for p in [q for q in ph.values() if q["state"] == "visible" and q.get("preview")]:
        if left() < 90 or pv[0] >= pv_cap:
            work_left = True
            break
        try:
            st = ensure_state(all_st, p)
            save()
            before = sum(1 for t in st["tracks"] if t["state"] == "ok")
            run_album(all_st, st, p["dir"], False, pv, save, cap=pv_cap)
            pv_map.clear(); pv_map[day] = pv_day + pv[0]
            after = sum(1 for t in st["tracks"] if t["state"] == "ok")
            if after > before:
                dv.scan(os.path.relpath(p["dir"], dv.ROOT_HOST))
                log(f"{p['artist']} / {p['album']}: {after} preview songs live")
            if any(t["state"] not in ("ok", "failed", "cancelled", "skipped") for t in st["tracks"]):
                work_left = True
        except Exception as e:
            log(f"{p['artist']}: preview pass failed: {e}")
            work_left = True
    save()
    slsk_tidy()
    idle = not req and not work_left and all(v.get("closed") or v.get("preview_only") for k, v in all_st.items() if not k.startswith("_daily")) \
        and all(v.get("closed") != "done" or not v.get("ratings") or v.get("carried") for k, v in all_st.items() if not k.startswith("_daily"))
    marker = os.path.join(dv.STATE, "standin.idle")
    if idle:
        open(marker, "w").close()
    elif os.path.exists(marker):
        os.remove(marker)


def pass_test(artist_mbid):
    p = placeholders().get(artist_mbid)
    if not p:
        raise SystemExit("no such placeholder")
    all_st = dv.jload("standin-test.json", {})
    st = ensure_state(all_st, p)
    target = os.path.join(dv.STATE, "standin-test", dv.safe(p["artist"]), dv.safe("Request - " + p["album"]))
    os.makedirs(target, exist_ok=True)
    src_cover = os.path.join(p["dir"], "cover.jpg")
    if os.path.isfile(src_cover):
        shutil.copyfile(src_cover, os.path.join(target, "cover.jpg"))
    daily = [0]
    run_album(all_st, st, target, True, daily, lambda: dv.jsave("standin-test.json", all_st))
    dv.jsave("standin-test.json", all_st)
    slsk_tidy()
    for t in st["tracks"]:
        last = t["verdicts"][-1] if t["verdicts"] else {}
        print(f"{t['pos']:2d} {t['state']:8s} {t.get('source', '-'):9s} {t['title'][:40]:40s} "
              f"{last.get('verdict', '-')} len {last.get('len')}/{last.get('want')} acoustid {last.get('acoustid')}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "standin"
    if mode == "standin":
        if not APPLY:
            raise SystemExit("standin needs --apply (test mode: test ARTIST_MBID)")
        pass_apply()
    elif mode == "test":
        pass_test(sys.argv[2])
    elif mode == "ytdlp":
        print("installed", ytdlp_version())
        print("upgraded" if ytdlp_update(force="--force" in sys.argv) else "not upgraded", ytdlp_version())
    elif mode == "tracklist":
        print(json.dumps(tracklist(sys.argv[2]), indent=1))
