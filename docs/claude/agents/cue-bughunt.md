# Agent cue-bughunt (cue_pipeline: find all bugs and fix)

Task (Dan, 2026-12-21 21:5x): "Use opus 5.6 on extra to work on the cupe pipeline app - find all bugs and fix".
Launched by the session 2026-12-21 21:52 (Opus 5.6, effort xhigh; the harness reports this agent runs as claude-opus-5-5). State, findings, changes with undo, next steps: below.

## Work log
Agent ID: a3b4d2be8cf29c404 (launched 21:54).

Agent: cue-bughunt (Opus, effort xhigh), worktree /home/claude/src/cue-bughunt, branch bughunt-20261221 (from main bd17b54).
Live: container cue_pipeline runs image 97608718a1c3 = guard-20261109-grabhygiene (d5f1f30, same *.py as main).
cue_pipeline:base is gone on Park: tests run on cue_pipeline:latest (no retag/prune).
Read-only helper on Park: /tmp/cue_bughunt_lget PATH (GET only, key never printed).

### 2026-12-21 21:53-21:59 log study (pipeline.log* 12-19 16:37 .. 12-21 21:54)
- 22 ERROR (all strict_import_only refusals, repeats of the same 6 albums), 5,385 WARNING, 0 tracebacks.
- B1 (HIGH, live): re-grab loop. The pipeline's own interactive search grabs a release, a later step rejects or
  discards it with "blocklisted", but no Lidarr blocklist entry exists, so the same release is grabbed again ~daily.
  Lowell Fulson '(Blues) [CD] Lowell Fulson - Reconsider Baby - 1992' hash 853CFCF5...: grabbed 12-19 18:28,
  12-20 06:37, 12-20 20:25, 12-21 20:24; each time split, refused, held auto-discard "removed + blocklisted" at
  19:22 / 21:16 -- the remove log has no "(blocklisted)": its Lidarr queue row was gone (clear_failed_queue_rows drops
  importFailed rows with blocklist=false = Lidarr "downloadIgnored"). Edith Piaf '(chanson) [CD] Edith Piaf - La vie
  en rose - 1998' grabbed via Prowlarr 12-20 02:11, 15:03, 12-21 18:31: Lidarr never grabbed it (no history), its
  queue DELETE blocklist=true answers 200 but blocklists nothing; _reject_wrong_grab logs "blocklisted in Lidarr".
  Lidarr blocklist (GET) has neither release. This is the root cause of cue-test F2 (re-splits).

### 2026-12-21 21:59-22:16 bug list (ranked by impact; cue-test findings taken in from docs/claude/agents/cue-test.md)
1. B1 HIGH (live) re-grab loop above; = root cause of cue-test F2 for re-grabbed releases. FIXED, commit f7bf7ef.
2. B1a HIGH (live, new) the isearch rankers ignore Lidarr's own `rejections` ("Release is blocklisted"); a grab
   through the API does not check them. Evidence: Lidarr history (GET, last 3,000) vs blocklist (2,465 entries): 27 of
   271 grabs since 12-20 14:54Z were titles already blocklisted; 7 releases, all cue-isearch via Lidarr /release:
   Shaggy Discography (12-20 18:52), Boz Scaggs Silk Degrees (20:06), Counting Crows This Desert Life (20:11),
   Macy Gray Discography (20:33), The Doors Strange Days (20:58), Atlanta Rhythm Section Truth In A Structured Form
   (21:38), David Guetta 7 (22:59). FIXED with B1 (f7bf7ef).
3. B2 MEDIUM (live, new) artist-scope match counted the tracker's genre tag as the album name: Fulson's only gap is
   45299 'San Francisco Blues' (0/12); '(Blues) [CD] Lowell Fulson - Reconsider Baby' passed the album-ident guard on
   'blues' from '(Blues)' with ratio 0.50 >= live floor 0.45 (ISEARCH_MIN_TITLE_RATIO=0.45 in webui_overrides; code
   default 0.55). Lidarr attached the grab to 45291 'My Baby' (11/11). (Earlier lead "took Reconsider Baby for My
   Baby" was this.) FIXED, commit d84e542.
4. B3 LOW (code) _reject_wrong_grab removed through Lidarr's queue delete with removeFromClient=true (checks neither
   category nor claims; HANDOFF: never used) and called any 200 "blocklisted in Lidarr". FIXED with B1 (f7bf7ef).
