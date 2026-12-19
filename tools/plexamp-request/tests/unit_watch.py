# Unit test for verifier findings F2-F5 (discover.py watch) with a fake Plex/Lidarr at the plex()/lidarr() level.
import os, sys, json, datetime, tempfile
base = tempfile.mkdtemp()  # run: python3 unit_watch.py (no network; fake Plex/Lidarr)
st = os.path.join(base, "state"); os.makedirs(st)
os.environ.update(STATE=st, PLEX_USERS="eric,admin", PLEX_ADMIN="admin", PH_SECTION="10", MUSIC_SECTION="10",
                  CAP_DAILY="3", CAP_VISIBLE="0", PH_ROOT_HOST=base + "/discover", PH_ROOT_PLEX="/P/discover")
sys.argv = ["discover.py", "watch", "--apply"]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import discover as dv
day = datetime.date.today().isoformat()
fails = []
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)

# ---- fake world ----
W = {"lidarr_down": False, "plex_down_suggest": False, "titles": {}, "retitle_fail": 0, "calls": [], "ratings": {}}
LIDARR = [{"id": 1, "artistName": "Lidarr Artist", "foreignArtistId": "mbA"}, {"id": 2, "artistName": "Liked Artist", "foreignArtistId": "mbE"}]
PLEX_ARTISTS = [{"title": "Plex Artist", "ratingKey": "900"}, {"title": "Placeholder Only", "ratingKey": "901"},
                {"title": "Lidarr Artist", "ratingKey": "902"}, {"title": "Nobody", "ratingKey": "903"}]
CHILDREN = {"900": [{"title": "Request - X"}, {"title": "Real Album"}], "901": [{"title": "Request - Y"}],
            "902": [{"title": "Request - Z"}], "903": [{"title": "Request - N"}]}
def fplex(p, token=None, method="GET", **q):
    W["calls"].append((method, p, dict(q)))
    if p == "/library/sections/10/all" and q.get("type") == 8:
        if W["plex_down_suggest"]:
            raise OSError("plex down")
        return {"MediaContainer": {"Metadata": PLEX_ARTISTS}}
    if p.startswith("/library/metadata/") and p.endswith("/children"):
        return {"MediaContainer": {"Metadata": CHILDREN.get(p.split("/")[3], [])}}
    if p.startswith("/library/metadata/"):
        rk = p.split("/")[3]
        return {"MediaContainer": {"Metadata": [{"title": W["titles"].get(rk, "?"), "parentRatingKey": "p" + rk}]}}
    if method == "PUT" and p == "/library/sections/10/all":
        if W["retitle_fail"]:
            W["retitle_fail"] -= 1
            raise OSError("plex retitle 500")
        W["titles"][str(q["id"])] = q["title.value"]
        return {}
    if p.endswith("/refresh"):
        return {}
    raise AssertionError(f"unexpected plex {method} {p} {q}")
def flidarr(path, method="GET", data=None):
    if W["lidarr_down"]:
        raise OSError("lidarr down")
    if path == "/artist":
        return LIDARR
    raise AssertionError(f"unexpected lidarr {method} {path}")
dv.plex, dv.lidarr = fplex, flidarr
dv.find_item = lambda p: {"ratingKey": p["rk"], "parentRatingKey": "p" + p["rk"], "grandparentRatingKey": "g" + p["rk"]}
dv.rating = lambda keys, tok: W["ratings"].get(str(keys[0]))
REQ = []
dv.request_album = lambda p: REQ.append(p["artist"]) or "added"
dv.album_imported = lambda p: False
dv.ensure_monitored = lambda p, search=False: None
dv.time.sleep = lambda s: None
SYNC = []
dv.sync_playlist = lambda: SYNC.append(1)

def mk(artist, rk, mbid, state="visible", **kw):
    d = os.path.join(base, "discover", artist, f"Request - B{rk}")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "01 - Like to get B.mp3"), "w").close()
    return dict({"artist": artist, "state": state, "rk": rk, "artistMbid": mbid, "albumMbid": "alb" + rk, "album": "B" + rk,
                 "dir": d, "file": "01 - Like to get B.mp3"}, **kw)
def run(ph, daily=None, block=None):
    json.dump(ph, open(os.path.join(st, "placeholders.json"), "w"))
    json.dump(daily or {}, open(os.path.join(st, "daily.json"), "w"))
    json.dump(block or [], open(os.path.join(st, "blocklist.json"), "w"))
    open(os.path.join(st, "log.txt"), "w").close()
    dv.watch()
    return (json.load(open(os.path.join(st, "placeholders.json"))), json.load(open(os.path.join(st, "daily.json"))),
            json.load(open(os.path.join(st, "blocklist.json"))), open(os.path.join(st, "log.txt")).read())

# ---- F2 ----
W["ratings"] = {"5": 10}  # E liked
ph, d, b, lg = run({"A": mk("Lidarr Artist", "1", "mbA"), "B": mk("Plex Artist", "2", "mbB"), "C": mk("Placeholder Only", "3", "mbC"),
                    "D": mk("Nobody", "4", "mbD"), "E": mk("Liked Artist", "5", "mbE")}, {day: 0})
