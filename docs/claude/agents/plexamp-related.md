# Agent plexamp-related (Sonnet 5.5 high), started 2026-12-19 19:05

## Task (Dan's words, 2026-12-19 19:1x)
"There no like or dislike and there's no related artirs like Spotify. This is stupid solution"
Later orders relayed by the coordinator:
- "Ten riddle me this idiot - why if I do t like that particular song but I like the artist?!" -> a song/album dislike must not blocklist the artist; only an artist-level 0.5-1 star does.
- "Related artist- that's where the magic os": related artists are the main deliverable.
- "Maybe there should be indexing done? Or delayed artists in my library and offered as suggestion".
iPhone screenshots 19:04 (facts only): Dan's Plexamp is in 5-star mode (no heart/thumbs); track menu has no like/dislike and no similar-artists entry; it has "Show Similar Tracks".

## State
19:05 read handoff/notes/code. 19:1x design + code + unit tests written in the repo (not committed). Deploy to Park pending (see Next).

## Findings (measured 2026-12-19 on Dan's Plex, Eric's token)
- Rating: 5-star mode stores userRating 0-10 (half star = 1, 1 star = 2, 4 stars = 8, 5 stars = 10). Plexamp's "One Star" like/dislike mode (Settings > Appearance > Rating System) stores like = 5 stars (10), dislike = 1 star (2) (forums.plex.tv t/899526, post 2024-12-21; t/343147 2024-09-08 "Star/No Star/Don't care"; unofficial, no Plex doc found, support.plex.tv 403). Watcher: >=8 like, <=2 dislike covers both modes; 3 stars (6) neutral.
- Home hubs of Eric (/hubs): "Recent Playlists" lists 🔎 Discover + the liked playlists. /hubs/sections/10: Recently Played Music, Recently Added, More by X, More in genre, Most Played ... no "Similar" hub on the section.
- The artist page hub (/library/metadata/ID/related = /hubs/metadata/ID/related) has "Similar Artists" (artist.similar) and "Sonically Similar Artists". Because the suggested artists are real library artists (discover folder in Music), Miranda Lambert's Similar Artists hub already lists Pistol Annies, Carrie Underwood, Carly Pearce, Ashley McBryde, Maren Morris (all suggestion artists) next to Little Big Town; /library/metadata/ID/similar returns 11 artist items. So in-library suggestion artists DO show on the seed's page (verified). Pistol Annies' own page lists Miranda Lambert etc. back. /hubs/metadata/ID/similar is 404.
- Whatever shows depends on the artist being in the library, therefore each suggestion artist must have real songs (previews), else the page shows an artist with only a spoken track.
- Artist-level rating: PUT /:/rate?key=<artist ratingKey>&identifier=com.plexapp.plugins.library&rating=N works and reads back as userRating on the artist item (tested as admin on 1069775, 2 -> 2.0, 10 -> 10.0, cleared with -1 -> none; nothing left). Plexamp's own UI does not show an artist star row in Dan's screenshots; Plex Web's artist page does (not verified here). So the artist-level dislike is possible via API/Plex Web, rare in Plexamp; song/album dislikes are the normal path.
- "Show Similar Tracks" (sonic): stand-in tracks have musicAnalysisVersion None (not analysed yet, 6 h after import), /nearest on a stand-in returns 0; so stand-ins do NOT show in Show Similar Tracks unless Plex's own analysis task reaches them later (not measured further; the live GET on a real track timed out, Park busy).
- Disk: one stand-in song = 2.6-3.7 MB m4a (~3.1 MB average, YouTube AAC 128k); cover 0.15 MB. A 3-song preview artist ~10 MB; 20 preview artists ~200 MB; a liked album's full stand-in set ~35 MB (Pistol Annies, 10 songs).

