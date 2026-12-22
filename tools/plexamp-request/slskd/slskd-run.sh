#!/bin/bash
# start slskd (container name Soulseek since 2026-12-22) like Unraid's dockerMan would from my-Soulseek.xml; add to Unraid autostart
D="/mnt/user/System Backups/Mac/plexamp-request/slskd"
docker rm -f Soulseek >/dev/null 2>&1
docker run -d --name Soulseek --net bridge -e TZ=Europe/Berlin -e HOST_OS=Unraid -e HOST_HOSTNAME=Park -e HOST_CONTAINERNAME=Soulseek \
  -e DOTNET_GCHeapHardLimit=0x14000000 \
  -l net.unraid.docker.managed=dockerman -l net.unraid.docker.icon=https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/soulseek.png \
  --user 99:100 -p 127.0.0.1:5030:5030 --cpus=0.5 --cpu-shares=2 --memory=512m --restart unless-stopped \
  -v "$D:/app:rw" slskd/slskd:latest
A=/var/lib/docker/unraid-autostart
[ -f "$A.bak-20261219-plexamp" ] || cp -p "$A" "$A.bak-20261219-plexamp"
grep -q '^Soulseek\b' "$A" || echo "Soulseek" >> "$A"
