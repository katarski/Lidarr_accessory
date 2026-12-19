#!/bin/bash
# run.sh MODE [args]: runs discover.py (or standin.py for MODE standin|test) in a throwaway container, quiet.
# Secrets go to the container through an --env-file that is a pipe (process substitution: no file on disk, mode irrelevant), never on the docker command line or in ps.
D="/mnt/user/System Backups/Mac/plexamp-request"
PREF="/mnt/cache/appdata/plex/Library/Application Support/Plex Media Server/Preferences.xml"
T=$(grep -o 'PlexOnlineToken="[^"]*"' "$PREF" | cut -d\" -f2)
# every user of the server: plex.tv shared_servers lists each shared (incl. managed/home) user's accessToken for this server;
# order: Eric first, the admin (Dan) second, then all others (standin.py keeps ratings by this index: never reorder)
SS=$(curl -s -H "X-Plex-Token: $T" "https://plex.tv/api/servers/d04a0e63012183114bf601942b418b415b7f6258/shared_servers")
EU=$(echo "$SS" | grep 'userID="557026927"' | grep -o 'accessToken="[^"]*"' | cut -d\" -f2)
OTHERS=$(echo "$SS" | grep -v 'userID="557026927"' | grep -o 'accessToken="[^"]*"' | cut -d\" -f2 | paste -sd, -)
PU="$EU,$T${OTHERS:+,$OTHERS}"
K=$(grep -o "<ApiKey>[^<]*" /mnt/cache/appdata/lidarr/config.xml | cut -d'>' -f2)
P=$(grep -o "<Port>[^<]*" /mnt/cache/appdata/lidarr/config.xml | cut -d'>' -f2)
IP=$(docker inspect lidarr --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' | awk '{print $1}')
: "${PH_SECTION:=4}" "${PH_ROOT_HOST:=/ph}" "${PH_ROOT_PLEX:=/All Media/Audio/Audiobooks/_Discover (test)}" "${PH_HOST_DIR:=/mnt/user/Audio/Audiobooks/_Discover (test)}"
SECRETS=()
export PH_SECTION PH_ROOT_HOST PH_ROOT_PLEX CAP_VISIBLE CAP_DAILY PL_TITLE PREVIEW PL_SEEDS VISIBLE_DAYS PER_SEED BUILD_PER_TICK
IMG=python:3.12-alpine; NEED=""; APP=discover.py; EXTRA=()
if docker image inspect plexamp-request:2 >/dev/null 2>&1; then IMG=plexamp-request:2
elif docker image inspect plexamp-request:1 >/dev/null 2>&1; then IMG=plexamp-request:1
else case "$1" in build|watch) NEED="apk add -q --no-cache espeak-ng ffmpeg >/dev/null &&";; esac; fi
case "$1" in standin|test|tracklist|ytdlp)
  [ "$IMG" = plexamp-request:2 ] || { echo "standin needs image plexamp-request:2"; exit 1; }
  APP=standin.py
  SLSKD_KEY=$(cat "$D/slskd/apikey" 2>/dev/null)
  ACOUSTID_KEY=$(docker inspect cue_pipeline --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^ACOUSTID_KEY=//p')
  export STANDIN_BUDGET STANDIN_DAILY STANDIN_PV_PASS STANDIN_PV_DAILY FORCE_YT_BAD SLSK_WAIT STANDIN_PAR
  SECRETS+=("SLSKD_KEY=$SLSKD_KEY" "ACOUSTID_KEY=$ACOUSTID_KEY")
  mkdir -p "$D/ytdlp"
  EXTRA=(-e STANDIN_PV_PASS -e STANDIN_PV_DAILY -e STANDIN_BUDGET -e STANDIN_DAILY -e FORCE_YT_BAD -e SLSK_WAIT -e STANDIN_PAR -e YTDLP_DIR=/ytdlp -e PYTHONPATH=/ytdlp/lib -v "$D/ytdlp:/ytdlp" -e SLSKD_URL=http://127.0.0.1:5030
         -e SLSKD_DL=/slskd/downloads -v "$D/slskd/downloads:/slskd/downloads" -v "$D/discover.py:/app/discover.py:ro");;
esac
mkdir -p "$D/state"; case "$1" in build|watch|standin) mkdir -p "$PH_HOST_DIR";; esac; [ -d "$PH_HOST_DIR" ] || PH_HOST_DIR="$D/state/empty"; mkdir -p "$PH_HOST_DIR"
SECRETS+=("PLEX_ADMIN=$T" "PLEX_USERS=$PU" "LIDARR_KEY=$K")
exec nice -n 19 ionice -c3 docker run --rm --network host --cpus=0.5 --cpu-shares=2 --env-file <(printf '%s\n' "${SECRETS[@]}") \
  -e LIDARR_URL="http://${IP:-127.0.0.1}:$P" \
  -e PH_SECTION -e PH_ROOT_HOST -e PH_ROOT_PLEX -e STATE=/state -e TZ=Europe/Berlin -e CAP_VISIBLE -e CAP_DAILY -e PL_TITLE -e PREVIEW -e PL_SEEDS -e VISIBLE_DAYS -e PER_SEED -e BUILD_PER_TICK "${EXTRA[@]}" \
  -v "$D/$APP:/app/$APP:ro" -v "$D/state:/state" -v "$PH_HOST_DIR:/ph" \
  "$IMG" sh -c "$NEED python -I /app/$APP \"\$@\"" sh "$@"
