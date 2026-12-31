# cue_pipeline: Claude's work log (2026-10-31 to 2026-11-04)

Moved here 2026-11-21 from Claude's lab repo (`windows/progress.md`), newest first, unchanged. Commit ids are DANIEL's or the scratch clone's as each entry says.

## 2026-12-31 16:56 A guest on the assistant's card (built, 1,195 tests pass, NOT deployed)
- Order 403: if the pipeline moves to the model on Park's A310, the assistant must not wait for it. New `llm_gate.SharedCardGate`, chosen by `ollama.shared_card` / `LLM_SHARED_CARD=true` (default false: nothing changes).
- It asks only when the assistant's model is loaded with exactly our `num_ctx`, nothing else is loaded, the microphone is idle and the assistant's last turn is 60 s old. It never loads, reloads or unloads. `repair_cue` is not asked there (0 of 2 usable, 25 to 30 s each).
- A question under way is dropped when somebody starts to speak (looked at every 0.5 s; the socket is closed, Ollama stops) and asked again on the next pass.
- Tried on the real card 16:54 with the assistant's loaded model (window 4096, the speaking simulated): a short question of the assistant waited 0.40 s instead of 15.8 s while the pipeline's answer was being written, 1.41 s instead of 12.6 s while it was reading a long text. Alone: 0.3 s.
- Not tried: with Home Assistant's real microphone state. To switch it on: `OLLAMA_ENABLED=true`, `LLM_BASE_URL=http://192.168.1.200:11435`, `LLM_MODEL=park-gemma4-e4b`, `LLM_NUM_CTX` = the window Home Assistant asks with (4096 today, 16384 planned), `LLM_SHARED_CARD=true`, `HA_URL`, `HA_TOKEN`.

