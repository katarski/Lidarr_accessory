# Unit tests for the related-artist previews (discover.py + standin.py), fake Plex/Lidarr, no network.
# Dan 2026-12-19 19:1x: a disliked SONG must not cost the artist; only an artist-level dislike blocklists.
import os, sys, json, datetime, tempfile, time
base = tempfile.mkdtemp()
st = os.path.join(base, "state"); os.makedirs(st)
os.environ.update(STATE=st, PLEX_USERS="eric,admin", PLEX_ADMIN="admin", PH_SECTION="10", MUSIC_SECTION="10",
                  CAP_DAILY="3", CAP_VISIBLE="0", PH_ROOT_HOST=base + "/discover", PH_ROOT_PLEX="/P/discover", PREVIEW="5")
sys.argv = ["discover.py", "watch", "--apply"]
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, ".."))
import discover as dv
import standin as sd
day = datetime.date.today().isoformat()
fails = []
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)

W = {"ratings": {}, "kids": {}, "similar": {}, "recent": [], "liked": [], "views": []}
def fplex(p, token=None, method="GET", **q):
    if p.startswith("/library/metadata/") and not p.endswith("children"):
        rk = p.split("/")[3]
        return {"MediaContainer": {"Metadata": [{"ratingKey": rk, "title": "T" + rk, "Similar": [{"tag": n} for n in W["similar"].get(rk, [])],
                                                  "parentRatingKey": "a" + rk, "grandparentRatingKey": "g" + rk}]}}
    if p == "/library/sections/10/all" and q.get("type") == 10:
        return {"MediaContainer": {"Metadata": W["liked"] if token == "eric" else []}}
    if p == "/library/sections/10/all" and q.get("type") == 8:
        return {"MediaContainer": {"Metadata": (W["recent"] if token == "eric" else []) if q.get("sort") == "lastViewedAt:desc" else W["views"]}}
    if p.endswith("/refresh"):
        return {}
    raise AssertionError(f"unexpected plex {method} {p} {q}")
dv.plex = fplex
dv.lidarr = lambda path, method="GET", data=None: []
dv.rating = lambda keys, tok: W["ratings"].get((keys[0], tok))
dv.time.sleep = lambda s: None
dv.sync_playlist = lambda: None
dv.album_imported = lambda p: False
dv.ensure_monitored = lambda p, search=False: None
REQ = []
dv.request_album = lambda p: REQ.append(p["artist"]) or "added"
dv.in_library_check = lambda: (lambda p: None)

def mk(artist, rk, state="visible", **kw):
    d = os.path.join(base, "discover", artist, f"Request - B{rk}")
    os.makedirs(d, exist_ok=True)
    files = {}
    for i, t in enumerate(["Hit", "Deep", "Third"], 1):
        f = os.path.join(d, f"0{i} - {t}{rk}.m4a"); open(f, "w").close(); files[t + rk] = f
    p = dict({"artist": artist, "state": state, "artistMbid": "mb" + rk, "albumMbid": "alb" + rk, "album": "B" + rk, "dir": d, "file": None,
              "preview": True, "pool": ["Hit" + rk, "Deep" + rk, "Third" + rk], "dropped_tracks": [], "created": time.time(), "seeds": ["Seed"]}, **kw)
    W["kids"][rk] = [{"ratingKey": rk + str(i), "title": t, "parentIndex": 1, "index": i, "userRating": None,
                      "Media": [{"Part": [{"file": dv.ROOT_PLEX + f"/{artist}/Request - B{rk}/" + os.path.basename(f)}]}],
                      "parentRatingKey": "a" + rk, "grandparentRatingKey": "g" + rk} for i, (t, f) in enumerate(files.items(), 1)]
    return p
def fpv(p, tok=None):
    ks = W["kids"][p["albumMbid"][3:]]
    out = []
    for k in ks:
        k = dict(k); k["userRating"] = W["ratings"].get((k["ratingKey"], tok if tok else "admin"))
        out.append(k)
    return {"ratingKey": "a" + p["albumMbid"][3:]}, out
dv.preview_tracks = fpv
def run(ph, daily=None, block=None):
    for n, v in (("placeholders.json", ph), ("daily.json", daily or {}), ("blocklist.json", block or [])):
        json.dump(v, open(os.path.join(st, n), "w"))
    for n in ("log.txt", "skipped-albums.json", "snooze.json"):
        open(os.path.join(st, n), "w").write("{}" if n.endswith("json") else "")
    dv.watch()
    L = lambda n: json.load(open(os.path.join(st, n)))
    return L("placeholders.json"), L("daily.json"), L("blocklist.json"), open(os.path.join(st, "log.txt")).read(), L("skipped-albums.json"), L("snooze.json")

