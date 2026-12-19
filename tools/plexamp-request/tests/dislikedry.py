# read-only check of discover.placeholder_disliked on the live requested placeholder and on a fake one (RK env)
import sys, os, json; sys.path.insert(0, "/app"); sys.argv = ["discover.py"]
import discover as dv
ph = json.load(open("/state/placeholders.json"))
p = next(v for v in ph.values() if v["state"] == "requested")
print("live", p["artist"], "disliked =", dv.placeholder_disliked(p))
print("fake rk", os.environ["RK"], "disliked =", dv.placeholder_disliked({"ratingKey": os.environ["RK"]}))
