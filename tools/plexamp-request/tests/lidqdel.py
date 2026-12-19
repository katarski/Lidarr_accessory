# lidqdel.py DOWNLOAD_HASH: remove ONE Lidarr queue item by its download hash (removeFromClient=true, blocklist=false).
# Used once to undo the agent's own Pistol Annies MP3 grab (session decision 2026-12-19). Key read in-container.
import json,urllib.request,re,sys
c=open("/lcfg/config.xml").read();k=re.search(r"<ApiKey>(.*?)</ApiKey>",c).group(1)
B="http://192.168.1.200:8686/api/v1"
def h(m,p):
    r=urllib.request.urlopen(urllib.request.Request(B+p,method=m,headers={"X-Api-Key":k}),timeout=120); b=r.read()
    return r.status, (json.loads(b) if b else None)
_,q=h("GET","/queue?pageSize=1000")
hit=[x for x in q["records"] if (x.get("downloadId") or "").upper()==sys.argv[1].upper()]
print("matches",[(x["id"],x.get("title"),x.get("artistId")) for x in hit])
if len(hit)!=1: sys.exit("expected exactly one match")
st,_=h("DELETE",f"/queue/{hit[0]['id']}?removeFromClient=true&blocklist=false")
print("delete status",st)
_,q=h("GET","/queue?pageSize=1000")
print("still there:",[x["id"] for x in q["records"] if (x.get("downloadId") or "").upper()==sys.argv[1].upper()])
print("artist 898 queue:",[(x.get("downloadId"),x.get("status")) for x in q["records"] if x.get("artistId")==898])