# ---- dislikes ----
W["ratings"] = {("11", "eric"): 2}   # track 1 of artist rk 1 rated 1 star by Eric
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")})
check("song dislike: only that file removed, artist + other songs stay", ph["A"]["state"] == "visible" and b == []
      and sorted(os.listdir(ph["A"]["dir"])) == ["02 - Deep1.m4a", "03 - Third1.m4a"] and ph["A"]["dropped_tracks"] == ["Hit1"])
check("song dislike logged, no blocklist, no skip", "only 'Hit1' dropped" in lg and "actions: song disliked 1" in lg and sk == {})
W["ratings"] = {("a1", "eric"): 1}   # the ALBUM rated 0.5 star
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")})
check("album dislike: suggestion dropped, album skipped, NOT blocklisted", ph["A"]["state"] == "dropped" and b == [] and sk == {"Artist One": ["alb1"]} and not os.path.exists(ph["A"]["dir"]))
W["ratings"] = {("g1", "eric"): 2}   # the ARTIST item rated 1 star
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")})
check("artist dislike: blocklisted + dropped", ph["A"]["state"] == "dropped" and b == ["Artist One"] and "actions: artist disliked 1" in lg)
W["ratings"] = {("g1", "admin"): 1}
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")})
check("artist dislike by the admin account counts too", b == ["Artist One"])
W["ratings"] = {("11", "eric"): 3}   # 1.5 stars: neither like nor dislike
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")})
check("1.5 stars (3) does nothing", ph["A"]["state"] == "visible" and len(os.listdir(ph["A"]["dir"])) == 3)
# ---- likes at every level, 4 stars = 8 ----
for key, name in (("11", "song"), ("a1", "album"), ("g1", "artist")):
    for val in (8, 10):
        REQ.clear(); W["ratings"] = {(key, "eric"): val}
        ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")}, {day: 0})
        check(f"like at {name} level ({val}) requests", ph["A"]["state"] == "requested" and REQ == ["Artist One"] and d[day] == 1 and ph["A"]["retitled"] is True)
REQ.clear(); W["ratings"] = {("11", "eric"): 10, ("12", "admin"): 2, ("g1", "eric"): 2}
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")}, {day: 0})
check("a like wins over dislikes in the same tick", ph["A"]["state"] == "requested" and b == [])
REQ.clear(); W["ratings"] = {("11", "eric"): 10}
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1")}, {day: 3})
check("daily cap still holds", ph["A"]["state"] == "visible" and REQ == [] and "daily cap 3 reached" in lg)
# ---- after the request ----
W["kids"].clear(); fx = fplex
def fplex2(p, token=None, method="GET", **q):
    if p == "/library/metadata/11":
        return {"MediaContainer": {"Metadata": [{"ratingKey": "11", "title": "Hit1", "parentRatingKey": "a1", "grandparentRatingKey": "g1"}]}}
    return fx(p, token, method, **q)
dv.plex = fplex2
def reqd(rk="1"):
    return mk("Artist One", rk, state="requested", ratingKey=rk + "1", requested=time.time(), retitled=True, monitored_ok=True)
