**Done (2026-10-31 16:12):** reported 460 tests OK; the session reviewed the diff, added the whole-torrent check, the known-track-count
rule, the outage guard, the 6 h cadence and a Lidarr-free startup refresh, and committed it as 90798af on DANIEL.

# cue-handadded (Sonnet coding worker)

## Task
Dan, 2026-10-31 15:1x-15:3x, on the cue_pipeline (Lidarr_accessory) repo: "if it hand added - it stays."; "but listen.
if it found a better torrent than the hand added one - we keep the better one!"; asked, he chose "Remove it with its
files" (a worse hand-added torrent, once Lidarr holds every song of it in better quality) and "Yes, copy it in" (a
better hand-added torrent, or music Lidarr lacks: Lidarr imports a copy, the torrent and its files stay).
Code only, in the scratch clone the brief names; tests in the cue_pipeline:base image on Park; no commit, no deploy,
no change to Lidarr, qBittorrent or the library (the repo's THE RULE).

## Agent
Sonnet 5.5, effort max, started 2026-10-31 15:43. ID: a4d5be685ceb80f2a.

## State now
DONE (16:02): all brief items 1-8 implemented in the scratch clone; py_compile clean; full suite on Park
(/tmp/cue_test_ha, image cue_pipeline:base): 460 tests, all pass (baseline 405 test methods in HEAD + 55 new; the brief's
"387" was out of date). Error check (item 9) done, risks below. Nothing committed, deployed or restarted; nothing of
Lidarr, qBittorrent or the library touched. Waiting for the session's review of the diff.

## Findings
- _MUSIC_ONLY_EXTS was only used in qbt_deselect.py (grep): deleted.
- Local python 3.13 has no yaml/requests/watchdog/mutagen: the tests only run in the Park image.
- The SyntaxWarning for '\A' at orchestrator.py ~9034 (a docstring with \\PARK\Audio) is old, not from this change.
- Test run: first full run 460 tests, 2 errors, both tests/test_record_download.py (stub `lambda alb, aid, a: 5` for
  _import_library_folder_by_tracknumber had no import_mode keyword; caused by my change); fixed in the test (`, **k`,
  line 69), a file the brief does not name. Second run: 460 OK. Python 3.11 in the image prints a DeprecationWarning for
  the old '\A' docstring in orchestrator.py (not mine).
- Local deviations from the brief, each small: library_strictly_better has a 5th optional keyword not_an_upgrade (the
  orchestrator passes dedup_downloads.NOT_AN_UPGRADE, so handadded.py needs no project import and the brief's import
  is used); handadded.load() logs a missing file at DEBUG, not WARNING (the file does not exist until the first
  hand-added torrent is seen, so a WARNING would fire on every start); main.py defines _ha_path/_grab_path once at the
  startup block and the qbt thread's kwargs reuse them (same values the brief gives).

## Changes (each with its undo)
Files changed in the clone (git diff --stat: 7 files, +431/-47, plus 2 new files): handadded.py (new, 432 lines),
qbt_deselect.py (adopt_uncategorised proof=, _MUSIC_ONLY_EXTS deleted), lidarr.py (+76: grabbed_download,
trackfile_qualities, quality_profile_index, manual_import_folder artist_id), main.py (+81: import, _is_excluded,
qbt loop proof + refresh + 2 kwargs, handadded_loop, startup load/refresh, harvest_loop filter, thread start),
dedup_downloads.py (+4), orchestrator.py (+236: import, process guard, _delete_originals guard, 2 nested _is_excluded,
import_mode in 2 methods, handadded_pass), tests/test_handadded.py (new, 55 tests), tests/test_deleters.py (Adopt
test rewritten), tests/test_record_download.py (1 line, `**k`). All undone by the clone-reset line below.
Scratch clone only: /tmp/claude-1000/-home-claude-nv3090-macos/47679674-3435-49c2-9188-cfeae6b514e1/scratchpad/la/repo
(base 0a57a15). Undo: git -C <clone> checkout -- . && git -C <clone> clean -fd. Park: /tmp/cue_test_ha (rm -rf).

## Locks, processes
None.

## Next steps
Session: review the diff line by line (git -C <clone> diff; handadded.py; tests/test_handadded.py), decide on the risks
below, then copy into the repo and deploy as the session sees fit (the worker does none of that).

## Risks seen in the error check (for the session)
1. The one destructive step (step 5) verifies only the AUDIO files under the single guessed folder. It does not check
   that the torrent holds nothing else: video, programs, archives or a bonus DVD go with it, and the folder is a NAME
   mapping (qBittorrent save path -> watch root), not the torrent's real files. A same-named folder in the download
   folder (e.g. the pipeline's own grab) would be verified instead of the torrent's real content. Cheap guard if wanted:
   `files = q.files(h)`; remove only when every file's extension is in AUDIO_EXTS or a sidecar set and the audio count
   equals len(audios).
2. manual_import_folder is given album_track_totals only for albums with a known total (zero totals skipped, as the
   brief says); an album without a total is then imported WITHOUT the full-album check (manual_import_folder treats
   total 0 as unchecked). Guard if wanted: pass allowed_album_ids=set(totals).
3. A Lidarr outage between the probe and the action is not guarded (no failure_generation check in handadded_pass):
   empty candidates read as "Lidarr lists no album" and route to the record step (_give_lidarr_the_download, which has
   its own generation checks). Removal needs positive evidence for every file, so an outage cannot cause it.
4. Startup: handadded.refresh runs in the main thread before scan_existing and asks Lidarr's history per unproven
   uncategorised torrent (up to N calls, 30 s timeout each if Lidarr hangs; the client's breaker makes a down Lidarr fast).
5. The startup load sits right before scan_existing as the brief says, after the watchdog observer and the cue worker
   have started: a CUE event in that window is queued; process() then skips it, but its path stays in cue_seen, so it is
   not re-queued until a restart if its torrent later stops being hand-added.
6. Only uncategorised torrents are protected. A hand-added torrent given some other category is neither protected nor
   handled (as the brief defines hand-added); the folder passes may still act on its folder (as before this change).
7. Not guarded (not in the brief): the album assembly's source scan, WebUI actions (Discard etc.), harvest sources
   other than the held list. The reconcile/cueless-sweep/purge/process/_delete_originals/harvest-held guards are in.
8. protected() compares case-sensitively and on unresolved roots; main._is_excluded/purge compare the RESOLVED path
   (a symlinked download folder would not match). Roots are a name mapping (two guesses for a nested content path).
9. Step 5 probes every single-folder torrent with force=True each pass (30 min): ~20 s of Lidarr work per torrent per
   pass, no cache, no 24 h gate (only the copy-in step has the gate).
10. stats["copied"] counts files on the manual-import path and folders on the record-step path (the brief's units);
    the summary line says only "copied in". The summary logs every pass while any torrent is "left" (a CUE sheet or an
    unknown artist): one INFO line per 30 min per pass.
11. load() logs a missing file at DEBUG (brief: WARNING for any error) so a first start with no hand-added torrent does
    not warn at every start.

## Log
- 2026-10-31 15:43 brief sent by the session.
- 2026-10-31 worker read the named files (qbt_deselect adopt, lidarr 890/1613, main.py ranges, orchestrator ranges, dedup purge, tests); python 3.13 local, image cue_pipeline:base present on Park.
- 2026-10-31 15:55 code for items 1-6 written (handadded.py, qbt_deselect, lidarr, main, dedup_downloads, orchestrator), py_compile clean; tests next.
- 2026-10-31 16:0x tests written (tests/test_handadded.py new, tests/test_deleters.py Adopt test changed), py_compile clean for all 8 files; shipping to Park /tmp/cue_test_ha and running the suite next.
- 2026-10-31 16:0x first full run on Park: 460 tests, 2 errors, both tests/test_record_download.py (its stub `lambda alb, aid, a: 5` for _import_library_folder_by_tracknumber has no import_mode keyword; caused by my change). Fixed in the test (`**k` added on line 69), a file the brief does not name; re-run next. New tests: 55, all pass.
- 2026-10-31 16:02 full suite on Park: 460 tests OK (405 baseline + 55 new). Error check done; handoff updated; report sent to the session.