## Design (built, in tools/plexamp-request/)
Spotify "Fans also like" = Plex's Similar Artists hub on the seed artist's page, filled with real library artists that are suggestions:
1. Seeds = artists the listeners like (rated tracks) + artists they played lately (lastViewedAt, 60 days, top 6 per listener, weight by rank).
2. Index (state/related-index.json): per library artist, Plex's own Similar names + Deezer related artists (keyless), refreshed after 7 days; seeds first, then a few (12) most-played library artists per tick, so the graph widens over the library without downloads. Trigger = the 5-minute watcher (new plays/likes/artists change the seeds at once).
3. Suggestions (cap 20 shown, 6 built per tick): related artists not in Lidarr/Plex, not blocklisted/snoozed. Each = folder discover/ARTIST/Request - ALBUM with the artist's 3 Deezer top songs of the album as checked stand-ins (YouTube first, Soulseek fallback, same checks) instead of a spoken track. They are real library artists in Music, so they show in the seed's Similar Artists hub, in Recently Added, search.
4. Playlists (Eric): "🔎 Discover" = all suggestion songs; "🎧 Fans also like SEED" for the 5 strongest seeds = their suggested artists' songs. Home shows Recent Playlists; pin is Dan's.
5. Likes: song, album or artist >= 8 (4-5 stars; One Star mode like = 10) -> Lidarr request of the album as before (cap 3/day), stand-ins then fill the whole album, removed at import, ratings carried.
6. Dislikes (<= 2 = 0.5-1 star; One Star mode dislike = 2): a song -> only that song is deleted and replaced by the next top song; an album -> that suggestion dropped, album added to state/skipped-albums.json, the artist stays eligible with another album; the ARTIST item -> blocklist. After a request: artist item -> blocklist; album -> drop request suggestion (Lidarr keeps it). Stand-in ratings are not judged (carried to the real tracks).
7. Refresh: a suggestion untouched for 10 days is dropped and the artist snoozed 30 days (state/snooze.json), making room for ones from current plays/likes.
Blocklist before: [] (read 19:10 on Park). Artists blocklisted via a song dislike: none (the earlier test-only blocklist of Lee Ann Womack was reset 12:4x; nothing to unblock). Lee Ann Womack is eligible again (state dropped, no blocklist).

## Later orders (coordinator, 19:2x-19:4x, Dan's words)
- "Where can I go check for the related artist? It should not be downs loaded imidiately because it will blow my library. Just offer 5 songs" -> PREVIEW=5 songs per suggestion artist, never an album before a like.
- "Then the 5 songs can be downloaded from YouTube. But I want it done quickly. Also setup sometime g to update the YouTube downloader when a new version is reallosed. Trigger, not listenenr" -> parallel fetch + trigger-based yt-dlp upgrade.
- A "Wrap it up / deploy nothing" message (19:3x/19:4x) was Dan's order for the HA tuning, cancelled for this agent ("The rest should keep working!!!"); nothing was restored.

