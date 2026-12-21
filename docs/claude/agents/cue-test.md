# Test agent cue-test (cue_pipeline: independent bug finding, then verification of cue-bughunt's fixes)

Dan (2026-12-21 21:5x): "Use opus 5.6 on extra to work on the cupe pipeline app - find all bugs and fix"; "Everything you do - dedicate agents to test".
Launched by the session 2026-12-21 21:54 (Sonnet 5.6, effort high). Agent ID: afc8bbe6d740bc383.

## Cases / findings
(Phase 1 done 2026-12-21; evidence copies: Park /tmp/cuetest_log.txt (72h log), /tmp/cuetest_suite.out, probes /tmp/cue_cuetest/probe_cue.py + probe_tm.py. Live /app == repo main modulo CRLF; image guard-20261109-grabhygiene.)

C1 RESULT: 749 tests, OK, rc=0, 77 s. Note: `cue_pipeline:base` image does NOT exist on Park (pruned again; only :latest / :guard-20261109-grabhygiene, id 97608718a1c3) -> the documented test command fails (rc=125); I ran with cue_pipeline:latest. deploy.sh refuses without base (HANDOFF s.1 says re-tag).
C2 RESULT: 0 tracebacks in 72 h (95k lines); restarts=0. See F1-F4.
C3 RESULT: GET / /healthz /api/held /api/assembly(/count) /api/activity /api/progress /api/cpu /api/log /api/convert/options all 200 and fast (<30 ms); bad paths (../, /etc) refused 404/400; no non-GET sent. /api/log ignores ?n (returns 83 KB for n=50; trivial).
C4/C5 RESULT: Lidarr health OK now (queue 6 downloading ok, 19 commands all completed, 479 missing); qBittorrent 66 torrents. Lidarr outage 2026-12-20 01:30 and 05:03 (1789 "breaker open" lines) recovered by itself.
C6 RESULT: cue_parser 35 probes, titlematch fuzz (28 odd strings x 11 functions, incl. 20k-char, emoji, RTL, nulls): no exception, no slow call.

## Findings
F1 (MEDIUM, confirmed live) Pending purges whose Lidarr command record is gone stay pending forever and are polled every pass.
  Evidence: harvest_ledger.json "pending" has 3 entries (cid 520878 Roberta Flack, 550416 Mauro Picotto 'Komodo', 550417 Macy Gray); log: `cue-harvest lidarr: command_status(N) failed: 404 ... /api/v1/command/N` 64x each (192 lines) since 12-19 10:49 and still at 12-21 21:5x. Lidarr keeps only ~19 command records (GET /api/v1/command lists 19), so any command older than a few days 404s.
  Cause: lidarr.command_status() (lidarr.py:1107) returns None on any exception incl. 404; song_harvest.settle_pending_purges (song_harvest.py:990) treats None as "no answer, wait" -> never purged, never dropped.
  Impact: those 3 source folders (move-mode harvest imports) are never purged and never judged; log noise; pending set only grows.
  Fix: distinguish 404 (record gone) from outage: on 404 skip the status check and decide from the files (all submitted tracks have a file + paths left the source -> purge; else drop_pending), or age out pending entries after N days.