5. F1 MEDIUM (live, cue-test) settle_pending_purges: command_status() None on a 404 -> purges 520878, 550416,
   550417 pending forever, 192 lines/72 h. FIXED, commit 8b28cf8.
6. F3 (cue-test) NOT A BUG: lifecycle hands a kept torrent over to held after lifecycle_hand_over_days (default 3,
   main.py:1013); that is the end state. Every torrent cue-test listed was grabbed under 3 days before (Safri Duo grab
   ts 1797759067 / 1797886051; Hans Zimmer imported 12-20); "NOT removing" repeats on the re-check throttle (~3-8 h).
   The log window (12-19 16:37 .. 12-21) is too short to show a hand-over. No change.
7. F4 LOW (cue-test) cue_parser quirks. FIXED, commit 9e99537 (unquoted FILE, quoted values whole, MODE/CDI data
   tracks skipped). HTOA (INDEX 00 before track 1) stays dropped by design; duplicate TRACK numbers already handled.
   _heal_cue_file_reference and _CUE_FILE_RE (twin-cue deletion) still read quoted FILE lines only (left
   conservative on purpose).
8. F2 (cue-test) = B1. The only same-folder repeats were Piaf 'La Vie En Rose': Prowlarr re-grabs at 12-20 02:11,
   15:03 and 12-21 18:31, each after a "Grab target ... blocklisted in Lidarr" removal (12-19 17:36, 12-20 02:36,
   12-21 18:12). Gary Numan Outland was two different releases; each Straight No Chaser title ran once.
9. W1 LOW-MEDIUM (code, webui security) DNS rebinding beat the POST gate: a page on a public domain that re-points
   its own name to 192.168.1.200 is same-origin to the browser, reads GET /api/token and POSTs with Origin == Host
   (e.g. /api/library/delete, /api/settings, /api/restart). No reverse proxy on Park (checked 22:2x; port 8830 on
   0.0.0.0). Path guards (converter.LibraryTree._safe_rel, make_dest_folder, _player_path) checked: OK. FIXED,
   commit 607ab2a.
10. L1 LOW (live) while the Lidarr breaker is open, list_albums_for_artist / list_all_albums / queue_list warned
   per refused call: 2026-12-20 00:00-06:00 1,302 lines from cue-library-audit, 358 cue-harvest, 49 held-curator,
   13 purge-imported, 27 cue-qbt. The audit already skips those artists and marks the pass incomplete (no wrong
   decision): log spam only. FIXED, commit 64c6b56.
11. Leads still open (not fixed): qBittorrent filePrio 404 (24 in 72 h) on torrents that existed (e.g. Eros
   Stilelibero removed right after); qBittorrent documents 404 as "torrent hash not found" (WebUI API 5.0 wiki); the
   cause needs a non-GET qBittorrent call (login POST), which the brief forbids. Impact LOW: pictures/owned files
   keep downloading. qbt login failed (17; connection errors, likely the VPN container restarting). ManualImport
   non-terminal (20). Per-album ranker has no album-ident guard (ratio only). The audit asks list_albums twice per
   artist (two warnings with the same artist ~1 ms apart).

### Fixes (branch bughunt-20261221, local commits only; undo = git revert the commit, or after a deploy redeploy
### guard-20261109-grabhygiene / 97608718a1c3)
- f7bf7ef B1/B1a/B3: new release_memory.py (rejected_releases.json beside sweep_ledger_file = /config; hash/guid/title
  key, 365-day TTL, caps 5,000 rejected / 2,000 grabs, atomic write). _remove_torrent remembers every blocklisting
  removal and logs "(blocklisted)" only when Lidarr grabbed it (grabbed_download), else "(not on Lidarr's blocklist
  -- ...; remembered as rejected by the pipeline)". _rank_releases / _rank_artist_releases skip "on Lidarr's
  blocklist" and "rejected by the pipeline before (hash|guid|title)" and log "skipped N release(s) already rejected".
  Every grab path (album, Prowlarr fallback, artist fill, assembly) notes hash -> guid/title. _reject_wrong_grab goes
  through _remove_torrent. Assembly ranking does not consult the memory (deliberate). Tests: tests/test_release_memory.py
  (9; before the fix 5 fail). Fixtures updated: test_wrong_grab (now expects queue delete (5, False, True) + qbt
  removal), test_redundancy (binds _remember_rejected/_release_memory). Full suite after: Ran 758, OK.
