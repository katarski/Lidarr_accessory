#!/bin/bash
# start slskd like Unraid's dockerMan would from my-slskd.xml; add to Unraid autostart
D="/mnt/user/System Backups/Mac/plexamp-request/slskd"
docker rm -f slskd >/dev/null 2>&1
docker run -d --name slskd --net bridge -e TZ=Europe/Berlin -e HOST_OS=Unraid -e HOST_HOSTNAME=Park -e HOST_CONTAINERNAME=slskd \
  -e DOTNET_GCHeapHardLimit=0x14000000 \
  -l net.unraid.docker.managed=dockerman -l net.unraid.docker.icon=https://raw.githubusercontent.com/slskd/slskd/master/docs/slskd.png \
  --user 99:100 -p 127.0.0.1:5030:5030 --cpus=0.5 --cpu-shares=2 --memory=512m --restart unless-stopped \
  -v "$D:/app:rw" slskd/slskd:latest
A=/var/lib/docker/unraid-autostart
[ -f "$A.bak-20261219-plexamp" ] || cp -p "$A" "$A.bak-20261219-plexamp"
grep -q '^slskd\b' "$A" || echo "slskd" >> "$A"
