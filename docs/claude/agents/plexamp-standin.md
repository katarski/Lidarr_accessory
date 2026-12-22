# Agent plexamp-standin (Opus 5.5, high)

## Task (Dan's words, 2026-12-19 12:0x-12:1x)
"will it be better if it extracts a youtube audio quicly of the track until the track/album is downloaded" ...
"lest do youtube then. Make sure to check your work and if it doesnt match - I guess do souleek. honeslty - do the
primary as to whicever you belevie will deliver results closest to my request and use the otherwone as a fallback" ...
"make sure to test your work for everythign I am requesting for plex".
Session decision: YouTube primary, Soulseek fallback per track.

## State
- 12:12 started by the session (agent id a854caa4713a9196b, Opus 5.5 high, background).
- 12:13 handoff, plexamp-request notes, code read; repo copy == Park copy (md5 of discover.py/run.sh/Dockerfile equal).
- 12:17 image plexamp-request:2 built quiet on Park (legacy builder, --cpu-quota 50000, cpu-shares 2).
- 12:19 slskd container up (template + autostart), logged in to Soulseek with its own new account.
- 12:2x-12:37 standin.py written; case b (test mode, Pistol Annies / Hell on Heels, FORCE_YT_BAD=2,5) passed.
- 12:39 deployed (backups `*.bak-20261219-1239`): discover.py, run.sh, Dockerfile, standin.py, standin.sh, User Script.
- 12:42 case d like (rating 10 on placeholder 1069765 by the admin token) and case e dislike (rating 2 on 1069768).
- 12:45 watcher: Pistol Annies liked -> Lidarr artist 898 added; Lee Ann Womack dropped + blocklisted, replacement
  placeholder Sara Evans / Real Fine Place built. Blocklist reset to [] afterwards (test only; backup
  `state/blocklist.json.bak-test-e`).
- 12:49 found Lidarr ignored `albumsToMonitor`: artist 898 and all 4 albums unmonitored, no search, no queue, no
  history. Fix in discover.py (`ensure_monitored`, see Changes), deployed 12:50 (backup `discover.py.bak-20261219-1250`).
- 12:5x cases e (Plex item 404), f (config) and g (25 hashes identical) checked.
- 12:50-12:52 live stand-in pass: release 4e963791, 10/10 tracks from YouTube (ATV, AcoustID match, durations within
  1 s), partial scan; Plex album 1069764 "Request - Hell on Heels": 1069765 "Downloading..." index 1, stand-ins
  1069990-1069999 index 2-11. 12:55:15 watch "request check: artist 898 + album 48145 monitored, album search
  started" -> AlbumSearch 1 report -> Lidarr grabbed a FLAC torrent (qBittorrent, queued). 12:55:37 playlist +10,
  reordered: Downloading then the 10 stand-ins in album order. 12:5x case c pass (ctest on 1069990/1069994).
- 12:56 admin rating 10 on stand-in 1069991 (Lemon Drop): 13:00 tick made no request (daily.json stays 1, no
  "liked" line), standin.json ratings {"Lemon Drop": {"1": 10.0}} (user 1 = admin). Rating carry dry-run
  (`tests/carrydry.py`, PUTs printed, not sent) on Fleetwood Mac / Rumours: "Go Your Own Way" -> key 779077 for
  users 0 and 1.
- 13:0x mp3 COMM comment verified with mutagen (Soulseek files carry "plexamp-request stand-in soulseek ..."). Test
  audio `state/standin-test/` (42 MB) removed; probes removed.
- 13:05 discover.py: a dislike (<= 2) on a requested placeholder's own track or album drops it (stand-ins + folder
  removed, artist blocklisted; Lidarr untouched). Predicate tested read-only (`tests/dislikedry.py`): live
  placeholder False; a fake placeholder on stand-in 1069992 rated 2 by the admin True; that rating cleared at once
  (13:05:48, between passes, so never collected). Deployed 13:05 (backup `discover.py.bak-20261219-1305`).
- Lidarr: the grabbed torrent (FLAC 24-96, 651 MB) waited behind 32 active downloads, started 13:13; at 13:16 0 MB
  done, Lidarr ETA 9-11 days (STALE_DAYS is 14). The import half of case d cannot be seen today; watchers stopped
  13:17 (no agent process left on Park). 13:17 gsnap again identical to the 12:22 baseline (`state/g-after2.txt`).
- 13:10 tick ran the 13:05 discover.py cleanly (placeholders.json written, no "failed this pass").

