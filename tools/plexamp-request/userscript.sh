#!/bin/bash
#description=Plexamp request-gated discovery (Lidarr_accessory docs/claude/HANDOFF-plexamp.md): a like on a Discover placeholder requests one album in Lidarr, a dislike blocklists. Max 8 shown, 3 requests a day. Requested albums get checked full-song stand-ins (YouTube, Soulseek fallback) until Lidarr imports them.
D="/mnt/user/System Backups/Mac/plexamp-request"
cd "$D" || exit 1
# stand-in fetch: its own lock and time budget, in the background so the 5-minute watcher is never held up
setsid bash "$D/standin.sh" </dev/null >/dev/null 2>&1 &
exec 9>/tmp/plexamp-request.lock; flock -n 9 || exit 0
PH_SECTION=10 PH_HOST_DIR="$D/discover" PH_ROOT_PLEX="/All Media/System Backups/Mac/plexamp-request/discover" CAP_VISIBLE=20 PREVIEW=3 CAP_DAILY=3 \
  timeout 1500 ./run.sh watch --apply >> "$D/state/cron.log" 2>&1
tail -n 2000 "$D/state/cron.log" > "$D/state/cron.log.t" && mv "$D/state/cron.log.t" "$D/state/cron.log"
