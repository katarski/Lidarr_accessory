# Agent cue-bughunt (cue_pipeline: find all bugs and fix)

Task (Dan, 2026-12-21 21:5x): "Use opus 5.6 on extra to work on the cupe pipeline app - find all bugs and fix".
Launched by the session 2026-12-21 21:52 (Opus 5.6, effort xhigh). State, findings, changes with undo, next steps: below.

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

### 2026-12-21 21:59 bug list (ranked by impact; cue-test findings taken in from docs/claude/agents/cue-test.md)
1. B1 HIGH (live) re-grab loop above; = root cause of cue-test F2 (re-splits). Fix: pipeline-side rejected-release
   memory (hash, guid, title) written by every blocklist=True removal, read by every isearch ranking; truthful logs.
2. F1 MEDIUM (live, cue-test) song_harvest.settle_pending_purges: lidarr.command_status() returns None on a 404
   (Lidarr keeps only ~19 command records), read as "still running" -> purges 520878, 550416, 550417 pending forever,
   192 404 lines in 72 h. Fix: 404 = gone (own sentinel), then decide from the files.
3. F3 LOW (cue-test) missingFiles torrents at 0 % logged "NOT removing" every ~3 h, no end state.
4. F4 LOW (cue-test) cue_parser quirks: unquoted FILE, inner quotes, INDEX 00 HTOA, MODE1 data track, dup TRACK.
5. Leads still open: library audit keeps looping while the Lidarr breaker is open (1,302 warnings); qBittorrent
   filePrio 404 (24); qbt login failed (17); artist-scope match took "Reconsider Baby" for missing album "My Baby".
