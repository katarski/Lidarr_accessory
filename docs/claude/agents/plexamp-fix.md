# Agent plexamp-fix (Sonnet 5.5 high), started 2026-12-19 20:37

## Task (Dan's words)
"In discord - is the new plexam functionality works for every logged in user?"; "Where can I go check for the related artist? It should not be downs loaded imidiately because it will blow my library. Just offer 5 songs"; "Then the 5 songs can be downloaded from YouTube. But I want it done quickly."; "make sure to test your work for everythign I am requesting for plex"; "how do I test the plex thing? i need to see an artist that I dont have, I wanna trigger the yourube download" (Dan tests from his own account tonight).
Brief: fix verifier findings F1 (day cap stalls downloads), F2 (playlists/ratings only for Eric), F3 (tokens in ps), F5 (playlist churn), F4 (disk numbers) in tools/plexamp-request, test, deploy to Park with FILE.bak-20261219-fix backups. No commits.

## State (20:48): all five fixed + short-folder fix, tests pass, DEPLOYED on Park (last 20:45). All 20 suggestion folders have >=5 songs (431 MB incl. Pistol Annies).
Park folder: /mnt/user/System Backups/Mac/plexamp-request/. Deployed md5 (first 8): discover.py af12f817, standin.py c3a287c6, standin.sh e1d02b32, run.sh 10463e07. Tests: tests/unit_watch.py, unit_related.py, unit_fix.py (new) ALL PASS before deploy.

## Changes
- F1 standin.py: STANDIN_DAILY (now 300, only REQUESTED-album fills). Preview songs (5 per suggestion) use their own counter: safety limits STANDIN_PV_PASS=60 songs per pass and STANDIN_PV_DAILY=400 per day (state/standin.json `_daily_pv`); STANDIN_PAR stays 3; quiet nice/ionice container unchanged. standin.sh STANDIN_DAILY=300.
- F2 run.sh: PLEX_USERS = Eric, admin (Dan), then every other shared user from plex.tv /api/servers/MACHINE/shared_servers (accessToken per shared/managed user; Eric and admin keep indexes 0,1 because standin.py stores carried ratings by index). discover.py: seeds/liked/recent per user token; sync_playlist builds "Discover" and "Fans also like <seed>" in EACH user's own account, from that user's own seeds; one user's failure does not stop the others. Ratings (like/dislike) are read for all 4 tokens (verdict loops USERS).
- F3 run.sh: secrets (PLEX_ADMIN, PLEX_USERS, LIDARR_KEY, SLSKD_KEY, ACOUSTID_KEY) now go through `--env-file <(printf ...)` (a pipe, /dev/fd/63; no file on disk, no token on the command line).
- F5 discover.py: user_playlists(): Discover is permanent (never deleted, even with 0 suggestions); a "Fans also like X" playlist is updated in place, created for a user's top PL_SEEDS seeds, kept while X is still any seed of that user (PL_MAX=12 cap), retired only when X left their likes/plays; never deleted just because it dropped from the top 5.
- F4: real size ~21 MB per suggestion artist (AAC 128k + cover; Shawn Colvin 32 MB), 20 suggestions ~ 400 MB (407 MB measured 20:43 incl. Pistol Annies' 11-song requested fill); the 16 MB / 320 MB in plexamp-related.md are superseded by this note. Not tuned (PREVIEW stays 5).

## Evidence (live, Park, 20:39-20:45)
- F3: ps -eo args during a running standin AND watch container: docker line shows `--env-file /dev/fd/63`; hits for the Plex admin token and the Lidarr key in ps: 0 (3 samples, grep without self-match).
- F1: standin pass started 20:39 with the old day cap long used up: Heather Nova, Maddie & Tae, Ciara ... filled continuously (log standin.log), no stall; 20:43 all 20 suggestion folders had 5 songs except Blake Shelton (running) and Sugarland (4).
- F2: PLEX_USERS carries 4 distinct tokens (counted). Through the API as each user: Dan (admin) Discover 90 items + 3 Fans playlists; Eric 90 + 5; Pepi_Spasowa 90 + 0; pepispasova 90 + 0 (Pepis have no plays/likes of their own -> no seeds -> Discover only). Test rating 3 stars (6) set on a Discover song as each of the 4 users, read back "6.0" with the same user's token, then cleared (restored none). Unit: a like from the 4th user is read by verdict().
- F5: unit_fix.py (seed pushed down keeps its playlist, unchanged input changes nothing, left seed retires, Discover survives empty).

## Undo
For f in discover.py standin.py standin.sh run.sh tests/unit_related.py in the Park folder: `cp -p $f.bak-20261219-fix $f` (rm tests/unit_fix.py). State additions are harmless: state/standin.json `_daily_pv`. Playlists created for Dan/Pepi accounts: delete via DELETE /playlists/ID with that user's token (titles "🔎 Discover", "🎧 Fans also like *"). Note old code only serves Eric, so after an undo the other users' playlists go stale.

## Open / notes
- Pepi accounts: ratings are read but none exist; a real like from them was not tested live (would add a Lidarr album): covered by unit test + rating read-back.
- Another Park job (HA helper /tmp/bw_cmd.sh via sshpass) shows a password on its docker command line in ps; not ours, not touched.
- Park load avg ~11 during fills.
- Extra fix 20:44: select_preview treats a "failed" song (no source passed) as gone and picks the next song of the album (Sugarland sat at 4 songs); unit_fix.py covers it; Sugarland filled to 5 at 20:45. Undo: standin.py.bak-20261219-fix (before this and F1).
