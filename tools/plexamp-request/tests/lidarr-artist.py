import json,urllib.request,re,os
# Lidarr state of one artist (AID env, default 898): monitored flags, queue, history, recent search commands. Run in python:3.12-alpine with lidarr config.xml at /lcfg/config.xml (key read in-command).
cfg=open("/lcfg/config.xml").read()
key=re.search(r"<ApiKey>(.*?)</ApiKey>",cfg).group(1)
port=re.search(r"<Port>(.*?)</Port>",cfg).group(1)
B=os.environ.get("LB","http://192.168.1.200:"+port)+"/api/v1"
def g(p): return json.load(urllib.request.urlopen(urllib.request.Request(B+p,headers={"X-Api-Key":key}),timeout=30))
a=g("/artist/"+os.environ.get("AID","898")+""); print("artist",a["monitored"],a.get("monitorNewItems"),a.get("statistics",{}).get("trackFileCount"))
for x in g("/album?artistId="+os.environ.get("AID","898")+""): print(x["title"],x["monitored"],(x.get("statistics") or {}).get("trackFileCount"),x["foreignAlbumId"][:8],x["id"])
q=g("/queue?pageSize=200&includeArtist=false")
print("queue for artist:",[r.get("title") for r in q["records"] if r.get("artistId")==int(os.environ.get("AID","898"))])
h=g("/history?pageSize=50&sortKey=date&sortDirection=descending")
print("history artist:",[(r["eventType"],r["date"][:19]) for r in h["records"] if r.get("artistId")==int(os.environ.get("AID","898"))][:10])
c=g("/command")
for r in c[-40:]:
  b=r.get("body",{})
  if r["name"] in ("AlbumSearch","ArtistSearch","RefreshArtist","MissingAlbumSearch") : print("cmd",r["name"],r["status"],r.get("started","")[:19],b.get("artistId"),b.get("albumIds"),r.get("message","")[:80])