F2 (LOW-MED, observation) Permanently failing cues are re-split and re-submitted repeatedly: Edith Piaf - La Vie En Rose "New CUE detected"+full "Processing" 4x in 3 days (12-19 17:32, 12-20 02:30, 12-20 16:57, 12-21 20:26; each 2-5 min, ends "Both Lidarr strategies failed ... strict_import_only"); Lowell Fulson (4x ERROR), also Tiziano Ferro, Straight No Chaser x6 titles, Gary Numan Outland (2x), etc. held_items seen_count up to 10. Source of the re-detect not traced (watchdog on_created/moved after the preserved split folder? or qbt-complete enqueue). Impact: repeated ffmpeg split + ManualImport load for items that cannot succeed unchanged. Fix: remember (cue path + file signature + Lidarr state) of a strict_import_only failure and skip until the album/target changes.
F3 (LOW) 4 lidarr-category torrents sit in qBittorrent state missingFiles at 0 % for 2+ days: Gary Numan - Outland, EP Ray Parker Jr. - Ghostbusters, Johnny Cash - The Man In Black, Safri Duo. Log repeats "lifecycle: NOT removing 'Safri Duo' ... not an album the library holds complete" every ~3 h (10x). By design (keep data for later pass) but no terminal decision for a torrent whose files were moved out; they never leave. Fix: after the hand-over period (lifecycle_hand_over_days) remove missingFiles torrents with no data left (qBittorrent has nothing to keep).
F4 (LOW) cue_parser quirks (pure, reproducible with /tmp/cue_cuetest/probe_cue.py):
  a) unquoted FILE (`FILE a.flac WAVE`, valid CUE) -> audio_files [] -> "CUE has no FILE reference" (cue_parser.py:496 uses quoted-only regex; same in orchestrator.py:8810/16406). No such cue in the live library (83) or downloads (14), so low.
  b) a TITLE/PERFORMER with inner double quotes is cut at the first inner quote ('Say "Hi" now' -> 'Say ').
  c) hidden track / HTOA: track 1 `INDEX 00 00:00:00` + `INDEX 01 05:00:00` -> start 300 s; the first 5 min (hidden track) are dropped (INDEX 00 ignored); a data track (`TRACK 03 MODE1/2352`) is added as an audio track (start 300 -> end = audio end).
  d) duplicate TRACK numbers and INDEX frames > 74 are accepted silently (trivial).
  e) UTF-16 without BOM and binary garbage -> ValueError "no Ollama fallback" (fine, handled by caller).
F5 (INFO) MusicBrainz 503 "busy": 792 warnings in 72 h across threads despite the 1.1 s limiter and Retry-After backoff (service-side). Lidarr "Read timed out" 469 warnings; handled by breaker. No fix needed.
F6 (INFO, process) `cue_pipeline:base` missing on Park (see C1): the documented test/deploy routine fails until re-tagged.

