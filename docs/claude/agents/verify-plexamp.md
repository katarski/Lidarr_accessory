# verify-plexamp (verifier, Sonnet 5.5 high), started 2026-12-19 19:49
Order: Dan 2026-12-19 "There no like or dislike and there's no related artirs like Spotify..." (HANDOFF-plexamp.md 19:0x bullet + 19:5x STATE). Implementer notes: agents/plexamp-related.md.
Method: Plex API 192.168.4.6:32400 (tokens read in memory over `ssh park`, never printed/written), Lidarr via ssh park (docker IP), Park logs. Helper scripts only in the session scratchpad.
Baseline 19:52: Lidarr 831 artists / queue 10 (all non-music-suggestion downloads); Plex Music artists 840, albums 8882, tracks 110980; blocklist []; daily.json 2026-12-19: 2 (cap 3); state backups in Park /tmp/{ph,daily,standin}-verify-base.json; Park load 12-14, RAM 29 GB used of 32.

## Case list
1. Real like (Eric 4-5 stars on a stand-in) -> watcher run -> Lidarr album request, nothing else downloaded.
2. Song dislike (Eric <=2) -> only that song deleted, replacement arrives, artist NOT blocklisted.
3. Album dislike -> suggestion dropped, album in skipped-albums, no blocklist.
4. Artist dislike -> blocklist (undo afterwards).
5. Caps: 5 songs/suggestion, 20 suggestion artists (~320 MB), no full album before a like.
6. Where it shows, for Eric and every other user (Dan admin, Pepi_Spasowa, pepispasova): Similar Artists row, "Request - <album>", playlists.
7. Speed: queued -> 5 songs in Plex; Park load during fills.
8. yt-dlp: GitHub check per run, upgrade into mounted dir, survives container recreation, forced retry on extractor error; restore latest after.
9. Watcher survives a Park docker restart; User Script schedule intact.
10. Side effects: library untouched outside stand-ins, Lidarr queue sane, Park load/RAM, no secrets in logs/repo.

## Results (all run 19:52-20:36, real Plex/Lidarr/Park)
| # | Case | Result |
|---|---|---|
| 1 | Like: Eric 5 stars (userRating 10) on Sara Evans "Coalmine" 19:52:22 | PASS. Tick 19:56:45: "liked -> artist added id 902"; 20:01:35 artist+album monitored, album search started. Lidarr history/queue: no grab for it, no other album touched; Sara Evans folder stayed 5 songs (no full-album download before the like landed). UNDO: rating cleared, Lidarr artist 902 deleted (deleteFiles=false), placeholder reset to visible, daily.json 3->2. |
| 1b | An earlier like already live: admin account rated Carrie Underwood "Flat on the Floor" 10 (not mine) -> 19:47 artist 901 added, 19:51 monitored+search, FLAC album grabbed 18:51Z, imported 20:10 ("album imported", stand-ins removed, rating carried 20:15). Real end-to-end like -> import works. Left as is (not mine). | PASS |
| 2 | Song dislike: Eric 1 star on Ashley McBryde "Behind Bars" | PASS with finding F1. 19:55:49 "only 'Behind Bars' dropped, artist and album stay"; blocklist stayed []; replacement "Creosote" arrived only 20:21 after I ran one standin pass with a higher day cap (F1). |
| 3 | Album dislike: Eric 1 star on Maren Morris "Request - HERO" | PASS. Suggestion removed 19:55:49, album in skipped-albums.json, no blocklist, artist rebuilt with another album ("Humble Quest", 5 songs by 20:2x). |
| 4 | Artist dislike: Eric 1 star on Natalie Merchant artist item | PASS. 20:10:11 "artist rated 0.5-1 star: blocklisted". UNDO: removed from blocklist.json (now []), rating cleared; her placeholder state stays "dropped". |
| 5 | Caps | PASS. 20 suggestion folders (19 + Pistol Annies requested), every one <= 5 songs (Pistol Annies 11 = requested album fill, expected); 3 folders at 0 songs and 2 at 4 wait for the day cap (F1). Size 357 MB incl. Pistol Annies 35 MB = ~21 MB per artist (16 MB claimed; Shawn Colvin 32 MB). CAP_VISIBLE counts the requested artist too. |
| 6 | Visibility, all four accounts (Dan admin zvaniel, Eric, Pepi_Spasowa, pepispasova) | Similar Artists row on Miranda Lambert (Pistol Annies, Carrie Underwood, Carly Pearce, Ashley McBryde, Lee Ann Womack...) is identical for all four: they are library artists in Music, section shared with all. Playlists "🔎 Discover" and "🎧 Fans also like X" exist ONLY for Eric; Dan's account and both Pepi accounts have none. Likes/dislikes are read only for Eric and the admin (Dan) tokens, Pepi's ratings are ignored (F2). |
| 7 | Speed | Monica 5 songs 20:19:41 -> 20:20:51 = 70 s; Ciara 4 songs 62 s; Carrie Underwood 99 s earlier (3 parallel YouTube). Latency is dominated by the 5-min tick plus the day cap (F1), not by the download. Park load average 6-12 in my window (46-48 spikes at 19:34 and 19:58 during fills with 3 yt-dlp), RAM 28.9 GB used of 32 (4.4 GB cache), standin runs nice 19/ionice c3 in a 0.5-CPU container. |
| 8 | yt-dlp | PASS. Under the standin lock: downgrade 2026.12.12 -> 2025.10.22 into the mounted folder (fresh container saw 2025.10.22), `run.sh ytdlp` upgraded to 2026.12.12 via GitHub latest check, a fresh container (= recreation) saw 2026.12.12, updates.log written; restored (prev deleted). Check runs once per standin pass that downloads (log 19:30, 19:42, 19:55, 20:17), NOT per watcher run when idle (standin.sh skips the container when nothing is open) - fine as a trigger. Forced retry on extractor error: unit_related.py ALL PASS (error -> upgrade + exactly one retry, no loop); not provoked live. |
| 9 | Watcher survives a container kill | PASS. There is no persistent container: every run is a throwaway `docker run --rm`. I `docker kill`ed the running watcher container 20:31:12; state json files all valid (atomic .tmp+replace), next tick 20:35:21 ran normally. User Script schedule `*/5 * * * *` intact in schedule.json. A Park docker/array restart not run (no Park restarts allowed). |
| 10 | Side effects | Plex Music artists 840->846, albums 8882->8889, tracks 110980->111034 = only suggestion stand-ins + Carrie Underwood import; Lidarr 831 artists before/after (902 removed), queue 10 unchanged (other pipelines); blocklist []; no Eric ratings left on suggestions; token/API-key strings (Plex admin, Eric, Lidarr, slskd) not found in plexamp-request files or the repo; but see F3. |