- d84e542 B2: the album-ident guard in _rank_artist_releases reads the title without its leading tag(s)
  (_GENRE_PREFIX_RE). Tests: tests/test_artist_scope_genre_tag.py (3; before the fix 1 fails, 2 controls pass).
- 8b28cf8 F1: lidarr.command_status() answers "gone" on HTTP 404 (info log, not counted as outage);
  settle_pending_purges judges a gone command by the files (all submitted tracks filed, move mode paths gone ->
  purge; else drop, nothing purged). Tests: tests/test_harvest_command_gone.py (6; before the fix 2 fail).

- 9e99537 F4: cue_parser.file_reference() reads quoted (first to last quote) and unquoted FILE lines (trailing type
  token dropped); _strip_value keeps inner quotes of a quoted value; TRACK nn MODE*/CDI* not appended to cue.tracks.
  Orchestrator's embedded-cuesheet check and companion finder use file_reference. Tests:
  tests/test_cue_parser_quirks.py (7; before the fix ImportError). Related modules (cue_encoding, multi_image,
  pipeline, cue_worker, spent_twin_cue): Ran 53, OK.
- 607ab2a W1: webui._host_allowed(): every GET and POST needs a Host that is an IP literal, a single-label name, a
  LAN/tailnet name (.local .lan .home .home.arpa .internal .localdomain .localhost .ts.net) or a name in env
  WEBUI_ALLOWED_HOSTS (comma-separated, read at start). Else 403 with X-CUE-Refused: host, one warning per name.
  Tests: tests/test_webui_host.py (8; before the fix 4 fail + 3 errors). test_webui + test_webui_host: Ran 17, OK.
- 64c6b56 L1: LidarrUnavailable (breaker open) in list_albums_for_artist / list_all_albums / queue_list logs at
  debug; real failures still warn; failure_generation still counts every refused call. Tests:
  tests/test_lidarr_outage_quiet.py (2; before the fix 1 fails: 43 warnings). With test_lidarr_failures and
  test_harvest_command_gone: Ran 37, OK.

### State (2026-12-21 22:28)
All fixes committed on bughunt-20261221 (6 commits on main bd17b54: f7bf7ef d84e542 8b28cf8 9e99537 607ab2a 64c6b56).
Full suite on Park (cue_pipeline:latest, quiet docker): Ran 784 tests in 75.5 s, OK (749 on main + 35 new). Nothing pushed, deployed or restarted. Park /tmp/cue_bughunt holds the last test copy.

### Deploy watch (for the session, after a deploy)
- No re-grab of Fulson hash 853CFCF5... or the Piaf 'La Vie En Rose' title; "skipped N release(s) already rejected".
- "removed torrent ... (not on Lidarr's blocklist ...)" vs "(blocklisted)" lines; /config/rejected_releases.json
  appears beside sweep_seen.json.
- Harvest purges 520878 / 550416 / 550417 settle ("Lidarr no longer holds import command ... judged by the files");
  the command_status 404 warnings stop.
- The WebUI still opens at Dan's usual address. If it answers 403 "refused: ... not an IP address or a LAN name",
  add that name to WEBUI_ALLOWED_HOSTS in the container's env.
- Next Lidarr outage: one "Lidarr is not answering" warning, not hundreds of list_albums lines.
- Undo: redeploy guard-20261109-grabhygiene / 97608718a1c3 (or git revert the commit of the one fix at fault).

### Next
cue-test Phase 2 verification of the branch (session's call). Open leads in item 11.