## Verdict (Phase 1)
Suite green (749/749), no tracebacks, UI healthy, live == main. One real bug (F1, fix in lidarr.command_status/settle_pending_purges), plus loop/leftover issues F2/F3 and minor parser edge cases F4. Phase 2 (verify cue-bughunt's fixes) not started: waiting for the session's branch message.

# PHASE 2 -- verification of branch bughunt-20261221 (6 commits on main bd17b54), 2026-12-21 night
Method: branch tree copied to Park /tmp/cue_cuetest2 (main copy /tmp/cue_cuetest), docker `cue_pipeline:latest`, quiet flags, config mounted READ-ONLY, downloads and library mounted READ-ONLY, Lidarr reached only through a session that raises on any non-GET. Probe scripts: Park /tmp/cuetest_probes/*.py (b1b b1c b1d b2 f1 f4 w1 l1), runner /tmp/runb.sh. Nothing deployed, pushed, restarted, deleted or written to Lidarr/qBittorrent/Plex.

## 1. Full suite on the branch: Ran 784 tests in 74.7 s, OK, rc=0.
(Note: a stray .py of mine in the tree root failed test_startup.test_every_module_imports once; moved out, suite re-run clean. Not a bug of the branch.)

## 2. Per fix, against live data
**B1/B1a (release memory + Lidarr "Release is blocklisted")** PASS.
- Live artist-scope /release answers (GET) for 9 artists, 407 releases, ranked by `_rank_artist_releases` on main vs branch (b1c, diff of the two runs):
  Fulson (gap 'San Francisco Blues'): main ranks 4 incl. `(Blues) [CD] Lowell Fulson - Reconsider Baby - 1992` and `My First Recordings [Arhoolie]`; branch ranks 2 (both gone: Reconsider Baby = Lidarr's "Release is blocklisted", My First Recordings = B2). Fulson all-albums: 8 -> 6, same two gone.
  Shaggy `Discography (26 Releases) 1992-2021`: ranked on main, dropped on branch (Lidarr: "Release is blocklisted"). Atlanta Rhythm Section `Discography (1973-2018) 16 CD`: same. Macy Gray `[SACD-R] The Trouble With Being Myself`: flagged (it ranks nowhere either way). Piaf, Boz Scaggs, Counting Crows, David Guetta: identical ranking on both.
  Everything else ranks as before (Shaggy 16->15, ARS 25->24, Macy 17, Boz 31, Counting Crows 16, Guetta 16): only the listed releases were dropped, good ones still rank.
- All 4 releases flagged "on Lidarr's blocklist" in the live answers are really on Lidarr's blocklist (GET /api/v1/blocklist, 2,465 entries, matched by title key): 4 of 4, 0 not found.
- ReleaseMemory seeded as a live rejection would seed it, on real live results (b1d): Piaf, Fulson, Macy Gray -- a rejection by title (case/spacing variant), by guid: the victim is skipped, all other releases still rank (4/4, 5/5, 16/16). By hash-only: live RuTracker/sktorrent results carry no infohash, so hash alone matches nothing; it works only through note_grab (hash -> title/guid), which every grab path calls (unit tests cover it).
- Piaf 'La vie en rose - 1998' and Fulson 'Reconsider Baby' as seeded unit titles: dropped (test_release_memory, 9 tests, in the suite).
- Not testable live: the current live /release?albumId= (album scope) returns 0 results for every Fulson/Shaggy album (12 s each; artist scope works) -- so the per-album `_rank_releases` was checked only by the unit tests and the code diff, not on live answers.

**B2 (genre tag is not the album name)** PASS with one regression (finding P2-1).
- Live: for gap 'San Francisco Blues' the Reconsider Baby release is refused; `(Blues) [CD] Lowell Fulson - San Francisco Blues - 1969` is still accepted (ratio 1.0).
- 6 real library albums whose name holds a genre word (Aretha Franklin 'Lady Soul', Army of Lovers 'Disco Extravaganza / Army of Lovers', Barbra Streisand 'Classical Barbra', Barry Manilow 'Swing Street', Kenny Wayne Shepherd '10 Days Out: Blues From the Backroads', David Bowie 'Let's Dance'), each in 3 tracker spellings (`(Genre) [CD] A - T - yr, FLAC...`, `A - T (yr) [FLAC]`, `[yr] A - T FLAC`): 18 of 18 accepted, none refused.
- Real albums named only by a genre word are fine (album 'Blues' <- '(Blues) [CD] X - Blues': OK).

**F1 (command gone)** PASS.
- Live GET: command_status 520878, 550416, 550417 -> "gone" (404). Controls: a live command -> "completed"; a never-existing id -> "gone" (same 404; fine).
- File proof on a COPY of the live ledger, purge_leftovers stubbed so nothing can be deleted, real LidarrClient reads:
  520878 Roberta Flack (move, albums 46595/46591: 3+1 tracks all have files, 4 submitted paths all gone, source folder no longer exists) -> proof holds, source gone -> pending dropped, nothing to purge.
  550416 Mauro Picotto 'Komodo' (1 track filed, path gone, source folder gone) -> same, dropped.
  550417 Macy Gray '2007 - Big' (album 1310: all 12 tracks have files in Lidarr, but all 12 submitted paths still exist, source folder exists) -> move-mode proof fails -> "Lidarr did not file every submitted track -- nothing purged", pending dropped, folder kept.
  Result: purged 0, pending 3 -> 0, no deletion; the 404 warning loop (192/72 h) ends.
- Finding P2-2 (LOW): the message for 550417 is wrong. Every track IS filed; what failed is "move mode and the source files are still there". Wording only. Also: once dropped, 550417's folder is judged again by the harvest on later passes (right behaviour; nothing in the branch makes it purge).

**F4 (cue parser)** PASS, all differences explained.
- Every .cue in the live downloads and library (97 files) through old (main) and new parser: 91 identical, 6 differ.
  * 5 differ by one track fewer: 'Fellowship of the Ring' 19->18, 'The Two Towers' 20->19, 'Return of the King' 20->19, 'Backstreet's Back (Jive J2 1617 CAN)' 13->12, 'Celine Dion - Let's Talk About Love' 16->15. Each cue ends with `TRACK nn MODEx/2xxx` (a CD-ROM/DATA track, titles "CD-ROM", "DATA", "Data / - BAD always hold 'shift' key...", INDEX 00 only). The old parser counted that data track as an audio track at 0:00 (the count was wrong); the new one skips it. Correct.
  * 1 differs: 'The Complete Works - CD32' track 2 title '' -> '"Salut, beau jeune..."' (a title with inner quotes; the old one cut it to empty). Correct.
  * 'Amr Diab - Al Leila.cue' fails "deterministic parse ... incomplete" on BOTH parsers (unchanged; not in this branch's scope).
- Unquoted FILE, quotes in titles, data tracks: probe_cue.py cases of phase 1 are covered by test_cue_parser_quirks (7).

**W1 (WebUI host check)** PASS (driven in-process with tests._Server, GET /, /api/token, /healthz and a POST with token, per Host):
- Allowed (200): `192.168.1.200:8830` (Dan's real address), `192.168.1.200`, Tailscale IP `100.109.134.120:8830` (Park's real tailnet IP, `tailscale ip -4`), `park:8830` (Tailscale short name / hostname Park), `park.<tailnet>.ts.net`, `park.lan`, `park.local`, `localhost`, `127.0.0.1`, `cue_pipeline:8830` (docker name), `[fd00::5]`, `PARK` (case), empty Host.
- Refused (403, X-CUE-Refused: host, also on POST): `evil.example:8830`, `192.168.1.200.nip.io`, `192-168-1-200.evil.com`, `192.168.1.200@evil.example`, 5000-char name, `pärk.example`, `.`, `evil.example.` (trailing dot).
- Allowed host + valid token still reaches the handler (POST /api/convert/pause -> 503 "converter unavailable" = the handler's own answer in the test server, not a refusal).
- P2-3 (INFO): `Host: park, evil.example` (comma list) is allowed because only the first item is read; a browser cannot send that, harmless. No reverse proxy / healthcheck on the live container (docker inspect Healthcheck null) so nothing else uses a public name; Dan on any custom DNS name (e.g. a name on his own domain) is refused until WEBUI_ALLOWED_HOSTS is set (documented in the branch notes). Live container left untouched.

**L1 (outage = one warning)** PASS: real LidarrClient pointed at a dead port, 500 x (list_albums_for_artist + list_all_albums + queue_list) = 1,500 refused/failed calls: branch logs 2 lines at INFO+ (the breaker's "Lidarr is not answering" and the first call's failure); main logs 1,501. failure_generation still counts all 1,500 (so the "an outage is not an answer" guards still work).

## 3. Edge cases and findings
P2-1 (LOW, regression from B2, evidence b2.py on main vs branch): the genre-tag strip (`_GENRE_PREFIX_RE`, leading bracket groups) also strips an album name that IS the leading bracket. Album '(Untitled)' <- release '(Untitled) - Some Band [FLAC]', '[Title]' and '(Pronounced Leh-nerd Skin-nerd)': main accepts, branch REFUSES. Real exposure: 7 of 10,233 library albums are wholly bracketed ('[Rammstein]', '[untitled]' x2, '[The Black Album]', '[Love Symbol]', 'pronounced ...', '[Led Zeppelin IV]') -- only hit when a tracker title starts with the bracket instead of the artist. Suggested fix: if the stripped title shares no word with the album name but the unstripped one does AND the stripped prefix equals the album name (norm), accept; or only strip a leading group when its words are not the whole album ident.
P2-2 (LOW): wording of the F1 drop for a move-mode source whose files are still there (see above): say "the submitted files are still in the source" instead of "Lidarr did not file every submitted track".
P2-4 (LOW, design): the rejection memory has no way out except its 365-day TTL; a release the pipeline rejected can't be un-rejected by unblocking it in Lidarr (title key), and a rejection by title blocks every release with that title for a year, e.g. a tracker re-uploading a fixed copy under the same title. Lidarr's blocklist has the same semantics but is visible/editable in its UI; this file (`/config/rejected_releases.json`) is not. Suggest: a line in the README/HANDOFF on how to remove an entry, or an `until` shorter default for title-only keys.
P2-5 (INFO): hash-only rejections need note_grab to have linked the hash to a title/guid (indexer results carry no infohash); grabs made by Lidarr's own RSS (not the pipeline) have no note and are remembered by the queue-row title only.
No other regression found; Piaf/Boz/Counting Crows/Guetta rankings are byte-identical between main and branch.

## Verdict (Phase 2): DEPLOY WITH NOTES
Suite 784/784. B1/B1a, F1, F4, W1, L1 proven on live data; B2 proven with one low-risk regression (P2-1). Watch after deploy (as cue-bughunt wrote), plus: the Macy Gray 550417 source folder stays (harvest re-judges it), WebUI at 192.168.1.200:8830 and the Tailscale IP keep working, a custom DNS name needs WEBUI_ALLOWED_HOSTS.
