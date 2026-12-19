# Agent plexamp-request (Opus 5.5, medium)

## Task (Dan's words, 2026-12-19 ~10:55)
On "Aurral or cmdarr's Last.fm discovery pick similar artists you don't have and send them to Lidarr. Once downloaded,
they're in the library and Plexamp suggests and plays them like any other artist. Suggestions show up only after the
download, not before.": "can we anebale thsi, but I wish there was a triggeer adn reflection on plex/plexamp to trigger
the download, otheriwse there will be who knows how many things that are downloaded without being requested".
Goal: suggested artists not in the library visible in Plexamp first; the listener (Eric 557026927, Dan) triggers the
download there; nothing downloads without it; afterwards it plays like any other artist.

## State
- 10:56 started; handoff, plexamp-taste notes, cue HANDOFF rule read.
- 11:2x live state read (read-only); prototype `discover.py` + `run.sh` in `/mnt/user/System Backups/Mac/plexamp-request/`
  on Park; `suggest` and `pick` tested read-only.
- 11:03-11:06 one test placeholder (Carrie Underwood / Carnival Ride) in Audiobooks (section 4), Eric's test playlist,
  like/dislike detection, partial scan, playlist sync, retitle tested. Done; the rest is staged for the session.

## Findings
- Plex libraries: Music = section 10 at /All Media/Audio/Music (host /mnt/user/Audio/Music = Lidarr root /music/Music);
  Audiobooks = 4 (/All Media/Audio/Audiobooks); Classical = 8. Plex mounts all of /mnt/user at /All Media.
- Sharing (plex.tv shared_servers): Eric, Pepi_Spasowa and pepispasova all have allLibraries="1" -> a new library is
  visible to all three automatically; to hide it from the Pepi accounts their shares must become a section list (a
  sharing change), or a music label restriction (filterMusic; forum reports mixed for music).
- Plex prefs: FSEventLibraryUpdatesEnabled=1, FSEventLibraryPartialScanEnabled=1, scheduled scan daily.
- Plex's own artist metadata carries ~30 `Similar` names per artist incl. artists not in the library (Miranda Lambert:
  Pistol Annies, Carrie Underwood, Carly Pearce ...); the Similar Artists hub shows only library ones. No secret needed.
- Lidarr: root /music/Music, quality profiles 1 Any/2 Lossless/3 Standard, metadata 1 Standard/2 None/3 Discovery
  (Album+Studio); 1,566 artists. Import list 1 "Cmdarr playlist" (CustomImport, enableAutomaticAdd=true,
  shouldMonitor entireArtist, monitorNewItems all, metadata 3) reads cmdarr /import_lists/discovery_playlistsync,
  which returns [] today. Anything cmdarr puts there is auto-added as a whole artist with no trigger.
- cmdarr discovery_lastfm (source, develop): seeds = a random sample of ALL Lidarr artists (not a listener's taste),
  adds results straight to Lidarr via add_artist (whole artist, monitored); no approval/pending step. Can't gate.
- Aurral (lklynet/aurral): web request manager for Lidarr; no approval step and no Plex reflection found
  (search 2026-12-19). Digarr has approvals, web UI only. None reflects into Plexamp -> new code needed.
- Lidarr AddArtistOptions : MonitoringOptions {Monitor, AlbumsToMonitor (foreign album ids), Monitored} +
  SearchForMissingAlbums. AlbumMonitoredService: a non-empty AlbumsToMonitor overrides Monitor; listed albums
  monitored, all others unmonitored (github Lidarr develop, checked 2026-12-19).
- Album popularity: Lidarr /album/lookup searches titles, not a discography; used api.lidarr.audio/api/v0.4/artist/MBID
  (discography) + /album/ID (ratings, genres, cover) + Deezer's keyless top-tracks API. Picks: Carrie Underwood ->
  Carnival Ride, Shawn Colvin -> A Few Small Repairs, Pistol Annies -> Hell on Heels.
- Tested 2026-12-19: Plex picked the new placeholder up by itself in ~16 s (file 11:03:09, item 11:03:25, FS events);
  it matched the artist online (plex://artist/5d07bc5f..., bio, art, 30 Similar); local genre tag dropped (respectTags
  off) -> the watcher keeps a plain playlist instead of a genre smart playlist. Eric sees it with his own token. A like
  set as Eric (rating 10) and a dislike (2) were read back by the watcher's dry run; admin does not see Eric's rating
  (per-user), so the watcher reads with each listener's token. A playlist mixing section 4 + 10 items is accepted by the
  server. `/library/sections/N/refresh?path=` answers 200 even for a path outside the library (200 proves nothing; FS
  events did the work). Title edit via PUT /library/sections/4/all?type=10&id=..&title.value=..&title.locked=1 works.
- Plexamp shows one library at a time (switch: tap library name top-left); playlists show when they contain music from
  the current library; a playlist with tracks from two libraries shows and plays in both (forums.plex.tv
  t/575436, 2020; t/926652). Not verifiable from here (no phone).

## Changes (with undo)
- Park folder `/mnt/user/System Backups/Mac/plexamp-request/`: discover.py, run.sh, Dockerfile, px/lx/ex (read helpers,
  tokens read in-command), state/ (placeholders.json, log.txt). Undo: `rm -rf` the folder.
- 11:03 test placeholder `/mnt/user/Audio/Audiobooks/_Discover (test)/Carrie Underwood/Request - Carnival Ride/`
  (mp3 14.5 s espeak-ng TTS + cover.jpg from the Lidarr metadata server + request.json), Plex items 1069720-1069722 in
  section 4 (title locked after the retitle test). Undo: `rm -rf "/mnt/user/Audio/Audiobooks/_Discover (test)"` then
  `px "/library/sections/4/refresh?path=%2FAll%20Media%2FAudio%2FAudiobooks"` and
  `rm "/mnt/user/System Backups/Mac/plexamp-request/state/placeholders.json"`.
- 11:04 Eric's plain playlist 1069723 "🔎 Discover (test)" = placeholder 1069722 + anchor 727465 (Beyoncé - Blow, his
  newest like). Undo: `ex DELETE /playlists/1069723`.
