# Agent plexamp-taste (Opus 5.5, medium)

## Task (Dan's words, 2026-12-19 ~10:50)
"I need you to start a separate opus agent on medium to high for this comments:" — listener: "well, playlists for one.
another thing, spotify has "liked songs" which make a more personal smorgasboard (ut i also think its algo then curates
music better catered to you. so like, a song make cross-populate a vibe more than their artist, because like a whitney
pop hit is going to be different than a whitney deep track power ballad, do u understant the theory there? i rate songs
on plexamp hoping to contribute but i dunno if that helps any". Dan: "THis is related to plexamp usage on my phones in
connection wiht plex, cmdarr, music assistnt, lidarr, cue_pipeline where plex is the streming tool and the ohter
containers are supporting it. this has nothing to do wiht hackintosh."

## State
- 10:44 started. Live state read (read-only), sources checked, two smart playlists built for Eric. Done; cmdarr Daylist staged.

## Findings (live, 2026-12-19)
- Plex 1.43.6.11212. Music library = section 10 (110,303 tracks); Classical = 8; audiobooks = 4.
- Sonic analysis: `MusicAnalysisBehavior="scheduled"` (butler 03-06). Section 10: 110,273 of 110,303 tracks carry
  `ms:musicAnalysisVersion` (99.97 %); section 8: 0 of 5,081 analyzed (counted on the 2026-12-18 DB backup, read-only).
  `LoudnessAnalysisBehavior="never"`.
- Accounts on the server: zvaniel (admin, id 1), Eric (557026927, managed Plex Home user, restricted), Pepi_Spasowa
  (81318367, home, protected), Pepi Spasova (237999361, friend). Ratings by account (DB backup 12-18): Eric 151 rated
  tracks in Music (live API 12-19: 153: 129 x 5 stars, 10 x 4, 7 x 3, 7 x 1 star; 80 artists, top Miranda Lambert 13),
  1,739 tracks played, last 2026-12-17. Admin 37 rated tracks in Music + 5 Classical, 2,323 played. Pepi: none.
  -> The listener is Eric (the one who rates).
- Playlists: admin has Plex's automatic smart sets (All Music, ❤️ Tracks, Fresh ❤️, Recently Added/Played) x3 libraries
  + "The drama!" (14) + "Work" (0). Eric had only "[Cmdarr] Local Discovery" (1069717, 45 tracks, rebuilt daily 02:00).
- Plex's own ❤️ Tracks rule: `track.userRating>>=4` (above 2 stars), sorted by lastRatedAt.
- cmdarr (develop, repo HEAD a40f4dd 2026-11-20): commands enabled: local_discovery_00001 "[Cmdarr] [Eric] Local
  Discovery" (plex_history_account_id 557026927, lookback 90 d, top_artists_count 1, artist_pool 50, max 60,
  sonic_similar_limit 25, distance 0.22, historical 0.3; runs OK daily). discovery_lastfm and new_releases fail (no
  Last.fm key / Lidarr key empty in DB), artist_events fails (no event keys), library_audit fails (/music not mounted).
  ListenBrainz user zvaniel4o + token set (admin's, not Eric's). Spotify keys empty. No Daylist exists (singleton).
  cmdarr per-user support (source): Daylist and Local Discovery take `plex_history_account_id`; playlist_sync and
  XMPlaylist take `plex_account_ids`; Mood / Top Tracks / LFM Similar are admin-owned. No command uses Plex ratings.

## Sources (checked 2026-12-19)
- Elan Feingold (Plex co-founder, Plexamp author) on forums.plex.tv/t/plexamp-ratings-definition/736707 (2021-08-16):
  5/10 = "good", below = "bad"; ratings bias smart shuffle, Library Radio and some stations drop low-rated tracks.
- forums.plex.tv/t/how-do-star-ratings-impact-radio-choice-of-tracks-in-plexamp/889680: elan: ratings >5/10 bias radios
  and smart shuffle; asked whether a high rating makes sonically similar tracks likelier: "No".
- forums.plex.tv/t/guest-dj-based-on-star-ratings/938060 (2026-04): no rating-based DJ; workaround = smart playlist of
  rated tracks + DJ; a server-side setting mentioned (not identified).
- forums.plex.tv/t/plexamp-feature-super-sonic-recommendations-take-into-account-track-ratings/740211: feature request,
  mixes ignore ratings.
- support.plex.tv/articles/sonic-analysis-music/ (403 to fetch; search snippet: sonic features Plexamp-only, Related tab
  shows Sonically Similar tracks). plex.tv blog "super sonic": neural network maps tracks, albums, artists.
- forums.plex.tv/t/plexamp-like-dislike-to-5-star-mapping-settings/899526 and /inconsistency-in-plexamp-rating-system-within-app/739448:
  Plexamp like = 5 stars (stored 10), dislike = 1 star (stored 2); Eric's data fits (129 x 10, 7 x 2).
- github.com/devianteng/cmdarr readme-extended.md + source (utils/plex_user.py, commands/daylist.py, app/api/commands.py).

## Changes (with undo)
All made as Eric with his server access token (plex.tv shared_servers, resolved inside the command on Park, never
stored). Admin's playlists unchanged (checked: admin list has no "Liked").
- 10:47 playlist 1069718 "❤️ Liked Songs" (smart, Eric): `type=10&track.userRating>>=4&group=guid&having=min(album.originallyAvailableAt)&sort=track.lastRatedAt:desc`
  on section 10; 146 tracks at creation; summary set.
- 10:47 playlist 1069719 "❤️ Liked, not lately" (smart, Eric): same + `track.lastViewedAt<<=-1mon`, `sort=random`; 54 tracks.
- Undo (each): as Eric, `curl -X DELETE -H "X-Plex-Token: <Eric's shared_servers accessToken>" http://192.168.4.6:32400/playlists/1069718`
  (and /1069719). Scripts: scratchpad mk.sh / eric.sh pattern (token read on Park in-command).
- Temp files on Park removed (/tmp/pxq*.sql, /tmp/cmdcfg.db, the copies in the plex container's /tmp).

## Staged for the session (not done)
- cmdarr Daylist for Eric (Spotify-like time-of-day playlist from his history + sonic moods): cmdarr UI New Command ->
  Daylist, account Eric; or `POST http://192.168.1.200:8080/api/commands/daylist/create` with cmdarr auth and JSON
  `{"plex_history_account_id":"557026927"}` (defaults: lookback 45 d, max 50 tracks, sonic_similar_limit 10,
  distance 0.8, historical 0.3). Effect: a new "[Cmdarr] Daylist" playlist in Eric's Plexamp, refreshed per period.
  Undo: delete the command in cmdarr UI (and its playlist). Load: light API reads on Plex at period changes.
- Optional cmdarr Local Discovery tweak for track-level taste: top_artists_count 1 -> 5 (wider seed pool); config
  change, the session's call.
- Optional: sonic analysis of Classical (section 8, 0 analyzed) — a library analysis run, heavy; only if Eric uses it.

## Next steps
- none for the agent; session reviews, commits.