W["ratings"] = {("g1", "eric"): 2}
ph, d, b, lg, sk, sn = run({"A": reqd()})
check("requested: artist dislike blocklists", ph["A"]["state"] == "dropped" and b == ["Artist One"])
W["ratings"] = {("a1", "eric"): 2}
ph, d, b, lg, sk, sn = run({"A": reqd()})
check("requested: album dislike drops the suggestion only", ph["A"]["state"] == "dropped" and b == [] and sk == {"Artist One": ["alb1"]})
W["ratings"] = {("11", "eric"): 1}
ph, d, b, lg, sk, sn = run({"A": reqd()})
check("requested: a stand-in song rated low is NOT an artist/album dislike", ph["A"]["state"] == "requested" and b == [])
dv.plex = fx
# ---- aging ----
W["ratings"] = {}
ph, d, b, lg, sk, sn = run({"A": mk("Artist One", "1", created=time.time() - 11 * 86400)})
check("untouched for 10 days: dropped, snoozed 30 days, no blocklist", ph["A"]["state"] == "dropped" and b == [] and sn.get("Artist One", 0) > time.time() + 29 * 86400)
# ---- legacy spoken placeholder: a track dislike is an album drop, not a blocklist ----
lp = dict(mk("Old Artist", "2"), preview=False, file="01 - Like to get B2.mp3", pool=[])
open(os.path.join(lp["dir"], lp["file"]), "w").close()
dv.find_item = lambda p: {"ratingKey": "21", "parentRatingKey": "a2", "grandparentRatingKey": "g2"}
W["ratings"] = {("21", "eric"): 2}
ph, d, b, lg, sk, sn = run({"L": lp})
check("legacy track dislike: that suggestion only, no blocklist", ph["L"]["state"] == "dropped" and b == [] and sk == {"Old Artist": ["alb2"]})
del dv.find_item  # restored below
import importlib
# ---- index / seeds / suggest ----
dv.find_item = lambda p: None
W["liked"] = [{"grandparentRatingKey": "1", "grandparentTitle": "Seed One"}, {"grandparentRatingKey": "1", "grandparentTitle": "Seed One"}]
W["recent"] = [{"ratingKey": "2", "title": "Seed Two", "lastViewedAt": time.time() - 3600}, {"ratingKey": "9", "title": "Old", "lastViewedAt": time.time() - 90 * 86400}]
sd_ = dv.seeds()
check("seeds: likes + recent plays, 90-day-old play ignored, strongest first", list(sd_) == ["2", "1"] and sd_["1"][1] == 2 and 0 < sd_["2"][1] <= 3)
W["similar"] = {"1": ["Alpha", "Beta", "In Library"], "2": ["Gamma", "Alpha", "Blocked", "Snoozed"]}
dv.deezer_related = lambda n: ["Delta", "alpha"] if n == "Seed One" else []
dv.library_names = lambda: ({"inlibrary"}, set())
json.dump(["Blocked"], open(os.path.join(st, "blocklist.json"), "w"))
json.dump({"Snoozed": time.time() + 86400}, open(os.path.join(st, "snooze.json"), "w"))
json.dump({"x": {"artist": "Beta", "state": "visible"}, "y": {"artist": "Gone", "state": "dropped"}}, open(os.path.join(st, "placeholders.json"), "w"))
os.remove(os.path.join(st, "related-index.json")) if os.path.exists(os.path.join(st, "related-index.json")) else None
sug = dv.suggest(10, quiet=True)
names = [x["artist"] for x in sug]
check("suggest: library, blocklist, snoozed and currently shown artists excluded", names == ["Alpha", "Delta", "Gamma"] or set(names) == {"Alpha", "Delta", "Gamma"})
check("suggest: Alpha liked by both seeds ranks first; deezer dup folded", names[0] == "Alpha" and names.count("Alpha") == 1 and sorted(sug[0]["seeds"]) == ["Seed One", "Seed Two"])
idx = json.load(open(os.path.join(st, "related-index.json")))
check("index written with Plex + Deezer names", idx["1"]["names"] == ["Alpha", "Beta", "In Library", "Delta"])
n0 = {"c": 0}
dv.deezer_related = lambda n: n0.__setitem__("c", n0["c"] + 1) or []
dv.related_of("1", "Seed One", idx)
check("index is reused within INDEX_DAYS (no refetch)", n0["c"] == 0)
idx["1"]["ts"] -= 8 * 86400
dv.related_of("1", "Seed One", idx)
check("stale index entry is refreshed", n0["c"] == 1)

# ---- standin preview selection ----
sd.dv.PREVIEW = 3
tr = [{"pos": i, "title": t, "ms": 200000, "state": "pending", "verdicts": []} for i, t in enumerate(["Intro", "Hit", "Filler", "Deep", "Outro", "Third"], 1)]
sd.tracklist = lambda mbid: ("rel", [dict(t) for t in tr])
all_st = {}
p = {"artist": "A", "artistMbid": "m", "album": "B", "albumMbid": "alb", "state": "visible", "preview": True, "pool": ["Hit", "Deep", "Third"], "dropped_tracks": []}
s1 = sd.ensure_state(all_st, p)
check("preview: only the Deezer top songs are pending, rest skipped", [t["title"] for t in s1["tracks"] if t["state"] == "pending"] == ["Hit", "Deep", "Third"]
      and sum(1 for t in s1["tracks"] if t["state"] == "skipped") == 3)
p["dropped_tracks"] = ["Deep"]
s1 = sd.ensure_state(all_st, p)
check("disliked song is replaced by the next track, never refetched", sorted(t["title"] for t in s1["tracks"] if t["state"] == "pending") == ["Hit", "Intro", "Third"]
      and next(t for t in s1["tracks"] if t["title"] == "Deep")["state"] == "cancelled")
for t in s1["tracks"]:
    if t["state"] == "pending":
        t["state"] = "ok"
