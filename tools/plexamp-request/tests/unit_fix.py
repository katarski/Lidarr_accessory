# Unit tests for the 2026-12-19 fixes (plexamp-fix): F1 preview songs not held by the day cap, F2 playlists + ratings for every
# user, F5 stable playlists. Fake Plex, no network.
import os, sys, json, tempfile, time, threading, datetime
base = tempfile.mkdtemp(); st = os.path.join(base, "state"); os.makedirs(st)
os.environ.update(STATE=st, PLEX_USERS="eric,admin,pepi1,pepi2", PLEX_ADMIN="admin", PH_SECTION="10", MUSIC_SECTION="10",
                  CAP_DAILY="3", PH_ROOT_HOST=base + "/d", PH_ROOT_PLEX="/P/d", PREVIEW="5", PL_SEEDS="2", PL_MAX="3")
sys.argv = ["discover.py", "watch", "--apply"]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import discover as dv, standin as sd
fails = []
def check(n, c):
    print(("PASS " if c else "FAIL ") + n)
    if not c: fails.append(n)

# ---- F1: preview songs ignore STANDIN_DAILY; only the per-pass / per-day safety limits hold ----
sd.PAR = 3; sd.BUDGET = 1000; sd.T0 = time.time(); sd.DL[0] = None
def quick(st_, t, target, test, daily):
    t["state"] = "ok"; daily[0] += 1; return True
sd.do_track = quick; sd.album_dir_ok = lambda m: (True, None)
mk = lambda n: {"artist": "A", "artistMbid": "m", "albumMbid": "alb", "tracks": [{"title": f"s{i}", "state": "pending"} for i in range(n)]}
a = mk(5); daily = [sd.DAILY]            # the REQUESTED-album day cap is used up ...
sd.run_album({}, a, "x", True, daily, lambda: None)
check("requested-album fill stops at the day cap", all(t["state"] == "pending" for t in a["tracks"]))
a = mk(5); pv = [0]                       # ... preview songs use their own counter and still run
sd.run_album({}, a, "x", True, pv, lambda: None, cap=sd.PV_PASS)
check("preview songs run although the day cap of album fills is used up", all(t["state"] == "ok" for t in a["tracks"]) and pv[0] == 5)
a = mk(8); pv = [0]
sd.run_album({}, a, "x", True, pv, lambda: None, cap=4)
check("per-pass safety limit stops a preview pass (cap 4 -> <= 4 + parallel overshoot)", 4 <= pv[0] <= 4 + sd.PAR - 1 and any(t["state"] == "pending" for t in a["tracks"]))
check("defaults: album cap 300/day, preview 60/pass 400/day", (sd.DAILY, sd.PV_PASS, sd.PV_DAILY) == (300, 60, 400))

# ---- short folder: a failed song is replaced by the next one ----
sp = {"pool": ["s0", "s1", "s2", "s3", "s4", "s5", "s6"]}
dv.PREVIEW = 5
stt = {"tracks": [{"title": f"s{i}", "state": "failed" if i == 1 else "ok" if i in (0, 2, 3, 4) else "pending"} for i in range(8)]}
sd.select_preview(stt, sp)
check("failed preview song -> next song (s5) becomes pending, 5 wanted", [t["state"] for t in stt["tracks"]][5] == "pending" and stt["tracks"][6]["state"] == "skipped")

# ---- F2/F5: playlists per user, stable ----
PL = {}      # (token, title) -> [keys]
CALLS = []
SEEDS = {"eric": {"s1": ["Seed1", 5], "s2": ["Seed2", 4]}, "admin": {"s3": ["Seed3", 5]}, "pepi1": {"s1": ["Seed1", 5]}, "pepi2": {}}
def fplex(p, token=None, method="GET", **q):
    CALLS.append((method, p, token))
    if p == "/playlists" and method == "GET":
        return {"MediaContainer": {"Metadata": [{"title": t, "ratingKey": f"{tok}:{t}", "smart": False} for (tok, t) in PL if tok == token]}}
    if p == "/playlists" and method == "POST":
        PL[(token, q["title"])] = q["uri"].split("metadata/")[1].split(","); return {}
    if p.startswith("/playlists/") and p.endswith("/items") and method == "GET":
        tok, title = p.split("/")[2].split(":", 1)[0], p.split("/")[2].split(":", 1)[1]
        return {"MediaContainer": {"Metadata": [{"ratingKey": k, "playlistItemID": f"i{k}"} for k in PL[(tok, title)]]}}
    if p.startswith("/playlists/") and "/items/" in p:
        return {}
    if p.startswith("/playlists/") and method == "PUT":
        key = p.split("/")[2]; tok, title = key.split(":", 1); PL[(tok, title)] += q["uri"].split("metadata/")[1].split(","); return {}
    if p.startswith("/playlists/") and method == "DELETE":
        tok, title = p.split("/")[2].split(":", 1); PL.pop((tok, title), None); return {}
    if p == "/library/sections/10/all":
        if q.get("type") == 8:
            return {"MediaContainer": {"Metadata": [{"ratingKey": k, "title": n, "lastViewedAt": time.time()} for k, (n, w) in SEEDS[token].items()]}}
        return {"MediaContainer": {"Metadata": []}}
    raise AssertionError(f"unexpected {method} {p}")
