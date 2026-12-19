#!/bin/bash
# standin.sh: one stand-in pass (standin.py); own lock, 10-minute budget; started by the User Script every 5 minutes.
# Skips the container when no request is open and the last pass left state/standin.idle (nothing to clean or carry over).
D="/mnt/user/System Backups/Mac/plexamp-request"
cd "$D" || exit 1
exec 8>/tmp/plexamp-standin.lock; flock -n 8 || exit 0
if ! grep -q '"state": "requested"' state/placeholders.json 2>/dev/null && [ -f state/standin.idle ]; then exit 0; fi
PH_SECTION=10 PH_HOST_DIR="$D/discover" PH_ROOT_PLEX="/All Media/System Backups/Mac/plexamp-request/discover" STANDIN_BUDGET=600 STANDIN_DAILY=300 \
  timeout 900 ./run.sh standin --apply >> "$D/state/standin.log" 2>&1
tail -n 3000 "$D/state/standin.log" > "$D/state/standin.log.t" && mv "$D/state/standin.log.t" "$D/state/standin.log"