## 2026-12-31 16:36 A check that two titles do not name two records (built, tests pass, NOT deployed)
- Dan about 16:21: "Goal for HA to be independent, except for translating and cue_pipeline for not although the pipeline could go to the a310 model. Do you think the pipeline can work with it?"; "Must have same context window" (order 403, lab repo, `HANDOFF-picam.md`).
- The 423 stored album questions asked again of the 7.5B model on Park's A310 (`park-gemma4-e4b`, `http://192.168.1.200:11435`) through this code: 64 reach the model, 53 end like DANIEL's 27B, 10 end in a wrong "you own this".
- `titlematch.contradiction` refuses such a pick: another part number ("Season 6" against "Season 4", "Seal II" against "Seal"), nothing in common but general words ("Live in Britain" against "Live in London"), one shared word with others on both sides. `pick_owned_album` uses it before asking and on the answer.
- With it: 62 of 64 like the 27B, no wrong "you own this" left. The two others: "Live in Britain" (the 27B was wrong) and "Barry Manilow I" (refused, costs at most a double download). The 27B's 29 yes answers: 28 stand, the 29th is that wrong one. 878 of his album titles, each in nine folder spellings: 1 of 7,902 refused ("Some Artist love").
- The rules were written with these 64 questions in view; new titles can show gaps.
- `repair_cue` on that model: two cues the parser refuses, 0 of 2 usable (one kept missing track numbers, one lost the album's title), 25 to 30 s each. The live log (container up since this morning) holds no repair at all.
- The live pipeline asks no model today: `OLLAMA_ENABLED=false` in its container, last stored answer 2026-12-22 05:34. Unchanged. Move = `LLM_BASE_URL`, `LLM_MODEL`, `LLM_NUM_CTX` in the template (one window with Home Assistant's agent), and `llm_gate.py`, which reads DANIEL's GPU, must learn Park's card first.

## 2026-12-24 05:10 (LIVE 06:05) scout311b: a lossless download is no longer thrown away over lossy songs
- **Found by the check of the first night** (settings of order 311 on since 12-23 13:38; count 12:11 -> 12-24 04:58: NOW LOSSY 0, lossless 78,263 -> 78,292, no album fell). Three faults, one repair each, all in `orchestrator.py`:
- **A, a wanted download lost:** the lossless search fetched The Grand Circle (album 6654, ten MP3s) as APE + .cue; 5 s after it was loaded the splitter deleted it ("Already in Lidarr library (10/10 tracks present)"). The question before the split was only
  "is the album complete". Now `_image_over_lossy`: a lossless image over a lossy file is split; songs that check out are left to the cueless sweep, held and filed song by song beside the lossy ones (`_file_lossless_songs`), never imported over them; songs that
  do not check out go and the image stays.
- **B, two verdicts on one folder:** the clean-up by name (`_auto_discard_held_unwanted`) did not read what the clean-up by sound had just found. Safri Duo and The Double Album CD1 went minutes after "stays, better here". No song lost: all were filed in FLAC before.
  Now a folder with a lossless song the library has lossy stays.
- **C, work for nothing:** The Double Album CD1 was listened to 113 times in 12 h for one song that fits no track by its length. Now tried once, again after the hearing's own time limit or when the folder changes.
- Tests: `tests/test_lossless_image.py` (7), two in `test_held_auto_discard.py`, one in `test_by_sound.py`; five of the ten fail on e735dfc, the other five guard what must stay. Whole suite 1,181 OK.
- **Live since 06:05:15** (image `guard-20261224-scout311b`, main 242c745; suite on Park 1,181 of 1,181 at 05:59); `lossless_search` back on 3 at 06:06 (it was 0 from 05:02). `held_sound` and `unneeded` stay 0. Undo: `NOWAIT=1 dep8.sh e735dfc guard-20261224-undo`.
- **The Grand Circle is searched for again:** its `tried`, `had` and `grabs` in `lossless_wanted.json` were cleared 06:10, because it was our own fault that threw its lossless copy away (without that not before 2027-01-06). All other entries unchanged; copy `lossless_wanted.json.bak-20261224`.
- 05:37-05:57 the container could not reach Park and Lidarr timed out: Park itself was out of memory then (another machine's build), cured 05:58. Not a fault of the pipeline.
- **Open:** the older clean-up by name (rule of 1 Nov) and the newer list by sound contradict each other: the older one took folders the list called "stays until he says". No library file was touched.
- Not repaired, only seen: a lossless grab of a live album or compilation can still go by its name before the sound step has heard it.

## 2026-12-23 10:19 First pass with the lossless guard and 5 repairs a pass: nothing lost
- 09:40-10:17, 846 artists: 24 handled (re-linked: Alaska y Dinarama 1, Ash 1977 2, Avril Lavigne Love Sux 11, B.B. King My Kind of Blues 3, Barbara Pravi La Pieva 12), 0 failed. Audio files 111,857 before and after, 0 names gone, lossless 78,262 before and after, NOW LOSSY 0.
- "FELL, NOT MEANT" for 28068 (Will Smith, Big Willie Style, 16 -> 13) and 47373 (Safri Duo, Sweet Freedom, 4 -> 1) was the moment of the count: both 16 of 16 and 4 of 4 a minute later. **Open, small:** Lidarr writes the tags of these two albums again and again
  (trackFileRetagged, up to 48 a clock hour since 22 Dec 03:00; each time the files count as new for a moment). Sweet Freedom has the release year 0001. Cause not looked into: which tag never matches, and what starts the refresh.

## 2026-12-23 09:38 RULE (Dan): "this should never happen. Lossless takes precedence" -- no import puts a file over a better one (main b651049)
- **Fault:** a ManualImport deletes the file a track has whatever its quality (Lidarr has no recycle bin). Lidarr's own "Not an upgrade" stays unsaid when it turns a folder down as a whole ("Has unmatched tracks"),
  and `_folder_fully_owned` then says "would be imported". 08:46 today: 22 MP3s out of a Barry Manilow discography over the 18 FLACs of a complete album (The Greatest Songs of the Seventies). Found by the count
  after bughunt10's first pass (18 names gone, 1 file fewer). The FLACs are gone for good, no second copy.
- **Extent** (Lidarr's history): 615 songs in 80 albums since 2026-07-24; today 429 songs in 63 albums are still lossy, 79 lossless again, 107 without a file. List: lab repo `lab/agents/cue-scout311/lossless-lost.tsv`.
- **Fix:** `lidarr.py _no_worse_over_better()` behind all four ways a ManualImport is sent: rank in the artist's quality profile, file by file; an outage sends nothing; files already in the artist's folder stay with
  their caller (a right song over a wrong one). `tests/test_keep_better.py`, whole suite 1,069 OK. Live 09:39 as `guard-20261223-keepbetter` (real album 189, 13 FLACs: 13 of 13 MP3s refused, FLACs allowed, nothing sent), undo `dep8.sh d8096a1 guard-20261223-bughunt10` with NOWAIT=1.
- After every deploy: `tools/lossless_check.py PRE.disk POST.disk` (lists of snap8.sh) must say NOW LOSSY 0.
- **Open** (cue-scout311): such a folder has to count as owned (else it is tried again each pass); the 63 albums back in lossless by the pipeline's own search (the profile has upgradeAllowed=false, so Lidarr never looks for them itself).

## 2026-12-23 08:29 OPEN, order 311 (Dan, 08:24): torrents in qBittorrent whose files are gone
- Dan: "add to cue_pipeline. qbittorrent has torrents where files are deleted. at some ponint track why the torrent is still present"
- Read only, 08:25-08:29: 5 of 52 torrents are in the state missingFiles, all of category lidarr, finished 12-20 and 12-21: three albums (two editions of one), two discographies.
- Why the files are gone: the pipeline works inside the torrent's own folder. It turned 13 .dsf into 12 .flac, cut one .flac + .cue into 13 .flac, and took songs out of the others (26 of 29, 1 of 273 and 27 of 344 .mp3 are left). qBittorrent
  misses its originals and stops the torrent.
- Why the torrent stays: `lifecycle: NOT removing ... is not an album the library holds complete; keeping data for a later pass` (06:50:33). Torrent and files are only removed together, so while anything in the folder may still be wanted, the torrent stays
  too, though it can never seed or be checked again.
- To build: a torrent that finished and whose files the pipeline itself changed or took out leaves qBittorrent WITHOUT its data (`delete_files=False`); the folder stays for the later passes and must still be found, harvested and cleaned up without a
  torrent (check: `lifecycle`, `cue-qbt`, reconcile, held curator, purge-imported, hand-added torrents). Never for a torrent still downloading, never for another category, never when the files are missing for another reason (disk or share away: then many
  torrents at once, or the folder itself is gone: say it on the page, remove nothing). First as a dry run that names the five.
- 08:35 Dan: "the torrent leaves qBittorrent and the remaining songs stay on disk for later - when are they deleted?" Told: by `purge_imported` (every 30 min) once every album in the folder is complete in the library and no file would improve it, and by the
  harvest's purge what no album wants; no time limit. A limit in days only if he names one.
- 08:37 Dan: "jagged little pill needs ththe broadway cast, not the real album. I assume the system will eba ble to distinguish and only look for the broaway album". Read: album 13328 (cast recording 2019) 0 of 23; the 1995 album 30 of 30, the acoustic one 13 of 13.
  Until 12-22 it did NOT tell them apart: 12-20 14:02 the 25th Anniversary edition was taken for it (15 of 23 titles), 12-20 and 12-21 its songs and the 2025 SACD's were filed as the cast recording; the audit found that itself on 12-22 05:01 (31 files, all
  recordings of the 1995 album) and set them aside. Filing refuses it since bughunt9 ("fits the gap, but as well 'Jagged Little Pill', which the library holds complete -- not taken"); the search since bughunt10, live 12-23 08:27 (0b23cfa).
- 08:4x Dan: "have the agent do socuting of what's downloaded, why, what is missing from the downloads, etc. I would like scenarios like the jagged little pill to be avoided and I would like the unnesesary downloads to be removed". Agent cue-scout311 since 08:43 (branch scout311; brief in the
  lab repo, `lab/agents/cue-scout311.md`): scouting read only, rules, clean-up first as a dry run; the list goes to Dan before the first real clean-up.
- **Also to build (part 2 of 311):** the two wrong downloads (SACD 399 MB, 25th Anniversary 310 MB) stay for good, because `dedup` says "matches 3 albums by that name -- 1 still incomplete, so NOT treating it as owned". The purge has to ask what the filing asks
  already: the files are recordings of an album the library holds complete (AcoustID, title and length) and fit no gap = a copy = may go. Then look at the first search for the cast recording after 08:27 in the log: only releases that name it.

## 2026-12-22 19:31 Deployed 18:54: guard-20261222-bughunt9 (62ccd6c); first pass clean

- New audit step `_lossless_under_another_number`: a song that plays a lossy file gets the lossless one of the same album that carries another number or lies in another disc folder; title with version, length and sound must agree; one album per pass. 172 songs in 21 albums will change (replay and live dry run), 62 stay as they are on purpose.
- First pass 18:54-19:28: ATB "Movin' Melodies" 6 of 6 songs linked to their FLACs, then the audit's release check (16 files on disk against 15 songs) filed all 15 again by title: 15 of 15 right now, song 15 on the Signum FLAC too. 65 files moved into `.superseded_by_lossless`; 111,848 audio files before and after, no name gone, 0 failed.
- The comparison first said "46425 fell 15 -> 6": false. Lidarr's list of all albums is a cache and kept a reading from the middle of a rescan; the album itself and its songs say 15 of 15. cmp9.py asks the songs now before it calls an album fallen.
- Suite 1010/1010. Undo: `git revert -m 1 62ccd6c`, image guard-20261222-bughunt8.
- Next: wrong files named like the song (42 songs; AcoustID dry run first), then more than one album per pass (`library_audit_relink_albums`).

## 2026-12-22 17:56 Deployed 17:12: guard-20261222-bughunt8 (10e5e7b); first pass clean

- New: the harvest refuses a song whose fingerprint names another album's recording; the set-aside step also judges folders of one to three songs; songs that play a file put aside are linked to the lossless one, and those put-aside files are hidden from Lidarr.
- First pass 17:12-17:53: 846 artists, 8254 album folders, 22 handled, 0 failed. 111,848 audio files before and after, no file name gone; 178 files moved into `.superseded_by_lossless`, 5 into `.set_aside`.
- Three folders set aside as planned: 13328 (3 songs), 48084 (1), 29661 (1), recordings of complete albums. No other album fell, no release switched.
- Album record 48070 ("Stevie Wonder's Greatest Hits, Vol. 2", 0 songs, not monitored) was deleted by Lidarr itself: "not found in metadata". Lidarr logged five MediaFileDeletionService errors (parent folder already moved); the same line came 60 times in the 7 days before.
- ATB "Movin' Melodies" (46425): 6 of 6 links right (titles, lengths). **Open, older than this version:** songs 8-11, 13, 14 play MP3s although FLACs of the same title and length lie in the folder under other track numbers; song 15 ("Signum remix", 455 s) has an MP3 of 193 s
  (the plain version), FLAC 13 (454 s) is the right one. The lossless step pairs by position, not by title and length.
- Suite 993/993. Undo ONLY with guard-20261222-undo5 (669d631), never plain bughunt5: it does not know the hidden folders.

## 2026-12-22 05:59 Deployed 05:59: guard-20261222-bughunt5 (999ceea)

- New: a song whose title is a number is filed ("0=2", "26"); titles in brackets are paired ("(Interval 1)", "Everything (Epilogue)"); a torrent that can only bring songs the album already has is dropped, not blocklisted ("This Desert Life", "Life Happens"); "prefer lossless" no longer puts the right MP3 aside for a FLAC of another length (27 songs on 10 albums had that; nothing is moved back).
- Suite 900/900. Undo: `git revert -m 1 999ceea`, deploy as guard-20261222-bughunt4.
- First passes of bughunt4 (04:59-05:14, 05:36-05:46): 0 failed, 13328 and 44111 set aside with all 229 entries unchanged, the Knef box is back (48248, 96 of 96), 111,806 audio files before and after.
- Decided by the session: the 31 folders without an album stay as they are (five of the six that could be added are compilations, remix or live, which Dan does not want added; files stay and play).
- Next (cue-live256): the re-link step for songs that have a wrong file while the right one lies beside it (291 songs in 58 folders): only the link changes, no file is moved or deleted; a recorded replay first, then one album, then a few per pass. Also: "Prince - Live 1991-1993" was accepted without a look at its contents.

## 2026-12-22 04:38 Deployed: guard-20261222-bughunt4 (613e29f)

- New: (1) an incomplete album whose folder holds only recordings of another, complete album of the artist (length, then fingerprints compared here) has its folder renamed to `/music/Music/.set_aside/<artist>/<album>`; nothing deleted; never for an album Lidarr's refresh would drop at 0 files (type, status, exclusion list). Replay: Jagged Little Pill cast 13328 and Natalie Cole Christmas With You 44111, no other. (2) A release already taken for an album is passed over for 30 days unless more is missing. (3) A half-loaded log no longer blocks a purge. (4) A folder that is another record of a filed album's name goes to the record step (brings back the Knef box).
- First pass of guard-20261222-unlink (04:02-04:23): 64 songs filed in 6 albums, no album fell, no release switch.
- Suite 880/880. Undo: `git revert -m 1 613e29f`, deploy with a new tag; a set-aside folder: move it back, rescan. Never start an image older than guard-20261222-unlink.

## 2026-12-22 03:41 Deployed: guard-20261222-unlink (3e60d03); the container runs again

- Rule now: anyReleaseOk is never turned on and the monitored release never changed for an album that holds files (counted live from its tracks; Lidarr unreadable = refused), in all callers and in ManualImport. Only `_switch_to_fitting_release` (Dan's deluxe order of 1 Oct) still may: it files the folder again, compares the counts, goes back, and no longer tries a release that cannot give more files.
- Cause in Lidarr's source (AlbumEditedService, checked 2026-12-22): a release change or anyReleaseOk off -> on empties the track links, and the rescan skips files that still have a track on the old release.
- Suite 848/848; 14 new or changed tests fail on 26902c6. Cost: a partly filled album is no longer moved to a better fitting release; its gaps are left to the import by title and the harvest.
- State: Gladiator 32 of 35 (22 before), Da Bomb 0 of 14 (1 before), the Knef box 47447 no longer in Lidarr, its 96 files on disk. Recovery: cue-live256.
- Undo: do NOT start guard-20261222-bughunt2 or older images (same fault); `docker stop cue_pipeline`.

## 2026-12-22 03:26 cue_pipeline STOPPED: the audit makes Lidarr drop an album's file records. (ended 03:41 by the hotfix above)

- Step 1 of the audit sends anyReleaseOk=True; Lidarr then unlinks every file of that album and rescans. Older versions did it too; 26902c6 reaches more such albums. Touched in this pass: Gladiator 47165 (22 files), Hildegard Knef box 47447 (94, then the album left Lidarr by its refresh), Da Bomb 29664 (1). No music file deleted.
- Stopped 03:26:18 by the session (`docker stop cue_pipeline`). No rollback to 0e1b273: same request there.
- Next: branch hotfix-20261222-unlink (cue-live256), review, deploy, recovery of the three albums by the pipeline itself.

## 2026-12-22 02:57 Deployed: guard-20261222-bughunt2 (26902c6)

- The audit files only onto empty tracks of an album that holds files, by title and (library files) by length within 5 s; never by position there, never a file Lidarr holds for another album; a version spelt out in a title stands above its number; a match carried over from another release never replaces a filed song; repeated-search and SearXNG-down fixes N4, N10, N11.
- Before the deploy: suite 830/830; replay on the live data, 555 audit rows, 217 download folders, 474 searches: 39 + 5 + 2 decisions differ, all judged right. The replay stopped the first approved state (c9697e5): it would have filed Give Up, Gladiator, Life Happens and others onto wrong or filled tracks (fixed in 813a6ce, af4e35e, 91594f5, 33549c4, 328451c).
- Not covered by the replay: the release switch (test only), folders remembered by the audit (judged again after 7 days), language model answers, real grabs.
- Undo: `git archive 0e1b273` into /tmp/cue_test on Park, `sh /tmp/cue_test/tools/deploy.sh guard-20261222-undo`, then `git revert -m 1 26902c6`.

## 2026-12-21 23:22 First live harvest pass on guard-20261221-bughunt: clean

- 23:21:23: the three stuck purges (commands 520878, 550416, 550417) are settled ("Lidarr no longer holds import command ... judged by the files"). Macy Gray '2007 - Big' keeps its folder: "every track is filed, but the submitted files are still in the source -- nothing purged". No Traceback or ERROR since the deploy.
- Next: a grab pass, to see the rejection memory act on live results.

## 2026-12-21 23:15 Bug hunt deployed: guard-20261221-bughunt

- cue-test phase 2: "deploy with notes". P2-1 fixed (an album whose whole name is a bracket, '(Untitled)', may open the release title) and P2-2 (the log says when every track is filed but the source files are still there): b6c7745. P2-4 documented in HANDOFF.md section 1.
- Suite on Park 786/786. Merged as a2d1074, pushed, Park checkout synced, deployed 23:15: running, 0 restarts, WebUI 200. Rollback image guard-20261109-grabhygiene.
- Next: watch the first live passes (errors, the three stuck harvest purges settled, the Macy Gray '2007 - Big' folder stays).

## 2026-12-21 22:30 Bug hunt done: 7 fixes on branch bughunt-20261221; session review passed; cue-test phase 2 running

- cue-bughunt (agents/cue-bughunt.md): 6 commits on main in worktree ~/src/cue-bughunt (not pushed, not deployed). Suite on Park (:latest, quiet docker): 784 OK, the 749 old tests plus 35 new; each new test fails on the old code.
  - f7bf7ef B1/B1a/B3: release_memory.py (/config/rejected_releases.json) and Lidarr's "Release is blocklisted" flag are checked in both rankers. Wrong-grab removal goes through the one remover, and logs say "blocklisted" only when Lidarr's history shows its own grab.
  - d84e542 B2: a genre tag no longer names the album in artist-scope search.
  - 8b28cf8 F1: a command_status 404 now reads "gone", and the purge is judged by the files with the same proof as before.
  - 9e99537 F4: unquoted FILE lines are read, quoted values are kept whole, and data tracks are skipped.
  - 607ab2a W1: a WebUI Host allow-list against DNS rebinding (IP, single label, LAN/tailnet suffixes, WEBUI_ALLOWED_HOSTS). Dan's address http://192.168.1.200:8830 is an IP and stays allowed. No reverse proxy for cue runs on Park (checked: port 8830 only, bridge network).
  - 64c6b56 L1: calls the outage breaker refuses log at debug.
- The session read the full non-test diff (986 lines) line by line and found it sound:
  - command_status has one caller (settle_pending_purges).
  - grabbed_download exists in lidarr.py.
  - _get raises HTTPError on a 404.
  - btih/magnet helpers exist.
- Not fixed (open): qBittorrent 404 on file priorities (24 in 72 h; finding the cause needs a POST login), qBittorrent login errors (VPN restarts), ManualImport never finishing (20), no album-name check in the per-album ranker, double album fetch in the audit, _heal_cue_file_reference/twin-cue delete still quoted-only.
- Model note: the harness ran cue-bughunt as claude-opus-5-5 although "opus" was asked (Dan wanted Opus 5.6); its commits carry the 5.5 line.
- Next: cue-test phase 2 (live read-only checks per fix), then deploy per HANDOFF section 1 (base image gone: re-tag from latest as on 9 Nov), watch the live pass, push.

## 2026-12-21 21:54 Bug hunt started (Dan: "find all bugs and fix")
- Dan 21:5x: "Use opus 5.6 on extra to work on the cupe pipeline app - find all bugs and fix"; "Everything you do - dedicate
  agents to test". Agent cue-bughunt (Opus 5.6, effort xhigh, docs/claude/agents/cue-bughunt.md) reviews logs and code,
  fixes on branch bughunt-20261221 in worktree ~/src/cue-bughunt, each fix with a unit test; no deploy (the session
  reviews and deploys). Test agent cue-test (Sonnet 5.6, docs/claude/agents/cue-test.md) finds bugs independently (live
  logs, GET-only checks, suite, edge-case probes), then verifies the branch. The owner's rule holds: only the pipeline fixes.

## 2026-12-19 16:22 Plex request verifier: pass with 5 findings, all fixed and live
- verify-plexreq (16:0x): pass with findings (repo = Park, ticks clean, state/playlist consistent, 34 YouTube stand-ins all
  checked, side effects none). F1 test rating 10 left on Lemon Drop (1069991); F2 hand-added artists never cleaned; F3
  suggest() outage ends the tick; F4 failed retitle never retried; F5 no tick log line, helpers not in repo.
- plexamp-standin fixed all five: F1 rating cleared + standin.json entry removed 16:09 (backup
  standin.json.bak-20261219-1609-f1); discover.py 5d3a85fe live 16:12:12 (backup discover.py.bak-20261219-1612) with F2
  drop of placeholders whose artist/album is now in Lidarr/Plex, F3/F4 try blocks + retitle retry, F5 one "tick:" line per
  run; tests/unit_watch.py 19/19; two live ticks 16:15/16:20 clean ("tick: 8 shown (1 requested), 1/3 requests today").

## 2026-12-19 16:00 Plex stand-ins: like flow proven end to end, test flag, cap reset
- Tracy Chapman 13:24-13:51 (found the missing ratingKey at like; fixed 13:48) and Bon Iver i,i 15:35-15:56 (fix proven: key stored at like, request in Eric's playlist, Lidarr grab, 13/13 imported, placeholder and stand-ins removed, 2 stand-in ratings carried to the real tracks without backfill, test ratings cleared).
- discover.py 4b2d9028: `build NAME --test` tags test placeholders; their like skips the daily cap. daily.json today 3 -> 1 (backup daily.json.bak-tests). Agent's own stuck Pistol Annies MP3 grab removed from Lidarr's queue (removeFromClient, no blocklist); FLAC grab untouched.
- Spec check: imported albums leave "🔎 Discover" by design.

## 2026-12-19 11:12 Request-gated discovery live
- Agent plexamp-request (Opus 5.5 medium) built and tested the prototype (placeholder in Audiobooks seen by Plex in 16 s,
  Eric's like/dislike read by the dry run, playlist and retitle tested). Session review: per-placeholder try/except,
  state saved right after a Lidarr add (no second add on a later failure), 14-day stale cleanup, a None release date
  crashed pick_album on run 1 (fixed, builds guarded). Test removed (Audiobooks folder, playlist 1069723, state).
- Music section 10 got the second folder `/All Media/System Backups/Mac/plexamp-request/discover` (PUT 200, both
  locations listed; Plex started a full Music scan). Runs 11:09/11:10 built 8 placeholders. User Script on */5 with flock.
- Not yet seen: the placeholders in section 10 (scan running), Eric's "🔎 Discover" playlist (made by the next run
  after the scan), a real like -> Lidarr add.

## 2026-12-19 10:55 Plexamp: order for request-triggered discovery

Dan wants discovery of similar artists enabled only behind a trigger seen and pulled in Plex/Plexamp, so nothing downloads unrequested. Agent plexamp-request started (Opus 5.5 medium).

## 2026-12-19 10:49 Plexamp: plexamp-taste done, liked-songs playlists for Eric

The listener is Eric. Ratings help a little (they bias Radio and smart shuffle, not sonic recommendations; Mixes and Guest DJ ignore them); track-level 'vibe' is already Plex's sonic analysis (Sonically Similar, Track Radio, Sonic Adventure). Built two self-updating smart playlists in Eric's account (1069718 ❤️ Liked Songs, 1069719 ❤️ Liked, not lately; undo = DELETE as Eric). cmdarr Daylist staged: its API needs Dan's sign-in. Four cmdarr jobs fail nightly for missing keys or a missing /music mount.

## 2026-12-19 10:43 Plexamp: new topic, agent plexamp-taste started

Dan passed on a listener's comments (playlists, a Spotify-like 'liked songs', track-level taste instead of artist-level, whether Plexamp ratings help) and asked for a separate Opus agent. Topic handoff `docs/claude/HANDOFF-plexamp.md`; agent notes `docs/claude/agents/plexamp-taste.md`.

## 2026-11-04 14:54 Sonarr and Radarr checked for Lidarr's queue error; DANIEL's CSM answered

- Dan: "heck sonarr and radarr for the same queue error". Neither has "Sequence contains more than one matching
  element" since 10-28 and neither logged a Fatal line in 3 days; their queue APIs answer 200. Nothing to fix there.
- Dan: "is scm disabled on 192.168.1.32? Windows", then "no. in the bios" (CSM). CSM is disabled in DANIEL's BIOS
  (4601): the NVRAM reads of 2026-11-02 and 11-03 15:17 (`HANDOFF-nvunlock.md` "BIOS", `nvunlock/progress.md`) both
  decode to CSM Disabled, Above 4G Enabled, ReBAR Enabled, Fast Boot Disabled. Live in Windows: firmware_type UEFI,
  Secure Boot off, the 3090's BAR1 32768 MiB (Resizable BAR active, which needs CSM off). Only read; nothing changed.
- The cue_pipeline commits on DANIEL (6 ahead of origin/main) still wait for Dan's push from GitHub Desktop.

## 2026-11-04 12:39 cue_pipeline: guard-20261104-multirelease live; album 1310 repaired, Lidarr reads again

- Dan 12:2x: "just deploy it", then "tunrn off the pipeline id needed". Not needed: the quiet deploy had found the
  pipeline idle at 12:26:54 and replaced the container (12:27:11, image f3f208d09bd0, `command ok`, restarts=0,
  /app/lidarr.py with the heal); stopping its idle-wait parent afterwards did not stop deploy.sh.
- Watched: the first reconcile pass 12:32:34 "looking for the album with more than one monitored release among 790
  artists"; 12:36:24 "album 1310 (artist 204) had more than one monitored release; Lidarr's RefreshAlbum (command
  555871) left one"; 12:36:59 "the album list reads again after 1 repair(s)". The scan took ~3.8 min.
- Checked 12:37: album 1310 now monitors only 12345 (the Japan release; its 13 track files still mapped there), no
  album in Lidarr has two monitored releases, GET /album/1310, /queue and /album answer 200, Lidarr logged no
  "more than one matching element" after 11:36:30 UTC and the pipeline no "500 Server Error" after 12:36:25.
- The cue repo's note (HANDOFF.md Live now): 89e0d50 in the scratch clone = the same tree dcab7c1d on DANIEL by
  `git am`; DANIEL 6 ahead of origin/main (3fbfe7c + the note): Dan pushes (GitHub Desktop once GitHub's 12:11
  incident is over).
- Dan 12:3x: "sasys plex is unreachable". Read-only checks 12:38-12:40: Plex (container `plex`, br2.2, 192.168.4.6,
  up 3 days) answers on the LAN (identity 200 in 15 ms from claude-a), both plex.direct HTTPS connections answer
  (local and 79.112.113.72:54765 by hairpin), signed in, remote access mapped, plex.tv lists it present; no pubsub
  error in its log since its 11-01 start. Park's load ~10 (Lidarr ~77 % CPU, qBittorrent, the pipeline's fpcalc);
  Plex logs SLOW QUERY lines (0.3-1 s). Asked Dan which device and network shows it.

## 2026-11-04 12:2x cue_pipeline: the multi-release repair, tested, deploying

- Sonnet worker (`lab/agents/cue-multirelease.md`): lidarr.py +254, main.py +6, `tests/test_multi_release_heal.py`.
  Session review: the hook fires on Lidarr's real 500 bodies (album/1310, queue, album list read live and run through
  `_send`'s filters: `_is_lidarr_error` and `_is_multi_release` true, none of the exclusions). One change by the
  session (the worker's risk 1): after waiting out a refresh, `set_album_monitored_release` re-reads the album and
  switches from Lidarr's state then, since a PUT writes every release of its body back; a test for it.
- Lidarr's global RefreshArtist runs every 1440 min (`ScheduledTasks`; last 11-03 14:26-14:29 UTC, 2.5 min), so the
  switch guard holds switches only for minutes a day.
- Tests: 26 new; 669 pass in `cue_pipeline:base` on Park (quiet, 43 s).
- Commit 879778b in the scratch clone = **3fbfe7c** on DANIEL by `git am` (tree a86e7397 both); DANIEL 5 ahead of
  origin/main: Dan pushes.
- Deploy: `/tmp/cue-quiet-deploy.sh guard-20261104-multirelease` started 12:22:18 on Park (log
  `/tmp/cue-deploy-20261104.log`); rollback `guard-20261101-librarycopies` (142cc68e4292).
- GitHub had an incident 12:11 CET (Git Operations degraded): the nv3090 push failed with "Permission denied
  (publickey)" and Dan's GitHub Desktop showed disconnected; the push went through at 12:18 on the 5th try. The deploy
  key is fine.

## 2026-11-04 12:06 cue_pipeline: Lidarr's 500 on /api/v1/queue: album 'Big' has two monitored releases

- Dan: "[Fatal] LidarrErrorPipeline: Request Failed. GET /api/v1/queue ... Sequence contains more than one matching
  element ... I do not kwno if the pipeline is good"; "find out what is wrong and fix it".
- Cause (read-only: Lidarr's DB opened `-readonly`, GETs only): album 1310, Macy Gray 'Big', has two releases with
  Monitored=1: 12345 (Japan, 15 tracks; its 13 track files are mapped to it) and 12346 (UK, 14 tracks, no files).
  Lidarr's resource mappers call `AlbumReleases.SingleOrDefault(x => x.Monitored)` (`QueueResource.cs` line 57 at
  v3.1.6.5079, the same in AlbumResource), so every read that includes this album fails: GET /api/v1/queue, /album,
  /album?artistId=204, /wanted/missing, /manualimport. Only this album is doubled (one row from the GROUP BY).
- Since 2026-11-02 16:55:27 UTC (17:55 CET), steadily ~650 an hour, 25,321 in Lidarr's log DB by 11-04 10:59 UTC.
- The pipeline is blind meanwhile: 1,275 "500 Server Error" warnings in `pipeline.log` from 07:10 to 12:00 today
  (`list_all_albums` 512 in cue-qbt + 57 in cue-reconcile, queue list 473 + 69 + 33 + 29, wanted/missing 18, one
  artist's albums 21). Each counts as a Lidarr failure (`failure_generation`), so passes conclude nothing.
- How it happened (Lidarr's code, v3.1.6.5079; the pipeline's logs of 11-02 are rotated away, so the actor is
  inferred): a refresh keeps exactly one monitored release in memory (`RefreshAlbumService.MonitorSingleRelease`) but
  saves the releases one at a time (`RefreshEntityServiceBase` -> `SaveEntity` -> `UpdateMany([one])`), while an import
  or a release switch writes all of an album's releases at once (`ReleaseRepository.SetMonitored`, PUT /album). A
  switch that lands mid-refresh is then overwritten for the releases the refresh saves later: two monitored. Lidarr's
  log: RefreshArtist 'Macy Gray' 16:54:52, RefreshAlbum 'Big' 16:54:54, an import of the FLAC discography's 'Big'
  folder 16:54:56 (its files went onto release 12345), the first error 16:55:27.
- Fix (THE RULE: the pipeline repairs, a code change): (1) the Lidarr client notes a 500 whose message is this one;
  (2) the reconcile thread then finds the album (artists' album lists, then the album ids of the failing artist from
  /track, then GET /album/{id}) and asks Lidarr for RefreshAlbum on it: Lidarr's own MonitorSingleRelease keeps the
  monitored release that holds the most files (here 12345, 13 files) and unmonitors the other; at most once every
  30 min; (3) the pipeline's own release switch waits for a running RefreshArtist/RefreshAlbum of that artist or album
  (up to 120 s) and does not switch while one runs. Measured for the locate step: 0.44 s per artist's album list
  (40 artists 17.7 s; 761 artists), recently refreshed artists first, stop once /album reads again.
- Code by a Sonnet worker in a scratch clone of DANIEL's repo (a29d993, 4 ahead of origin/main),
  `lab/agents/cue-multirelease.md`; the session reviews, tests in the image on Park, deploys when idle.

## 2026-11-01 17:38 cue_pipeline: a held library copy with nothing better in it is deleted (Dan's "library has better" / "same quality"); a better one stays; dcae106, deploy waiting for idle

- Dan's rules for the held downloads of an album the library has (15:0x): "if library has better - then why are these
  downloaded", "if it is the same quality as the library why was it dowlnloaded", "if the download is better than the
  library - then it should overwrite it". THE RULE: a pipeline change.
- **dcae106** (scratch clone; **0154256** on DANIEL by `git am`, tree 18c0d9dd = the scratch clone's; DANIEL 3 ahead
  of origin/main): the unwanted-download discard also takes rows whose summary says the library has the album, with one
  more condition, `_held_no_better_file`: no file of the download is better than the library's own file of the same
  song. Same song: the titles agree (`song_harvest._same_song_title`), the variant words agree (live, remix, demo,
  edit ...: never a live take for a studio one) and the lengths are within 3 s, on any album of the artist with
  files. Better: a strictly higher place in the artist's quality profile (Lidarr's parse of each file in its import
  preview, a GET, against the library file's quality). A row with a better file stays (an upgrade to import later);
  anything unknown keeps the row (no artist in Lidarr, profile or library qualities not read, an untagged file, a file
  the preview does not parse, a multichannel download, Lidarr failing). At most 3 such rows a pass
  (`held_auto_discard_library_max_per_pass`, Settings tab; 0 turns it off); a kept row is checked again after 6 h or
  when its folder changes. All the other guards stay (harvest judged the folder as it is, nothing pending, no
  monitored Lidarr album missing it, download finished, not hand-added, not the keep folder).
- Tests: 8 new (same quality deleted, worse deleted, a better file kept and not asked again within 6 h, a live take
  is not the studio song, another length is not the same recording, unknowns keep the row, multichannel stays, no
  budget leaves them); 643 pass in `cue_pipeline:base` on Park (quiet).
- Deploy: `/tmp/cue-quiet-deploy.sh guard-20261101-librarycopies` started 17:38:39, idle at 17:42:09 (22 checks),
  deploy.sh exit 0 at 17:42:47 ("command ok", restarts=0, image 142cc68e4292; `/app/orchestrator.py` has the new
  check); rollback `guard-20261101-unwanted`.
- Watched (17:49): the 17:43 pass deleted More Abba Gold ("Lidarr's album is complete, none of its 12 file(s) is better
  than the library's (3 are songs the library holds)") and Frida's The Sun Will Shine Again CD2 (1 song held); the
  17:49 pass Frida's CD1 and 13 no-album rows that had become eligible (Ellen Allien 7, Ludovico Einaudi's Seven Days
  Walking box CDs 4, Allred, Sugar Pie DeSanto, Chambao CD2; each by deselecting only its album in a bigger torrent).
  No failed discard, no traceback; 69 held rows at 17:49 (new downloads keep arriving).
- The cue repo's note (HANDOFF.md: Live now, item 16): 94ca3a6 in the scratch clone, **a29d993** on DANIEL by `git am`
  (tree 078c32bc = the scratch clone's); DANIEL 4 ahead of origin/main.

## 2026-11-01 17:34 cue_pipeline: the 43 held downloads "with a library copy" read through Lidarr's own preview: none is a better copy of a library album

- After the no-album deletes, the held rows whose library summary says "in the library" (43 at 17:2x) looked like Dan's
  other cases ("library better", "same quality", "download better: overwrite"): 15 same quality with more tracks, 8
  download better with fewer, 8 library better with fewer, 7 download better with more, 5 library better with more.
- The summary's library match is loose: Aretha Franklin's "Aretha's Gold [MFSL]" (5 FLAC) was compared with the
  library's "Aretha (1986)" (27 MP3), a different album.
- Read-only check (`held-preview.py`: Lidarr's manual-import preview per folder with the artist's id, a GET; every
  non-GET request refused in the process; nothing imported, moved or deleted): no file is "not an upgrade" and none
  accepted. They are other albums or editions: "Album match is not close enough" (More Abba Gold against Gold, the
  Bon Jovi box set CDs against "Bon Jovi" at 27-46 %, Frida's "The Sun Will Shine Again" against "Shine", Lili
  Ivanova, Lowell Fulson, Odetta, The 4 Seasons), "no track" (Peggy Lee, Pearl Bailey), "Has fewer tracks than existing
  release" (Counting Crows This Desert Life 10, Safri Duo Episode II 4, Montell Jordan More 2, Kool & The Gang 1,
  Chambao 1), "Album release not requested" / "Has missing tracks" (Bon Jovi Cross Road editions); 5 artists not in
  Lidarr under those names; 13 folders with no audio Lidarr can read (Arielle Dombasle's 7, Pet Shop Boys "Very Flac",
  ABBA Super Trouper, Gin Blossoms ...: partial downloads or empty). Every matched track (59 files in 9 folders) belongs
  to a release with no library file, so no file maps onto a library file to replace.
- So by Lidarr's matching nothing here overwrites anything. Before any delete of these "library copy" rows, the
  pipeline must still compare each file with the library album's own files by title and duration (within 3 s, no
  live/remix difference) and keep a row with a file strictly better than its library file (Dan: "if the download is
  better than the library - then it should overwrite it"). Next: that check and the delete of the rest (Dan's
  "library has better" / "same quality": why downloaded) as a pipeline change.

## 2026-11-01 16:34 cue_pipeline: the held-download deletes watched (180 in 9 passes, 71 rows left); repo note 39c2a40 on DANIEL

- From 15:41 every curator pass deleted 20 held downloads nothing wants: 9 passes by 16:34 (180), no failed discard,
  one by deselecting only its album in a bigger torrent; 71 held rows left at 16:34 (about 39 of them no-album rows,
  so about two more passes). The "No companion audio" errors for Triumph and Arielle Dombasle in the same log are older
  and not from the deletes (their folders untouched, the audio still partial `.!qB` downloads).
- The cue repo's note "guard-20261101-unwanted is live" (HANDOFF.md: Live now, item 15 with what is left open):
  2242a71 in the scratch clone, **39c2a40** on DANIEL by `git am` (tree e56b9c02 = the scratch clone's). DANIEL is 2
  ahead of origin/main (a04136d, 39c2a40): Dan pushes, then Park's checkout is synced.

## 2026-11-01 15:37 cue_pipeline: held downloads nothing wants are deleted by the pipeline (Dan: "delete them"); a04136d on DANIEL; deploy waits for idle

- Dan 15:1x, asked whether the 221 held downloads with no matching album in the library should be deleted or kept:
  "delete them". THE RULE: the pipeline does it, so a code change.
- Read-only check first (Lidarr GETs, the harvest ledger, inside the container): 219 such rows at 15:1x, none wanted
  by a monitored Lidarr album: 103 artist in Lidarr (monitored) but no such album, 94 artist not in Lidarr, 11 artist
  unmonitored, 6 album complete, 3 album unmonitored, 2 not yet judged by the harvest (Triumph, its torrent still
  downloading). One row is the harvest's own keep folder `/downloads/_harvest_pending` (songs still wanted wait
  there): never touched.
- **0b24018** (scratch clone; **a04136d** on DANIEL by `git am`, tree 1bcf51fd = the scratch clone's, 1 ahead of
  origin/main: Dan had pushed 72e88fa, 5454e4e and fbbdb34): the curator's `_auto_discard_held_unwanted` discards a row
  the way the WebUI's Discard does (torrent removed or only this album deselected in a bigger one, folder deleted, row
  dropped), 20 a pass (`held_auto_discard_max_per_pass`), oldest first, only when: the row's library summary says not
  in the library; Lidarr, asked now, has no monitored album of it still missing tracks (Lidarr failing keeps the
  row); the song harvest judged the folder as it is now and has nothing pending there (harvest off or dry run: no
  deletes); no torrent of any category still writing into it; not hand-added, not the keep folder, not a root. Its own
  switch `held_auto_discard_unwanted` (on) in the Settings tab. 15 new tests; 635 pass in `cue_pipeline:base`.
- `cue_pipeline:base` was missing again at 15:2x (only `:latest` = `guard-20261101-zeropercent`, f0535f707d18):
  re-tagged from `:latest` (deploy.sh's own fix). Park's checkout synced to origin/main (fbbdb34).
- Deploy: `/tmp/cue-quiet-deploy.sh guard-20261101-unwanted` started 15:36:55; idle at 15:40:07 (20 checks), deploy.sh
  exit 0 at 15:40:46 ("command ok", restarts=0, image ee90a858867f; `/app/orchestrator.py` has the new pass);
  rollback tag `guard-20261101-zeropercent`. Expected after it: up to 20 rows a curator pass (every 300 s), so the
  219 in about an hour; each one logged "held auto-discard: deleted ...".

## 2026-11-01 15:12 cue_pipeline: the held downloads traced (Dan: "in the pipeline i have 274 that need attention ... And held is new - I dont even know what this menas")

Read only, inside the cue_pipeline container with its own config and clients (nothing secret printed):
`held_items.json`, qBittorrent's torrent list, Lidarr's grab history per torrent (`/api/v1/history`, eventType 1),
the harvest's log. Script `held-origin.py` (scratchpad), removed from Park after the run.
- **"Held" = the Needs-attention list** (#11, 4538e5b, 2026-07-28): a download the pipeline could not import by itself
  (outcome `failed` or `skipped_unmonitored`); its files stay where they are until someone picks keep existing /
  move held (overwrite the library) / discard in the WebUI. The curator (`curate_held_pass`) already clears three
  kinds on its own: nested duplicate rows, a monitored Lidarr gap the folder fills with exactly the album's track
  count (imported), and "green" rows (the library has as many tracks or more and the download is no upgrade). The
  green auto-dismiss only removes the row: the files stay, and the sweeps record them again (74 re-held today).
- **269 rows at 15:0x** (274 at 14:0x). Against the library: 221 no such album in the library, 20 library better,
  14 same quality, 14 download better.
- **Why downloaded:** 99 rows still have their torrent in qBittorrent: 98 are Lidarr grabs with releaseSource
  InteractiveSearch (the pipeline's own album search pushes a release through Lidarr), 1 Search; 4 lidarr-category
  torrents have no Lidarr grab. 94 of the 99 are another album of the torrent, not the album it was grabbed for (5 are
  the grabbed album): a discography or collection grabbed for one missing album brought the rest (46 torrents; most
  rows: Safri Duo 11, The Art of the Piano - 2017 10, Triumph - 2010 - Diamond Collection (FLAC) 9, Arielle Dombasle 7,
  Chambao 6, Kirk Franklin Discography 1993-2011 5). 166 rows: the torrent is gone from qBittorrent, the folders stay
  in /downloads (mostly created 08-13..08-19; `_harvest_pending`): no grab record left. The cause in code:
  `qbt_deselect.plan_torrent` deselects an album only when Lidarr has it 100 % present and the title is equal; an
  album Lidarr does not track (compilation, box, unmonitored, outside the metadata profile) is kept on purpose
  ("Mis-parses err toward KEEP"), downloads and ends held as "no monitored album target".
- **Live vs studio:** Lidarr's metadata profile "Standard" takes studio albums and soundtracks only; the song harvest
  refuses live / alternate take / remix / demo / instrumental / karaoke / reprise unless the wanted track says so, and
  needs the artist and the duration (10 s) to agree. It has scanned these folders: its pass at 15:00:32 read 264
  sources, 0 matches; in the logs 990 passes with 0 matches, 37 with 1-21.
- **Plan given to Dan** (a pipeline change, THE RULE; a dry run first that lists each row's verdict, then live):
  (1) library same or better and no song the library lacks: discard (files, torrent; a discography leaf only
  deselected); (2) download better (lossless over lossy, multichannel over stereo, more bits or rate) for the same
  recordings (per track title + duration within 3 s, no live/remix marker difference): overwrite through Lidarr,
  verified, then the download goes; (3) no album in the library and nothing the harvest wants: discard; (4) the
  cause: a multi-album torrent grabbed for one album keeps only what a monitored album wants selected. Asked Dan
  whether (3) may discard; (1) and (2) are his own rules (the message above).

## 2026-11-01 14:18 cue_pipeline: the state at 14:0x (Dan: "how are ... the pipeline"); 4 ERROR lines, all harmless

Read only (qBittorrent API with cue_pipeline's own login, never printed; `docker logs`; the library on disk).
- qBittorrent 13:58: 159 torrents (162 at 11:55): lidarr 141 = 71 at 100 % (forcedUP 40, stalledUP 21, stoppedUP 10;
  added 08: 2, 09: 6, 10: 46, 11: 17), 60 downloading (forcedDL 43, stalledDL 10, forcedMetaDL 5, downloading 2; the
  oldest added 09-29: Triumph 99.9 %, The Sweet Inspirations 97 %), 8 missingFiles and 2 with every file deselected,
  all kept (songs Lidarr does not hold: Safri Duo x2, Chambao, Gladiator, The Art of the Piano, Legrand Jazz, L.Fulson,
  Hot Chocolate; Zwan, Vadim Tsagareishvili); tv-sonarr 15 (Abbott Elementary missingFiles); none 3.
- Lifecycle since 11:55: removed Atlanta Rhythm Section - коллекция (12:20, fully imported), Nat King Cole -
  Unforgettable (1996) (12:49, fully imported), Barry Manilow Copacabana and Seal Deluxe (13:01), B.B. King Legendary
  Album Collection (13:39, every file deselected: partial files deleted, blocklisted), Etta James Greatest Hits (12:50,
  entry only, blocklisted), 4 "REMOVED torrent (every song is already in the library)" (12:36-12:51); paused Priscilla
  Ahn (6/7) and Syl Johnson (12/257; one track "would be imported (Lidarr: accepted)", re-checked every few minutes).
- ERROR lines since the deploy (11:27): 4. Three "No companion audio next to ... .cue" (12:05-12:08, Atlanta Rhythm
  Section - коллекция: cue sheets without their audio; the torrent was removed at 12:20 as fully imported). One "Both
  Lidarr strategies failed for Nat King Cole - Unforgettable.flac.cue ... Source folder and split files are preserved"
  (12:39:04): not true. Lidarr's ManualImport (cmd 545647) started at 12:38:13 and emptied the staging folder by
  12:38:33; it had not reached a terminal state after the 300 s wait. The 24 tracks are in the library
  (`/mnt/user/Audio/Music/Nat King Cole/The Unforgettable (2008)/CD 01|02`, mtime after 12:30). An existing wording
  and timeout weakness of the orchestrator (not the zeropercent change); nothing lost. A possible pipeline fix (its
  rule: only the pipeline fixes things): an emptied staging folder counts as imported.
- Dan 13:5x: "lets keep home assistant off for now": the GPU gate stays blind (Home Assistant off = free).

## 2026-11-01 11:59 cue_pipeline: the "pruned" images were archived first; DANIEL 3 ahead

- `/mnt/user/System Backups/docker-images/` holds `cue_pipeline_base.tar.zst` and every `cue_pipeline_guard-20261031-*`
  (1 Nov 03:21-03:24, ~276 MB each), beside the 4 Oct batch: the images were saved, then removed from Docker (all but
  the one the container ran). No user script, plugin setting or cron saves or removes images: a one-off (Claude was
  off then). Nothing is lost; `zstd -dc FILE | docker load` brings one back. The 11:2x entries' "pruned" means this.
- The cue repo's note: a8afab3 = fbbdb34 on DANIEL (`git am`, tree ef27361f = the scratch clone's). DANIEL is 3 ahead
  of origin/main (72e88fa, 5454e4e, fbbdb34): Dan pushes, then Park's checkout is synced.
- Park's user share is 99 % full (73 GB free of 5.4 TB).

## 2026-11-01 11:56 cue_pipeline: the first lifecycle pass under zeropercent removed 40, kept the songs; docs on DANIEL

- 11:45-11:54, "qbt lifecycle: removed 40 fully-imported, paused 1 mid-import torrent(s)":
  - 19 with every file deselected: 15 "REMOVED (every file deselected; its partial files and extras deleted;
    blocklisted in Lidarr)" (VA - Stax Singles Vol. 4, Atb, Inner Circle, Carly Simon x4, Stevie Wonder, Marvin Gaye,
    Clint Black, Barenaked Ladies, Nat King Cole Best Of (DSF), George Benson, Barry Manilow, Bill Laurance), 2 the same
    without a Lidarr queue row (Matt Berry, Shaggy), 2 "removed torrent entry only (... nothing of it under
    /downloads; blocklisted)" (Nat King Cole Trio Essential Classics, Nat King Cole Live At The Blue Note).
  - 21 "REMOVED (fully imported)": all 21 were missingFiles at 10:48 (Nat King Cole Unforgettable, Julie Zenatti, The
    Staple Singers, Journey, Moby, Elmore James x2, The Weeknd, Diana Krall, J Balvin, Glass Animals ...).
  - Kept, "NOT removing ... is not an album the library holds complete; keeping data": Safri Duo (x2), Chambao,
    Gladiator, The Art of the Piano, Michel Legrand & Miles Davis (missingFiles with songs); paused: Four Seasons (a
    progress-1.0 torrent, 2/24 imported, the old rule).
- qBittorrent at 11:55: 162 torrents (192 at 10:48; lidarr 145, tv-sonarr 15, none 2). Left with every file deselected:
  Zwan - Discography and Vadim Tsagareishvili - A Tribute to Nat King Cole (finished songs on disk: kept). missingFiles:
  the 8 lidarr ones with songs (L.Fulson'92 and Hot Chocolate not re-checked yet: the 6 h throttle) and Sonarr's Abbott
  Elementary (not the pipeline's category). At 100 %: 65 lidarr (forcedUP 35, stalledUP 23, stoppedUP 7), Dan's rule
  open. No ERROR in the pipeline's log since the deploy.
- The repo's docs commit bc47e23 ("docs: guard-20261101-zeropercent is live": Live now, the pruned base, the idle
  check, open item 14) is 5454e4e on DANIEL by `git am` (tree 2cef7e66 = the scratch clone's): DANIEL is 2 ahead of
  origin/main (72e88fa, 5454e4e); Dan pushes, then Park's checkout is synced.
- Home Assistant's VM on Park is shut off ("Home Assistant: shut off" in virsh; its API does not answer): the GPU gate
  of cue_pipeline and of the subtitles reads DANIEL's GPU load from it and counts "no answer" as free, so both translate
  on the 3090 even while Dan games. Not started by Claude (Dan's VM; asked on Discord).

## 2026-11-01 11:40 cue_pipeline: guard-20261101-zeropercent live (11:27)

- Deploy: idle at 11:26:32 (9 checks), deploy.sh exit 0 at 11:27:07 ("command ok", 0 restarts); `/app/qbt_deselect.py`
  has `_lifecycle_owns`. Start: LLM reachable (Ollama on DANIEL, Qwen3.8, `num_ctx` 16384), qBittorrent loop enabled
  (every 30 s, deselect, manage_completed), "resumed the re-check state -- 253 completed torrent(s) already checked".
- A background wait on Park collects the first lifecycle pass's lines (it runs after the deselect pass, up to an hour
  after the restart); each removal is read against the 10:48 disk check before the repo's docs commit.

## 2026-11-01 11:27 cue_pipeline: finished torrents at 0 % become the lifecycle's (e6face8 = 72e88fa on DANIEL); deploy waits for idle

Dan (11:0x): "im going out. make sure you look into anything and the cue pipeline issue". Read (code, log, disk) before
the change, against the 10:48 qBittorrent read:
- **18 "seeding" at 0 % = every file deselected.** The deselect pass keeps a torrent whose every song it deselected
  when some are not proven in the library ("keeping torrent data: N deselected song(s) are not proven in the
  library"). qBittorrent counts a torrent with nothing wanted finished at once (`completion_on` set) and shows 0 %
  (wanted part done, nothing wanted). On disk: 14 folders hold only `.!qB` partial files (songs cut off by the
  deselect), 2 hold finished songs (Zwan - Discography 6, Vadim Tsagareishvili - A Tribute to Nat King Cole 10), 2
  have no folder.
- **32 `missingFiles`, all completed once:** the pipeline moved or deleted their files (Nat King Cole - Unforgettable
  (1996): staged 08:42, imported 08:53, then flagged), so qBittorrent reads 0 %. 23 folders without audio, 8 still with
  songs (L.Fulson'92 16, Safri Duo 4 + 4, Chambao 90, Gladiator 3, Hot Chocolate 40, The Art of the Piano 178, Legrand
  Jazz 11), 1 folder gone.
- **Why nothing removed them:** the lifecycle walked only progress 1.0. The dead-grab reaper (live
  `QBIT_DEAD_GRAB_GRACE_MINUTES=1440`) took both kinds for grabs that never started (its states include stalledUP,
  forcedUP, missingFiles): 24 h after the ADD it deletes them with their data, unread, and blocklists the Lidarr queue
  row. Today 09:10 "Peggy Lee - Classics & Collectibles (2CD)" and 10:16 "The Staple Singers - The First Family Of
  Gospel" (missingFiles, 30.6 d). For the 8 with songs not imported, and the 2 deselected ones with finished songs,
  that would have deleted music the library may not hold (25 of the 32 were added today: from tomorrow).
- **e6face8** (the scratch clone; 72e88fa on DANIEL by `git am`, the same tree, 1 ahead of origin/main: Dan pushes,
  then Park's checkout is synced): `_lifecycle_owns` = progress 1.0, or completed once and now missingFiles or nothing
  selected in a finished state; the lifecycle walks these and both reapers leave them. A missingFiles torrent follows
  the existing rules (no audio in its folder -> removed with its data; songs on disk -> removed only when Lidarr holds
  them, else kept for the WebUI; no folder -> entry only) and is never paused. A torrent with every file (music among
  them) deselected leaves once `completion_on` is 5 min old: with its data when its folder holds only partial files and
  extras, or no folder but its `.<hash>.parts` under the download root (the 34 part files there all belong to live
  torrents, no orphans); else the entry only; a finished song or disc image keeps it. Its Lidarr queue row is
  blocklisted, as the reaper did. 19 new tests, 620 pass in `cue_pipeline:base` (quiet: `--cpus=0.5`).
- **`cue_pipeline:base` was gone again** (only `:latest` = `:guard-20261031-nopictures`, 280f57b46918; the rollback
  tags back to `guard-20261031-sacdchain` gone too; no prune in the user scripts or cron, no image delete in Docker's
  event buffer): re-tagged from `:latest`, deploy.sh's documented recovery. Rollback for this deploy:
  `guard-20261031-nopictures`.
- **The idle check of the earlier deploys never saw processes:** `docker top cue_pipeline -o args` fails on Park
  ("Couldn't find PID field in ps output"), so its count was always 0. Now `-o pid,args`. Idle = no `/api/activity`
  item, no ffmpeg/sacd_extract/7z/dvda/sox/shntool/fpcalc/flac process, no import, hand-off, grab or staging line in
  the last 60 s (`/tmp/cue-quiet-deploy.sh` on Park, up to 90 min).
- The 60 at 100 % (Lidarr does not hold their albums complete) are unchanged: kept by design for the WebUI; Dan's rule
  for them is still open.

## 2026-11-01 00:06 cue_pipeline: the state at Claude's power-off

- Live `guard-20261031-nopictures` (since 23:35:40). The recount planned for ~00:24 did not run (Claude turned off).
  At 23:48: 502 pictures still to download in 16 torrents, each due at its 30-min re-check. Next cue_pipeline task:
  one read-only count with `windows/tools/cue-picture-count.py` (its header has the command).
- DANIEL: af338d7, 6a29b04 and ef27030 wait for Dan's push; after it, sync Park's checkout (`git -c
  safe.directory=$D -C $D fetch -q origin`, then `reset -q --hard origin/main`, D=/mnt/cache/appdata/cue_pipeline_src).
- Lidarr's metadata settings before the 23:34 change (the undo): `windows/lidarr-metadata-before-20261031.json`.

## 2026-11-01 10:55 cue_pipeline: why seeding and 0 % torrents stay in qBittorrent (read only)

Dan: "what is going on with the cue pipeline in qbitt torrent. i see torrents that are still seeding. do we need them?
I see torrents with 0 perceent taht are also seeding. why are they not removed?" Read only (qBittorrent API with
cue_pipeline's own login from its template, never printed; /app code; the log). 192 torrents at 10:48:
- 18 `lidarr` at 0 % in forcedUP/stalledUP, all added 10-31, 0 MB selected: the deselect pass dropped every file
  (owned albums, video, pictures), so qBittorrent counts them finished. The lifecycle (`qbt_deselect.py` ~l. 1351)
  skips completed torrents with no selected audio ("not a music torrent (or all audio deselected) -> ignore"): nothing
  removes them.
- 60 `lidarr` at 100 % seeding (some since 2026-08-16, ratio 0.00): the lifecycle removes a torrent only when its
  audio left the folder (imported) or Lidarr holds every file at the same or better quality; else "NOT removing ...
  is not an album the library holds complete; keeping data" (Cher "Oh No Not My Baby" CDM, Isaac Hayes "Best Of XL",
  02:36 today), for the WebUI to resolve.
- 31 `lidarr` `missingFiles` (data gone; the lifecycle only walks progress 1.0 torrents with a folder), 13 `tv-sonarr`
  (Sonarr's), 3 uncategorised.
- Told Dan; next (after the subtitles): a pipeline change (THE RULE) that removes the all-deselected and missingFiles
  torrents, and Dan's rule for the stuck 100 % ones.

## 2026-10-31 23:49 cue_pipeline: pictures deselected in 20 torrents; the repo's Live now docs applied on DANIEL

- The watch (/tmp/nopic_watch.sh) ended at 23:48:17 with 20 "PICTURES -> deselect" lines, 23:36:44-23:47:23, each
  followed by "-> deselected N file(s)" (no FAILED), no Traceback or ERROR. E.g. [OST] Underworld 8, Journey - Arrival
  10, Mauro Picotto - The Album 9, Peggy Lee - That Old Feeling 8, Diana Krall - Wallflower 4.
- Read-only recount 23:48: 215 torrents; 1,801 pictures, 1,500 selected, 502 still to download in 16 torrents (36
  before). The 16 are torrents planned before the restart, waiting for their 30-min re-check (among them '2011 - The
  Collection (6 Complete Albums)' with 440, Cream - Classic Artists 218 MB, Roberta Flack Sings The Beatles 160 MB),
  and one added at 23:47. A recount runs in the background at ~00:24.
- Repo docs commit "guard-20261031-nopictures is live" (6aefae6 in the scratch clone) applied on DANIEL with `git am`:
  ef27030; DANIEL is 3 ahead of origin/main (af338d7, 6a29b04, ef27030), tree 0936331 = the scratch clone's. Dan
  pushes; then Park's checkout is synced.

## 2026-10-31 23:36 cue_pipeline: guard-20261031-nopictures live

- Deploy: quiet at 23:34:51 (36 checks), deploy.sh exit 0 at 23:35:40; running, 0 restarts; /app/qbt_deselect.py has
  `_picture_file_indices`. Startup: "LLM reachable: Ollama (http://daniel:11434 ...)" (DANIEL on); "qBittorrent loop:
  enabled (every 30s, deselect=True, ... pause-scan=False ...)"; "resumed the plan ledger -- 127 torrent(s) already
  planned", so each of those drops its pictures at its next re-check (redeselect_recheck_seconds 1800).
- A background wait on Park (/tmp/nopic_watch.sh, up to 75 min or 20 lines) collects the "PICTURES -> deselect"
  lines; then the read-only picture count runs again.
- The repo's "Live now" docs commit follows the watch (af338d7 and 6a29b04 wait on DANIEL for Dan's push).

## 2026-10-31 23:34 cue_pipeline: Lidarr's artist and album images off (Dan); patches applied on DANIEL, which is on

Dan (23:33): "trun them off. the pc is not off".
- Lidarr (PUT /api/v1/metadata/{id} on Dan's word, 202 each, 23:34): Kodi (XBMC) / Emby (id 1) and Roksbox (id 3):
  artistImages and albumImages true -> false, read back. Their other fields (artist and album metadata, track
  metadata) and WDTV are unchanged. Undo: those four fields back to true (Settings > Metadata). Pictures Lidarr
  already wrote stay in the library folders.
- DANIEL answers `ssh daniel-win` (hostname Daniel): it was not off. The repo was at 8cb2f11 = origin/main, clean.
  `git am` of the series: af338d7 (docs: sacdchain live) and 6a29b04 (no pictures); tree 2c73b03 = the scratch
  clone's; 2 ahead of origin/main: Dan pushes. The copied patch on DANIEL is deleted; `windows/pending-cue-pipeline.patch`
  is removed here.
- The deploy `guard-20261031-nopictures` still waits on Park for quiet.

## 2026-10-31 23:29 cue_pipeline: no pictures (Dan); 5b01d41 tested, the deploy waits for quiet

Dan (23:18): "lidarr keeps images to be downlaoded. At one pont i requested no pictures and I am still seeing them".
- History: no earlier request for no pictures is recorded (this log, HANDOFF-windows.md, the repo's HANDOFF.md and git
  log, Claude's transcripts on claude-a). DANIEL's own Claude transcripts cannot be read while it is off.
- Read-only (23:20, GET only, from the container): qBittorrent v5.3.0, 216 torrents (lidarr 194, tv-sonarr 18, none
  4). 176 carry pictures: 1,827 picture files, 1,590 selected, 566 still to download in 36 torrents (e.g. '2011 - The
  Collection (6 Complete Albums)' 440 pictures, 57 MB; 'Cream - Classic Artists' 218 MB; 'Roberta Flack Sings The
  Beatles' 160 MB; 'Journey - Arrival' 148 MB). qBittorrent's "Excluded file names" is off and empty. Lidarr:
  importExtraFiles false (extensions 'srt'); metadata writers on: Kodi (XBMC) / Emby (artist and album metadata,
  artist and album images), Roksbox (track metadata, artist and album images), WDTV (track metadata).
- Cause: the deselect pass (qbt_deselect) drops video, owned albums and noise folders, never pictures; no setting
  for them existed.
- Fix 5b01d41 (scratch clone, on 24ddb49): `_picture_file_indices` (.jpg .jpeg .jpe .jfif .png .gif .bmp .tif .tiff
  .webp .heic; still selected, not finished) is deselected in `process_torrent` beside the video, whatever the album
  plan says, at first sight and at each re-check (redeselect_recheck_seconds 1800 live). Finished pictures and
  hand-added torrents (no category) are untouched. `qbittorrent.deselect_images` (default true, env
  QBIT_DESELECT_IMAGES). Nothing in the pipeline reads a picture file. 18 new tests; 601 pass in cue_pipeline:base on
  Park.
- Not changed: Lidarr's own metadata images (a Lidarr setting; asked Dan).
- Deploy `guard-20261031-nopictures` (rollback `guard-20261031-sacdchain`) waits on Park for quiet (background loop).
- DANIEL is off: `windows/pending-cue-pipeline.patch` (24ddb49 docs, 5b01d41) replaces
  `pending-cue-docs-sacdchain.patch`; `git am` it there, Dan pushes, then Park's checkout is synced.

## 2026-10-31 20:34 cue_pipeline: guard-20261031-sacdchain live; Lara Fabian 9 went through, torrent and folder gone

- Deploy: quiet at 19:43:14 (111 checks), deploy.sh exit 0 at 19:43:58; running, 0 restarts; "LLM not reachable yet
  ... LLM decisions wait until it is; everything else carries on" (DANIEL off); Lidarr reachable; no ERROR.
- Lara Fabian 9, read from the log: 19:43:48 "SACD: deleted FABIAN LARA - 9 CD1.iso -- its 11 FLAC carry the whole
  6-channel area (11 track(s))"; 19:44:09 hand-off (tag identity 'FABIAN LARA' found nothing, folder identity 'LARA
  FABIAN' / '9' matched); pre-flight 11/11 (the AAC copies); "is in the library (11/11), but 01 - LA LETTRE.flac would
  be imported (Lidarr: accepted) -- NOT deleting; importing instead"; 11 candidates [OK]; 19:46:52 "Pre-split handoff
  succeeded (0 audio files remaining)", "Lidarr reflects 11/11".
- Library '9 (2005)': 11 .flac (19:45-19:46) with the .xml sidecars; the .m4a are gone (Lidarr's recycle). Lidarr
  album 1203: 11 track files, all FLAC, mediaInfo.audioChannels 6.
- The lifecycle runs after the qBittorrent loop's deselect pass (up to an hour after a restart): 20:34:03
  "lifecycle: REMOVED (disc image spent, its tracks imported) 'LARA FABIAN - 9 (2005) [SACD] (ISO)'"; the torrent is
  gone from qBittorrent and the download folder is deleted (md5, sfv, jpeg, log with it).
- The repo's docs commit for this (24ddb49 in the scratch clone: Live now = guard-20261031-sacdchain) waits for DANIEL
  (off): `windows/pending-cue-docs-sacdchain.patch`, to apply with `git am` there and for Dan to push.

## 2026-10-31 19:35 cue_pipeline: Dan pushed 8cb2f11; Park checkout synced; DANIEL being turned off

Dan: "pushed"; then "i will have to turn off daniel so im turning it off".
- DANIEL's repo = origin/main (8cb2f11); Park's checkout reset to origin/main 8cb2f11 (it matches /tmp/cue_test, the
  deployed-to-be tree, except its own untracked config.docker.yaml and my-cue_pipeline.xml).
- With DANIEL off: no `ssh daniel-win`, and the pipeline's LLM (Ollama on DANIEL's Windows) is unreachable; the
  pipeline defers only LLM-bound decisions. The deploy `guard-20261031-sacdchain` still waits for quiet on Park;
  Lara Fabian 9's chain (spent ISO, hand-off, lifecycle) needs no LLM.

## 2026-10-31 19:23 cue_pipeline: SACD chain and multichannel rule committed (8cb2f11); deploy waits for quiet

Dan (between 18:57 and 19:01): "ok go ahead".
- The Sonnet worker (lab/agents/cue-sacd-chain.md) reported 583 tests OK (497 + 86 new) and seven risks; the session
  read the whole diff (lidarr.py trackfile_media/album_trackfile_media; dedup_downloads multichannel_over_library and
  folder_fully_owned; orchestrator same-pass flags, _sacd_iso_spent/_delete_spent_sacd_iso, the owned-branch verdict,
  _filter_acceptable's [MULTICHANNEL]; qbt_deselect's pure disc-image branch, completed torrents of our category
  only) and found no fault; claims.busy ignores the caller's own claim, _album_already_in_library needs every track
  imported. Rerun on Park: 583 OK; py_compile clean.
- Worker's open risk 2 answered from Lidarr's source (develop, checked 2026-10-31): ManualImport replaces the tracks'
  files whatever the profile says, and the import's UpgradeSpecification compares quality only (not cutoff or
  upgradeAllowed). Lara Fabian (artist 185) has profile 1 "Any": every quality allowed, upgradeAllowed false, cutoff
  "High Quality Lossy"; Lossless ranks above AAC-VBR, so her FLAC import as an upgrade.
- Committed 93ae598 in the scratch clone, applied on DANIEL as 8cb2f11 (tree d07271e1, the same; Dan had pushed
  d403c1e), 1 ahead. The repo's HANDOFF.md: Live now guard-20261031-twincues, the two new rules.
- Deploy `guard-20261031-sacdchain` waits on Park for a quiet moment (/tmp/cue_test = the tested tree). Expected at
  the start: Lara Fabian 9's ISO deleted ("its 11 FLAC carry the whole 6-channel area"), the hand-off and Lidarr's
  import over the AAC copies, then the lifecycle removing the torrent with its extras.

## 2026-10-31 19:07 cue_pipeline: the twin sheet went; Lara Fabian 9 is 11 FLAC 5.1

- 19:06:40 "Deleted twin cue 2 Unlimited - II (Enhanced) wav.cue -- its image 2 Unlimited - II (Enhanced).ape was
  downloaded whole in torrent '2 Unlimited 1998 - II (Enhanced)' and is gone -- split before, with its twin sheet";
  its cue_seen.json row is gone.
- 19:01:06 "DSD->FLAC: LARA FABIAN - 9 (2005) [SACD] (ISO) -> 11 FLAC (48kHz/16-bit)" (18:53:36-19:01:06, ~40 s a
  track; the bar went 0 / 9.1 / 18.2 / 36.4 % a minute apart). ffprobe: flac, 48000 Hz, 6 ch, layout 5.1, track 1
  234.27 s, 60.9 MB; no DSF left; the ISO and the extras are still there (the old code imports on the next pass).
- Lidarr source checked (develop, 2026-10-31): ManualImportService.Execute builds its decisions without the
  specifications (no "not an upgrade" check on the files sent), and UpgradeMediaFileService.UpgradeTrackFile always
  recycles the existing files of the tracks it imports, with no quality comparison: a 6 ch FLAC the pipeline sends
  replaces a 2 ch file.

## 2026-10-31 18:54 cue_pipeline: guard-20261031-twincues live; Lara Fabian 9's DSD->FLAC started with its bar

- The quiet wait found the pipeline idle at 18:53:06 (65 checks); deploy.sh exit 0 at 18:53:44 (d403c1e: twin sheets
  an earlier split left are deleted). Start: LLM and Lidarr reachable, hand-added pass on, running, 0 restarts, no
  ERROR.
- The startup sweep reached Lara Fabian 9 at once: /api/activity 18:53:54 stage "DSD->FLAC", "track 1/11 -- 01 - LA
  LETTRE", pct 0.0 (the per-track bar). Watching for the twin sheet's deletion (2 Unlimited, when the cue worker
  reaches it) and the conversion's end; the import then waits a pass under this code (the worker's same-pass change is
  not live yet).

## 2026-10-31 18:53 cue_pipeline: Lara Fabian 9 waits a pass per step; the ISO and torrent never go; multichannel rule

Dan (after 18:41): "Lara Fabian? why are there dfs file not converted to flat? why does it still exists there?
multichannel takes precedence over 2 Chanel and should have been replaced"; then "and once moved - everything
associated with the download - had to be deleted."
- State (read-only, 18:42): the download folder holds the ISO, 11 DSF (6 ch, 17:10) and the torrent's extras; the
  library's '9 (2005)' holds 11 AAC files, 2 ch, 44.1 kHz (Lidarr: album 1203, "AAC-VBR", mediaInfo.audioChannels 2);
  Lidarr had 1 of 11 registered until the library audit's positional import at 18:11:55 registered all 11 (not a new
  import: the files were there since April). Torrent 3511a563... category lidarr, stalledUP, five files (ISO, md5,
  sfv, jpeg, log).
- Causes in code: (1) a finished SACD extraction makes the cueless sweep `continue` ("Re-scan on the next sweep"):
  DSD->FLAC waits a whole pass, and its FLACs wait another (stability check); the startup pass began 16:15 and was
  still running at 18:45. (2) `delete_source_folder_on_success` is off (the owner's override), so nothing deletes the
  ISO, and the torrent lifecycle skips the torrent (`sel_audio == 0`: `.iso` is not an audio extension); a normal
  torrent is removed with its data once its audio left. (3) Lidarr judges quality only: 6 ch FLAC over 2 ch FLAC is
  "Not an upgrade", so `folder_fully_owned` calls it redundant and step 2b deletes it; `_extract_sacd_folder` also
  skips an ISO whose album is complete by name. For Lara itself, FLAC over AAC is an upgrade, so (3) does not block
  her album.
- A Sonnet worker (cue-sacd-chain, effort max) codes: the same-pass chain (extract -> DSD->FLAC -> hand-off), the spent
  ISO deleted under delete_originals once its FLACs carry the disc's whole best area (or the library holds it complete,
  lossless, at the disc's channels), the lifecycle removing a pure disc-image torrent with its extras once no ISO and
  no audio are left, and the multichannel rule (redundancy test, import filter, the SACD owned check). The twin-CUE
  deploy keeps waiting for quiet; its restart starts Lara's DSD->FLAC within seconds of the startup pass.

## 2026-10-31 18:41 cue_pipeline: twin sheets an earlier split left are deleted (Dan)

Dan (between 17:44 and 18:41): "make it delete twin ques after that".
- Cause: '2 Unlimited - II (Enhanced) wav.cue' names the APE image its twin '... ape.cue' split at 14:41; b6091cf
  (twins deleted with their image) went live minutes later. A sheet gone from disk leaves no ledger row, so no record
  ties the WAV sheet to the split. The read-only check over cue_seen.json found it is the only failed sheet whose
  image is missing (attempt 2 of the cap).
- Fix d403c1e on DANIEL (1 ahead of origin; Dan had pushed d960b8d): `_spent_twin_cue` -- with no companion, every
  FILE of the sheet must name (by stem) an audio file of our torrent (category lidarr) in the sheet's own folder that
  qBittorrent downloaded whole (progress 1) and that is gone from disk; then the sheet is deleted and its ledger row
  dropped, also for a sheet that already gave up. Anything less keeps the old failure. 16 new tests; 497 pass in
  cue_pipeline:base on Park (/tmp/cue_twin, copied to /tmp/cue_test).
- Deploy `guard-20261031-twincues` waits on Park for a quiet moment (no activity row, no ffmpeg/sacd_extract/7z/sox/
  shntool/fpcalc/flac process, no import, hand-off or grab line in the last 60 s). A restart before Lara Fabian 9's
  DSD->FLAC is fine: the DSF are on disk and the startup sweep reached that folder within 2 s last time.

## 2026-10-31 17:44 cue_pipeline: Lara Fabian 9 extracted; the interactive search uses Lidarr's releases again

- Lara Fabian 9: "SACD: FABIAN LARA - 9 CD1.iso -> 11 per-track DSF (multichannel) ... DSD path will transcode (ISO
  kept until verified import)" at 17:10:41 (started 16:16:04; 11 DSF, 5.33 GB, one track every ~5 min at the 0.5 CPU
  cap). The DSD->FLAC step runs when the cueless sweep's next pass reaches the folder (the startup pass, begun 16:15:58,
  was still walking other folders at 17:44); a background wait on Park samples its bar when it starts.
- Reconcile (17:32) found the folder first: manualimport 0 candidates (Lidarr reads no DSF), content-identify 11/11 by
  titles, "Force-import (exact)" -> "manual_import_positional: no candidates (0)": nothing imported; no release flip
  was needed (no "restored" line: release 11659 was already the monitored one). Harmless, old behaviour.
- The first interactive-search pass (16:32, 300 of 584 eligible albums across 103 artists): Lidarr's releases are
  candidates again (The Weeknd - After Hours (Deluxe) grabbed from Lidarr's list and accepted, 14/15 titles; Ike & Tina
  Turner - Come Together had 2 Lidarr releases skipped by the artist-name rule); Prowlarr still fills in where Lidarr's
  candidates fail (Come Together, Don't Play Me Cheap, Feel Good / Nutbush City Limits, Her Man... His Woman, all
  lossless). "N candidate(s) tried, none verified; needs manual attention" is only a log line before the Prowlarr
  fallback.
- 16:28 "No companion audio next to .../2 Unlimited - II (Enhanced) wav.cue": the torrent carries two sheets for one
  APE image; the APE and its sheet were split and imported at 14:41, minutes before b6091cf (twin sheets deleted with
  their image) went live, so the WAV sheet was left. It fails twice more, then sits in needs-attention. Not from today's
  code.
- Container running, 0 restarts; no ERROR or traceback from the new code.

## 2026-10-31 16:20 cue_pipeline: guard-20261031-handadded live, watched; Dan had pushed

- Deployed `guard-20261031-handadded` (code 9d94200 with e0c62da, c1936aa, 027984f): the wait on Park found the
  pipeline idle at 16:15:32 (17 checks: no activity row, no ffmpeg/sacd_extract/7z/sox/shntool process) and deploy.sh
  ran (exit 0, 16:16:14; running, 0 restarts; downloads=200 music=9).
- Watched at the start (16:15:53-16:16:20, read-only): LLM and Lidarr reachable; the three hand-added torrents stay
  ('Middle Earth Shadow of Mordor.dmg', 'Witcher 2 Assassins Of Kings', 'concierto chambao basico.AVI'); '2 Unlimited
  1998 - II (Enhanced)' adopted through its grab record (4/93 audio files); "Hand-added pass: enabled (every 1800s)";
  Peggy Lee's pre-split handoff ran again; "SACD: deleted what an interrupted extraction left in LARA FABIAN - 9 (2005)
  [SACD] (ISO) (2 file(s)) -- it runs again", then "SACD: extracting multichannel area from FABIAN LARA - 9 CD1.iso (11
  track(s))". No ERROR, WARNING or traceback.
- The bar works: /api/activity shows stage SACD, "multichannel, track 1/11 -- 01 - LA LETTRE", pct 0.6 (16:16:2x),
  1.8 (16:17:02), 3.7 (16:18:04), 7.7 (16:20:17). The DSF bytes match the pct (100 MiB at 1.8 %, 192 MiB at 3.7 %, 288
  MiB a minute later): ~96 MiB/min with the container at its 0.5 CPU cap (docker stats 50.3 %), so the 5.37 GB area
  takes ~55 min (done ~17:10), under the 7200 s limit the old code had too; then DSD->FLAC per track.
- Dan had pushed the 5 commits (DANIEL's origin/main = 0e7db08). Docs commit d960b8d (the repo's HANDOFF.md: "Live
  now" = guard-20261031-handadded, guard-20261031-wronggrab first for rollback) applied on DANIEL with git am (blob
  c503ecfe, the same as the scratch clone's); DANIEL is 1 ahead, Dan pushes. Park's checkout synced to origin/main
  0e7db08 (it was on 02fb97b); it matches the deployed /tmp/cue_test except its own untracked files.
- Next: watch Lara Fabian 9 to its FLAC import, the first interactive-search pass (Lidarr releases used again, no
  "no torrent candidates" flood) and the assembly pass.

## 2026-10-31 16:12 cue_pipeline: four fixes committed on DANIEL (not pushed), deploy waits for an idle pipeline

Dan (16:1x): "also - make a progress bar for teh sacd like when splitting a regular cue".
- DANIEL's repo, on 0a57a15, ahead of origin by 5 (Dan pushes; tree 8269b28e, the same as the scratch clone's):
  90798af hand-added rules (the Sonnet worker's code; the session's review added: removal only when the torrent's own
  file list holds just music and sidecars and every audio file was checked, copies only of albums with a known track
  count, a Lidarr failure decides nothing, the "worse" check at most every 6 h per torrent, a startup refresh without
  Lidarr calls); 29c3df3 `_is_torrent_release` (Lidarr's "TorrentDownloadProtocol"); a3c803b Find missing in the
  background with a status per row; bd7cc6c interrupted extractions (a leftover `.sacd_extract_tmp` is deleted on the
  way in and the extraction reruns; a `.dvda_extract_tmp` older than the process is a leftover; no pass takes the
  pipeline's temp folders; SACD progress bar from the DSF bytes against `sacd_extract -P`'s area size, DSD->FLAC bar per
  track); 0e7db08 the repo's HANDOFF.md. 481 tests pass in cue_pipeline:base (twice: scratch tree and /tmp/cue_test).
- Lara Fabian 9's multichannel area: 6 channels, 11 tracks, 42:15:32, so ~5.4 GB of DSF to write (the ISO is 2.95 GB,
  DST-compressed).
- Deploy `guard-20261031-handadded`: a background wait on Park polls `/api/activity` and the container's processes every
  10 s and runs `tools/deploy.sh` at the first moment with no split, extraction or transcode (at 16:1x a CUE split of
  "2002 - The Others" was on track 11/12). Park's checkout sync waits for Dan's push.

## 2026-10-31 16:00 cue_pipeline: why Find missing never found anything (Lidarr's protocol name); its fix and the background start

Dan (16:0x): "ok, go ahead. I will need it to wrok".
- Root cause (measured, read-only): Lidarr 3.1.6.5079 (image of 10-26, container updated 10-28 11:27Z, running since
  10-31 13:09 after Lidarr was stopped from 10-28 to today) names a release's protocol "TorrentDownloadProtocol"
  (`GET /api/v1/release?albumId=46907`, Cream: both releases). The pipeline kept only `protocol == "torrent"` in three
  places (`_rank_releases`, `assembly_find_missing`, `_rank_artist_releases`), so every Lidarr release was dropped: Find
  missing always answered "your indexers offered no torrent", and every interactive search logged "no torrent
  candidates" and fell back to Prowlarr (66 times in today's log; on 10-01 ~180 grabs from Lidarr's list per log file).
  Lidarr's searches themselves are quick (Cream: artist 11.4 s, 210 seeded results; album 6.5 s).
- Scratch clone 2 (`la/repo2`, base 0a57a15), two commits: 106b1eb `_is_torrent_release` ("torrent",
  "TorrentDownloadProtocol", 2) at the three places + tests; then (uncommitted while the full suite runs) Find missing
  answers at once: `assembly_find_missing_start` queues the album for one background thread (cue-asm-find), the plan's
  `hunt` keeps state/note/finished, the continuing hunt writes its answer too, the Assembly row shows "searching…",
  "hunting · n of m release(s) tried" or "last search: …" and refreshes every 15 s while a search runs; every outcome is
  logged at INFO. Page JS checked with node (`node --check`), 8 new tests pass in the image.
- 27 of the 28 assembly plans have missing songs; none has ever had a hunt record.

## 2026-10-31 15:53 cue_pipeline: the Assembly tab's "Find missing" (Dan: "I am not sure anythign happens")

Dan (15:5x): "ok go ahead. also, when i go to assembly nd I hit find missing, I am not sure anythign happens. this needs
to be looked at". Read-only so far (code at 0a57a15, Park's logs):
- The button runs the whole hunt inside the click's request: `POST /api/assembly/find` -> `assembly_find_missing`
  (orchestrator.py ~12379) asks Lidarr for an artist-wide interactive search and then the album's (each may take up to
  120 s: `release_search_artist` / `release_search`, lidarr.py ~490-530), then grabs and waits for the torrent. The page
  shows "working..." for 3.2 s (`toast`, webui.py ~511) and the answer only when the request ends, again for 3.2 s.
- A refusal before a grab (no plan, nothing missing, no torrent with a seeder, every release tried, a Lidarr error) is
  never logged: it only goes back to that toast; the WebUI logs requests at DEBUG. No "assembly: grabbing" line is in
  any `pipeline.log*` (10-01 and 10-31), and `assembly.json` holds no `hunt` record at all, so no click has ever reached
  a grab. A re-plan does keep a hunt (checked), so that is not the cause.
- Fix (after the hand-added deploy; it changes orchestrator.py too): the button starts the hunt in the background and
  answers at once; each Assembly row shows the hunt's state (searching, tried n of m, grabbed X, nothing found and why);
  every outcome is logged at INFO. Order now: hand-added deploy, Find missing, then (Dan: "at the end") resume after an
  interruption with the leftovers deleted.

## 2026-10-31 15:47 cue_pipeline: hand-added code with a Sonnet worker; Lara Fabian 9's interrupted extraction, cause

- The code for Dan's hand-added rules (proof-based adoption, `handadded.py` fencing their folders, the hand-added pass)
  is being written by a Sonnet worker in a scratch clone (`lab/agents/cue-handadded.md`); the session reviews the diff,
  tests in the image on Park and deploys only when no job runs (Dan's complaint about the cut extraction).
- Lara Fabian 9 (read-only): the extraction started 15:08:04 ("SACD: extracting multichannel area from FABIAN LARA - 9
  CD1.iso") and was killed by Claude's stop at 15:15:15. It left `.sacd_extract_tmp/9/6ch/` with `01 - LA LETTRE.flac`
  and `02 - UN AVE MARIA.dsf`; the 2.95 GB ISO is intact. Cause it is not resumed: `_extract_sacd_folder`
  (orchestrator.py ~3034) takes any .dsf/.dff/.flac under the folder as "already extracted", and its rglob also searches
  `.sacd_extract_tmp`; so it skips the extraction and drops to the DSD path. Reconcile also probed the temp folder
  (15:30:46). Fix after the hand-added deploy (Dan: "do it at the end"): leftovers of a killed run don't count, the
  temp folder is skipped by the other passes, and the extraction runs again. Dan (15:5x): "will the leftovers from
  the interupted extraction be deleted? they should be": the stale `.sacd_extract_tmp` is deleted first, in every
  path (today only right before an extraction, so not when the album is owned or the ISO unreadable).

## 2026-10-31 15:38 cue_pipeline: the 45 "hand-added" torrents were the pipeline's own; Dan's hand-added rules

Dan (15:1x): "C:\Users\zvani\Documents\GitHub\cue_pipeline\Lidarr_accessory is the lidardd thing in git. I have
nothign to push!"; "if an artist lidar doens t have - why is there a download? I dont understand the hand added thing.
if it hand added - it stays."; "but listen. if it found a better torrent than the hand added one - we keep the better
one!". Asked (AskUserQuestion), he chose "Remove it with its files" for a worse hand-added torrent once Lidarr holds
every song of it in better quality, and "Yes, copy it in" when the hand-added one is better or Lidarr lacks the music
(a copy; the torrent and its files stay). Then: "btwm your restart of the container interupted the sacd extraction of
lara fabian 9. I expect if someting is interupted, to be resumed later"; "do it at the end".
- Push: nothing waits. GitHub `main` = DANIEL's HEAD 0a57a15; the repo's reflog shows "update by push" at 15:13:29
  (Dan's push of the 9 commits). The SSH session still can't push (Git Credential Manager has no credential store there).
- The 15:07 deploy (ddf89d6) adopted 45 uncategorised torrents into `lidarr` in one pass (15:07:50). Claude took them
  for Dan's and stopped `cue_pipeline` at 15:15:15, then started the same container again at 15:24:34 (down 9 min). The
  stop cut Peggy Lee's pre-split handoff and Lara Fabian 9's SACD extraction (Dan). After the start, the reconcile pass
  found the half-done `.sacd_extract_tmp/9/6ch` (2 files) and did not force it (15:30:48).
- Measured (read-only: qBittorrent's torrent list, Lidarr's history by downloadId, the pipeline's `grab_targets.json`):
  none of the 45 was added by hand. 40 have a Lidarr `grabbed` event for their hash (releaseSource InteractiveSearch, the
  pipeline's search; RuTracker, 1337x, The Pirate Bay), the other 5 are in the pipeline's grab record. Christina
  Aguilera 1999-2003 was grabbed by Lidarr on 10-01 10:36 for the album "Christina Aguilera": the 14:46 entry's "added by
  hand" was wrong (it looked by name, not by downloadId). Why these grabs had lost their category is not found: Lidarr
  has one client (category `lidarr`, no post-import category), and the pipeline sets a category only in the adoption.
- qBittorrent now: 120 `lidarr`, 56 `tv-sonarr`, 4 uncategorised (concierto chambao basico.AVI, missingFiles; Witcher 2;
  Middle Earth Shadow of Mordor.dmg: no record anywhere, so Dan's; 2 Unlimited 1998 - II (Enhanced): in the grab record,
  not adopted because of its data files).
- "An artist Lidarr doesn't have": every artist of the 45 is in Lidarr except Klaus Badelt, whose "Basic (Recording
  Sessions)" was grabbed 10-01 18:02 for Ramin Djawadi's "House of the Dragon: Season 3". Such a download is a wrong grab:
  the record step finds no artist and returns, then `_reject_wrong_grab` blocklists, deletes and re-searches. Today's log
  has no "is not in Lidarr" line.
- Next (code, Dan's rules): adoption only with proof (the pipeline's tag, its grab record or a Lidarr grab event); every
  other uncategorised torrent's folder fenced off from the split, delete and move passes; a hand-added pass that copies
  in better or missing music (whole albums, Lidarr's zero-rejection verdict; the record step in copy mode) and removes a
  hand-added torrent with its files only when Lidarr holds every song of it in strictly better quality. Then, last (Dan):
  interrupted work resumes after a restart (Lara Fabian 9's SACD extraction first).

## 2026-10-31 15:08 cue_pipeline: record step for downloads, wrong-grab rejection, hand-added adoption

Dan: "it should force a sycn wiht lidar and then qbit is out of the picture once sycn is correct. give that
muzicartists or whatever confirms this is the correct music for the missing album/artist"; "if it is not correct - then
something needs to be done behind resoning of why it was downloaded in the firts place". Asked (AskUserQuestion), he
chose "Blocklist, delete, re-search" for wrong music and "Yes, treat them like Lidarr's" for hand-added torrents.
- 6e934df (live 14:49): `_give_lidarr_the_download`. MusicBrainz confirms the record (`identify_record`), then Lidarr
  adds it unmonitored and the folder is imported by trackId. Lidarr writes names and MBIDs into the tags; the
  lifecycle removes the torrent. Multi-disc split tracks also get discnumber tags.
- ddf89d6 (live 15:07, `guard-20261031-wronggrab`): `_reject_wrong_grab` applies when the songs are not the album the
  torrent was grabbed for and no record fits them. It removes the queue row with blocklist + removeFromClient (Lidarr
  re-searches: autoRedownloadFailed is on) and deletes the leftovers. It acts only when the folder holds the whole
  torrent. `adopt_uncategorised` now also takes hand-added torrents that hold only music and sidecars. Preview: of
  49 uncategorised, the music ones qualify; 2 game .dmg/.zip, a concert .AVI and an enhanced CD don't. tv-sonarr has
  its own category.
- The repo is ahead of origin by 9 commits (the SSH session can't push); Dan pushes them. Still open: a download whose
  artist Lidarr lacks, and a hand-added download that is no record.

## 2026-10-31 14:46 cue_pipeline: split once, delete after split, multi-CD whole (Dan's rules)

Dan: "i have the suspission that the same cue things are getting split over and over again"; "tehy are supposed to be
split once and processed (imported, etc)"; "the original that was split from has to be deleted adn once imported, the
torrent must be removed"; "the original should be deleted after the split. no point of keeping it"; "then the cue should
be deleted too"; "obvosou cirstina aguiliera should not be pending, both cds should be split and improted if missing";
"you may have to check how multi cds are handled"; "your wokr should apply not only for cristina, but for absolutelry
every album/artist".
- Measured: 58 splits in the logs, the same albums repeatedly. Christina Greatest Hits CD2 was split 10 times on 10-01.
  Chambao CD1 was split at 13:19 and again at 13:51 today. A failed import was retried each pass, up to 3 times, and
  each retry re-split the whole image. The ledger shows 312 CUEs that hit the limit; only 8 ever imported after a
  failure.
- cf03910 `split_cue(reuse_existing=True)`: a track is kept when it is a whole FLAC (STREAMINFO sample count set) and as
  long as the sheet says (within 0.1 s). Live 14:16 (`guard-20261031-splitonce`).
- 2ff7218: once every track checks out, the disc image(s) and the .cue are deleted before the import (Dan's rule). A
  refused import leaves a plain split folder for the cueless sweep. Live 14:30.
- b6091cf: a disc of a multi-disc album goes into its disc folder and is not imported alone. The sweep imports the
  album whole once no disc holds a .cue. Twin .cue files of a deleted image are deleted too. Live 14:42.
- 87c540d: CUEs that gave up before 14:44 get one more try under the new rules. Live 14:46
  (`guard-20261031-retryonce`).
- Found: the Christina 1999-2003 torrent was added by hand on 10-01 10:36 (no qBittorrent category; the pipeline's
  grab record and Lidarr history don't have it). Lidarr's Christina Aguilera albums are all complete except "Burlesque:
  The Musical" (0/29). The profile carries no compilations.
- Next (asked by Dan): B, MusicBrainz confirms the release, then Lidarr gets the album, the files get MBID tags, and
  the import runs, after which the lifecycle removes the torrent. C, if the music is not the wanted album, act on why it
  was grabbed. The repo commits since 02fb97b wait for Dan's push.

## 2026-10-31 13:48 cue_pipeline: third fix live (Lidarr queue row 500)

- Dan pushed c2a9ccc at about 13:40. The 30-minute watch found 3 ERRORs: Chambao CD1/CD2 and Christina Aguilera
  1999-2003 CD1. All three are strict_import_only refusals of compilations that aren't in Lidarr, the repo's open
  item 13, so not bugs.
- Bug 3: the queue reaper's DELETE of row 468890554, which has no artist or album, got HTTP 500 every 10 min. The cause
  is Lidarr 3.1.6.5079's NullReferenceException in `IgnoredDownloadService.IgnoreDownload`, line 28 (`RemoteAlbum`
  is null; checked against Lidarr's source on 2026-10-31). Each 500 counted against Lidarr (`failure_generation`).
  Fix 57e9807 (`lidarr.py` + `tests/test_unignorable_row.py`): that answer is not counted, and the row is not asked
  about again. The test fails on the old code. All 387 tests pass.
- Deployed `guard-20261031-unignorable` at 13:44. My wait for the running CUE's verdict was broken (`docker logs
  --since` with a bare time), so the deploy killed Christina CD2's split at track 14/20. That used one of its 3
  attempts, and the CUE would have been refused anyway (item 13). Live check at 13:48:27: one INFO line for the row,
  0 errors, 0 restarts.
- 57e9807 and the docs commit after it are local on DANIEL. Dan pushes them. Until then Park's checkout is behind.

## 2026-10-31 13:13 Lidarr_accessory (cue_pipeline) started and fixed

Dan: "do you hae access to the lidarr_accessory repo in git? 192.168.1.32 does have it ... Id like you to start it. it
also runs on Daniel as part of the llm"; "start it and see if tehre are any bugs on it and fix them"; "the
cue_container is what does the magic and is the correct one". The repo is on DANIEL's Windows,
`C:\Users\zvani\Documents\GitHub\cue_pipeline\Lidarr_accessory` (github.com/katarski/Lidarr_accessory; its own
`HANDOFF.md` holds its rules and deploy routine). It runs as the Docker container `cue_pipeline` on Park, and its LLM is
Ollama on DANIEL's Windows (`http://daniel:11434`).
- State found: cue_pipeline had been stopped since 10-20 16:46 (SIGTERM) and Lidarr since 10-28 11:31. Claude started
  Lidarr.
- Bug 1: the template's `LLM_MODEL` was `huihui_ai/Qwen3.6-abliterated:27b`, which Ollama doesn't have ("model not
  found"; it has `huihui_ai/Qwen3.8-abliterated:27b` and `qwen3.8:27b`). Changed in Park's
  `/boot/config/plugins/dockerMan/templates-user/my-cue_pipeline.xml` (backup `.bak-20261031-qwen38`).
- Bug 2: `tools/deploy.sh` builds FROM `cue_pipeline:pre-gate-20260929`, which an image prune had removed. Only `:latest`
  and `guard-20261001-artistnames` were left. A new `cue_pipeline:base` is tagged from those, and deploy.sh now checks
  that the base exists.
- Deployed `guard-20261031-qwen38`: 02fb97b, which includes c9e9213 and 02fb97b from 10-01 that were never deployed.
  385 tests pass. The log shows LLM reachable, Lidarr reachable, 0 restarts, and LLM answers in about 27 s.
- Repo commit c2a9ccc (deploy.sh + its HANDOFF) is only local on DANIEL. A push over SSH fails because Git Credential
  Manager has no access to the Windows credential store there. Dan pushes it (GitHub Desktop, Push).
- Next: watch the live log (a Monitor for ERROR/Traceback runs 30 min).