dv.plex = fplex
dv.MACHINE = "mach"
dv.log = lambda m: None
dv.preview_tracks = lambda p, tok=None: ({}, [{"ratingKey": k} for k in p["keys"]])
ph = {"m1": {"state": "visible", "preview": True, "keys": ["11", "12"], "seeds": ["Seed1"]},
      "m2": {"state": "visible", "preview": True, "keys": ["21"], "seeds": ["Seed2", "Seed3"]},
      "m3": {"state": "visible", "preview": True, "keys": ["31"], "seeds": ["Seed4"]}}
dv.jsave("placeholders.json", ph)
dv.sync_playlist()
users = ["eric", "admin", "pepi1", "pepi2"]
check("every user has the permanent Discover playlist", all((u, dv.PL_TITLE) in PL for u in users))
check("Discover holds every suggestion song for each user", all(sorted(PL[(u, dv.PL_TITLE)]) == ["11", "12", "21", "31"] for u in users))
fans = lambda u: sorted(t[len(dv.SEED_PL):] for (tok, t) in PL if tok == u and t.startswith(dv.SEED_PL))
check("Fans also like built from each user's OWN seeds", fans("eric") == ["Seed1", "Seed2"] and fans("admin") == ["Seed3"] and fans("pepi1") == ["Seed1"] and fans("pepi2") == [])
# F5: eric's seeds shift (Seed2 drops out of top 2 but is still a seed) -> playlists stay; Seed2 truly leaves -> retired
SEEDS["eric"] = {"s1": ["Seed1", 5], "s3": ["Seed3", 9], "s2": ["Seed2", 1]}
dv.sync_playlist()
check("F5: a seed pushed down the ranking keeps its playlist", fans("eric") == ["Seed1", "Seed2", "Seed3"])
before = dict(PL)
dv.sync_playlist()
check("F5: unchanged input -> playlists not recreated/changed", PL == before)
SEEDS["eric"] = {"s1": ["Seed1", 5], "s3": ["Seed3", 9]}
dv.sync_playlist()
check("F5: a seed that left the listener's likes/plays is retired", fans("eric") == ["Seed1", "Seed3"])
# all suggestions vanish: Discover and Fans playlists are NOT deleted
ph["m1"]["state"] = ph["m2"]["state"] = ph["m3"]["state"] = "dropped"; dv.jsave("placeholders.json", ph)
dv.sync_playlist()
check("F5: Discover stays when there are no suggestions", all((u, dv.PL_TITLE) in PL for u in users))
# one user failing does not stop the others
bad = dv.plex
def failing(p, token=None, *a, **k):
    if token == "admin": raise RuntimeError("boom")
    return bad(p, token, *a, **k)
dv.plex = failing
PL.clear(); ph["m1"]["state"] = "visible"; dv.jsave("placeholders.json", ph)
dv.sync_playlist(); dv.plex = bad
check("one user's failure does not stop the others", ("eric", dv.PL_TITLE) in PL and ("pepi2", dv.PL_TITLE) in PL and ("admin", dv.PL_TITLE) not in PL)
# F2: verdict reads every user's rating
dv.rating = lambda keys, tok: {"pepi2": 10}.get(tok) if keys[0] == "T" else None
dv.preview_tracks = lambda p, tok=None: ({}, [])
v = dv.verdict({"preview": True}, {"grandparentRatingKey": "T", "parentRatingKey": "X", "ratingKey": "Y"})
check("F2: a like from the 4th user (Pepi) is read", v["like"] is True)
print("ALL PASS" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)