- 13:2x RESUMED by the session (Dan 13:2x: "torrent finishes in days?! please do a torrent taht finishes in less
  that 10 minutes or somteing..."): rerun the import half of d with a fast, well-seeded album; Pistol Annies left as is.
- 13:2x qBittorrent: `Session\QueueingSystemEnabled=false` (no queue; MaxActiveDownloads 10 is inert), so topPrio /
  force start would change nothing; Pistol Annies is slow from its peers, not from a queue.
- 13:24 picked Tracy Chapman / Tracy Chapman (1988; not in Lidarr or Plex; Prowlarr: FLAC 210 MB with 70 seeders on
  1337x, 42 on TPB). `run.sh build 'Tracy Chapman'` under the watcher's flock -> placeholder, Plex track 1070081.
  13:24:43 admin rating 10 (like). 13:25:41 watch: artist 899 added. 13:30:31 request check "wait: album not listed
  yet": Lidarr's RefreshArtist for 899 sits queued behind other artists' refreshes. 13:30-13:32 11/11 stand-ins
  (YouTube, AcoustID match), Plex album 1070080, stand-ins 1070094-1070123 idx 2-12.
- 13:33 ratings on stand-ins for the carry test: admin 8 on Fast Car (1070095), Eric 6 on Talkin' Bout a Revolution
  (1070094).
- 13:35:29 watch: "artist 899 + album 48156 monitored, album search started"; the AlbumSearch then sat queued behind
  two Johnny Cash AlbumSearch commands running since 13:23. 13:39:23 grabbed the 70-seeder FLAC (1337x, 210 MB) myself
  through Lidarr's interactive search API (GET /release?albumId=48156, POST /release; `tests/lidrel.py`), torrent
  hash E7372647410FFCB5503411E531422FEA659C9F15. qBittorrent untouched (no queue, see above). 13:41:00 15 MB left;
  13:41:25 11 track files imported, 13:41:33 downloadImported (grab -> import 2 min 10 s).
- 13:46:01 watch: "remove: Tracy Chapman (album imported)", `discover/Tracy Chapman/` gone. 13:47 Plex items still
  200 (trash), 404 by 13:51 (1070080, 1070081, 1070094, 1070095, 1070096, 1070123).
- 13:47 found: the placeholder had no `ratingKey` (bug, see Findings), so the stand-in pass never collected the
  ratings and the request never entered Eric's playlist. 13:47:55 one-off backfill of the two ratings into
  standin.json with the same rule as `collect_ratings` (Plex items still present; backup
  `state/standin.json.bak-backfill`). 13:48:06 deployed the fix (discover.py 351f059f...).
- 13:50:10 stand-in pass: "carried 2 stand-in ratings onto the imported album"; standin.json a738bdf1 closed done,
  carried "2 ratings onto 1070156". Real album 1070156: admin Fast Car 1070158 = 8, Eric Talkin' Bout a Revolution
  1070157 = 6 (each in its own account). Playlist 1069793: 18 items, no Tracy item, Pistol Annies Downloading +
  10 stand-ins in album order (idx 3-13). 13:51:31 the two test ratings on the real tracks cleared (rating=-1, read
  back: none). 13:55 tick ran the fixed discover.py, no error.
- 13:57 gsnap: 24/25 hashes same as 13:17; `lidarr /rootfolder` changed: its answer carries freeSpace (2,851,229,138,944
  at 13:57), which the import moved; settings fields (path, default profiles/monitor options, tags) read back normal.
  Nothing in my runs writes rootfolders. Park /tmp helpers removed.
- 14:00 NEXT STEP (coordinator, after commit e676573): (1) follow Pistol Annies to its import, grab a fast release via
  the interactive search API if needed, confirm cleanup/carry/playlist; (2) watch ticks for the first real like by
  Dan/Eric (none made by me) and check the ratingKey-at-like fix end to end; time box 90 min -> state written and
  stop by 15:30; (3) bugs: fix repo + $D with .bak, unit test, deploy that file only. No settings, no Lidarr deletes.
- 14:00 Pistol Annies: FLAC 24/96 torrent 09F94A07... 649 of 651 MB left after 65 min, Lidarr ETA 8-9 days. Every
  other release is "rej" only because "Release in queue already meets cutoff: FLAC 24bit". 14:02:38 grabbed the 1337x
  MP3-320 (75 MB, 4 seeders; hash 929EA4936B10441E49FFE611B4B00626DF8E9DB6) via POST /release: a different torrent,
  so the import can come from it; the FLAC stays queued and Lidarr upgrades the files if it ever finishes (normal
  Lidarr behaviour, nothing removed). 14:03 the MP3 sits "queued" (magnet metadata). `tests/lidrel.py` got `V=1`
  (prints hash, leechers, rejections).
- 14:25 the MP3 magnet (929EA493...) still has no metadata after 23 min (no peers reachable; indexer seed counts look
  stale); the FLAC has 648 of 651 MB left. The other candidates are 1-2-seeder torrents or rejected "Unknown Artist"
  (RuTracker, "Miranda Lambert & Pistol Annies", would not auto-import). No further grabs: each dead torrent only
  adds a stuck entry to Dan's qBittorrent and I may not delete. Pistol Annies cannot import inside the time box.
  Open for the session: the stuck MP3 grab is Lidarr queue item hash 929EA4936B10441E49FFE611B4B00626DF8E9DB6 (undo =
  remove it from Lidarr's queue with "remove from client", a delete I was told not to make). Watching ticks for a
  real like until 15:30.
- 15:30 TIME BOX END, stopped. 14:00-15:30: no like or dislike by Dan/Eric (log.txt: no new watch line after 13:50;
  ticks ran every 5 min, placeholders.json rewritten 15:25:09, 7 placeholders visible, no error in cron.log). The
  ratingKey-at-like fix is therefore still not seen end to end on a real like. Pistol Annies at 15:29: FLAC 646 of
  651 MB left (Lidarr ETA 9.7 days), MP3 grab still without metadata, album 48145 0/10 files -> placeholder still
  requested, stand-ins live, playlist order unchanged (as checked 13:51). No bug found, nothing deployed in this
  step. Park /tmp helpers (lidq.py, lidrel.py, pawait.sh) removed.
- 15:31 NEXT STEP (session): prove the 13:48 ratingKey-at-like fix end to end with one more album, the Tracy way:
  (a) key stored at the like, (b) request + stand-ins in the liker's playlist in album order, (c) one stand-in rating
  per account + fast grab via interactive search if Lidarr queues, (d) import -> placeholder/Plex items gone, ratings
  carried with NO backfill, playlist drops stand-ins, (e) test ratings cleared + read back. Time box 60 min (16:31).
  This like is the third request today (daily.json 2 -> 3 = CAP_DAILY): a real like by Eric later today waits for
  tomorrow (logged "daily cap 3 reached").
- 15:3x candidates absent from Lidarr and Plex, `pick` + Prowlarr: KT Tunstall (32 seeders but 498 MB / 27 at 324
  MB), Sara Bareilles (14), Lumineers Cleopatra (38, 103 MB, deluxe), Hozier (96, 177 MB, deluxe), Bon Iver / i,i
  (131 seeders, 109 MB MP3-320 on 1337x/KAT/SkTorrent) -> Bon Iver.
- 15:34:57 `run.sh build 'Bon Iver'` under the watcher's flock 9 -> placeholder i,i (albumMbid
  e53d381a-3b37-4154-9a6e-7d343b3e182e), scan, Plex track 1070300. 15:35:12 admin rating 10 (200, read back 10).
  15:36 placeholders.json: state visible, no ratingKey (same start as Tracy Chapman: liked before any playlist sync).
- 15:40:38 watch: "Bon Iver liked -> artist added id 900"; placeholders.json at 15:40:51: state requested,
  ratingKey "1070300" (a: PASS - Tracy Chapman had none at this point), daily.json 3. 15:41:02 playlist +1 (the
  "Downloading i,i..." track entered Eric's 🔎 Discover 1069793 - Tracy never did).
- 15:45:03-15:48:22 stand-in pass: release 816a1255-9415-4b3c-88de-c57caec25b29, 13/13 from YouTube, AcoustID match;
  Plex album 1070299, Downloading 1070300 idx 1, stand-ins 1070309 (Yi, idx 2) onward in album order. 15:45:16 watch
  "artist 900 + album 48162 monitored, album search started"; Lidarr's own search grabbed at 15:45:25 (222 MB, ETA 9
  min; no interactive grab needed). 15:45:32 playlist +1 (most likely the first stand-in Yi, which Plex had picked up
  by then; not read at that moment).
- 15:48:26 test ratings: admin 8 on iMi stand-in 1070310, Eric 6 on We stand-in 1070311 (200, read back).
- 15:48:23 Lidarr downloadImported (13/13 files; grab -> import 3 min). 15:50 stand-in pass collected the ratings
  itself: standin.json {'We': {'0': 6.0}, 'iMi': {'1': 8.0}} - NO backfill. 15:50:21 watch "remove: Bon Iver (album
  imported)", folder gone; 15:50:23 playlist -2. The import came before the 15:50 sync, so the full stand-in list
  never reached the playlist (stand-ins went live 15:48:22, one second before the import); stand-in ordering in
  the playlist stays proven by Pistol Annies (same code once the key is set).
