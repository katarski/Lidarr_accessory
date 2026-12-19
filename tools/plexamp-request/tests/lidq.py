# lidq.py ARTIST_ID: Lidarr queue entries of one artist (status, size left, ETA, tracked state) and the album's file count.
# Key read in-container from config.xml, never printed.
import json,urllib.request,re,sys
c=open("/lcfg/config.xml").read();k=re.search(r"<ApiKey>(.*?)</ApiKey>",c).group(1)
B="http://192.168.1.200:8686/api/v1"
def h(p):
    return json.load(urllib.request.urlopen(urllib.request.Request(B+p,headers={"X-Api-Key":k}),timeout=120))
aid=int(sys.argv[1])
q=h(f"/queue?pageSize=500&artistIds={aid}")
for x in q.get("records",[]):
    if x.get("artistId")!=aid: continue
    print("queue",x.get("status"),x.get("trackedDownloadStatus"),x.get("trackedDownloadState"),round((x.get("sizeleft") or 0)/1e6),"MB left of",round((x.get("size") or 0)/1e6),"eta",x.get("timeleft"),x.get("downloadId"),[m.get("messages") for m in x.get("statusMessages",[])][:2])
for a in h(f"/album?artistId={aid}"):
    if a.get("monitored"): print("album",a["id"],a["title"],"files",(a.get("statistics") or {}).get("trackFileCount"),"/",(a.get("statistics") or {}).get("totalTrackCount"))
for e in h(f"/history/artist?artistId={aid}"):
    print("history",e.get("eventType"),e.get("date"))