## Where Dan sees them in Plexamp (API-confirmed 19:35 as Eric)
1. Artist page of a seed artist (e.g. Miranda Lambert) -> "Similar Artists" row: lists the suggestion artist (Carrie Underwood, Pistol Annies...) among real artists; tap it -> artist page with album "Request - Carnival Ride" holding 5 real songs (Flat on the Floor, So Small, Just a Dream, I Know You Won't, I Told You So). CONFIRMED via /hubs/metadata/737514/related and the library tracks.
2. Playlists tab / Home "Recent Playlists": "🎧 Fans also like Miranda Lambert", "🎧 Fans also like Pistol Annies", "🎧 Fans also like Shania Twain" (Fans also like SEED for the 5 strongest seeds) and "🔎 Discover" (all suggestion songs). CONFIRMED listed for Eric (/playlists). Dan can pin one to Home himself (not an API-checked step).
3. Music library search / Recently Added (suggestion albums are in section 10). Not separately measured.
NOT confirmable from here: how the iPhone app renders any of it (no phone); "Show Similar Tracks" does not include them (stand-ins have no sonic analysis, /nearest size 0).

## Deployed on Park 2026-12-19 19:18-19:27 (works; tests passed first)
Files in /mnt/user/System Backups/Mac/plexamp-request/: discover.py (md5 26461da0...), standin.py (7f611b1b...), standin.sh, run.sh (78070cb5...), userscript.sh + the live Unraid User Script "Plexamp request watcher" (CAP_VISIBLE=20 PREVIEW=5), tests/unit_related.py, tests/unit_watch.py. Tests (local, fake Plex/Lidarr): unit_watch.py 20/20 PASS; unit_related.py all PASS (likes at song/album/artist levels, 4-5 stars; song/album/artist dislike rules; after-request rules; ageing; seeds; index reuse; preview selection + replacement; yt-dlp upgrade/retry; 3-parallel songs). Live: tick 19:21 built 6 suggestions, 19:27 3 more, standin filled 5 songs each.
Measured speed: Carrie Underwood 5 songs checked + in Plex 19:30:10 -> 19:31:49 = 1 min 39 s (3 parallel YouTube); Shawn Colvin 19:31:49 -> 19:34:08 = 2 min 19 s incl. one Soulseek fallback (YouTube length check failed, Soulseek mp3 passed). About 2 min per artist; the first one waited 9 min for the next 5-min tick (my own lock held the tick at 19:25). Park load average was 46 during this (SSH banner timeouts happened before my changes too).
Disk: 5 songs ~3.1 MB each (2.6-3.7) + cover 0.15 MB = ~16 MB per suggestion artist; cap CAP_VISIBLE=20 suggestion artists = ~320 MB total; each liked album then ~35 MB stand-ins until Lidarr imports and the stand-ins are deleted. Aged-out (10 days) and disliked ones are deleted.
yt-dlp: installed 2026.12.12 = GitHub latest (checked 19:25 and 19:30, "is current"); no upgrade has happened yet, so the persistence-on-recreation proof is NOT done with a real upgrade: the mount (YTDLP_DIR=/ytdlp, PYTHONPATH=/ytdlp/lib from host dir plexamp-request/ytdlp) is in place and a recreated container still runs 2026.12.12; the unit test fakes pip. Next: first real newer release or run `./run.sh ytdlp --force` under the standin lock to prove it.
Migration done: the 7 old spoken placeholders (Shawn Colvin, Natalie Merchant, Carly Pearce, Maren Morris, Ashley McBryde, Sara Evans, Carrie Underwood) were dropped without blocklist at 19:17 and rebuilt as 5-song suggestions. Pistol Annies (requested, legacy spoken "Downloading" track + 10 stand-ins) untouched. Blocklist = [] (before and now); no artist was ever blocklisted through a song dislike (Lee Ann Womack's 12:45 drop was a test; blocklist reset; she is suggested again).

## Undo
Code: for f in discover.py standin.py standin.sh run.sh userscript.sh in the Park folder: cp -p $f.bak-20261219-1925-related $f (originals; also .bak-...-ytdlp for standin.py/run.sh, .bak-...-1930-related5 for discover.py); live User Script: cp userscript.sh.bak-20261219-1925-related-liveUS "/boot/config/plugins/user.scripts/scripts/Plexamp request watcher/script". State: state/placeholders.json.bak-20261219-related holds the pre-migration placeholders (their folders are gone: after restoring code, delete the preview entries from placeholders.json, rm -rf their discover/ARTIST folders, and the old code rebuilds spoken ones). Delete Eric's playlists "🎧 Fans also like *" (DELETE /playlists/ID), remove state/related-index.json skipped-albums.json snooze.json, rm -rf ytdlp/. Repo diff: tools/plexamp-request/{discover.py,standin.py,standin.sh,run.sh,userscript.sh,tests/unit_related.py,tests/unit_watch.py} (originals in the scratchpad copies; git diff shows them; uncommitted).

## Next steps
1. Session: commit tools/plexamp-request changes + this note; add the handoff entry (order done: preview suggestions, song-dislike rule, index, yt-dlp trigger).
2. Verify with the verifier: a real like on a preview song (4-5 stars) -> Lidarr add, album stand-ins fill, import, preview/placeholder removed; a 1-star song -> only that file removed and replaced; unhandled: F1 (Dan's admin test rating 10 on Lemon Drop will carry onto the real track) still open.
3. Watch Park load (46 at 19:34) while the 20 suggestions fill (STANDIN_PAR 3, STANDIN_DAILY 120/day); lower STANDIN_PAR to 2 if Park chokes.
4. Prove a real yt-dlp upgrade survives recreation when a newer release exists (or --force).
5. Open design points: a like requests Deezer's most popular studio album, not necessarily the album of the liked song; stand-ins are not sonically analysed; the artist-level star exists in the API/Plex Web but not in Plexamp's menu per Dan's screenshots.

## Correction 2026-12-19 20:48 (F4, plexamp-fix.md)
Real disk: ~21 MB per suggestion artist (not 16 MB), ~400 MB for 20 (431 MB measured incl. a requested album's stand-ins). The 16 MB / 320 MB figures above are superseded.