## Findings
- F1 (medium) STANDIN_DAILY=120 is used up (121) by the first fill of 20 artists (+replacements, +Carrie's 13 album tracks), so from ~20:03 nothing downloads until midnight: song-dislike replacements, new suggestions and fills stall (Behind Bars replacement took 26 min, 3 folders still 0 songs, 2 at 4). Fix: raise STANDIN_DAILY (e.g. 300) or exempt preview songs and replacements from the cap and count only album fills.
- F2 (medium) Playlists "Discover"/"Fans also like" exist only for Eric; Dan's own account and both Pepi accounts get none (built as Eric, run.sh passes only Eric's token as the playlist owner). Only Eric's and Dan's ratings are read as likes/dislikes, Pepi accounts' are ignored. Suggestions and the Similar Artists row are visible to everyone. Fix: build the playlists per user token (all shared_servers tokens) and read ratings from all of them, or state that it is Eric+Dan only.
- F3 (low) run.sh passes tokens/keys as `-e VAR=value` on the docker command line: visible in `ps` on Park for the run (I saw the Plex admin token prefix in a ps listing). Park is single-admin; fix: `--env-file` on a 0600 file or `-e VAR` without value (env already exported).
- F4 (low) Disk ~21 MB per artist, 357 MB total, vs the 16 MB / 320 MB in the notes (cover + AAC 128k; Shawn Colvin 32 MB). Update the numbers.
- F5 (low) Playlist churn: "Fans also like X" playlists are created/deleted as seeds change ("seed no longer strong", Joan Osborne, k.d. lang, Sheryl Crow deleted 20:10-20:25; Faith Evans, Björk created), so a playlist Dan pinned can vanish; Discover shows +7 -18 swings.
- F6 (info) Stand-in album search for Maren Morris/HERO hit a yt-dlp YouTube Music parse error 19:42 ("Unable to find 'contents'") - fell back, no stall; worth watching with the yt-dlp trigger.
- F7 (info) Carrie Underwood album request came from the admin (Dan) account's 5-star on a stand-in; the daily request cap (3) counted it; today now 2/3.
- Not run: iPhone Plexamp rendering (no phone), a live extractor-error retry, a Park docker daemon restart, a real artist-dislike via Plexamp UI (done via API only), Show Similar Tracks.

## Verdict: PASS WITH FINDINGS
Undo state at 20:36: no test rating left, blocklist [], Lidarr artist 902 removed, daily.json 2, ytdlp lib = latest (2026.12.12), prev removed. One manual standin pass with STANDIN_DAILY 125/135 (cap override for that run only) fetched ~10 songs; no config changed. Park backups of state before tests: /tmp/{ph,daily,standin}-verify-base.json and /tmp/ph-verify-pre-undo.json on Park.
