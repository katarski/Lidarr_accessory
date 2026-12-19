# Plexamp listening and recommendations (topic handoff)

Topic: Plexamp on Dan's phones with Plex as the streaming server and the supporting containers on Park (cmdarr,
music-assistant, lidarr, cue_pipeline). Not the hackintosh. Log: `docs/claude/progress.md` (newest first).
Agent notes: `docs/claude/agents/plexamp-taste.md`.

## Dan's open orders
- **2026-12-19 19:0x (Dan): "There no like or dislike and there's no related artirs like Spotify. This is stupid solution"** (after the Discord note that likes/dislikes are pressed on the Discover placeholders). Two gaps: (1) Plexamp shows no like/dislike buttons in its default 5-star rating mode; the forums say Settings > Appearance > Rating System > One Star turns the player's star into a like / dislike / don't-care toggle (unverified, forums.plex.tv 343147, 899526); the watcher already reads 4-5 stars as like (>=8) and 0.5-1 star as dislike (<=2). (2) No Spotify-style related artists: Plex lists similar artists only when they are in the library, and the Discover playlist with 8 spoken placeholder tracks is not a browsing experience. Goal: related artists for any artist the listener plays or likes, browsable inside Plexamp, each with real playable songs (stand-ins), keep with a like, drop with a dislike. State: agent plexamp-related (Sonnet high) started, notes `docs/claude/agents/plexamp-related.md`. Dan 19:1x (screenshots): his Plexamp is in 5-star mode, the track menu has "Show Similar Tracks" and no similar-artists entry. Dan 19:1x: "Ten riddle me this idiot - why if I do t like that particular song but I like the artist?!" -> a song dislike drops only that song (another of the artist comes up), an album dislike that album, the artist is blocked only by an artist-level dislike; artists blocked by a song dislike get unblocked. Dan 19:1x: "Related artist- that's where the magic os" -> related artists are the main deliverable. Dan 19:1x: "Maybe there should be indexing done? Or delayed artists in my library and offered as suggestion" -> design: a related-artist index (Plex Similar + Deezer related + MusicBrainz) refreshed on plays/likes/new artists; related artists added to the library as suggestion artists with stand-in songs (real album after a like), so Plex's own artist pages and Similar Tracks show them; own folder/label, undo. Dan 19:2x: "Where can I go check for the related artist? It should not be downs loaded imidiately because it will blow my library. Just offer 5 songs" -> 5 stand-in songs per suggestion artist, album only after a like, cap on suggestion artists; the report names the exact place in Plexamp. Dan 19:2x: "Then the 5 songs can be downloaded from YouTube. But I want it done quickly. Also setup sometime g to update the YouTube downloader when a new version is reallosed. Trigger, not listenenr" -> 5 songs from YouTube in parallel (Soulseek fallback), time to playable measured; yt-dlp upgrade triggered by each download run (latest-release check) and by an extractor failure (upgrade + one retry), persistent across container recreation, logged with rollback. Dan 19:4x: "Deploy the HA fine tuning only" / "The rest should keep working!!!": the wrap-up was for the HA assistant only; plexamp-related keeps working on its full brief (tested deploy allowed).
  **19:5x STATE (agent plexamp-related, docs/claude/agents/plexamp-related.md): LIVE on Park.** Where it shows (checked through the Plex API as Eric): an artist page's Similar Artists row (e.g. Miranda Lambert -> Carrie Underwood, Pistol Annies); a suggestion artist holds album "Request - <album>" with 5 real songs (YouTube first, Soulseek fallback, checked by duration/title/AcoustID); playlists "🔎 Discover" and "🎧 Fans also like <artist>", also under Home -> Recent Playlists. Index: Plex Similar + Deezer related for artists Eric and Dan like or play; cap 20 suggestion artists (~16 MB each, ~320 MB); 5 songs each, 3 downloads in parallel (Carrie Underwood 1 min 39 s, Shawn Colvin 2 min 19 s via Soulseek). A like at any level -> Lidarr album; a song dislike deletes that song and brings a replacement; an album dislike drops that suggestion; only an artist dislike blocklists; untouched suggestions are replaced after 10 days. yt-dlp: GitHub release check per watcher run (trigger), upgrade into a mounted folder, one forced retry on an extractor error; 2026.12.12 is the latest. Tests unit_watch 20/20, unit_related pass. Open: a live like and song-dislike test, the yt-dlp upgrade surviving a container recreation, the playlists in Dan's own account (built as Eric), Show Similar Tracks does not include stand-ins (not sonically analysed); a verifier when a slot frees.
  **20:5x verify-plexamp PASS WITH FINDINGS (docs/claude/agents/verify-plexamp.md); plexamp-fix (docs/claude/agents/plexamp-fix.md) fixed and deployed F1-F5:** previews no longer wait on the day cap (own limits 60/pass, 400/day; album fills cap 300), an unobtainable song is replaced by the next one (all 20 suggestions had >= 5 songs at 20:47); every user (Eric, Dan, both Pepi) gets their own "🔎 Discover" (90 songs each) and "🎧 Fans also like" (Eric 5, Dan 3, Pepi 0: no plays/likes yet) and every user's ratings are read (test rating set/read/cleared as each); tokens via --env-file from a pipe (0 hits in ps); Discover never deleted, Fans-also-like updated in place (retired only when the seed leaves, max 12/user); ~21 MB per suggestion (~431 MB with Pistol Annies' album). Open: a live like from a Pepi account (unit test only). Undo: plexamp-fix.md.
