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