- 15:55:06 "carried 2 stand-in ratings onto the imported album"; standin.json closed done, carried "2 ratings onto
  1070318". 15:55:54: stand-in items 1070299/1070300/1070309/1070310/1070311/1070317 404; real album 1070318 (13
  tracks): admin iMi 1070320 = 8, Eric We 1070321 = 6; playlist 18 items, no Bon Iver item, Pistol Annies block in
  order. 15:56:03 both test ratings cleared, read back none (e: PASS). Park /tmp helpers removed. No bug found,
  nothing deployed. Step done at 15:56 (inside the 60-min box).
- 15:56 NEXT STEP (session, 30 min box): (1) daily cap: the two test requests must not eat Eric's real likes; lower
  today's count by 2 and add a test-safe build path; (2) undo my stuck Pistol Annies MP3 grab (queue remove,
  removeFromClient=true, blocklist=false; session decision, FLAC left alone); (3) read the spec: should the real album
  join the liker's playlist after import?
- 15:57:08 under flock 9: `state/daily.json.bak-tests` written, {"2026-12-19": 3} -> 1, read back 1; log.txt 15:57:13
  "daily: 2026-12-19 count 3 -> 1 (the Tracy Chapman and Bon Iver test requests do not count; ...)".
- 15:57:50 discover.py test flag deployed (md5 4b2d9028a1b7212ce43a7dbe1fe5543e, repo == $D, backup
  `discover.py.bak-20261219-1558`): `run.sh build 'NAME' --test` tags the placeholder `"test": true`; its like
  skips the daily cap check and the daily increment, log line ends "(test placeholder, not counted)". Argv flag, not
  env TEST=1, because run.sh passes no TEST env (that would have meant a second file). Unit test t2.py ALL PASS.
