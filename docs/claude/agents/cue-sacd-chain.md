**Reviewed (2026-10-31 19:23):** the session read the whole diff, found no fault, reran 583 tests OK and committed it as 8cb2f11 on DANIEL; deploy `guard-20261031-sacdchain` waits for a quiet pipeline.

**Done (2026-10-31 19:19):** all of brief A-D implemented in the scratch clone; py_compile clean on every changed file;
full suite on Park: 583 tests OK (497 existing + 86 new). Waiting for the session's review of the diff. Nothing committed,
deployed, restarted; no request sent to Lidarr, qBittorrent or the library.

# cue-sacd-chain (Sonnet coding worker)

## Task
Owner (Dan), 31 Oct 2026, about the cue_pipeline repo: "Lara Fabian? why are there dsf file not converted to flac? why
does it still exists there? multichannel takes precedence over 2 Chanel and should have been replaced" and "and once
moved - everything associated with the download - had to be deleted."
Code only, in the scratch clone `REPO=/tmp/claude-1000/-home-claude-nv3090-macos/47679674-3435-49c2-9188-cfeae6b514e1/scratchpad/la/repo`
(HEAD 3df6936). Change only orchestrator.py, qbt_deselect.py, dedup_downloads.py, lidarr.py and NEW tests under tests/.
Tests only in the cue_pipeline:base image on host park. No commit, no deploy, no request to Lidarr/qBittorrent/library.
Brief items: A same-pass chain (sweep loop), B the spent SACD image goes, C multichannel takes precedence over stereo,
D pure disc-image torrents in the lifecycle.

## Agent
Sonnet 5.5, effort max, started 2026-10-31 18:53.

## State now
DONE. Diff stat: dedup_downloads.py +63, lidarr.py +57, orchestrator.py ~+340/-30, qbt_deselect.py +54, three new test
files (86 tests). Full suite on Park 583 OK. The new tests were mutation-checked on Park (13 mutations of the new
behaviour, each caught by at least one test). Next is the session's line-by-line review of `git -C REPO diff`.

## Findings
- The sweep's `filenames` is listed lazily by os.walk at the start of each folder's iteration, so it is fresh when the
  SACD block runs.
- `now_ts` is taken once at the start of a pass, so any file made later in the pass has a NEGATIVE age: that is why a
  fresh DSF/FLAC looks "too new" in both the DSD block and the pre-split stability check, hence `fresh_dsd`/`fresh_flac`.
- `LidarrClient.manual_import_apply` always sends `replaceExistingFiles: False` (and importMode move). Whether Lidarr
  then replaces the library's stereo file with a forced "not an upgrade" 6-channel candidate is NOT verified (no Lidarr
  access here): a risk for the session to check live.
- `dedup_downloads.VIDEO_EXTS` holds `.iso`, so `purge_imported_downloads` never touches a folder with an ISO (unchanged).
- Existing tests build the Orchestrator with `Orchestrator.__new__` and a bare SimpleNamespace cfg: every new cfg read
  uses getattr with a default, and `self.lidarr` is touched only when a "not an upgrade" rejection is present.
- Two Park test runs at once collide: both use /tmp/cue_sacd (one run saw its files deleted: 5 bogus errors in
  test_tag_clean "could not get source code"). Run them one after the other.
- Test numbers: baseline with my code and no new tests 497 OK; new files: test_multichannel_precedence 31,
  test_sacd_same_pass 38, test_lifecycle_disc_image 17 (86 in all); full suite 583 OK.

## Changes (each with its undo: `git -C REPO checkout -- FILE`; new test files: delete them)
- lidarr.py: `_media_of`, `trackfile_media`, `album_trackfile_media` (new, after `trackfile_qualities`).
- dedup_downloads.py: `multichannel_over_library` (new), check in `folder_fully_owned`, typing import.
- orchestrator.py: import line; `_top_level_files`; `_disc_vs_library`, `_disc_against_library`, `_audio_under`,
  `_sacd_iso_spent`, `_delete_spent_sacd_iso` (new, after `_sacd_area_info`); `_extract_sacd_folder` (docstring, the
  `already` branch deletes a spent image, the owned branch asks the library, one log line text); the cueless sweep loop
  (`fresh_dsd`, `fresh_flac`, SACD block falls through after an extraction, DSD block, stability check);
  `_candidate_multichannel` (new) and `_filter_acceptable` (not-an-upgrade + more channels is overridable).
- qbt_deselect.py: `_disc_image_or_audio_on_disk` (new) and `torrent_lifecycle_pass` (`sel_disc`, pure disc-image branch).
- tests/test_sacd_same_pass.py, tests/test_multichannel_precedence.py, tests/test_lifecycle_disc_image.py (new).
- No existing test was changed.
- Deliberate deviations from the brief, each small and safe-side: (1) `fresh_flac` holds only the FLAC the transcode call
  created (a FLAC already beside its DSF stays under the age guard); (2) `_sacd_iso_spent` judges nothing when the folder
  has more than one .iso (the FLAC cannot be attributed, and only the largest image is ever extracted); (3)
  `_delete_spent_sacd_iso` also defers while `claims.busy(folder)` or this process extracts it, and checks the image's own
  path against `handadded.protected`, and catches any exception (never raises); (4) an unnamed Lidarr quality is
  "unknown", never lossy ("Unknown" by name is lossy, as the brief's rule reads); (5) "enough" (spent) needs EVERY library
  file lossless with channels >= the disc's, "better" (extract) is the brief's max-channels / any-lossy rule; a mixed
  album settles neither and keeps today's behaviour; (6) a lossy-library extraction logs "lossless takes precedence"
  when the channels are not more; (7) the [OVERRIDE] log line of `_filter_acceptable` is written only when a standard
  overridable rejection was used (a multichannel-only override logs [MULTICHANNEL] instead).

## Risks seen (for the report)
1. The image is deleted BEFORE the hand-off is verified (A5 and `already` branch: the FLAC carry the area): if the import
   then fails, the 48 kHz/16-bit FLAC are all that is left of the disc.
2. Lidarr may not replace the library file on a forced candidate (`replaceExistingFiles: False`): not verified.
3. The provenance proof is counts and channels, not content: an independent FLAC rip of >= tracks files at >= channels
   beside an image also "spends" it.
4. Stereo-or-lossy library vs. SACD: every owned-as-lossy SACD image in /downloads now gets extracted (CPU, GB of DSF).
5. `folder_fully_owned` costs one Lidarr GET (+ one mutagen open when the library side is known) per file Lidarr calls
   "not an upgrade", also in the purge and lifecycle threads.
6. A mixed album (some library files fewer channels / unknown) keeps the image and is not extracted (today's behaviour).

## Locks / processes
None.

## Next steps
The session reviews the diff (`git -C REPO diff`, three new test files), decides on risk 1 and 2, then deploys.

## Log (newest first; times of the middle steps are approximate, none is later than the clock)
- 2026-10-31 19:19 error check done: two safety edits (image must sit in the folder; the owned-branch comparison never raises) with a test each; full suite 583 OK; handoff final.
- 2026-10-31 19:1x lifecycle tests (17) written and mutation-checked (4 mutations, all caught).
- 2026-10-31 19:1x multichannel + same-pass tests written; 9 mutations, all caught.
- 2026-10-31 19:0x first full-suite run: 497 OK with the code changes only.
- 2026-10-31 19:0x all code written (lidarr, dedup_downloads, orchestrator, qbt_deselect).
- 2026-10-31 18:53 start; handoff written.
