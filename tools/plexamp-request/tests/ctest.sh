#!/bin/bash
# ctest.sh RATINGKEY...: as Eric, stream each track's part (direct) and a universal transcode; ffprobe the bytes
D="/mnt/user/System Backups/Mac/plexamp-request"; cd "$D"; mkdir -p state/ctest; rm -f state/ctest/*
for rk in "$@"; do
  part=$(./ex GET "/library/metadata/$rk" | grep -o '"key":"/library/parts/[^"]*"' | head -1 | cut -d'"' -f4)
  ./ex GET "$part" -r 0-1048575 -o "state/ctest/$rk.direct" -w "" >/dev/null
  ./ex GET "/music/:/transcode/universal/start.mp3?path=%2Flibrary%2Fmetadata%2F$rk&mediaIndex=0&partIndex=0&protocol=http&directPlay=0&directStream=0&musicBitrate=192&X-Plex-Client-Identifier=plexamp-standin-test&X-Plex-Product=Plexamp&X-Plex-Platform=Android&session=standin-$rk" -m 25 -o "state/ctest/$rk.trans" >/dev/null
  echo "$rk part=$(basename "$part") direct=$(stat -c %s state/ctest/$rk.direct 2>/dev/null) trans=$(stat -c %s state/ctest/$rk.trans 2>/dev/null)"
done
docker run --rm --cpus=0.5 --cpu-shares=2 -v "$D/state/ctest:/c" plexamp-request:2 sh -c 'for f in /c/*; do echo "$(basename $f): $(ffprobe -v error -show_entries stream=codec_name,sample_rate,channels -of csv=p=0 $f | head -1) dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 $f)"; done'