- **2026-12-19 10:43 (Dan): start a separate Opus agent on these comments** (a listener's comments Dan passed on): "well,
  playlists for one. another thing, spotify has "liked songs" which make a more personal smorgasboard (ut i also think
  its algo then curates music better catered to you. so like, a song make cross-populate a vibe more than their artist,
  because like a whitney pop hit is going to be different than a whitney deep track power ballad, do u understant the
  theory there? i rate songs on plexamp hoping to contribute but i dunno if that helps any". Dan: "THis is related to
  plexamp usage on my phones in connection wiht plex, cmdarr, music assistnt, lidarr, cue_pipeline where plex is the
  streming tool and the ohter containers are supporting it. this has nothing to do wiht hackintosh." State 2026-12-19 10:49: answered and
  built (agent plexamp-taste done, notes `docs/claude/agents/plexamp-taste.md`); reported in chat. Open only: the cmdarr
  Daylist (needs Dan's cmdarr sign-in; the API takes a session or an API key whose hash only is stored).
- **2026-12-19 10:55 (Dan): discovery with a request trigger in Plexamp.** On "Aurral or cmdarr's Last.fm discovery pick
  similar artists ... Suggestions show up only after the download": "can we anebale thsi, but I wish there was a
  triggeer adn reflection on plex/plexamp to trigger the download, otheriwse there will be who knows how many things
  that are downloaded without being requested". Goal: suggested artists not in the library are visible in
  Plexamp first; a download starts only when the listener asks for it there. State 2026-12-19 11:12: LIVE (agent
  plexamp-request designed it, notes `docs/claude/agents/plexamp-request.md`; session hardened and deployed it). Open:
  first real like -> Lidarr add -> import -> placeholder removed is untested until Eric or Dan likes one; how it looks
  in Plexamp is not seen from here.
- **2026-12-19 12:12 (Dan): full-song stand-in until the requested album is downloaded.** "will it be better if it extracts a
  youtube audio quicly of the track until the track/album is downloaded"; after the options (YouTube, Soulseek, Deezer
  30 s): "lest do youtube then. Make sure to check your work and if it doesnt match - I guess do souleek. honeslty - do
  the primary as to whicever you belevie will deliver results closest to my request and use the otherwone as a
  fallback"; then "make sure to test your work for everythign I am requesting for plex". Decision: YouTube primary
  (fastest per track, album versions via YouTube Music "Topic" uploads), each file checked (duration, title/artist,
  fingerprint) before it shows; Soulseek (slskd) per track when YouTube has no match or the check fails. Every part of
  the Plex feature gets a real test on Dan's Plex (placeholder, stand-in playback, like -> Lidarr -> import -> removed,
  dislike -> blocklist). State 12:12: agent plexamp-standin started (notes `docs/claude/agents/plexamp-standin.md`). State 16:00: stand-ins (YouTube primary, Soulseek fallback) live; like -> Lidarr -> import -> placeholder removed -> stand-in ratings carried PROVEN end to end twice (Tracy Chapman 13:24-13:51, grab->import 2 min 10 s; Bon Iver i,i 15:35-15:56 after the ratingKey-at-like fix of 13:48, no backfill); dislike -> blocklist tested 12:42 and 13:05. Test placeholders are built with `run.sh build 'NAME' --test` (not counted in the daily cap); today's count reset 3 -> 1 after the two tests. Imported albums do not join "🔎 Discover" (spec: it follows placeholders); liked real tracks show in "❤️ Liked Songs". Pistol Annies waits on its slow FLAC torrent (the agent's extra MP3 grab removed 15:58). Tracy Chapman and Bon Iver stay in the library from the tests. Verifier next.

