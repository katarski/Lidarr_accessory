# cue-multirelease: the pipeline repairs an album with two monitored releases

**DONE (2026-11-04 12:39):** reviewed (one change by the session: re-read the album after a wait), 669 tests pass,
deployed as `guard-20261104-multirelease` 12:27:11, album 1310 repaired 12:36:24 (`windows/progress.md` 12:39).

## Task
Dan, 2026-11-04 ~12:00 CET, pasting Lidarr's "[Fatal] LidarrErrorPipeline: Request Failed. GET /api/v1/queue ...
Sequence contains more than one matching element": "I do not kwno if the pipeline is good"; "find out what is wrong
and fix it". Cause and design: `windows/progress.md` 2026-11-04 12:06. THE RULE of the cue repo: only the pipeline
repairs Lidarr, so the fix is a code change.

Worker brief limits: code only, in the scratch clone below; no commit, push, deploy, Lidarr write or Discord.

## Agent
Sonnet 5.5 coding worker, effort max, started 2026-11-04 12:1x CET. ID: a1688666f90fd1b02.

## State now
Worker, 12:19 CET: DONE, reported to the session. All 8 steps of the brief are in the scratch clone (nothing committed, deployed or written to Lidarr). tests/test_multi_release_heal.py has 25 tests and passes; 13 deliberate breaks of the new code each fail at least one of them. On this machine the three other named modules need yaml (orchestrator import), so 25 of their tests error on the import only; with MagicMock stand-ins for yaml, watchdog, mutagen and chardet (scratchpad runner /tmp/claude-1000/-home-claude-nv3090-macos/38a3da46-0c1d-4593-83bb-6f20e17d4824/scratchpad/stubrun/run_stubbed.py, not in the repo) the untouched HEAD and the working tree give the identical 8 failures in tests.test_record_adder.GiveLidarrTheRecord (stub artifacts), also across a wider 19-module run of every test that uses LidarrClient (178 tests): nothing new broke. The full suite in cue_pipeline:base on Park is still the session's step.

## Findings
See `windows/progress.md` 2026-11-04 12:06 (album 1310 'Big', releases 12345 and 12346 both monitored).

Worker's error check of its own diff (2026-11-04 12:19), risks the session should weigh:
1. set_album_monitored_release reads the album BEFORE the new wait (as the brief places it); after a wait that actually waited for a refresh, its releases are pre-refresh and the PUT writes them back (a release the refresh removed, trackCount and similar fields reverted until the next refresh). Remedy if wanted: re-read the album (and re-check the release is still in it) after a wait that waited.
2. A RefreshArtist naming no artist (Lidarr's scheduled global refresh, ~761 artists, tens of minutes) makes every switch wait 120 s and then return False for the whole run. Callers at orchestrator.py 2474, 7161, 9884, 11106 treat False as a refused switch; 6083 and 6963 ignore the result and go on importing against the unswitched release (as with a failed PUT today). No call site holds a lock around the call (checked lexically only).
3. heal_multi_release_albums runs in the cue-reconcile thread with no overall time cap: ~0.44 s per artist (~6 min for 761), up to 60 s per read on timeouts (a read timeout does not open the breaker), 300 s per RefreshAlbum wait, and a probe that downloads the whole /api/v1/album (tens of MB) when it reads fine. The reconcile pass waits meanwhile; a stop event is not checked mid-scan (daemon thread, so exit is not blocked).
4. The heal exists only if reconcile_enabled (the thread starts only then). Detection rides on _send's existing exclusion chain: a 500 whose first 4000 characters also contain "NotFound" (or the unignorable-row/conflict/unreadable-search texts) is not remembered; not expected for queue or album reads.
5. If the breaker opens mid-scan the remaining artists fail fast (each adds to failure_generation); there is no early exit. An album with no tracks is not found through /track?artistId= (nothing repaired, nothing logged beyond the scan's start line). A repair that does not take is an ERROR line and the next try needs a new 500 plus 30 minutes (the pipeline stays blind meanwhile).
6. No lock in the heal (only the reconcile thread calls it); time.time() stamps, so a backward clock jump delays the throttle. RefreshAlbum keeps the release with most files, which may undo a deliberate switch to a release that holds no files yet.
Deviations from the letter of the brief: one try/finally around the probe, the candidate scan and the repairs sets _heal_last_at on every exit (same effect as the explicit sets); int() guards also catch OverflowError; 25 tests, i.e. the listed ones plus candidate order, a timing-out artist, a switch that waits for a refresh that ends, a refusal of an unknown release, a client built without __init__ and two reconcile_loop tests (main.py compiled out of the file with ast, since importing main needs yaml and watchdog). Warnings: none new; titlematch.py (untouched) has three pre-existing SyntaxWarnings on Python 3.13 (invalid escape sequences, lines 367-369).

## Changes
Scratch clone only: `/tmp/claude-1000/-home-claude-nv3090-macos/38a3da46-0c1d-4593-83bb-6f20e17d4824/scratchpad/cue/repo`
(base a29d993). Files: `lidarr.py` (+240 lines), `main.py` (+6), `tests/test_multi_release_heal.py` (new, 25 tests).
lidarr.py: class attributes _MULTI_RELEASE_MARK, _HEAL_INTERVAL (1800 s), _REFRESH_IDLE_WAIT (120 s); __init__ fields _multi_release_seen_at and _heal_last_at; _is_multi_release (static) and its hook in _send (records the time of a 500 carrying the mark, nothing else in _send changed); _refresh_running and _wait_refresh_idle (GET /api/v1/command, queued or started RefreshArtist for the artist or naming none, RefreshAlbum for the album; false when Lidarr cannot say); the wait in set_album_monitored_release (refuses with False and a warning when a refresh still runs after 120 s); heal_multi_release_albums (probe GET /api/v1/album, scan the artists most recently refreshed first, locate through /api/v1/track and /api/v1/album/{id}, repair, stop when the list reads again) and _repair_multi_release (its only write: POST /api/v1/command RefreshAlbum, then wait_for_command 300 s and a re-read). main.py: reconcile_loop calls orch.lidarr.heal_multi_release_albums() in its own try/except before each reconcile_monitored_gaps pass. Scratchpad only, outside the repo: stubrun/run_stubbed.py (the stand-in runner described above).
Undo: `git -C <clone> checkout -- . && git -C <clone> clean -fd`.

## Locks and processes
None.

## Next steps
1. Worker: the code and tests per the brief, local unittest run of the new file, its own error check, report.
2. Session: review the diff line by line; the full suite in `cue_pipeline:base` on Park (quiet); commit; deploy with
   `/tmp/cue-quiet-deploy.sh guard-20261104-multirelease` (rollback `guard-20261101-librarycopies`); watch the
   reconcile pass repair album 1310 and the 500s stop; `git am` on DANIEL.

## Log
- 2026-11-04 12:1x: brief written by the session.
- 2026-11-04 12:07: worker started; reading the code named in the brief.
- 2026-11-04 12:11: steps 1-7 written (lidarr.py, main.py); py_compile clean; tests next.
- 2026-11-04 12:15: step 8 done: tests/test_multi_release_heal.py, 25 tests OK; mutation check 13/13 caught; baseline-vs-working run with stubs: same 8 failures (stub artifacts in test_record_adder.GiveLidarrTheRecord), none new. Error check of the diff next.
- 2026-11-04 12:19: error check of the diff and the test file done (OverflowError guards added, one test renamed, one test's log noise suppressed); final runs: new module 25 OK; the four-module command 61 tests, 25 errors that are all `No module named 'yaml'` on the orchestrator import, no assertion failures. Risks written under Findings; report sent to the session.
