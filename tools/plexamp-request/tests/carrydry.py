# dry run of standin.carry_ratings against a real album: PUTs are printed, never sent
import sys; sys.path.insert(0, "/app"); sys.argv = ["standin.py"]
import standin as s
orig = s.dv.plex
def fake(p, token=None, method="GET", **q):
    if method != "GET":
        print("WOULD", method, p, "user", s.dv.USERS.index(token) if token in s.dv.USERS else "?", "key", q.get("key"), "rating", q.get("rating")); return {}
    return orig(p, token, method, **q)
s.dv.plex = fake
s.log = lambda m: print("LOG", m)
st = {"artist": sys.argv[0] and __import__("os").environ["A"], "album": __import__("os").environ["B"], "done_at": 0,
      "ratings": {__import__("os").environ["TT"]: {"0": 8.0, "1": 10.0}}}
s.carry_ratings(st); print("carried:", st.get("carried"))
