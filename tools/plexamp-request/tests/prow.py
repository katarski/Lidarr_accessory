# prow.py "QUERY": Prowlarr music search, top results by seeders (key read from config.xml in-container, never printed)
import json,urllib.request,urllib.parse,re,sys,os
c=open("/pcfg/config.xml").read();k=re.search(r"<ApiKey>(.*?)</ApiKey>",c).group(1)
u="http://192.168.1.200:9696/api/v1/search?type=search&limit=100&categories=3000&query="+urllib.parse.quote(sys.argv[1])
r=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"X-Api-Key":k}),timeout=120))
r=[x for x in r if x.get("protocol")=="torrent"]
r.sort(key=lambda x:-(x.get("seeders") or 0))
for x in r[:12]: print(x.get("seeders"), round((x.get("size") or 0)/1e6),"MB", x.get("indexer"), x.get("title")[:90])
