#!/bin/bash
# run.sh MODE [args]: runs discover.py in a throwaway python:3.12-alpine container, quiet; secrets only in env, never stored
D="/mnt/user/System Backups/Mac/plexamp-request"
PREF="/mnt/cache/appdata/plex/Library/Application Support/Plex Media Server/Preferences.xml"
T=$(grep -o 'PlexOnlineToken="[^"]*"' "$PREF" | cut -d\" -f2)
EU=$(curl -s -H "X-Plex-Token: $T" "https://plex.tv/api/servers/d04a0e63012183114bf601942b418b415b7f6258/shared_servers" | grep 'userID="557026927"' | grep -o 'accessToken="[^"]*"' | cut -d\" -f2)
K=$(grep -o "<ApiKey>[^<]*" /mnt/cache/appdata/lidarr/config.xml | cut -d'>' -f2)
P=$(grep -o "<Port>[^<]*" /mnt/cache/appdata/lidarr/config.xml | cut -d'>' -f2)
IP=$(docker inspect lidarr --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' | awk '{print $1}')
: "${PH_SECTION:=4}" "${PH_ROOT_HOST:=/ph}" "${PH_ROOT_PLEX:=/All Media/Audio/Audiobooks/_Discover (test)}" "${PH_HOST_DIR:=/mnt/user/Audio/Audiobooks/_Discover (test)}"
export PH_SECTION PH_ROOT_HOST PH_ROOT_PLEX CAP_VISIBLE CAP_DAILY PL_TITLE
IMG=python:3.12-alpine; NEED=""
if docker image inspect plexamp-request:1 >/dev/null 2>&1; then IMG=plexamp-request:1
else case "$1" in build|watch) NEED="apk add -q --no-cache espeak-ng ffmpeg >/dev/null &&";; esac; fi
mkdir -p "$D/state"; case "$1" in build|watch) mkdir -p "$PH_HOST_DIR";; esac; [ -d "$PH_HOST_DIR" ] || PH_HOST_DIR="$D/state/empty"; mkdir -p "$PH_HOST_DIR"
exec nice -n 19 ionice -c3 docker run --rm --network host --cpus=0.5 --cpu-shares=2 \
  -e PLEX_ADMIN="$T" -e PLEX_USERS="$EU,$T" -e LIDARR_URL="http://${IP:-127.0.0.1}:$P" -e LIDARR_KEY="$K" \
  -e PH_SECTION -e PH_ROOT_HOST -e PH_ROOT_PLEX -e STATE=/state -e TZ=Europe/Berlin -e CAP_VISIBLE -e CAP_DAILY -e PL_TITLE \
  -v "$D/discover.py:/app/discover.py:ro" -v "$D/state:/state" -v "$PH_HOST_DIR:/ph" \
  "$IMG" sh -c "$NEED python -I /app/discover.py \"\$@\"" sh "$@"