check("F2 Lidarr artist dropped", ph["A"]["state"] == "dropped" and ph["A"]["dropped_why"] == "artist in Lidarr" and not os.path.exists(ph["A"]["dir"]))
check("F2 Plex real album dropped", ph["B"]["state"] == "dropped" and ph["B"]["dropped_why"].startswith("in Plex (Real Album)") and not os.path.exists(ph["B"]["dir"]))
check("F2 placeholder-only Plex artist kept", ph["C"]["state"] == "visible" and os.path.exists(ph["C"]["dir"]))
check("F2 unknown artist kept", ph["D"]["state"] == "visible")
check("F2 like wins over in-library (request, not drop)", ph["E"]["state"] == "requested" and REQ == ["Liked Artist"] and d[day] == 1)
check("F2 no blocklist, no extra request", b == [] and len(REQ) == 1)
check("F2 cleanup = remove() (scan logged)", lg.count("remove: Lidarr Artist (artist in Lidarr; placeholder no longer needed)") == 1 and "scan: partial scan" in lg)
check("F5 tick line", "tick: 3 shown (1 requested), 1/3 requests today, actions: " in lg and "requested 1" in lg and "in library 2" in lg)
print("LOG1:", lg)
# F2 outage: Lidarr down -> nothing dropped, one log line, sync still runs
W["lidarr_down"] = True; W["ratings"] = {}; SYNC.clear()
ph, d, b, lg = run({"A": mk("Lidarr Artist", "1", "mbA"), "D": mk("Nobody", "4", "mbD")})
check("F2 Lidarr down: nothing dropped", ph["A"]["state"] == "visible" and ph["D"]["state"] == "visible")
check("F2 Lidarr down: logged once + sync ran", lg.count("library check skipped this pass") == 1 and SYNC == [1] and "actions: failed 1" in lg)
W["lidarr_down"] = False
# dry run: would drop, changes nothing
sys.argv = ["discover.py", "watch"]
ph, d, b, lg = run({"A": mk("Lidarr Artist", "1", "mbA")})
check("F2 dry run: would drop, state kept", ph["A"]["state"] == "visible" and "would drop the placeholder (dry run)" in lg and lg.rstrip().endswith("(dry run)"))
sys.argv = ["discover.py", "watch", "--apply"]

# ---- F3 ----
dv.CAP_VISIBLE = 8; SYNC.clear(); W["plex_down_suggest"] = True
ph, d, b, lg = run({"D": mk("Nobody", "4", "mbD", state="requested", ratingKey="4", retitled=True)})
check("F3 suggest outage: logged, sync still ran, tick line", "suggestions failed this pass" in lg and SYNC == [1] and "tick: 1 shown (1 requested)" in lg)
W["plex_down_suggest"] = False; dv.CAP_VISIBLE = 0

# ---- F4 ----
W["calls"].clear(); W["titles"] = {"7": "Like to get B7", "8": "Downloading B8..."}
ph, d, b, lg = run({"R": mk("Nobody", "7", "mbR", state="requested", ratingKey="7"), "S": mk("Nobody2", "8", "mbS", state="requested", ratingKey="8")})
check("F4 stuck title retitled", W["titles"]["7"] == "Downloading B7..." and ph["R"]["retitled"] is True and "retitle retried" in lg)
check("F4 good title untouched, flag set", W["titles"]["8"] == "Downloading B8..." and ph["S"]["retitled"] is True and lg.count("retitle retried") == 1)
W["calls"].clear()
ph, d, b, lg = run(ph)
n7 = sum(1 for c in W["calls"] if c[1] == "/library/metadata/7")  # placeholder_disliked's own read stays (1)
check("F4 no further title reads/retitles once confirmed", n7 == 1 and not any(c[0] == "PUT" for c in W["calls"]))
# like whose retitle fails -> requested, retried next tick
W["ratings"] = {"9": 10}; W["retitle_fail"] = 2; W["titles"]["9"] = "Like to get B9"
ph, d, b, lg = run({"L": mk("Nobody3", "9", "mbL")}, {day: 0})
check("F4 like with failing retitle: requested + counted + logged", ph["L"]["state"] == "requested" and d[day] == 1 and "retitle failed, retried next pass" in lg and "retitle retry failed" in lg and "liked -> added" in lg and not ph["L"].get("retitled"))
W["ratings"] = {}
ph, d, b, lg = run(ph, d)
check("F4 next tick retries the retitle", W["titles"]["9"] == "Downloading B9..." and ph["L"]["retitled"] is True and d[day] == 1)

# ---- kept behaviour ----
W["ratings"] = {"4": 2}
ph, d, b, lg = run({"D": mk("Nobody", "4", "mbD")})
check("legacy spoken track dislike drops only that suggestion, NO blocklist (Dan 12-19 19:1x)", ph["D"]["state"] == "dropped" and b == [] and "actions: album disliked 1" in lg)
W["ratings"] = {"1": 10, "4": 10}
ph, d, b, lg = run({"T": mk("Nobody", "4", "mbD", test=True), "N": mk("Nobody2", "1", "mbN")}, {day: 3})
check("cap + --test kept", ph["T"]["state"] == "requested" and ph["N"]["state"] == "visible" and d[day] == 3 and "daily cap 3 reached" in lg)
print("ALL PASS" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)