## Now
- Containers on Park (read 2026-12-19 10:43): plex (linuxserver), cmdarr (ghcr.io/devianteng/cmdarr:develop), music-assistant,
  lidarr, cue_pipeline. cue_pipeline rule: only the pipeline fixes things (top-level HANDOFF.md).
- The listener is Eric (managed Plex Home user, account id 557026927): 153 rated tracks (129 liked = stored 10,
  7 disliked = stored 2), 1,739 plays. Plexamp like = 5 stars; ratings above 2.5 stars bias Radio and smart shuffle,
  Library Radio drops low-rated tracks; ratings do NOT make sonically similar tracks likelier, Mixes and Guest DJ ignore
  them (Elan Feingold on forums.plex.tv, checked 2026-12-19). Sonic analysis is per track (Music 99.97 % analysed,
  Classical 0 of 5,081).
- Built 2026-12-19 10:47 as Eric: smart playlists 1069718 "❤️ Liked Songs" (track.userRating>>=4, newest rated
  first, 146) and 1069719 "❤️ Liked, not lately" (+ not played for a month, random, 54). Undo: as Eric
  `DELETE http://192.168.4.6:32400/playlists/1069718` (and 1069719).
- cmdarr (Park :8081, br2.2 192.168.4.205): "[Cmdarr] [Eric] Local Discovery" runs nightly 02:00 fine
  (top_artists_count 1). Failing every night: discovery_lastfm (no Last.fm key), new_releases (Lidarr key empty in
  cmdarr), artist_events (no event keys), library_audit (/music not mounted). Keys are Dan's to enter.
- **Request-gated discovery (live since 2026-12-19 11:12)**: code `tools/plexamp-request/` (copy on Park
  `/mnt/user/System Backups/Mac/plexamp-request/`, state in its `state/`: placeholders.json, blocklist.json, daily.json,
  log.txt, cron.log). Unraid User Script "Plexamp request watcher" every 5 min (flock, timeout 25 min, docker image
  plexamp-request:1 quiet). Suggestions = Plex's own `Similar` artists of the artists Eric/Dan liked, minus Lidarr +
  Plex + blocklist. One spoken placeholder track per artist ("Like to get ALBUM", most popular studio album by Deezer
  top tracks + Lidarr metadata ratings) in `plexamp-request/discover`, which is a second folder of the Music library
  (section 10, added 2026-12-19 11:12 by API with both locations; outside Lidarr's root and cue_pipeline's mount). Eric's plain
  playlist "🔎 Discover" follows the placeholders. A like (track, album or artist; Eric or Dan) -> Lidarr adds the
  artist with only that album monitored, monitorNewItems none, quality profile 1, metadata profile 3, search started;
  track retitled "Downloading ALBUM..."; removed when the album has files, or after 14 days without import. A dislike
  -> removed + blocklisted. Caps: 8 shown, 3 requests a day. Visible to every account that shares Music (Eric, Dan,
  both Pepi accounts). THE RULE: these adds are listener requests by Dan's order of 10:55, not hand repairs;
  download/import stay the pipeline's. First placeholders: Carrie Underwood, Shawn Colvin, Natalie Merchant, Lee Ann
  Womack, Pistol Annies, Carly Pearce, Maren Morris, Ashley McBryde.
  Undo: delete the User Script (schedule.json + customSchedule.cron backups `*.bak-20261219-1109-plexamp`, then
  `update_cron`), remove the discover folder from Music (PUT /library/sections/10 with only /All Media/Audio/Music),
  `rm -rf` the discover folder, delete Eric's "🔎 Discover" playlist; artists added are in state/log.txt.
- Staged: cmdarr Daylist for Eric (New Command -> Daylist, account Eric; singleton, none exists); optional
  top_artists_count 1 -> 5; optional sonic analysis of Classical (heavy, only if Eric listens to it).