- 15:58:15 Lidarr queue item 1920184959 "Pistol Annies - Hell On Heels 2011 Country 320kbps CBR MP3 [VX] [P2PDL]"
  (hash 929EA493..., my 14:02 grab) removed by `tests/lidqdel.py` (DELETE /queue/id removeFromClient=true
  blocklist=false) -> 200, gone; artist 898 queue = only the FLAC 09F94A07... (untouched). Park /tmp copy removed.
- 15:59 spec read (HANDOFF-plexamp.md "Eric's plain playlist 🔎 Discover follows the placeholders ... removed when
  the album has files"; Dan's 12:12 order "placeholder, stand-in playback, like -> Lidarr -> import -> removed";
  agents/plexamp-request.md step 4; discover.py sync_playlist docstring "playlist = the visible placeholders"). The
  playlist carries pending requests only (placeholder, then Downloading + stand-ins); nothing says the real album
  joins it. Bon Iver's empty share of 1069793 after import is the spec, not a bug. Liked real tracks show in Eric's
  smart playlist 1069718 "❤️ Liked Songs" (userRating >= 4), which a carried stand-in rating reaches. No change.
- 16:08 RESUME (session): fix the 5 findings of the Plex verifier (`docs/claude/agents/verify-plexreq.md`, read whole).
  Allowed: edits in tools/plexamp-request, deploy with dated .bak, one Plex write (F1).
- 16:09:24-16:09:26 F1 under the stand-in lock (flock 8): backup `state/standin.json.bak-20261219-1609-f1`; admin
  rating on 1069991 (Lemon Drop) set -1; read back: no userRating for admin, none for Eric; "Lemon Drop" removed from
  the open Pistol Annies entry de4ec012 (ratings now {}); file format kept (indent 1, `_daily` intact).
- 16:10-16:11 discover.py F2/F3/F4/F5 written; unit test `scratchpad/ut/t3.py` (fake Plex/Lidarr) 19/19 PASS; earlier
  t.py/t2.py still pass; py_compile ok.
- 16:11:59 dry run of the new file against a COPY of live state (run.sh copy, discover mounted ro): rc 0, one line
  "tick: 8 shown (1 requested), 1/3 requests today, actions: none (dry run)", state json byte-identical; none of the 7
  visible placeholders is in Lidarr/Plex (F2 drops nothing today).
- 16:12:12 deployed under flock 9: discover.py md5 5d3a85fe2d73b535c9b33b80cf9657e5 (repo == Park), backup
  `discover.py.bak-20261219-1612` (= 4b2d9028); restore points `standin.py.bak-20261219-1612`,
  `standin.sh.bak-20261219-1612` (unchanged copies); py_compile of the deployed file ok. Repo `tests/ex`, `tests/lx`,
  `tests/px` = Park's `$D/ex|lx|px` (md5 equal; tokens read in-command from Preferences.xml / Lidarr config.xml).
