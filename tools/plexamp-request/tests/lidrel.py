# lidrel.py ALBUM_MBID [GUID_PREFIX]: Lidarr interactive search for one album (top releases by seeders); with a GUID V=1 env: hash, leechers, rejections.
# prefix it grabs that release (POST /release). Key read in-container from config.xml, never printed.
import json,urllib.request,re,sys,os
c=open("/lcfg/config.xml").read();k=re.search(r"<ApiKey>(.*?)</ApiKey>",c).group(1)
B="http://192.168.1.200:8686/api/v1"
def h(m,p,d=None,t=180):
    r=urllib.request.Request(B+p,method=m,headers={"X-Api-Key":k,"Content-Type":"application/json"},data=json.dumps(d).encode() if d is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=t))
alb=h("GET","/album?foreignAlbumId="+sys.argv[1])
if not alb: sys.exit("album not in Lidarr")
a=alb[0]; print("album",a["id"],a["title"],"monitored",a["monitored"],"files",(a.get("statistics") or {}).get("trackFileCount"))
rel=h("GET",f"/release?albumId={a['id']}")
rel.sort(key=lambda x:-(x.get("seeders") or 0))
for x in rel[:10]:
    print(x.get("seeders"),round(x["size"]/1e6),"MB",x["quality"]["quality"]["name"],"rej" if x.get("rejected") else "ok",x["indexer"],x["title"][:70],x["guid"][:60])
    if os.environ.get("V"): print("   hash",x.get("infoHash"),"leechers",x.get("leechers"),"rejections",x.get("rejections"))
if len(sys.argv)>2:
    g=next(x for x in rel if x["guid"].startswith(sys.argv[2]))
    print("grab ->", h("POST","/release",{"guid":g["guid"],"indexerId":g["indexerId"]}).get("title"))
