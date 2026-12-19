#!/bin/bash
# gsnap.sh OUT: md5 of config reads (Lidarr settings, Plex prefs, sharing, cue_pipeline) - hashes only, no secrets
D="/mnt/user/System Backups/Mac/plexamp-request"; cd "$D"
OUT="$1"; : > "$OUT"
h() { md5sum | cut -c1-32; }
for p in /config/host /config/mediamanagement /config/naming /config/metadataprovider /config/ui /qualityprofile /metadataprofile /rootfolder /importlist /downloadclient /indexer /notification /tag /delayprofile /releaseprofile /customformat; do
  echo "lidarr $p $(./lx "$p" | sed -E 's/"(apiKey|password|lastInfoSync|freeSpace|totalSpace|accessibleChildCount)"[^,}]*//g' | h)" >> "$OUT"
done
echo "plex prefs $(./px '/:/prefs' | sed -E 's/"(LastAutomaticMappedPort|PubSubServerPing|LastLookupRefreshAt|LastRun[A-Za-z]*|ScheduledLibraryUpdate[A-Za-z]*)"[^}]*\}//g' | h)" >> "$OUT"
echo "plex sections $(./px '/library/sections' | grep -o '"Location":\[[^]]*\]\|"title":"[^"]*"\|"agent":"[^"]*"' | h)" >> "$OUT"
PREF="/mnt/cache/appdata/plex/Library/Application Support/Plex Media Server/Preferences.xml"
T=$(grep -o 'PlexOnlineToken="[^"]*"' "$PREF" | cut -d\" -f2)
echo "plex sharing $(curl -s -H "X-Plex-Token: $T" 'https://plex.tv/api/servers/d04a0e63012183114bf601942b418b415b7f6258/shared_servers' | grep -o 'userID="[0-9]*"\|allLibraries="[01]"\|<Section [^>]*shared="[01]"' | sed -E 's/ (updatedAt|lastSeenAt|accessToken)="[^"]*"//g' | h)" >> "$OUT"
echo "plex prefs.xml-keys $(sed -E 's/ (LastAutomaticMappedPort|PubSubServerPing|MetricsEpoch|CertificateVersion|LastUpdate[A-Za-z]*|AcceptedEULA|ArticleStrategy|PlexOnlineToken|anonymousMachineIdentifier)="[^"]*"//g' "$PREF" | tr ' ' '\n' | grep -v -E '^(LastAutomatic|PubSub)' | h)" >> "$OUT"
for f in config.yaml webui_overrides.json; do echo "cue $f $(md5sum < /mnt/cache/appdata/cue_pipeline/$f | cut -c1-32)" >> "$OUT"; done
echo "cue env $(docker inspect cue_pipeline --format '{{range .Config.Env}}{{println .}}{{end}}' | h)" >> "$OUT"
echo "cue template $(md5sum < /boot/config/plugins/dockerMan/templates-user/my-cue_pipeline.xml | cut -c1-32)" >> "$OUT"
echo "lidarr config.xml $(md5sum < /mnt/cache/appdata/lidarr/config.xml | cut -c1-32)" >> "$OUT"
wc -l "$OUT"
