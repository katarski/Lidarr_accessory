#!/bin/bash
#description=Plexamp request-gated discovery (Lidarr_accessory docs/claude/HANDOFF-plexamp.md): a like on a Discover placeholder requests one album in Lidarr, a dislike blocklists. Max 8 shown, 3 requests a day.
D="/mnt/user/System Backups/Mac/plexamp-request"
exec 9>/tmp/plexamp-request.lock; flock -n 9 || exit 0
cd "$D" || exit 1
PH_SECTION=10 PH_HOST_DIR="$D/discover" PH_ROOT_PLEX="/All Media/System Backups/Mac/plexamp-request/discover" CAP_VISIBLE=8 CAP_DAILY=3 \
  timeout 1500 ./run.sh watch --apply >> "$D/state/cron.log" 2>&1
tail -n 2000 "$D/state/cron.log" > "$D/state/cron.log.t" && mv "$D/state/cron.log.t" "$D/state/cron.log"