- 16:15:36 and 16:20:26 live ticks: "tick: 8 shown (1 requested), 1/3 requests today, actions: none" each; cron.log
  0 traceback/error, standin.log 0 traceback; Pistol Annies got `"retitled": true` without a retitle (its title already
  reads "Downloading", F4 read once); playlist 1069793 still 18 items, no playlist change; standin.json Pistol Annies
  ratings still {} (F1 holds). Repo `tests/unit_watch.py` = the t3 unit test (no network), ALL PASS. Step done 16:20.

## Findings
- YouTube from Park: every yt-dlp client fails over IPv6 with "Sign in to confirm you're not a bot"; over IPv4 (the
  router's NordVPN exit, see my-SearXNG.xml note) format 140 (m4a AAC 129 kbps) downloads fine -> yt-dlp runs with
  `-4`. If the IPv4 exit gets flagged too, YouTube fails per track and Soulseek takes over (by design).
- ytmusicapi (unauthenticated) album search finds the right album; `get_album` tracks are often OMV (music video)
  ids; the album's `audioPlaylistId` playlist has the ATV ("Topic") audio ids, preferred first.
- yt-dlp 2026.12.12 needs a JS runtime: node 22+ with `--js-runtimes node` (deno is the default one) + yt-dlp-ejs
  (pip `yt-dlp[default]`) (yt-dlp wiki EJS, checked 2026-12-19). Image: python:3.12-alpine (Alpine 3.25), nodejs
  v26.15.1, yt-dlp 2026.12.12, yt-dlp-ejs 0.9.0, ytmusicapi 1.12.4, mutagen 1.48.1, chromaprint fpcalc, ffmpeg, espeak-ng.
- AcoustID key: cue_pipeline container env ACOUSTID_KEY (read in-command by run.sh; never printed).
- slskd 0.26.2 API: POST /api/v0/searches {id, searchText, searchTimeout, responseLimit, fileLimit}; responses only
  after the search state contains "Completed" (GET /searches/ID/responses); files: filename (Windows backslash
  paths!), size, bitRate, length, isLocked; response: username, hasFreeUploadSlot, queueLength, uploadSpeed. Download:
  POST /transfers/downloads/{user} [{filename,size}]; state in GET /transfers/downloads/{user} directories->files.
  A readwrite API key gets 403 on /api/v0/server (admin only), 200 on searches/transfers. No port forwarding (no router
  change, 50300 not published): passive only; search + downloads worked (one peer answered "Completed, Rejected",
  the next candidate was tried).
- Bug found in testing and fixed: `os.path.basename` does not split Soulseek's backslash paths -> title check failed;
  `fbase()` splits on both, plus the file's own title tag as fallback.
- **Lidarr ignores `addOptions.albumsToMonitor` with `monitor: none`** on POST /artist (artist 898, 12:45): artist
  and every album came out unmonitored, `searchForMissingAlbums` searched nothing. The old like path therefore never
  downloaded a newly added artist's album. Fixed in the watcher's like path (no Lidarr setting changed).
- Plex keeps a removed placeholder item answering 200 for a few minutes (trash), then 404 (1069768 at 12:5x).
- The Soulseek account name appeared once in my tool output (slskd's "Logged in as" log line) - not written anywhere.
- The mp3 COMM comment is there (mutagen); ffprobe's compact output just does not show it.
- Lidarr's own `searchForMissingAlbums` ran at 12:52 (7 min after the add): "search for 0 albums" - confirms the
  add-options bug. After `ensure_monitored` the AlbumSearch found 1 report and grabbed it at 12:55:26.
- **Bug found in the import test and fixed (13:48):** a placeholder's `ratingKey` was stored only by sync_playlist
  while it was visible. One built, liked and requested within a single tick (Tracy Chapman) never got it, and three
  things need it: `collect_ratings` (no carry), the playlist (request + stand-ins missing from Eric's 🔎 Discover)
  and the requested-state dislike check. In Dan's normal flow the like comes from the playlist, so the key is
  already set (Pistol Annies had it). Fix: the like branch stores `t["ratingKey"]`; sync_playlist looks the item up by
  path for a requested placeholder without a key. Unit test (stubbed Plex): key set, playlist gets 500,501,502 in
  album order.
- Lidarr runs AlbumSearch commands one at a time behind long ones (two Johnny Cash searches ran 15+ min). A grab
  through the interactive search API does not wait in that queue.
- run.sh (pre-existing design, not changed): the Plex/Lidarr tokens go into `docker run -e NAME=value`, so they show
  in Park's process list while a run lasts; my new keys (slskd, AcoustID) are passed as `-e NAME` only.

## Changes (with undo)  ($D = /mnt/user/System Backups/Mac/plexamp-request)
- Park image `plexamp-request:2` (`$D/img2/Dockerfile`, repo `tools/plexamp-request/Dockerfile`). Undo:
  `docker rmi plexamp-request:2` (`:1` kept; run.sh falls back to :1 for watch).
- Park slskd: `$D/slskd/` (slskd.yml + apikey chmod 600, owner 99:100, downloads/, incomplete/), container `slskd`
  (slskd/slskd:latest, bridge, 127.0.0.1:5030 only, --user 99:100, --cpus=0.5 --cpu-shares=2 --memory=512m,
  --restart unless-stopped), template `/boot/config/plugins/dockerMan/templates-user/my-slskd.xml`, line `slskd` in
  `/var/lib/docker/unraid-autostart` (backup `unraid-autostart.bak-20261219-plexamp`). Scripts `$D/slskd-setup.sh`,
  `$D/slskd-run.sh`. Since 2026-12-22 the container, its template (`my-Soulseek.xml`) and the autostart line are named Soulseek. Undo (use the new name): `docker rm -f slskd; rm /boot/config/plugins/dockerMan/templates-user/my-slskd.xml;
  sed -i '/^slskd$/d' /var/lib/docker/unraid-autostart; rm -rf "$D/slskd"`.
- `$D/standin.py` (new; repo copy) and `$D/standin.sh` (new; flock, skips when idle, timeout 900, budget 600 s, daily
  cap 80 tracks, log `state/standin.log`). Undo: `rm "$D/standin.py" "$D/standin.sh"`.
- `$D/run.sh`: image :2 > :1 > alpine; modes standin/test/tracklist; passes SLSKD_KEY/ACOUSTID_KEY by `-e NAME`.
  Undo: `cp run.sh.bak-20261219-1239 run.sh`.
- `$D/Dockerfile`: + chromaprint nodejs, yt-dlp[default] ytmusicapi mutagen. Undo: `.bak-20261219-1239`.
- `$D/discover.py`: (1) 12:39 sync_playlist adds a requested placeholder's stand-ins after its "Downloading" track
  in album order and re-orders the playlist; (2) 12:50 `ensure_monitored()`: the pass after a like monitors the
  artist (monitorNewItems stays none) + the requested album and starts one AlbumSearch (flag `monitored_ok` in
  placeholders.json); the existing-artist path now also monitors the artist; (3) 13:05 `placeholder_disliked()`: a
  dislike on a requested placeholder's own track/album drops it + blocklists the artist (Lidarr untouched). Undo:
  `cp discover.py.bak-20261219-1305 discover.py` (drops 3), `.bak-20261219-1250` (drops 2+3), `.bak-20261219-1239`
  (drops all). (4) 13:48 ratingKey fix (md5 351f059f79753957c28fb03316b0df26; repo copy identical). Undo of 4 only:
  `cp discover.py.bak-20261219-1348 discover.py`. (5) 15:57 test flag `build NAME --test` (md5 4b2d9028...). Undo of 5
  only: `cp discover.py.bak-20261219-1558 discover.py`. (6) 16:12 verifier fixes F2-F5 (md5 5d3a85fe...): F2 visible
  placeholder whose artist is in Lidarr (MBID or name) or has a non-"Request - " album in Plex -> state dropped,
  `dropped_why`, remove() (folder + scan; playlist entry goes at the sync), no blocklist, no request (a like still wins
  and requests); F3 suggest(), scan() and sync_playlist() each in try/except with one log line; F4 like-time retitle in
  its own try, `retitled` flag, retried each tick while state requested and the title reads "Like to get" (one title
  read per requested placeholder until confirmed); F5 one "tick: N shown (R requested), D/3 requests today, actions:
  ..." line per watch run in log.txt. Undo of 6 only: `cp discover.py.bak-20261219-1612 discover.py`.
- `state/standin.json`: 16:09 "Lemon Drop" (admin 10, test) removed from Pistol Annies' ratings (F1). Undo:
  `cp state/standin.json.bak-20261219-1609-f1 state/standin.json` (and admin rating 10 on 1069991 via arate.sh).
- Plex: 16:09 admin rating on stand-in 1069991 cleared (-1) (F1).
- `state/daily.json`: 2026-12-19 count 3 -> 1 at 15:57 (test requests not counted). Undo:
  `cp state/daily.json.bak-tests state/daily.json`.
- User Script `/boot/config/plugins/user.scripts/scripts/Plexamp request watcher/script` (repo `userscript.sh`):
  starts `standin.sh` detached before the watch. Undo: `cp script.bak-20261219-1239 script`.
- Helpers on Park: `$D/gsnap.sh` (config hashes), `$D/ctest.sh` (case c stream test), `$D/arate.sh` (admin rating
  set/read-back), `$D/state/g-before.txt`, `g-after.txt`, `state/standin-test.json` (+ .out logs), `state/ctest/`.
  Repo copies: `tools/plexamp-request/tests/` (also `lidarr-artist.py`, `carrydry.py`, `dislikedry.py`) and
  `tools/plexamp-request/slskd/` (setup, run, template; no secrets). Undo: rm.
- Lidarr data (not settings): artist 898 Pistol Annies added by the test like (a real request per Dan's order).
  Artist 899 Tracy Chapman added by the resumed test's like (13:25), album 48156 monitored, release grabbed by me via
  the interactive search API (13:39) and imported (13:41; real Plex album 1070156). Undo (if Dan wants it gone):
  Lidarr DELETE /artist/899 (with or without files) - not done, the album is a normal library album now.
- Lidarr queue: 14:02:38 extra grab for Pistol Annies album 48145, 1337x MP3-320 75 MB (hash
  929EA4936B10441E49FFE611B4B00626DF8E9DB6), stuck without metadata. UNDONE 15:58:15 by session decision (queue
  item 1920184959 removed, removeFromClient=true, blocklist=false). The FLAC grab is Lidarr's own, untouched.
- Repo `tools/plexamp-request/tests/lidrel.py`: `V=1` prints hash, leechers, rejections (14:01).
- Lidarr data: artist 900 Bon Iver added by the test like (15:40), album 48162 i,i grabbed by Lidarr itself and
  imported (Plex album 1070318). Third request today (daily cap 3 reached for 2026-12-19). Undo if wanted: Lidarr
  DELETE /artist/900 - not done. Repo `tests/lidhas.py` (artist-in-Lidarr check, new), `tests/lidqdel.py` (remove
  one queue item by download hash, removeFromClient=true, blocklist=false; new).
- Plex: test ratings admin 8 / Eric 6 carried onto 1070158 / 1070157 and cleared again at 13:51 (nothing left).
  standin.json a738bdf1 got the two ratings by a one-off backfill (backup `state/standin.json.bak-backfill`; the
  entry is closed, nothing to undo). `state/g-after3.txt` (hashes).
- Repo `tools/plexamp-request/tests/`: `lidrel.py` (interactive search list/grab), `prow.py` (Prowlarr search),
  `lidq.py` (Lidarr queue/history of one artist). Park /tmp copies removed 13:57.
- Blocklist reset after test e (backup `state/blocklist.json.bak-test-e`).

## Tests
| case | result | evidence |
|---|---|---|
| a placeholders visible to Eric | PASS | 8 "Like to get" in section 10 as Eric; playlist 1069793 🔎 Discover 8 items (12:4x) |
| b YouTube + check + Soulseek fallback | PASS | test mode, Hell on Heels: 8 tracks YouTube ATV, AcoustID match; forced-bad 2+5 -> Soulseek mp3 320/256 (one peer Rejected -> next), len within 1 s, AcoustID match; tags (title/artist/album "Request - ..."/track n/11/disc/comment/cover) verified |
| c stand-ins play in Plex, album order | PASS | album 1069764: Downloading idx 1, stand-ins 1069990-1069999 idx 2-11; as Eric direct part 1 MiB aac 44.1k 2ch, universal transcode 3.9/3.1 MB mp3 in 25 s (1069990, 1069994) |
| d like -> request -> stand-ins -> playlist | PASS | 12:42 like; 12:45 artist 898 added; 12:55 monitored + AlbumSearch -> grabbed; 12:50-12:52 10/10 stand-ins (YouTube); 12:55 playlist +10 in album order after "Downloading" |
| d rating on a stand-in = no 2nd request | PASS | 12:56 admin 10 on Lemon Drop stand-in; 13:00/13:05/13:10 no request (daily 1); rating stored for carry; carry dry-run correct |
| d import -> placeholder + stand-ins removed | PASS (Tracy Chapman) | 13:39:23 grab (70 seeders), 13:41:33 imported; 13:46:01 watch "remove: Tracy Chapman (album imported)", folder gone, Plex 1070080/81/94-123 404 by 13:51 |
| d rating on stand-in carried to real track | PASS after fix | 13:50:10 "carried 2 stand-in ratings"; real 1070158 admin 8, 1070157 Eric 6; cleared 13:51. Ratings were collected by a one-off backfill because of the ratingKey bug (fixed 13:48) |
| d playlist after import | PASS | 13:51 playlist 18 items, no Tracy item, Pistol Annies Downloading + 10 stand-ins in album order. Tracy was never in it (same bug) |
| d ratingKey-at-like fix end to end (Bon Iver) | PASS | 15:35:12 like; 15:40:38 request with ratingKey 1070300 stored; 15:41:02 request in playlist; 15:50 ratings collected by the pass itself (no backfill); 15:50:21 removed after import; 15:55:06 carried 2 ratings (admin iMi 8, Eric We 6 on real 1070320/1070321), cleared 15:56; stand-ins 404 |
| test flag: test like not counted | PASS (unit) | t2.py: cap reached (daily 3) -> test placeholder requested, daily stays 3, normal one "daily cap 3 reached; waits"; cap free -> both requested, daily 1; log "(test placeholder, not counted)"; build tag + argv filter present |
| F1 test rating cleared | PASS | 16:09 1069991 admin + Eric no userRating; standin.json Pistol Annies ratings {} |
| F2 in-library placeholder dropped | PASS (unit + dry run) | t3: Lidarr-MBID and Plex-real-album artists dropped (folder gone, scan, dropped_why), placeholder-only Plex artist and unknown kept, like wins (request), no blocklist; Lidarr down -> one log line, nothing dropped; dry run "would drop"; live dry run drops none |
| F3 suggest outage | PASS (unit) | t3: suggest raises -> "suggestions failed this pass", sync_playlist still runs, tick line written |
| F4 retitle retry | PASS (unit) | t3: "Like to get" title retitled + flag; "Downloading" title untouched + flag; no more reads after; like with 2 failing retitles -> requested, counted, logged, retried next tick |
| F5 tick line | PASS (unit + dry run) | t3 + Park dry run "tick: 8 shown (1 requested), 1/3 requests today, actions: none (dry run)" |
| e dislike -> drop + blocklist | PASS | 12:45 removed, blocklist ["Lee Ann Womack"] (reset to [] after), playlist -1, Plex item 404 at 12:5x; requested-state dislike predicate tested read-only 13:05 |
| f survives Park restart (config) | PASS (config only, no restart) | */5 cron in customSchedule.cron + schedule.json; slskd RestartPolicy unless-stopped, line 19 in unraid-autostart, my-slskd.xml; images :1 :2 on disk; slskd config 600 on the array |
| g nothing else changed | PASS | gsnap 25 hashes (Lidarr config endpoints, Plex prefs/sections/sharing, cue config/env/template, lidarr config.xml) before 12:22 == after 12:5x == after 13:17; 13:57: 24/25 same, `/rootfolder` moved with its freeSpace (the import), settings fields normal |

## Next
- The ratingKey fix is proven end to end (Bon Iver, 15:35-15:56). Not seen: a full stand-in list in the playlist for
  a request liked before any sync (the import came first); the code path is the Pistol Annies one.
- Verifier findings F1-F5 fixed and deployed 16:12; watch a real like/dislike when one comes for the new paths
  (retitle flag, tick line actions). Run `python3 tools/plexamp-request/tests/unit_watch.py` after any discover.py edit.
- Future test requests: build the placeholder with `run.sh build 'NAME' --test` (same env as the User Script) so the
  like does not count toward CAP_DAILY.
- Playlist after import: by spec it drops the request; liked real tracks live in ❤️ Liked Songs (1069718).
- Pistol Annies: only the FLAC 09F94A07... left in Lidarr's queue (nearly dead; my MP3 grab removed 15:58). Once it
  imports, the same chain runs (below).
- Import check for Pistol Annies: when Lidarr album 48145 (Hell on Heels, artist 898) has trackFileCount > 0, the next
  watch logs "remove: Pistol Annies (album imported)", `discover/Pistol Annies/` is gone, the stand-in pass logs
  "leftover folder removed"/closes the entry and carries the Lemon Drop rating (admin 10) onto the real track
  ("carried N stand-in ratings"), standin.json entry gets `closed: done` and `carried`, playlist drops the 11 items.
  Probe: `tests/lidarr-artist.py` (AID=898) in python:3.12-alpine with lidarr config.xml at /lcfg/config.xml.