- Eric's ratings on 1069722: set 10, then 2, then removed (-1); none left.
- No Plex setting, sharing, Lidarr, cmdarr or cue_pipeline change.

## Staged for the session
(D = "/mnt/user/System Backups/Mac/plexamp-request"; all on Park)
1. Placeholder home, recommended B: add the folder `/All Media/System Backups/Mac/plexamp-request/discover` to Music
   (section 10): Plex Web -> Music -> Manage Library -> Edit -> Add folders. Outside Lidarr's root and cue_pipeline's
   /music mount. Effect: placeholders show natively in Music for every account sharing it (Eric, Dan, both Pepi):
   Recently Added, search, the Similar Artists hub of liked artists. Side effects: sonic analysis of ~8 short clips; a
   clip can come up in library shuffle/radio (8 of 110k tracks). Undo: remove the folder in the same dialog.
   Alternative A: new library "Discover" (Music, Plex Music agent) on the same folder: all three shared accounts get it
   (allLibraries=1); Plexamp needs a library switch; the playlist's anchor track keeps "🔎 Discover" in the Music view
   (forum 2020, unverified). Undo: delete the library.
2. Before going live: remove the test (Changes above), `mkdir -p "$D/discover"`.
3. Optional image (saves an apk download per run): `cd "$D" && nice -n 19 ionice -c3 docker build -t plexamp-request:1 .`
   Undo `docker rmi plexamp-request:1`. run.sh uses it when present.
4. Watcher as Unraid User Script, every 5 min:
   `PH_SECTION=10 PH_HOST_DIR="$D/discover" PH_ROOT_PLEX="/All Media/System Backups/Mac/plexamp-request/discover" CAP_VISIBLE=8 CAP_DAILY=3 "$D/run.sh" watch --apply`
   First run builds 8 placeholders and Eric's plain playlist "🔎 Discover". A like (track, album or artist; Eric or
   admin) -> Lidarr POST /api/v1/artist {foreignArtistId, qualityProfileId 1, metadataProfileId 3, rootFolderPath
   /music/Music, monitored true, monitorNewItems none, addOptions {monitor none, albumsToMonitor [album MBID],
   searchForMissingAlbums true}} (artist already in Lidarr: PUT /album/monitor + AlbumSearch), track retitled
   "Downloading <album>..."; album trackFileCount > 0 -> placeholder deleted; dislike -> deleted + state/blocklist.json.
   Max 3 requests a day. Undo: delete the User Script, `rm -rf "$D/discover"`, delete Eric's "🔎 Discover" playlist;
   artists it added are listed in state/log.txt ("artist added id N").
   Note: cue_pipeline HANDOFF "THE RULE" says never add anything in Lidarr by hand; these adds are listener requests,
   not repairs; the session decides. The download/import itself stays the pipeline's.
5. cmdarr: no change needed. Fact: discovery_lastfm adds whole artists to Lidarr with no gate, seeded from random
   Lidarr artists; with a Last.fm key entered and its schedule on, it would download unrequested artists. Lidarr import
   list 1 "Cmdarr playlist" auto-adds whole artists (monitorNewItems all) from cmdarr's playlist-sync discovery
   endpoint (empty today).

## Next steps
- none for the agent; session picks 1 (B or A), then 2-4. Untested: the Lidarr add (POST) and placeholder removal after
  import (needs a real like); Plexamp's display (no phone here).
- Last.fm key: not needed (Plex Similar metadata + Lidarr metadata server + Deezer, all keyless).
