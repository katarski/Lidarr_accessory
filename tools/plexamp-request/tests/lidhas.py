# lidhas.py NAME...: is each artist in Lidarr (by name, case-insensitive)? Key read in-container, never printed.
import json,urllib.request,re,sys
c=open("/lcfg/config.xml").read();k=re.search(r"<ApiKey>(.*?)</ApiKey>",c).group(1)
a=json.load(urllib.request.urlopen(urllib.request.Request("http://192.168.1.200:8686/api/v1/artist",headers={"X-Api-Key":k}),timeout=120))
names={x["artistName"].lower():x["id"] for x in a}
for n in sys.argv[1:]: print(n, "IN LIDARR id %s"%names[n.lower()] if n.lower() in names else "absent")