p["state"] = "requested"
s1 = sd.ensure_state(all_st, p)
check("like: the rest of the album becomes pending, preview songs kept, disliked song stays cancelled",
      sorted(t["title"] for t in s1["tracks"] if t["state"] == "pending") == ["Filler", "Outro"] and not s1["preview_only"]
      and next(t for t in s1["tracks"] if t["title"] == "Deep")["state"] == "cancelled")
p2 = dict(p, state="visible"); s1["closed"] = "dropped"
s2 = sd.ensure_state(all_st, p2)
check("same album suggested again after it was closed: clean state", s2 is not s1 and sum(1 for t in s2["tracks"] if t["state"] == "pending") == 3)

# ---- yt-dlp trigger update ----
import subprocess as _sp
ydir = tempfile.mkdtemp(); sd.YTDLP_DIR = ydir
V = {"cur": "2026.11.01", "latest": "2026.12.18", "pip": 0, "api": 0, "fetch": 0}
class R:  # fake CompletedProcess
    def __init__(s, out="", rc=0, err=""): s.stdout, s.returncode, s.stderr = out, rc, err
def fake_run(cmd, **kw):
    if cmd[:2] == ["yt-dlp", "--version"]:
        return R(V["cur"])
    if cmd[0] == "pip":
        V["pip"] += 1
        os.makedirs(cmd[cmd.index("--target") + 1]); V["cur"] = V["latest"]
        return R()
    raise AssertionError(cmd)
sd.subprocess.run = fake_run
def fake_http(m, url, *a, **k):
    V["api"] += 1
    return {"tag_name": V["latest"]}
sd.dv.http = fake_http
sd._UPD.update(checked=False, upgraded=False)
check("yt-dlp: older than GitHub's latest -> upgraded once at the start of a run", sd.ytdlp_update() is True and V["pip"] == 1 and V["cur"] == "2026.12.18")
check("yt-dlp: upgrade logged with both versions", "2026.11.01 -> 2026.12.18" in open(os.path.join(ydir, "updates.log")).read() and os.path.isdir(os.path.join(ydir, "lib")))
check("yt-dlp: second call in the same run does nothing (no extra API call)", sd.ytdlp_update() is False and V["api"] == 1 and V["pip"] == 1)
sd._UPD.update(checked=False, upgraded=False); V["cur"] = "2026.12.18"
check("yt-dlp: current version -> no pip, no change", sd.ytdlp_update() is False and V["pip"] == 1)
os.makedirs(os.path.join(ydir, "lib"), exist_ok=True); open(os.path.join(ydir, "lib", "marker"), "w").close()
sd._UPD.update(checked=False, upgraded=False); V["latest"] = "2026.12.20"
check("yt-dlp: newer release -> previous lib kept for rollback", sd.ytdlp_update() is True and os.path.exists(os.path.join(ydir, "prev", "marker")))
# extractor error -> forced upgrade + one retry
sd._UPD.update(checked=True, upgraded=False); calls = []
def bad_then_good(vid, out):
    calls.append(vid)
    if len(calls) == 1:
        raise RuntimeError("ERROR: Unable to extract nsig function")
    return ("p", "c", "t")
sd._yt_fetch = bad_then_good; V["latest"] = "2026.12.21"
check("yt-dlp: extractor error -> upgrade + exactly one retry", sd.yt_fetch("x", "o") == ("p", "c", "t") and len(calls) == 2)
sd._UPD.update(checked=True, upgraded=True); calls.clear()
def always_bad(vid, out):
    calls.append(vid); raise RuntimeError("ERROR: Unable to extract nsig function")
sd._yt_fetch = always_bad
try:
    sd.yt_fetch("x", "o"); ok = False
except RuntimeError:
    ok = len(calls) == 1
check("yt-dlp: already upgraded this run -> no second retry loop", ok)

# ---- parallel songs ----
sd.PAR = 3; sd.BUDGET = 1000; sd.T0 = time.time(); sd.DL[0] = None
pst = {"artist": "A", "artistMbid": "m", "albumMbid": "alb", "tracks": [{"title": f"s{i}", "state": "pending"} for i in range(5)]}
def slow(st_, t, target, test, daily):
    __import__("threading").Event().wait(0.4); t["state"] = "ok"; daily[0] += 1; return True
sd.do_track = slow; sd.album_dir_ok = lambda m: (True, None)
t0 = time.time(); sd.run_album({}, pst, "x", True, [0], lambda: None)
el = time.time() - t0
check(f"5 songs with 3 at a time take ~2 rounds ({el:.1f}s, serial would be 2.0s)", all(t["state"] == "ok" for t in pst["tracks"]) and el < 1.4)

print("ALL PASS" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)
