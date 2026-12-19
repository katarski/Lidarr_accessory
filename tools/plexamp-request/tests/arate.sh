#!/bin/bash
# arate.sh RK RATING: set the admin's rating on RK (token read in-command, never printed); prints http code + read-back
T=$(grep -o 'PlexOnlineToken="[^"]*"' "/mnt/cache/appdata/plex/Library/Application Support/Plex Media Server/Preferences.xml" | cut -d\" -f2)
curl -s -o /dev/null -w "%{http_code} " -X PUT -H "X-Plex-Token: $T" "http://192.168.4.6:32400/:/rate?key=$1&identifier=com.plexapp.plugins.library&rating=$2"
curl -s -H "X-Plex-Token: $T" -H "Accept: application/json" "http://192.168.4.6:32400/library/metadata/$1" | grep -o '"userRating":[0-9.]*\|"title":"[^"]*"' | head -2 | tr '\n' ' '; echo
