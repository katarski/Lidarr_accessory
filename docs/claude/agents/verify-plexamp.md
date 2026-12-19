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

## Results
(filled in below)
