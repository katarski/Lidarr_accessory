# cue_pipeline — handoff

Consolidated 30 Sep 2026. This file is rewritten, not appended to: everything
below is current. `README.md` explains what the pipeline does; this is what a
fresh session needs — how to deploy, what is true now, what is still open, and
the mistakes worth not repeating.

**THE RULE (owner, repeated 1 Oct): only the pipeline fixes things; you fix
the pipeline.** Never add, import, switch, remove or repair anything in
Lidarr, qBittorrent or the library yourself -- not by API call, and not by
running the pipeline's own functions by hand (1 Oct: traces of
`_give_lidarr_the_record` added three albums; that was handling it). A
diagnostic may only read: refuse every non-GET Lidarr request in it. The
deliverable is always a code change, tested, deployed, and then watched
while the live pipeline does the work on its own pass.

---

## 1. Deployment (use exactly this)

The image is **built locally on PARK and exists in no registry**. Every code
change needs a rebuild AND a container replace — `docker restart` keeps the old
image.

**The routine used for every fix since 29 Sep** (the Windows repo pushes;
PARK only pulls):

```bash
# Windows, in the repo: commit, push, ship the tree to PARK
git push origin main
tar --exclude=.git --exclude=__pycache__ -cf - . | ssh root@192.168.1.200   'rm -rf /tmp/cue_test && mkdir -p /tmp/cue_test && tar -xf - -C /tmp/cue_test'
# PARK: tests in the image, sync the checkout, deploy
docker run --rm -v /tmp/cue_test:/src -w /src -e PYTHONIOENCODING=utf-8   --entrypoint python cue_pipeline:base -m unittest discover -s tests -t .
D=/mnt/cache/appdata/cue_pipeline_src
git -c safe.directory=$D -C $D fetch -q origin && git -c safe.directory=$D -C $D reset -q --hard origin/main
sh /tmp/cue_test/tools/deploy.sh guard-<date>-<what>
```

`tools/deploy.sh` builds FROM `cue_pipeline:base` (a full build; until 31 Oct
`pre-gate-20260929`, which an image prune had removed by then with every other
image no container used: only `:latest` and `guard-20261001-artistnames` were
left, and `base` was tagged from those. deploy.sh now refuses to start when the
base is missing and prints the `docker tag` that recreates it) with the repo's `*.py` and `tools/`, checks `OrchestratorConfig` is
still a dataclass, generates the run command from the flash template
(`tools/tpl2run.py`), and `tools/mkrun.py` refuses unless it has exactly 6
mounts, 52 env vars, HA_URL/HA_TOKEN/LLM_* present and the image last. Only
then is the container replaced. Live now: **`guard-20261221-bughunt`**
(a2d1074, deployed 21 Dec 23:15; image c11e25b753f1; rollback: the image `guard-20261109-grabhygiene`,
97608718a1c3, also `cue_pipeline:base`). The bug hunt of 21 Dec (docs/claude/agents/cue-bughunt.md, cue-test.md): releases
the pipeline or Lidarr rejected are remembered in `/config/rejected_releases.json` for 365 days and not grabbed again (to
allow one again, delete its entry there; unblocking it in Lidarr alone is not enough), a genre tag does not name an album,
a harvest import command Lidarr no longer holds is settled, the cue parser reads unquoted FILE lines and skips data
tracks, the WebUI refuses public host names (a custom name goes into `WEBUI_ALLOWED_HOSTS`), a Lidarr outage logs one
warning. 786 tests. Before that: **`guard-20261109-grabhygiene`**
(062858c + d5f1f30, deployed 9 Nov 11:41:16; image 97608718a1c3. `cue_pipeline:base`
had been pruned: re-tagged from `latest` before the deploy). The owner, 9 Nov: 0 B
torrents seeding, Seal's best-of downloading, Lidarr-forced torrents not forced.
Found: (1) **qBittorrent config** -- "Copy .torrent files to" and "...for finished
downloads" both pointed at `/data/torrents`, which is also the WATCHED folder (and
the temp path). Every add was re-added ~10 s later as a duplicate, and a torrent the
pipeline rejected within those seconds came back UNCATEGORISED, was adopted and
downloaded (Seal 'Best 1991-2004', Trammps 8CD, Stacey Kent, Sweet Inspirations,
Alanis since at least 8 Nov). Changed 9 Nov 11:3x via setPreferences: backup dir
-> `/config/qBittorrent/torrent-backup`, finished-backup off; watched folder kept.
(2) 'Best 1991-2004' passed both compilation patterns (Best + years) -- fixed in
`_COMPILATION_TITLE_RE` and qbt_deselect `_UNOFFICIAL_ALBUM`. (3) Discographies
were accepted on folder count alone: `_verify_discography(missing=)` now rejects
one with no folder named for a missing album (`reject:no-wanted-album`; Arielle
Dombasle 7 CD for 'Iconics', Trammps DJ for two Christmas albums). (4) A reject
removed the torrent before Lidarr's queue row existed, so no blocklist:
`_await_queue_row` (30 s) first. (5) Lifecycle: no audio/image selected = nothing
wanted, even with a .txt/.cue still selected (Trammps DJ seeded on a Demonoid
.txt; removed 11:41:20). (6) `mirror_initial_state` + `LidarrClient.qbit_initial_state`:
Lidarr's qBittorrent Initial State (1 = Force Start here) is applied every qbt pass
to running torrents of the category (stopped/paused and the hunt's metaDL left
alone); 11:41:13 forced 2. 749 tests. Before that: **`guard-20261108-unproven`**
(e9c9834, 8 Nov; section 6 item -2), after `guard-20261108-keepdlrows`
(b06725f) and `guard-20261108-judgever` (fbf0701). When a deploy changes how the cueless
sweep judges a download, bump `SWEEP_JUDGE_VERSION` (orchestrator.py): ledger
entries under an older number are judged again on the next pass instead of on
their 24 h expiry (ISO facts keep theirs). Before it: `guard-20261108-unreadsearch`
(06b4b55), `guard-20261108-leftovers`
(b1e6cb7, item -1) and **`guard-20261108-longnames`**
(9cc4b5e, 8 Nov; restarts=0, no ERROR). Owner: "I keep readding fiona
apple's album and it never moves it". 'When the Pawn...' is 444
characters: every Lidarr import failed with PathTooLongException (a name
over 255 bytes) yet read "completed" -- 252 failures in two hours. Fixed
on both sides (see the "Names over 255 bytes" bullet in section 3); the
album filed at 11:58 (12/12). Before that: **`guard-20261105-heldcleanup2`**
(0cc0bc2, deployed 5 Nov 16:47:15 the same way, idle at 16:46:40; image
0f622948373e. Owner: "I do not need anything to stay there that the library
has better, or same. And if its new - there needs to be a decision if it
should be imported. I do not want compilations or best of". 53f7a9a
(`guard-20261105-heldcleanup`, 16:27:31, image 0f39f6ba5928) made the
held curator decide instead of keeping every row one check could not
answer: no-music folders (empty, only cue/log/art or `.!qb` parts, iTunes
LP interface sounds) go once the torrent is done; a row nothing identifies
goes once the harvest judged it (identity now also from tags and from
'YEAR - Artist - Album' / en-dash folder names); a library copy that is a
compilation / best-of (title, Various Artists, Lidarr's own Compilation
type -- same title only, 0cc0bc2) goes without the preview; when the
per-song check cannot judge, the two folder summaries decide; a gap row
goes when the library holds every song of it as good or better, or none
of its songs is on the album Lidarr misses ('Blue Moods'); the record
step adds no compilation to Lidarr; library copies per pass 3 -> 10;
`_held_stay_reasons` says why each row stays. And the harvest had judged
its pass by Lidarr failures on ANY thread, so any ManualImport timeout
elsewhere during its index build voided every verdict: 17 rows were
scanned pass after pass, never marked. lidarr.py now also counts failures
per thread (`thread_failures`); song_harvest uses its own. Watched:
16:27:49-16:28:09 20 deleted (the per-pass cap), 16:32:23 the harvest
judged 31 sources, 16:33:27 20 more, 16:38:48 16 more (the 17 included);
76 rows -> 14. A read-only dry run of 0cc0bc2 at 16:45 deletes none of the
14, each with its reason: 5 gaps Lidarr misses that the download partly
fills (This Desert Life, Peggy Lee The Collection, JLP MFSL SACD, Outland,
Mauro Picotto CD2 -- a better file), 3 assembly sources (Mauro Picotto CD1,
Refined Sugar, Die grossen Erfolge), 3 "upgrade by format" rows nothing
imports (Barry Manilow Even Now vinyl sides, Ray Parker Jr. 'wv', Kirk
Franklin Christmas), 2 harvest imports pending, the keep folder. Open: an
auto-import of real upgrades (owner 1 Nov: "if the download is better than
the library - then it should overwrite it") and a gap fill for partial
downloads the harvest rejects. Before that: **`guard-20261105-asmorphans`**
(c11e5c2, deployed 5 Nov 14:59:13 the same way, idle at 14:58:35; image
5908df7ef2b8. Owner: "when I click add to library from the assembly tab or
use the add to library from the drop down - nothing happens". Hard Candy
(0/15) and Jagged Little Pill (0/12) had their files in their own folders
with no Lidarr record, so every assembled copy failed on
DestinationAlreadyExists; the leftover `/downloads/assembly-37` was then
record-stepped by the sweep, which switched the release from a stale
snapshot and orphaned the 29 files the audit had filed at 14:30. Now
`set_album_monitored_release` refuses, read live, any switch that orphans a
held file (opt-in `allow_orphaning` only for callers that re-file at once),
Add files the album folder's untracked songs in place first, staging lives
in `/downloads/_cue_assembly_staging/` (pipeline temp: no pass takes it),
and toasts/log carry every action's answer. Watched: 14:59:12 and 14:59:31
the guard refused switches of 'Dream Street' and 'Blues Cross Country' (1
and 2 held files); 14:59:48 the planner removed the old `assembly-37` and
`assembly-6598`; a read-only probe paired 15/15 Hard Candy and 12/12 Jagged
Little Pill library files to the empty tracks. The 6 commits from 1-4 Nov
had never reached origin; pushed with this one). Earlier tags for rollback,
newest first: `guard-20261104-multirelease`
(3fbfe7c, deployed 4 Nov 12:27:11 the same way, idle at 12:26:54; image
f3f208d09bd0. Lidarr had answered HTTP 500 "Sequence contains more than one
matching element" since 2 Nov 16:55 UTC to every read mapping album 1310,
Macy Gray 'Big', whose releases 12345 and 12346 were both monitored (a
refresh saving releases one at a time while an import switched them): no
queue, album list or wanted list for the pipeline. Watched: the first
reconcile pass, 12:32:34, scanned the 790 artists, found album 1310 and
Lidarr's RefreshAlbum (command 555871) left 12345, the release with its 13
files, monitored at 12:36:24; "the album list reads again after 1
repair(s)" at 12:36:59; no 500 since. Owner, on the error: "find out what
is wrong and fix it"), then
`guard-20261101-librarycopies`
(dcae106, deployed 1 Nov 17:42:47 the same way, idle at 17:42:09. Watched:
the 17:43 and 17:49 passes deleted 3 held library copies with nothing better
in them -- More Abba Gold, Frida's The Sun Will Shine Again CD1 and CD2 --
and 13 more no-album rows; no failed discard), then
`guard-20261101-unwanted`
(0b24018, deployed 1 Nov 15:40:46 by the nv3090 session over SSH with its
idle wait, `/tmp/cue-quiet-deploy.sh` on PARK, then `tools/deploy.sh`).
Watched: from 15:41 every curator pass deleted 20 held downloads nothing
wants (180 in 9 passes by 16:34; 71 held rows left), one of them by
deselecting only its album in a bigger torrent; no failed discard. Earlier
tags for rollback, newest first: `guard-20261101-zeropercent`
(e6face8, deployed 1 Nov 11:27 by the nv3090 session over SSH once the
pipeline was idle: no `/api/activity` item, no converter process -- read
with `docker top cue_pipeline -o pid,args`, as `-o args` alone fails on
PARK ("Couldn't find PID field") and so always counted 0 -- and no import,
hand-off, grab or staging line in 60 s. Watched: the first lifecycle pass,
11:45-11:54, removed 40 and paused 1: 17 torrents with every file
deselected left with their partial `.!qB` files and extras (15 blocklisted
in Lidarr, 2 had no queue row), 2 with nothing on disk as entries only, 21
fully imported (all of them missingFiles at
10:48); it kept 7 missingFiles
torrents whose songs Lidarr does not hold ("NOT removing ... keeping data")
and the 2 deselected torrents with finished songs on disk. qBittorrent
then held 162 torrents (192 at 10:48), 8 lidarr missingFiles, all with
songs. `cue_pipeline:base` was gone again on 1 Nov: on 1 Nov 03:21-03:24
it and every `guard-20261031-*` tag were archived to
`/mnt/user/System Backups/docker-images/` (`cue_pipeline_base.tar.zst`,
`cue_pipeline_<tag>.tar.zst`) and removed from Docker, all but the image
the container ran (no scheduled job does this: a one-off, like the 4 Oct
02:0x batch). It was re-tagged from `:latest`; `zstd -dc FILE | docker
load` brings an archived one back. Then:
`guard-20261031-nopictures`
(6a29b04, deployed 31 Oct 23:35 by the nv3090 session over SSH once no job
ran; the only earlier image still on PARK on 1 Nov. Watched: from 23:36 the re-checks deselected the pictures of 20
torrents in 11 minutes ("PICTURES -> deselect N picture file(s)", each one
"-> deselected"), no error; torrents with pictures still to download went
from 36 to 16 by 23:48, the rest waiting for their 30-minute re-check). The
owner also had Lidarr's own artist and album images turned off (Settings >
Metadata: Kodi/Emby and Roksbox, 23:34). Then (archived and
removed from PARK on 1 Nov): `guard-20261031-sacdchain` (8cb2f11, 19:43; Lara Fabian 9's ISO
deleted at 19:43:48, 11 FLAC at 6 ch replaced the AAC stereo copies
19:44-19:46, the torrent and its folder removed at 20:34:03),
`guard-20261031-twincues` (d403c1e, 18:53; at 19:06 it deleted '2 Unlimited
- II (Enhanced) wav.cue'),
`guard-20261031-handadded` (9d94200 with e0c62da,
c1936aa and 027984f; 16:16), `guard-20261031-wronggrab`
(ddf89d6), `guard-20261031-recorddl` (6e934df),
`guard-20261031-retryonce` (87c540d), `guard-20261031-multidisc` (b6091cf),
`guard-20261031-deleteaftersplit` (2ff7218), `guard-20261031-splitonce`
(cf03910), `guard-20261031-unignorable` (57e9807), `guard-20261031-qwen38` (02fb97b; the LLM model fix and the two
commits of 1 Oct), `guard-20261001-artistnames` (10017ac; the only earlier tag the prune left; the
ones listed next are gone from PARK, their archives are in
`/mnt/user/System Backups/docker-images/`), `guard-20261001-artistpath`,
`guard-20261001-queued`,
`guard-20261001-manualmark`,
`guard-20261001-relafter`,
`guard-20261001-askall`,
`guard-20261001-edition`,
`guard-20261001-record`,
`guard-20261001-summary`,
`guard-20261001-passbudget`,
`guard-20261001-heldcount`,
`guard-20261001-edition`,
`guard-20261001-webevidence`,
`guard-20261001-searxnglink`,
`guard-20261001-disjoint`,
`guard-20261001-mbident`,
`guard-20261001-catalogue`,
`guard-20261001-riptail`,
`guard-20261001-llmanswers`,
`guard-20261001-tagrule`,
`guard-20261001-nollmpick`,
`guard-20261001-albumid`,
`guard-20261001-grabbind`,
`guard-20261001-switchsafe`,
`guard-20261001-artistid`,
`guard-20261001-leftover`,
`guard-20261001-weaktitle`,
`guard-20261001-conflict`,
`guard-20261001-verifyfolder`,
`guard-20261001-deluxe`,
`guard-20261001-imagesfirst`,
`guard-20261001-multiimage`,
`guard-20261001-keepdedupe`,
`guard-20261001-acoustidkeep`,
`guard-20261001-fetchtorrent`,
`guard-20261001-judgever`,
`guard-20261001-acoustidids`,
`guard-20261001-auditseen`,
`guard-20261001-reconseen`,
`guard-20261001-notfound`,
`guard-20260930-artistwords`,
`guard-20260930-hydratealbum`,
`guard-20260930-noorphan`,
`guard-20260930-overridealbum`,
`guard-20260930-discledger`,
`guard-20260930-repairorigin`,
`guard-20260930-albumpin`,
`guard-20260930-logtail`,
`guard-20260930-recids`,
`guard-20260930-compbatch`,
`guard-20260930-datename`,
`guard-20260930-treedemand`,
`guard-20260930-keepname`,
`guard-20260930-cuegone`,
`guard-20260930-lifestate`,
`guard-20260930-cpucap`,
`guard-20260930-floatrange`,
`guard-20260930-harvestgate`,
`guard-20260930-cuecodec`,
`guard-20260930-posexact`,
`guard-20260930-onepath`,
`guard-20260930-envbool`,
`guard-20260930-setsave`,
`guard-20260930-auditstate`,
`guard-20260930-csrf`,
`guard-20260930-cli03`,
`guard-20260930-isstate`,
`guard-20260930-auditidx`,
`guard-20260930-reconcile`,
`guard-20260930-isearch`,
`guard-20260930-compneg`,
`guard-20260930-lossless`,
`guard-20260930-disccues`,
`guard-20260930-multidisc`,
`guard-20260930-titles`, `guard-20260929-songs`, `-asmplan`,
`-f4`, `-claims`, `-assembly`, `-binding`, `-deleters`, `-pairing`,
`-names`, `pre-gate-20260929`.

The bundle procedure below is only for commits made ON PARK.

| Location | Role |
|---|---|
| `C:\Users\zvani\Documents\GitHub\cue_pipeline\Lidarr_accessory` | the repo that can push (`main`) |
| `/mnt/cache/appdata/cue_pipeline_src` (PARK) | the checkout the build reads |
| `/mnt/cache/appdata/cue_pipeline` (PARK) | `/config` — state, logs, settings |

**PARK cannot push.** No `~/.git-credentials`, no helper; it reads the remote
anonymously and push fails. Commit on PARK, then move the commits with a bundle:

```bash
# on PARK (git needs safe.directory: the checkout is root-owned)
D=/mnt/cache/appdata/cue_pipeline_src
G="git -c safe.directory=$D -C $D -c user.name=park -c user.email=park"
$G add <files> && $G commit -F /tmp/msg.txt        # -F a FILE: an apostrophe in
$G bundle create /tmp/cue.bundle main              #    -m breaks ssh quoting
# on Windows
ssh root@192.168.1.200 'cat /tmp/cue.bundle' > cue.bundle
cd "$REPO" && git fetch ../cue.bundle main:refs/remotes/park/x \
  && git merge --ff-only park/x && git push origin main
# back on PARK
$G fetch -q origin && $G reset -q --hard origin/main
```

`origin/master` is an abandoned branch (PARK was once 263 commits ahead of it).
**`main` is the live one.**

Build incrementally — a full build stalls re-fetching ffmpeg's dependency tree:

```bash
rm -rf /tmp/cuebuild && mkdir -p /tmp/cuebuild && cp $D/<changed>.py /tmp/cuebuild/
printf 'FROM cue_pipeline:latest\nCOPY <changed>.py /app/\n' > /tmp/cuebuild/Dockerfile
docker build -q -t cue_pipeline:latest /tmp/cuebuild
docker tag cue_pipeline:latest cue_pipeline:guard-$(date +%Y%m%d)   # see below
```

**Never use the Unraid UI → Edit → Apply for this container** unless a second
tag exists: Apply tries to *pull* `cue_pipeline:latest`, fails, and can drop the
tag. Protection in place:

- **two tags on every build** (`:latest` + a `guard-<date>`), so Apply cannot
  orphan the image;
- **an archive per build** in `/mnt/user/System Backups/docker-images/` via
  `docker-image-backup.sh` (verify with `zstd -t`; its log line reports a bogus
  "1.0K" size because `du` on shfs answers before the flush);
- **`/mnt/user/appdata/scripts/cue_pipeline-restore-image.sh`** — re-tags from a
  guard tag, else the newest dangling image, else loads the archive. Never
  starts the container.

To replace the container **without starting it**, generate the run command from
the flash template and turn it into a `create`:

```bash
docker run --rm --entrypoint python3 -v /boot/config/plugins/dockerMan/templates-user:/tpl:ro \
  cue_pipeline:latest /app/tools/tpl2run.py /tpl/my-cue_pipeline.xml > /tmp/cue.run.sh
# docker run -d  ->  docker create ; --restart no ; re-add the two labels
# tpl2run omits (net.unraid.docker.icon and .webui) or the WebUI link disappears
```

Gate the `docker rm` on assertions about the generated text (6 mounts, 48 env
vars, the image on the last line) and refuse if any `docker run` survived.
**Build that transformation in Python, not sed** — a `\n` in a sed replacement,
and backslashes through ssh→docker→`python -c`, both silently produced a literal
`\n` that would have handed docker `n` as the image name.

Apply also **starts** the container (there is no inert mode: `main.py` takes only
`--config`) and injects `HOST_OS`/`HOST_HOSTNAME`/`HOST_CONTAINERNAME`, so a
hand-created container shows 54 env vars where Apply gives 57.

---

### Tests

`tests/` is plain `unittest`; run it **in the image** (mutagen, ffmpeg):

```bash
# Windows: ship the working tree
tar -cf - --exclude=__pycache__ --exclude=.git . | ssh root@192.168.1.200 'rm -rf /tmp/cue_test && mkdir /tmp/cue_test && tar -xmf - -C /tmp/cue_test'
# PARK
docker run --rm -v /tmp/cue_test:/src -w /src --entrypoint python cue_pipeline:latest -m unittest discover -s tests -t .
```

Green tests are not a deploy check: `tests/test_startup.py` exists because a
class inserted above `OrchestratorConfig` took its `@dataclass` and the
container crash-looped while every other test passed. And never build from a
context copied under `umask 077` — the files become root-only and the
container (uid 99) cannot read `/app/main.py`.

---

## 2. Configuration: three layers, and the last one wins

`main.py` builds the config in this order (~line 1127):

```
load_config(config.yaml)  ->  apply_env_overrides()  ->  apply_webui_overrides()
                              a template env var           webui_overrides.json
                              BEATS config.yaml            BEATS both
```

`put()` ignores an env var that is unset or empty, so an empty template field
means "use the YAML".

**Editing `config.yaml` alone is often a no-op.** Both of these were live traps:

- `flac_compression_level: 5` in the YAML did nothing — `webui_overrides.json`
  held `{"ffmpeg": {"flac_compression_level": 8}}`.
- `ollama.base_url` in the YAML was dead text — the template's `LLM_BASE_URL`
  overrode it, pointing at an address that no longer answered.
- The **AcoustID key in `config.yaml` is the expired public TEST key and is not
  what runs.** `ACOUSTID_KEY` in the template is a different, valid key. Do not
  conclude the key is broken by reading the YAML.

- A **stale `ollama.model` in `webui_overrides.json`** (the 14B, from an old
  "switch models via overrides" trick) beat the template's `LLM_MODEL` for
  weeks: the LLM asked for a model that was gone. Removed 29 Sep. `main.py`
  now WARNS at startup whenever a Settings-tab value overrides a container
  variable — read that line after every deploy.

**Always read the EFFECTIVE value**, without starting the pipeline:

```bash
docker inspect cue_pipeline --format '{{range .Config.Env}}{{println .}}{{end}}' > /tmp/cue.env
docker run --rm --env-file /tmp/cue.env -v /mnt/cache/appdata/cue_pipeline:/config:ro \
  --entrypoint python cue_pipeline:latest -c 'import sys;sys.path.insert(0,"/app");import main;...'
# load_config -> apply_env_overrides -> apply_webui_overrides, then print the field
```

**Never store a LAN address.** Daniel has moved between .32 and .45 and "it can
be anything". PARK and its containers resolve `daniel` via the router, so every
layer says `http://daniel:11434`.

---

## 3. What protects the library

- **A source folder is never deleted while its audio is still in it.** A real
  import MOVES the files out, so audio still present means nothing was imported.
  `_delete_source_folder` refuses unless the caller supplies proof or
  `_verify_library_reflects_album` confirms Lidarr holds the album; with no
  evidence at all it refuses. Every automated caller funnels through it.
  The two WebUI actions (resolve/discard) bypass it on purpose — a human
  decided. This came from `Hans Zimmer/Crimson Tide`: 10 mp3s deleted seven
  seconds after "content-identify 10/10", album left at 0/10.
  A hand-off is judged by the files it SENT (`_submitted_paths`) and its
  leftovers by a walk of the whole folder, never one level: a multi-disc
  album is handed off at its parent, and a one-level listing read "cleared"
  with Disc 2 still in CD2 (orch2 F9). `_finish_handoff_source` keeps the
  folder and its .cue while any audio Lidarr did not take is under it
  (logs "Keeping ... and its .cue"). Folder deletion is OFF live
  (`delete_source_folder_on_success: false` in the Settings overrides), so
  a successful hand-off removes only the orphan .cue.
- **A multi-disc album is ONE unit of work** (`_multidisc_cue_unit`): a .cue
  in CD1/Disc 2/... of a root with two or more such folders belongs to the
  root. Its job holds the root; the album hand-off's verdict goes to every
  disc .cue in the cue ledger (own signature each, one shared attempt
  count, the root as a fifth field) and to `_skip_seen`; the held entry is
  one, at the root; after a clean import every disc .cue goes, and folder
  deletion targets the handed-off folder (`_source_sentinel`), never the
  .cue's own folder. Before this, each disc .cue handed the whole root off
  again (Nat King Cole 4-CD: 12 hand-offs in an hour) and the emptied disc
  folders were recorded "No companion audio" failures (orch2 F3, loops F6).
  A single-image .cue in a disc folder still splits on its own; CD folders
  loose in the watch root are never one album. The 4 per-disc held entries
  of Nat King Cole "100 Hits" predate this (it gave up in the old code).
- **Prefer-lossless works per folder** (`_prefer_lossless_in_album`): a song
  is (folder, name key), the lossy twin is quarantined in its OWN folder's
  `_superseded_by_lossless/`, and every folder it changed is rescanned
  (orch2 F11). Nothing is deleted. Under another number or in another folder
  it is `_lossless_under_another_number`: never by number, title and length
  alone (four re-recordings of Chuck Berry's fit so), always by sound too.
- **"Could not ask" is never stored as an answer** in the compilation hunt
  or the external audit (orch3 COMP-NEG-1): `compilations_for_tracks`
  returns (results, complete); a partial walk serves one pass and gets no
  cache stamp; a Lidarr failure (generation check) leaves the hunt as it
  was; the audit records nothing for an artist whose album list failed.
- **A Lidarr failure during the interactive search is not an attempt**
  (orch3 ISEARCH-AVAIL-1): a failed search or grab (generation check) or
  `available()` false before a grab ends the album's candidate loop with
  None -- no candidate burned, no Prowlarr fallback, no cooldown stamp --
  and the pass stops there; a failed queue read skips the pass.
- **Reconcile caches "nothing importable" only when Lidarr answered**
  (orch2 F6): the probe snapshots `_lidarr_generation()`; a changed
  generation caches nothing, and with the breaker open the pass stops.
- **The library audit treats a failed album list as unknown** (orch2 F7):
  `_album_index` returns None and caches nothing, and that artist is
  skipped for the pass; a song-title resolve that lost an album to a failed
  read returns None; `_bail_if_green` also gates an album resolved by songs
  or tags (green = holds as many files as the folder, or complete). The
  external audit's Lidarr side (orch2 "missed") was closed by COMP-NEG-1.
- **Interactive-search state is checkpointed per album** (orch3
  ISEARCH-STATE-1): `_save_isearch_state` after every album and artist
  fallback; main.py passes the shutdown event and the pass stops between
  albums. Pruning happens only at the end of a pass.
- **"Could not ask Lidarr" is never an empty answer** (clients CLI-03):
  `wanted_missing` raises `LidarrUnavailable` unless the walk is whole;
  `_monitored_album_status` answers "unknown" (not "skip") when the
  generation moved under it; edition dedup defers a group Lidarr could not
  rank (`_editions_deferred`) instead of recording losers.
- **WebUI POSTs need the page token** (orch3 WEBUI-CSRF-1, `guard-20260930-csrf`). Every
  POST to :8830 must send `X-CUE-Token` (the page has it inline; scripts `GET /api/token`
  first), and one whose Origin/Referer names another site is refused 403 and logged
  "webui: refused POST". The token changes on every restart; an open tab refreshes it itself.
- **Library audit state is `library_audit.state.json`** (orch2 F5, `guard-20260930-auditstate`):
  the first-run marker and the signature of the last COMPLETE pass. A pass with any Lidarr
  failure, unlisted artist, busy folder or failed repair is logged "pass incomplete" and not
  recorded, so the next one walks again. `library_audit.csv` is now replaced each pass
  (rows go to `.csv.partial` first). The root-owned `library_audit.sig`/`.sig.bak` are unused.
- **Settings tab saves only what you change** (orch3 SETTINGS-SAVE-1, `guard-20260930-setsave`).
  A save drops every saved value equal to config.yaml/the container variable, so setting a
  field back to that value hands it to the template again; the tab marks values "saved here;
  else X". Live, all 125 keys are still saved from before (38 equal the template and go at
  the next save). The 4 saved values that beat the template (max albums/pass 300, search
  interval 1000 s, dead-grab grace 1440 min, delete source folder off) are now the template's
  values too (1 Oct, owner: keep the tab's; backup `my-cue_pipeline.xml.bak-20261001-settings`),
  so no "overrides the container variable" warning since `guard-20261001-imagesfirst`.
- **CPU caps (30 Sep, owner: "as quiet as possible")**: lidarr `--cpus 1.0 --cpu-shares 256`,
  cue_pipeline `--cpus 0.5 --cpu-shares 128`, both applied live (`docker update`) and in the
  templates' ExtraParams (backups `*.bak-20260930-cpu`); the owner's own pinning is lidarr `2,8`,
  cue_pipeline `1,7`. deploy.sh recreates from the template, so the cap survives deploys.
- **CPU caps are set in the WebUI** (Settings tab, top row; `guard-20260930-cpucap`): the
  current cap and pinned threads of cue_pipeline and Lidarr, and Apply, which changes them live
  through Docker's update call (no restart). Saved in `/config/cpu_caps.json` and applied again
  at every start, since a deploy recreates cue_pipeline with its template's `--cpus`. Only these
  two containers (Lidarr = `$LIDARR_CONTAINER`, else `lidarr`), 0.1..CPU count.
- **Overall review vs Lidarr (30 Sep, after the audit list closed at 91/91).** Lidarr API
  surface: reads album/artist/track/trackfile/command/system/wanted/queue/manualimport; writes
  only `PUT album` (monitored release, anyReleaseOk), `POST command` and `POST release` (grab); no
  DELETE, no `/history`. Live findings: (1) **fixed** `guard-20260930-repairorigin`: a split
  from a lead-in-repaired copy deleted the copy but not the original, so the Joe Nichols
  `.iso.wv` (342 MB) was re-extracted and re-processed every few minutes since 21:05; (2) open,
  low: a folder Lidarr refuses (Hildegard Knef `Comps/... [4×CD]`, "no acceptable candidates")
  is remembered only in memory, so every restart hands it off again (one cached probe, ~5 s);
  (3) the 102 breaker-open warnings all fall at 22:49, the owner's Lidarr restart; none since,
  with Lidarr capped at 1 CPU. `lifecycle_state.json` is written; `library_audit.state.json`
  appears after the first complete audit pass.
- **One CUE describing several images (vinyl sides), 1 Oct.** `Ray Parker
  Jr. - After Dark`, `A Woman Needs Love`, `I Love You Like You Are` (32/192
  vinyl rips) ship one .cue with FILE "... (Side 1)" and "... (Side 2)". Each
  track now carries its FILE index (`Cue.is_multi_image`: >=2 FILEs, >=2
  tracks each; EAC per-track cues are not), is cut from its own image
  (found by name, or same stem with another audio extension), and the album
  is imported whole; every image goes with the sheet. Sheets given up before
  `_MULTI_IMAGE_SINCE` get one more try. Live: I Love You Like You Are 12/12,
  A Woman Needs Love 8/8. After Dark was already owned and, before
  `guard-20261001-imagesfirst`, only its .cue and Side 1 were deleted. The
  sweep now deletes such a leftover (`guard-20261001-leftover`): a file named
  '<sheet> (Side N)/(CD N)/(Disc N)' where a .cue sat that `ledger.csv` last
  records as imported/already in the library, while Lidarr holds the album
  complete (else kept, asked again in 6 h). Side 2 went at 06:35 on 1 Oct;
  the dry run over /downloads matched only that file. A Woman Needs Love
  was recorded imported_unverified: the post-import check never got the
  artist Lidarr filed it under, because ManualImport candidates carry it as
  `artist.id` and two call sites read `artistId` (absent on every live
  candidate), so it fell back to the CUE performer 'Ray Parker Jr. And
  Raydio'. `_committed_artist_id` now reads both (`guard-20261001-artistid`;
  live probe: Cream candidates -> 817). The album likewise: Hank Williams,
  Jr. / Five-O-Five was filed 10/10 into Lidarr's 'Five‐O' and then not
  found by the CUE title; the check now asks for the album the candidates
  name (`album.id`, when they agree; `guard-20261001-albumid`; live: by
  title nothing, by id 46065 10/10). Second layer: the check also tries
  the artist folder the album landed in (`guard-20261001-verifyfolder`;
  live re-run on Raydio: 8/8, old path 0/0).
- **Library audio Lidarr has no record of (1 Oct scan, owner's call).**
  1,364 audio files in 163 album folders are on disk but neither mapped nor
  in Lidarr's unmapped list -- mostly a second disc left behind when an
  album's release moved to a single-disc edition (Pablo Honey CD 02, Pet
  Shop Boys CD 02s, The Beatles (1968)), plus old-numbering copies from an
  earlier switch (The Drifters (2001): 11 files from 24 Apr beside the 12
  filed ones). The music plays; Lidarr just does not track it. Where the
  album is short of exactly those tracks (ABBA (1975): 8/18 with its 13
  originals present) the audit's under-registered repair re-files them. A
  complete album whose folder (disc folders included) holds more audio is
  reported "album has untracked files" and switched (owner, 1 Oct: "switch to
  deluxe"; `guard-20261001-deluxe`) to the release those files are: more
  tracks than now, exactly as many as the untracked files (or tracked +
  untracked), >=90% of their titles on it; then filed by title. Fewer files
  after than before restores the old release, re-filing the files Lidarr
  held. At most 10 switches per audit pass; every album is looked at
  (`guard-20261001-passbudget` -- the budget used to be spent on looks too,
  10 of 303 per pass; the 1 Oct replay finds 32 switches due). First live pass (07:12, 1 Oct): Aaliyah /
  Age Ain't Nothing but a Number switched to its 14-track release, 14/14; 8
  others had no fitting release; the rest deferred. It first acted on the
  album's second copy '(2003) - Aaliyah - ...' and judged the switch 0.4 s
  after the PUT, while Lidarr was still unlinking (read 0 files, "undone",
  the copy's files imported; nothing lost). `guard-20261001-switchsafe`: a
  folder holding none of Lidarr's files is a second copy, not switched (9 of
  the pass's 305 flagged); after a switch, import and count wait until
  Lidarr's track list is the new release, read the same twice. Live check on
  the copy: "a second copy, not switched".
  An edition carries the record Lidarr holds (`guard-20261001-edition`): when
  the untracked files alone make up the bigger release, >=90% of the tracked
  files' titles must be on it too, else "another record, not switched". The
  08:48 pass had switched Allred / Covers (MusicBrainz groups Covers, Volume
  II, III and IV in one release group) from Covers III (tracked) to Volume II
  (untracked, same folder). Replay of the 303 untracked-file albums,
  write-blocked: 288 same, 2 changed, both correct (Allred; Daft Punk TRON:
  Legacy, whose 5 held files on 'Enhanced CD 02' carry tags Crash / Fragile /
  Prestige / Synopsis / TRON Legacy Theme but are filed as Encom I-II, Round
  One, Castor, Reflections -- no release fits all 27). **Lidarr trap:** after
  that switch GET /api/v1/album/5291 kept the OLD release's statistics (0 of
  10) while the artist's album list and the track files said 12 of 12 (1 of
  244 sampled albums differ, only that one). Count what an album holds from
  its track files where it matters: the switch does
  (`guard-20261001-heldcount`), so a switch that loses files is undone even
  when those statistics read 0.
  Per-folder counts: /config/_orphan_scan.json.
- **Lidarr load and failure accounting (1 Oct, night).** `find_artist`'s
  spelling fallback now requires the same number of words ('J. D.
  Blackfoot' was taken for 'Blackfoot' 49 times). A Lidarr 5xx that is its
  own answer no longer opens the breaker: NotFound (a queue row it lists but
  cannot delete -- 845 Fatals in its log, one row retried every 10 min) is an
  answer and that row is not asked about again; another 5xx with Lidarr's
  JSON error counts as a failed call with the breaker shut. "Failed to
  connect to qBittorrent" on a grab is qBittorrent's 409 Conflict (the
  torrent is already there -- all 232 in Lidarr's logs): an answer about that
  release, so the search tries the next candidate (`guard-20261001-conflict`;
  Fehlfarben - Monarchie und Alltag, held uncategorised, ended 11 passes).
  That grab was itself wrong: the album is '?0??', and when artist + album
  hold under two real words the match was mostly the artist's name (~0.5
  for any Fehlfarben release). The album's own words must now be in the
  release title (`guard-20261001-weaktitle`; 5 of 586 missing albums have
  this shape: Fehlfarben ?0??, P.I.F. 3/5/6, D2 6). Reconcile's "nothing importable" verdicts persist
  (`reconcile_seen.json`, was 60-173 /manualimport probes an hour after
  restarts), and the library audit remembers what it did to each folder
  (`library_audit.seen.json`): unchanged on disk and in Lidarr, the repair is
  not repeated for a week. The harvest's AcoustID gate proves a match by
  MusicBrainz recording/artist id (Hildegarde Neff = Hildegard Knef) and
  reads "Cheatin'"/"Cheating", "Gonna"/"Going to" as one title; harvest
  verdicts carry `JUDGE_VERSION` so a rule change re-judges every source
  once. A Prowlarr .torrent link is fetched by the pipeline: a refusal is
  known at once (was a 40 s wait, 28 times), the infohash is exact, and a
  copy under another category is never taken over.
- **Wrong-album imports and orphaned library files (30 Sep, second session).**
  At 11:52 the sweep forced the compilation 'More Abba Gold' into the 1975
  album 'ABBA' on a 50.2% match (override floor 50%), the import switched
  that album to an 18-track release, and 13 of its files were left on disk
  with no Lidarr record; every harvest import onto their paths then failed
  on DestinationAlreadyExists and re-ran each pass. Three guards: the
  match-% override and the hydrate lookup accept only the album the
  download names (edition/soundtrack noise, a year, the artist's name and
  roman numerals allowed), and every ManualImport the client sends drops
  files whose release switch would orphan filed tracks. The library
  audit's "under-registered" repair re-files the ABBA files on its next
  pass (it starts 1300 s after a start). A multi-disc album handed off at
  its parent is now recorded disc by disc in the sweep ledger (the Knef
  4-CD box was handed to Lidarr 50 times in two days).
- **Audit pass summary (1 Oct).** The pass line reads "N discrepancies
  found: H handled this pass, U unchanged since last handled, D deferred, F
  failed" (`_audit_outcome_summary`). It used to say "531
  DownloadedAlbumsScan actions triggered" for rows that were nearly all
  "unchanged -- not repeated" or "deferred". The log watcher keys on the
  "Library audit: scanned" prefix only (`guard-20261001-summary`).
- **A folder Lidarr does not list is given its record (1 Oct,
  `guard-20261001-record`, 298277b).** Owner: "figure out where it goes,
  send it to lidarr and mark as owned". The metadata profile ("Standard":
  Album; Studio + Soundtrack) leaves out live albums, compilations, EPs and
  singles, so such folders stayed "album not in Lidarr" every pass. When
  nothing filed such a folder (also when Lidarr's fuzzy match named an
  album that filed nothing, `-askall`), the audit calls
  `_give_lidarr_the_record` -> `record_adder.identify_record`:
  - a folder whose files Lidarr already owns, under any album
    (`list_trackfiles_for_artist`, matched on the last 3 path parts), gets
    nothing ("record: Lidarr already owns this folder as ..."; partly owned:
    "record: none given"). Lidarr's album lookup never offered the Beatles'
    own Abbey Road or Magical Mystery Tour, only tributes and bootlegs;
  - candidates: Lidarr's lookup by the folder's names, then MusicBrainz
    song votes (every voted release group read, or past 3 none -- Édith
    Piaf's song-named folders vote for 9-42 and set order picked which 3),
    then SearXNG; no model;
  - a release must carry >= 90% of the folder's titled songs and the folder
    >= half of it; a record Lidarr does NOT list must be >= 90% in the
    folder or carry the folder's name ('Paint the Sky With Stars: The Best
    of Enya' is 11 of 16, named); another artist's record never; a tie is
    no answer; MusicBrainz down is "not judged" (deferred);
  - added `addType: manual`, unmonitored, no search; forced artist
    refresh (a second one if the album still has no releases: our client
    hands back a refresh of that artist already running, `-relafter`);
    THEN the release the folder fits is monitored and read settled, and
    the title-paired import files the rest. An added album that files
    nothing is removed (files untouched); an import still queued in Lidarr
    leaves it in place (`-queued`). A listed album already holding as many
    as the folder fits makes it "a copy"; one holding another edition is
    "another edition ... not switched", no refresh (`-edition`); one that
    files nothing is not counted handled. At most `_RECORDS_PER_PASS` = 40
    per pass; the rest "deferred (per-pass limit)" -- each still costs a
    ~30 s ManualImport probe before it reaches the limit.
  **Lidarr trap (`-manualmark`):** a refresh deletes an album the metadata
  profile leaves out that is not addType manual AND holds no files
  (RefreshAlbumService.ShouldDelete). PUT /api/v1/album copies addOptions
  from its body and the GET never returns them, so ANY release switch
  drops the manual mark: Lorde's 'Te ao mārama' was switched before the
  refresh and that refresh deleted it. The step never switches before the
  refresh, and `set_album_monitored_release(keep_manual=True)` sends
  addOptions {addType: manual}. Once it holds files an album is safe.
  Write-blocked replay over the 197 not-in-Lidarr folders: 19 to add (7
  EPs, 2 live, 9 compilations, 1 single), 7 listed under another name, 34
  already owned. First live pass (11:39-15:14): 8 added by the pipeline
  and verified (unmonitored, files linked, no history): Allred 'Sunrise/
  Sunset', Celia Cruz 'A Night Of Salsa', Enya 'Paint the Sky With
  Stars', Farmer Boys, Gorillaz 'Meanwhile EP', Isaac Hayes 'Wattstax' and
  'Ultimate', Kaki King. Pass line: "515 discrepancies found: 75 handled,
  314 unchanged, 126 deferred, 0 failed". Added by hand, against THE RULE
  above, and left as they are: Donny Hathaway 'In Performance' (46993),
  Lorde 'Te ao mārama' (47008), Isaac Hayes 'Wonderful' (47009) and
  'Instrumentals' (47011). Second pass (17:42, `-artistnames`): the
  pipeline added Melody Gardot 'Sayonara Meu Amor' (EP) 6/6 on its own.
- **The audit's artist for a library folder (1 Oct, `-artistpath`,
  `-artistnames`).** The Lidarr artist whose path is that folder; else
  one whose name or sort name is the folder's; else the longest whose
  name's words open the folder name ('Kenny Wayne Shepherd Band');
  'Various'/'VA' -> Various Artists (MusicBrainz id). Disambiguations
  are not names: George Harrison's ('The Beatles') took the Beatles
  folder, Rob Thomas's took Matchbox Twenty, Aria's took 'Paul
  Schwartz'; a substring gave 'Pink' to Pink Floyd. Left as is:
  'Queen of The Damned OST' -> Queen (its name opens it).
- **Nothing is grabbed for an unmonitored album or artist** — Lidarr will not
  import into one either, so the download is wasted twice. Fails open: no id, or
  a lookup error, and the grab proceeds.
- **prefer-lossless quarantines, never deletes**, and cannot nest: quarantined
  paths are excluded both at the audit and inside the mover. It once nested
  `_superseded_by_lossless` 71 levels deep, which made a Jellyfin validation
  worker spin a core for 13 h.
- `replace_existing` **does not exist** on `LidarrClient` — see §5.
- **"Redundant" is Lidarr's per-file verdict**, never a track count:
  `dedup_downloads.folder_fully_owned` — every file mapped AND rejected "Not an
  upgrade". Used by the pre-split check and the purge. A count deleted a song
  Lidarr did not know, and a FLAC download of an album held as MP3.
- **One redundant album never takes its neighbours**
  (`_dispose_redundant_download`): torrent found by content path in our
  category, queue row by downloadId, a discography leaf only deselected.
- **One worker per folder** (`claims.py`): the CUE job, each hand-off, the
  WebUI Add/Overwrite/Discard, Assembly Add's source unlink and the harvest
  (per source and its purge) claim their folder. `_delete_folder_under_watch`,
  `QbtClient.remove` and `robust_rmtree` refuse a folder another thread holds.
  The sweep is one thread and one pass at a time. Reconcile (per folder) and
  held auto-resolve skip a claimed folder with no verdict and no negative
  cache. In the library, the audit claims each album folder
  (`_claimed_dirs`, skips a held one), and the positional nudge and
  `_manual_move_to_library` wait for that claim, so the audit never sees a
  folder half-written. Left: the audit can still act while Lidarr's own
  ManualImport is moving files in, before the worker's verify claims it;
  the audit's green gate re-polls the album first. Reconcile counts an
  import only when the command completes (`_wait_for_manual_import`); a
  failed or timed-out one waits out the recheck. The log format carries
  `%(threadName)s`.
- **Song evidence decides a grab** (`_verify_torrent`): below
  `verify_track_titles_reject` it is `reject:` (blocklisted); in the gray
  zone up to `verify_track_titles_accept` it is `unsure:` (removed, not
  blocklisted, `_blocklists`); the file count decides only with no title
  evidence. A single disc image is not scored by its one file name. An
  assembly-hunt grab that could not be inspected is removed, not
  blocklisted.
- **One torrent remover** (`Orchestrator._remove_torrent`): qBittorrent must
  answer, our category only, never while claimed; Lidarr's queue rows (by
  downloadId) are dropped with `removeFromClient=false` (blocklisting when
  asked), and we remove the torrent. Lidarr never deletes from the client.
  `QbtClient.lookup` tells "gone" from "could not ask".
- **Nothing concluded during an outage is recorded**: LidarrClient counts
  failures (`failure_generation`, fail-fast breaker); a hand-off in which one
  happened records only facts and is not remembered by the sweep. The
  assembly plan pass prunes no plan in such a pass (nor when a gap album's
  track list is missing), and a keep-set that cannot be read makes the
  deselect and the stalled reaper skip the pass (`_assembly_keep` raises;
  None means only "assembly off").
- **An unanswered LLM question is not a "no"** (`UNAVAILABLE`, `llm_gate.py`):
  the item waits and is re-examined when the gate reopens.
- **The 3090 only for what needs it (owner, 1 Oct).** 28 Sep-1 Oct: 324
  `pick_owned_album` asks (132 distinct, 9 in 10 NONE), 8 `normalize_tags`,
  3 `confirm_album`, no CUE repair or folder parse. `pick_owned_album` now
  answers none itself when no owned title passes its own guards
  (`same_record_evidence`, release type) -- verdict-identical, and an answer
  rather than a deferral while the GPU is busy (`guard-20261001-nollmpick`).
  Split tracks are tagged by rule (`tagger.clean_tag` strips bracketed rip
  junk); the model is no longer asked: Lidarr rewrites all imported tags from
  MusicBrainz (writeAudioTags=sync, scrub on), and 5 of its 8 runs were
  unusable (`guard-20261001-tagrule`). The model's answers persist in
  /config/llm_answers.json (per question and model, 30 days; UNAVAILABLE
  never stored), so a restart does not re-ask (`guard-20261001-llmanswers`).
  A download name's trailing rip tags ('320', '192-320', '24-44.1', codec
  words that are not English words, a trailing '⭐️') are cut before it is
  matched to owned albums (`strip_rip_tail`): 'Black Roses 320' is the owned
  'Black Roses'. Replayed on the 17 logged rip-tag questions: no verdict
  change, 4 need no model (`guard-20261001-riptail`).
  The artist's catalogue identifies a download before the model is asked
  (`_core`, `_records_named`; `guard-20261001-catalogue`): a title that,
  without edition words and years (numbers kept), IS one of the artist's
  Lidarr albums is that album, owned or not; a name carrying 2+ of the
  artist's titles is a multi-album release, not owned while one is missing.
  The model had removed two torrents on 29 Sep: 'Breathe In (2024) Extended
  Edition' taken for the owned 'Breathe', and 'Quartet + Lament' for the
  owned 'Lament' (Ultravox Quartet still 0/118; searched again 1 Oct). A
  two-in-one needs its titles on separate words ('The Unforgettable Nat King
  Cole' is not 'Unforgettable' + 'The Unforgettable';
  `guard-20261001-disjoint`). Replay of 16 real names:
  4 verdicts change, all corrections, none needs the model.
  Then MusicBrainz (`_musicbrainz_identity`, release groups of every type,
  cached a week; `guard-20261001-mbident`): a download it names as a record
  Lidarr lists (foreignAlbumId) is that album; as one Lidarr does not list,
  not owned (Lidarr cannot hold it). VOCES8 'A Choral Christmas' (2023) had
  been taken for the owned 'Christmas' (2012). Replay of 19 names: no
  verdict change; 4 more need no model. Still for the model: soundtracks
  titled 'X: Original Motion Picture Soundtrack', names the browse misses.
  **SearXNG is reached at http://SearXNG:8080 over `searxng_link`**, an
  --internal bridge network joining cue_pipeline and SearXNG, created and
  attached by tools/deploy.sh on every deploy (re-attaches a recreated
  SearXNG too; `guard-20261001-searxnglink`). Internal = no gateway: SearXNG
  still egresses on br2.2, the pipeline via the bridge and the VPN. Why not
  routing: Park has its own leg on br2.2 (192.168.4.188) and cannot reach
  its ipvlan children; with the owner's host route (192.168.4.7/32 via
  192.168.1.1) the host gets 200, but NATed container traffic fails --
  bridged conntrack (bridge-nf-call-iptables=1) remaps the source port as
  the packet re-crosses br2.2. The engines rate-limit (brave "too many
  requests" on the first query): keep queries few and cached. Used for:
  web evidence in the model's `pick_owned_album` prompt, searched only when
  the model is about to be asked (`websearch.py`, 20 s apart, 30/hour,
  /config/websearch_cache.json for a month, blocked = no evidence, never
  kept; `guard-20261001-webevidence`). Live: 'Breathe In' shows as an
  album of its own beside 'Breathe'.
- **Encodes appear only complete** (`_encode_flac`: `.partial`, verify, tag,
  rename); DVD-Audio publishes the whole disc or nothing.
- **Titles compare in any script** (`titlematch.py`) — see README.
- **Deselected is not owned** (`qbt_deselect`): `plan_torrent` gives each
  album `have` (don't download) and `owned` (Lidarr holds it complete, matched
  without the LLM). Only `owned` may ground a delete; the lifecycle pass also
  requires `folder_fully_owned` for every on-disk folder, and never asks the
  LLM. Uncategorised torrents are adopted only with proof they are ours (our
  tag, `grab_targets.json`, a Lidarr Grabbed event); the rest are the owner's
  and stay as they are (`handadded.py`, 31 Oct).
- **A submitted import is not an import**: the harvest purge waits in the
  ledger (`pending`) until every submitted track has a file; unproven audio is
  never deleted; only the torrent whose content IS the folder is removed.
  Assembly Add re-reads the tracks (never imports onto a filled one: an
  explicit-trackId import there is an Upgrade that deletes) and frees a source
  only when its track holds a new trackfile outside staging
  (`LidarrClient.command_succeeded` is the one verdict on a command record).
- **A release title must NAME the album** (`titlematch.album_naming`,
  `_title_relation`): its words a whole field once the artist's credit is
  taken out once, not inside a longer name nor inside a more specific
  album of the same artist (the album list is asked once per search pass;
  a failed ask is not cached). Containing the words is not enough: it
  grabbed "Dusty In Memphis", "Ev'rything's Coming Up Dusty" and "Simply
  Dusty" for "Dusty", and "Blue Eyed Soul" for Simply Red's "Blue". Not
  named scores 0. A colon opens a field but does not close one ("Joker:
  Folie a Deux" is not "Joker"). **Nothing below the title floor is ever
  grabbed**, not even after the relevant candidates were rejected. The
  live floor is **0.45** (`ISEARCH_MIN_TITLE_RATIO` and the Settings tab),
  not the 0.55 default -- test title rules against 0.45.
- **A grab is bound to its own queue row** (`_await_grab`): the infohash, or a
  row new since the pre-grab snapshot whose album id or whole title is the
  release's. Never a substring: Priscilla Ahn's "La La La" once bound to, and
  deleted, Confidence Man's live "5AM (LA LA LA)". A reject removes only the
  row with that hash, and only our torrent. A guid with no infohash (RuTracker
  topic links) is bound through the artist's grab history (`grab_download_id`,
  filtered by artist + eventType=1), which records that guid's downloadId:
  its queue row carries the torrent's own name and often no album, so 61
  grabs in four days went unverified ("no queue hash";
  `guard-20261001-grabbind`).
- **WebUI Add/Overwrite** imports only the files it copied (title pairing onto
  empty tracks), refuses two held files with one name, and deletes the held
  folder only when every song has an equal copy in the library. Discard never
  reaps on an unreadable file list, and deselects by the album's path inside
  the torrent, not a folder-name segment.
- **Names over 255 bytes** (a Linux file or folder name; UTF-8, so a CJK
  character or a curly quote is 3). Lidarr's naming truncates since 8 Nov
  (owner-approved): folder `{Album Title:120} ({Release Year})`, file
  `{Artist Name} - {Album Title:80} - {track:00} - {Track Title:100}`
  (multi-disc the same with `{Medium Format} {medium:00}/`). 120 is above
  the longest title already in the library (116, The Idler Wheel...), so
  no existing album changes folder. The old format had no `:N`. Characters
  are not bytes, so the pipeline also guards: `tagger.fit_name` cuts our
  own folder names to 255 bytes (album cut, year kept, U+2026 mark), and
  when Lidarr's log (`import_failed_on_long_name`: "Couldn't import track
  <path>" + PathTooLongException after the import started) names the
  cause, the held force-import and the Assembly Add call
  `_file_under_short_name`: files go into the artist folder under the
  album name cut to fit, are imported in place, and unfiled ones go back.

---

## 4. Performance: what actually costs, measured on PARK

| operation | cost |
|---|---|
| `/api/v1/manualimport` for one folder | **10–20 s** (Lidarr parses every file first) |
| `RefreshArtist` | **2.5 s**, and everything else queues behind it |
| `mutagen.File(p)` **sniffing** a FLAC | **631 ms** → **264 ms** when the parser is named |
| `fpcalc` fingerprint | ~0.37 s per file |
| FLAC encode, level 8 → 5 | 2.1 s → 1.2 s per track, for 1.35% more size |
| `list_albums_for_artist` | 0.02 s (already cached per artist) |
| the whole on-disk library walk | under a minute |

Everything above is now cached or deduped:

- **`manual_import_candidates`** caches per (folder, artist hint), validated by a
  cheap folder fingerprint (file count + total size + newest mtime) and a
  15-minute TTL; `force=True` bypasses. An import moving files out changes the
  fingerprint, so the cache cannot mask real work. Persisted to
  `/config/manualimport_cache.json`, bounded (4 MB budget, newest first, writes
  debounced to one per 30 s).
- **`refresh_artist`** skips only while the previous command for that artist is
  still queued or running (one cheap GET of `/api/v1/command/{id}`). A blanket
  cooldown would be wrong: every call site is a post-import reconcile.
- **AcoustID** results persist to `/config/acoustid_cache.json`. Only a real
  answer is cached — `_lookup` returns `(status, data)` and an `"error"` is never
  stored, or a spell of bad key/no network would be baked in as "no match"
  forever. Misses expire after 30 days; after three rejected lookups the client
  disables itself for the run.
- **`_extract_embedded_cuesheet`** caches its answer per (path, size, mtime).
  The cueless sweep asks it about every audio file in every pre-split folder on
  a 60 second timer -- measured here, 3,515 files, ~42 ms each: **149 seconds of
  parsing per pass, on a 60 second timer**, re-deriving an answer that cannot
  change unless the file does. Cached, an unchanged pass costs ~1 s. An
  unreadable file is deliberately NOT cached, so a half-written download is
  re-read once it settles. Persisted beside the sweep ledger.
- **`audio_open.File`** is a drop-in for `mutagen.File` that names the parser
  from the extension. `mutagen.File()` with no hint scores every parser it
  knows; py-spy showed four of five worker threads inside
  `mutagen/apev2.py:score` at one instant. Falls back to a full sniff when the
  extension lies. Verified identical on 60 real files (same class, same tags,
  same errors), 2.1× faster.

**Profile before optimising.** Two things I was sure about were wrong: the
library audit's Lidarr lookups were already batched (0.02 s each, 19 s for 758
artists), and a duplicated directory scan I found cost 0.44 s per pass — 0.7% of
one core, not worth a diff.

---

## 5. Mistakes worth not repeating

**An album was destroyed.** Building "prefer lossless over lossy",
ManualImport was called with `importMode="move"` + `replaceExistingFiles=True`
on files *already inside the library*. Lidarr moved each file onto itself and
deleted the "existing" copy; with the recycle bin off that was permanent.
Frida/Shine — 24 files — gone, tested against the live library as the *first*
test of a feature whose purpose is removing files.

- Test destructive changes on **copies**, and prove the file count before equals
  after.
- Prove a change does not regress: diff old vs new verdicts across the whole
  library and show the changed rows.
- **Before caching anything, ask what the cached value means when the underlying
  call FAILED.** A cache that cannot tell "no" from "I could not ask" turns an
  outage into a permanent wrong answer.
- **Unavailable is not "no" — anywhere.** The same bug came back in four
  places (LLM answers, Lidarr lookups, a partial Lidarr index, an in-memory
  skip set that never expired). Each is fixed at the source now; any new
  "could not ask" path must say so distinctly.
- **Do not read a rate off progress lines.** The gap between two
  "[n/758] discrepancy" lines is filled with searches, imports and harvests, not
  scanning — which is how the audit got blamed for 50 minutes of other work.

---

## 6. Open items

-2. **Watch (8 Nov): Lidarr's 503 album search, live `guard-20261108-unreadsearch`
   (06b4b55).** Owner: "Lidarr's album search fails with a 503 -- should not
   be failing"; Voces8 - A Choral Christmas sat in downloads, not in Lidarr.
   Cause (Lidarr 3.1.6 bug, lidarr.txt stack): one result whose track credits
   an artist missing from its album's artist list throws KeyNotFoundException
   in `SkyHookProxy.MapTrack`, and the WHOLE answer is a 503 "Invalid response
   received from LidarrAPI". The metadata server itself answers 200. Null
   ratings are NOT the cause (Fiona Apple/Madonna answers carry them, 200).
   A newer Lidarr may fix it; updating Lidarr is the owner's call. Built:
   `lookup_albums` reads the server's answer itself (Lidarr's
   `/api/v1/config/metadataprovider` metadataSource, empty = built-in
   `https://api.lidarr.audio/api/v0.4/`) and looks each album up as
   `lidarr:<id>` (that path reads it). Not read stays `SearchUnread`, never
   []; record_adder then says "not judged", `_give_lidarr_the_download`
   returns None, and the two callers do NOT `_reject_wrong_grab` on it (a
   not-judged download was one step from blocklist+delete). The record's own
   artist may be one Lidarr lacks ('A Choral Christmas' is VOCES8 Foundation
   Choir's): `add_album_unmonitored(new_artist_ok=True)` (downloads step
   only) adds it with the matched artist's profiles/root, unmonitored,
   monitor none, no search; filed under it; album and artist taken back when
   nothing lands. Verified live with the new code: the search now gives 5
   records, 'A Choral Christmas' first. Same "(0 looked at)" verdicts
   before: Voces8, Mauro Picotto 'The Lizard Man', 'Meganite Ibiza 2007'.
   Check: Voces8's Record step line. A failed folder is judged again only
   on its 24 h ledger expiry, so `SWEEP_JUDGE_VERSION` (2, fbf0701) re-opens
   all of them at once.
   Evening, owner: "torrents that are completed long time ago ... The
   pipeline is supposed to take care of these"; "if the assembly is empty
   then whatever is incomplete and not missing - should be removed from
   qbit as well as its contents"; "i dont need compilations, mixes,
   remixes"; "I dont want live! And why does it need attention if its the
   same!". Built (live since 17:58 as `guard-20261108-keepdlrows`, b06725f;
   by 19:05, 53 torrents had left the client, the curator had
   deleted 91 rows and 28 wanted albums were unmonitored):
   (1) 2c4bf51: the curator's "green" auto-dismiss no longer drops a row
   under the watch root while the auto-discard is live. It had hidden copies
   within minutes, before the harvest judged them, so the folders stayed on
   disk and the untracked sweep re-held them every pass (Christina
   Aguilera 39x).
   (2) b5ba13f: a done torrent whose songs are still on disk
   `qbittorrent.lifecycle_hand_over_days` (default 3) after completing
   leaves the client. Its files are kept and its part file deleted; the
   held row (outcome done_unimported) goes to the curator. 87 done lidarr
   torrents, up to 40 days, had been "keeping data for a later pass".
   (3) e01fd18: `_not_an_album_reason` covers compilations, profile-excluded
   MB types (live, remix, dj-mix ...), non-Album primary types, and
   mix/remix/live-set/radio-show titles. Wanted albums of that kind are
   unmonitored and never searched (dry run: 28 of 474). Torrents named so
   are never grabbed. Held rows of that kind are discarded, gap or not,
   after the harvest. "We're the Best of Friends" no longer reads as a
   best-of.
   (4) b06725f: a wholly deselected torrent with finished songs on disk
   (10 at 0 %, "HAVE library 8/8") leaves the client, blocklisted, and
   goes to the curator as leftovers.
   (5) e9c9834, live `guard-20261108-unproven`: DATA LOSS FIX. At 18:23
   the curator deleted 'Voces8 - A Choral Christmas' (VOCES8 Foundation
   Choir, 15 songs, none in the library) as a library copy of VOCES8's
   'Christmas': "none of its 15 file(s) is better than the library's (0 are
   songs the library holds)". The summary's "library has it" is a name
   match. Now a copy whose songs are under half the library's stays ("not
   proven the library's album; the record step decides it"). The dry run
   over 3 days of logs gives 10 such deletions: 9 albums are whole in the
   library (other encodings); Voces8 is the only loss. The record step
   skipped the album as another artist's. An artist whose name opens with
   the artist's whole name is now taken when the folder carries the
   record's name. Re-fetch: Lidarr history hash 4B679F5A0976AB55DD494A61B9E6FB4695B65DEF
   (1337x, 1.4 GB): the owner said yes; re-added 19:15 (category lidarr,
   1 seed). Check: its Record step line files it under VOCES8 Foundation
   Choir.
   Still open: "artist X is not in Lidarr" (soundtrack and DJ artists)
   needs the new-artist path via Lidarr's artist lookup. "Fits X, but
   Lidarr filed none of it" (The Album, Hard Candy, Heart & Soul) is
   usually a copy Lidarr already holds; it is decided once it is held.

-1. **Watch (8 Nov): downloads-folder leftovers, live `guard-20261108-leftovers`
   (b1e6cb7).** Owner: "when audio is processed or rejected ... the audio
   downloads (partial, complete) and torrents from qbittorrent must be
   discarded as well"; "a lot of stuff in my internet downloads folder".
   Inventory scripts: scratchpad inv*.py / dry.py (run in the image with
   main.load_config + apply_env_overrides; dry.py stubs the hold and the
   rmtree). qBittorrent keeps incomplete torrents in `/data/torrents`
   (download_path), done ones in `/data`; `.<hash>.parts` are live part
   files. Built:
   (a) `torrent_lifecycle_pass`: finished songs of DESELECTED albums no
   longer count as "still needed" (`_deselected_audio_on_disk`) and are
   left out of `_songs_on_disk_owned` (`skip`). When nothing else remains,
   `_release_to_held` removes the torrent entry, deletes its part file, and
   hands the folder to the held curator (`on_leftovers` ->
   `Orchestrator._hold_leftovers`). The curator deletes it unless it is better
   than the library. 6 done torrents had been stuck (Fiona Apple Discography
   V0 12/12 imported, J Balvin, Nat King Cole, Kaleida, Fiona Apple, Ray
   Charles).
   (b) `_adopt_untracked_downloads` (each curator pass, max 10): a
   top-level folder with no torrent of ANY category, no held row, no
   assembly source, not '.'/'_', unchanged 24 h, holding music or download
   leftovers (cue/log/checksums/.!qB) -> held row (outcome "untracked"); an
   empty tree the ledger names -> removed; anything else (owner's Movies, TV
   Shows, Misc, Network Documents) never touched. Dry run 8 Nov: 21 to hold
   (17 with music, 4 of only .!qB partials of torrents removed mid-download:
   311 Archive FLAC 1.3 GB, Diana Krall 1.1 GB, Cream, Chic) and 13 empty
   shells. Check: the curator then deletes / imports / keeps them by its
   rules (`_auto_discard_held_unwanted`, needs the harvest's verdict).
   (c) The two video torrents (Mauro Picotto Live At Mayday 2000.mpg, Nas &
   Damian Marley VOB; RuTracker, 5 Nov 00:55 / 16:29) have NO category, so
   they are not the pipeline's: every grab stamps `qbt_category` (lidarr)
   since August. Added by hand or by another app; handadded.py leaves them.
   (d) Owner, 13:20: "remove any leftovers from the pipeline or lidarr".
   Deleted after re-checking each one (no torrent; only .!qB, or no file):
   5 folders of .!qB partials (Diana Krall 1.1 GB, Cream, Nat King Cole St.
   Louis Blues, Blue Stahli, Roberta Flack), 11 empty album shells, and the
   pipeline's old logs/CSVs at the downloads root (pipeline.log*, ledger.csv,
   library_audit*.csv; the live ones are in /config). The curator had
   already deleted 311 Archive FLAC, 1962 Peggy Lee and Chic by itself at
   13:19. Lidarr queue: 266 rows, none without its torrent. Kept on purpose:
   the root `.cue_pipeline_archives` marker (in use), `_cue_assembly_staging`,
   `_harvest_pending`, the held rows in Needs attention, the owner's files,
   and `cleanup_level2_small_dirs.ps1` (206 d, origin unknown). Music
   folders with no torrent are adopted 10 per curator pass; the curator
   decides them.

0. **31 Oct, started again after 11 days stopped** (Signal 15 on 20 Oct
   16:46; Lidarr stopped since 28 Oct 11:31, started 31 Oct). Fixed then:
   the template's `LLM_MODEL` named `huihui_ai/Qwen3.6-abliterated:27b`,
   which DANIEL's Ollama (0.40.13) does not have (only
   `huihui_ai/Qwen3.8-abliterated:27b` and `qwen3.8:27b`): changed in
   `my-cue_pipeline.xml` (backup `.bak-20261031-qwen38`). If HA still asks for
   the 3.6 name it fails the same way: check HA's model on DANIEL's side.
   c9e9213 and 02fb97b (1 Oct, committed, never deployed) are live too: 385
   tests OK in the image. **Pushing from an SSH session on DANIEL fails**
   (Git Credential Manager cannot reach Windows Credential Manager there):
   commits made that way wait for the owner's push (GitHub Desktop, Push).
   Then a third fix, 57e9807: the queue reaper's DELETE of row 468890554 (no
   artist/album) got Lidarr 3.1.6's NullReferenceException in
   `IgnoredDownloadService.IgnoreDownload` (HTTP 500) every 10 minutes, and each
   one counted against Lidarr. Now it's an answer: the row is remembered and
   left to Lidarr. Verified live 13:48:27 (one INFO line, 0 errors). The deploy
   at 13:44 killed Christina Aguilera 1999-2003 CD2's split at track 14/20,
   which used one of its 3 attempts (item 13; it would have been refused anyway).
   The three ERROR lines on 31 Oct (Chambao CD1/CD2, Christina CD1) are
   strict_import_only refusals of compilations Lidarr doesn't carry: item 13.

   **The owner's rules of 31 Oct, all live (one commit each, tests in the
   image):**
   - *Split once* (cf03910). A retry keeps every track that is already whole
     and as long as the sheet says. It used to re-split the whole image on
     each of up to 3 retries: 58 splits in the logs, one disc 10 times.
   - *The image and .cue go right after the split* (2ff7218): "the original
     should be deleted after the split", "then the cue should be deleted too".
     Only when every track checks out. A refused import leaves a plain split
     folder for the cueless sweep. **This reverses the old "source stays until
     a verified import" guarantee**; the owner decided it.
   - *Multi-disc CUE albums are imported whole* (b6091cf). A disc's tracks go
     into its CD folder, get discnumber tags and are never imported alone. The
     sweep imports the album once no disc holds a .cue. Twin .cue files of a
     deleted image are deleted.
   - *Given-up CUEs get one more try* under these rules (87c540d; 312 in the
     ledger before 14:44).
   - *Record step for downloads* (6e934df; was item 13). After the grab-target
     import and the song-title rescue, `_give_lidarr_the_download` asks
     MusicBrainz (`identify_record`). If the songs are a record, Lidarr gets it
     (added unmonitored), and the folder is imported by trackId. Lidarr then
     writes names and MBIDs into the tags, and the lifecycle removes the
     torrent.
   - *Wrong music for its grab* (ddf89d6). The owner chose "Blocklist, delete,
     re-search": Lidarr's queue row is removed with blocklist and
     removeFromClient, Lidarr re-searches (autoRedownloadFailed on), and the
     leftovers are deleted. Only when the folder holds every audio file of the
     torrent.
   - *A torrent added by hand stays* (e0c62da; replaces ddf89d6's "hand-added torrents
     are adopted": the owner, 31 Oct 15:1x, "I dont understand the hand added
     thing. if it hand added - it stays"; "if it found a better torrent than
     the hand added one - we keep the better one!"). Asked, he chose: a worse
     hand-added torrent goes with its files once Lidarr holds every song of it
     in better quality; a better one, or music Lidarr lacks, goes in as a COPY
     and the torrent and its files stay as they are. In code: an uncategorised
     torrent is adopted only with proof it is ours (our tag, `grab_targets.json`,
     or a Lidarr Grabbed event for its hash); every other one is hand-added.
     `handadded.py` keeps their folders (refreshed each qbt pass, persisted in
     `handadded.json`, loaded before the startup scan) and the CUE worker, the
     cueless sweep, reconcile, the purge sweep, the harvest and
     `_delete_originals` skip them. Only `Orchestrator.handadded_pass` (every
     30 min) acts on them: it removes one with its files when Lidarr's
     manual-import preview rejects every file as "not an upgrade" and every
     library file is in a strictly higher quality group of the artist's profile,
     and otherwise copies in whole albums Lidarr accepts (missing or upgrade),
     or gives Lidarr the record (`_give_lidarr_the_download`, copy mode). A
     hand-added CUE image is not split (a split would change the torrent).
     The 45 torrents ddf89d6 adopted at 15:07 were all ours by that proof (40
     Lidarr grab events, 5 in the grab record), so none was Dan's.
   A download whose artist Lidarr doesn't have is a wrong grab when the
   pipeline grabbed it (`_reject_wrong_grab` runs after the record step finds
   no artist; e.g. Klaus Badelt's "Basic" grabbed for Ramin Djawadi's "House of
   the Dragon: Season 3"), and stays when it was added by hand.
   - *Lidarr's release protocol* (c1936aa). Lidarr 3.1.6.5079 (Park's image
     update of 28 Oct, running since 31 Oct 13:09) names a release's protocol
     "TorrentDownloadProtocol"; three filters kept only "torrent", so every
     release was dropped: Find missing always answered "your indexers offered
     no torrent", every interactive search logged "no torrent candidates" and
     fell back to Prowlarr. `_is_torrent_release` takes both and the enum's 2.
   - *Find missing answers at once* (027984f; the owner: "when i go to
     assembly nd I hit find missing, I am not sure anythign happens"). The
     hunt ran inside the click (Lidarr's artist and album searches, then a
     grab) behind a 3-second toast, and a refusal was never logged. Now
     `assembly_find_missing_start` queues it for one background thread
     (cue-asm-find); the plan's `hunt` keeps state/note/finished, the row
     shows it and refreshes every 15 s while a search runs; outcomes are
     logged at INFO.
   - *An interrupted extraction runs again, its leftovers go* (9d94200; the
     owner: "I expect if someting is interupted, to be resumed later", "will
     the leftovers ... be deleted? they should be"). A `.sacd_extract_tmp`
     found when an SACD extraction starts is deleted and the extraction
     reruns (before, its files made the folder look extracted; Lara Fabian's
     '9' after the 31 Oct 15:15 stop). A `.dvda_extract_tmp` older than the
     process is a leftover, not a running rip. No pass takes the pipeline's
     temp folders for downloads (`dedup_downloads.in_pipeline_temp`).
   - *SACD progress bar* (9d94200; the owner: "make a progress bar for teh
     sacd like when splitting a regular cue"): DSF bytes written against the
     area's size from `sacd_extract -P`, "track i/n -- name"; DSD->FLAC moves
     the bar per track.
   - *A twin sheet an earlier split left goes* (the owner: "make it delete
     twin ques after that"). '2 Unlimited - II (Enhanced) wav.cue' named the
     APE image its twin '... ape.cue' split at 14:41, minutes before b6091cf
     deleted twins with their image, so it failed as "No companion audio"
     toward needs-attention. `_spent_twin_cue`: every FILE of a sheet with no
     companion names (by stem) an audio file of OUR torrent (category) in the
     sheet's own folder that qBittorrent downloaded whole (progress 1) and
     that is gone from disk -> the sheet is deleted and its ledger row
     dropped, also for one that already gave up. Anything else (still
     downloading, never in the torrent, another app's or no torrent, no
     qBittorrent) keeps the old failure.
   - *An SACD goes from image to library in one pass, and then everything of
     it goes* (the owner: "why are there dfs file not converted to flat? why
     does it still exists there? multichannel takes precedence over 2 Chanel
     and should have been replaced"; "and once moved - everything associated
     with the download - had to be deleted"). Lara Fabian's '9' waited a whole
     sweep pass (over 2.5 h) after its extraction before DSD->FLAC, and its
     FLAC would have waited another before the import; with
     `delete_source_folder_on_success` off nothing ever deleted the ISO, and
     the lifecycle skipped the torrent (`.iso` is no audio extension).
     Now: the DSF an extraction just placed (`fresh_dsd`) are transcoded in
     the same pass and the FLAC it wrote (`fresh_flac`) skip the age guard, so
     the hand-off follows at once. `_sacd_iso_spent` / `_delete_spent_sacd_iso`
     (under `delete_originals_on_success`): the image goes when the folder's
     FLAC carry its whole best area (no DSF left, as many FLAC as the area has
     tracks, each with the area's channels), or when no audio is left and
     Lidarr holds the album complete in lossless files of at least the disc's
     channels; never for a folder with two images, a hand-added or claimed
     folder, or one this process extracts. `torrent_lifecycle_pass`: a pure
     disc-image torrent (a selected .iso, no selected audio) is removed with
     its data once no image and no audio is left under it; never while either
     is, and only the entry when its folder is not visible.
   - *Multichannel takes precedence over stereo* (same words). Lidarr's quality
     profile never counts channels: a 6-channel FLAC over the library's stereo
     FLAC is "Not an upgrade". `multichannel_over_library` (the candidate's
     `tracks[].trackFileId` -> GET /api/v1/trackfile `mediaInfo.audioChannels`
     against the file's own count): such a file is not owned in
     `folder_fully_owned` (pre-split 2b, the purge, the lifecycle), and
     `_filter_acceptable` accepts its "not an upgrade" (`[MULTICHANNEL]`). The
     SACD owned check extracts a disc whose album the library holds with fewer
     channels or in lossy files ("lossless takes precedence"), and calls the
     image spent when the library is lossless at as many channels. Unknown
     channels or qualities never count. Lidarr's ManualImport replaces either
     way: `ManualImportService.Execute` builds its decisions without the
     specifications and `UpgradeMediaFileService.UpgradeTrackFile` recycles the
     tracks' existing files with no quality comparison; the import's
     `UpgradeSpecification` compares quality only, not the cutoff or
     `upgradeAllowed` (Lidarr develop source, checked 31 Oct 2026).
   - *No pictures* (the owner: "lidarr keeps images to be downlaoded. At one
     pont i requested no pictures and I am still seeing them"). No rule for
     them existed: the deselect pass dropped video, owned albums and noise
     folders, never pictures. Read on 31 Oct 2026 at 23:20: 1,590 selected
     pictures in 176 of qBittorrent's torrents, 566 of them still to download
     in 36. `_picture_file_indices` (.jpg .jpeg .jpe .jfif .png .gif .bmp
     .tif .tiff .webp .heic; still selected and not finished) joins
     `process_torrent` beside the video, whatever the album plan says, so a
     torrent's first sight and every re-check (`redeselect_recheck_seconds`,
     1800 live) drop them; a finished picture and a hand-added torrent (no
     category) are left alone. `qbittorrent.deselect_images` (default true).
     Lidarr's own metadata writers (Kodi/Emby and Roksbox, artist and album
     images on) are Lidarr settings, not the pipeline's.

1. **0 audit findings are open: `docs/AUDIT_OPEN.md`**, in fix order, each
   with evidence, root cause and the agreed fix (the verifier's correction
   where there was one). Start at item 1 (none). 91 are fixed;
   CLI-04/06/07 were refuted — do not redo them. **The owner compacts
   after every fix: finish one (tests, deploy, verify, these two files),
   then stop.** orch2 F4 (30 Sep) is deployed; its first live
   interactive-search pass was not yet watched -- look for "best title
   match 0.00" lines naming a release that WAS the album.
2. **Orphan CUE whose image is gone** (logged once each, `[ERROR] No companion
   audio next to ...`): `/downloads/Oliver Deriviere - Music From Alone In The
   Dark/` holds only `CDIMAGE.flac.cue` (FILE "CDIMAGE.flac"), `CDIMAGE.log`
   and `scans/`; same for Carly Simon *Have You Seen Me Lately*
   (`edit.flac.cue`). Not investigated: find whether the pipeline imported the
   image and left the cue (then the cue should be retired as done, not an
   ERROR) or the torrent never had it (then it is a real hold).
3. **The owner must re-download** Simply Red *Blue*, the Slim Harpo box and
   Elmore James *The Sky Is Crying* (the old number-only pairing misfiled
   them; the pairing is fixed).
4. **Lidarr's own AlbumSearch found 0 reports** for 9 missing albums (Cyrillic,
   Arabic, Japanese, Latin with curly quotes): indexer coverage, not code.
5. **CUE ledger "gave up" rows** from before 29 Sep may be outage artefacts
   (Lidarr down -> `skipped_unmonitored` x3). Replace/edit the .cue to retry.
6. **Lidarr's recycle bin is OFF** (`recycleBin: ''`). Still worth proposing.
7. **`interactive_search_max_candidates` is 1000.** The user's setting.
8. **`.mkv` files in the music library.** **Cloud LLM** wired but unused.
9. `staging.delete_source_folder_on_success` is **effectively false** via
   `webui_overrides.json` (`delete_originals_on_success` true).
10. **Recommend rotating the Prowlarr API key** (it was in old logs before
   CLI-08). Ask the owner; never rotate it yourself.
11. The owner sometimes **pauses the Lidarr container on purpose**; the
    pipeline then waits ("Lidarr not reachable ... no deadline"). Don't unpause.
12. **Don Davis / '1999 - The Matrix (Complete Original Motion Picture
    Score)'**: its 10 disc-2 files (2-01 Choices, Exit Mr. Hat, Cypher's
    Burnout ...) are owned by 'The Matrix Reloaded' (added 29 Sep 03:45,
    the old number-only pairing). Nothing detects a file owned by an album
    whose track it is not; the record step trusts Lidarr's ownership and
    reports that folder as owned. Needs a mis-filed-file check.
13. (31 Oct: the record step now runs for downloads too, item 0.)
    **Christina Aguilera / Greatest Hits CD1+CD2** (/downloads/Christina
    Aguilera_Greatest_Hits): Lidarr matches 'Christina Aguilera' (1999)
    and the import is rightly refused (strict_import_only). The CUE
    ledger (/config/cue_seen.json) caps it at 3 attempts; 7 splits on
    1 Oct because 5 runs were killed by deploys before a verdict (CD2 at
    2 attempts, CD1 at 1 at 17:10). Each retry is a full ~10 min split
    though nothing changed. The compilation is not in Lidarr: the record
    step's add-then-import would place it, but runs for library folders
    only -- worth extending to downloads.
14. (1 Nov) **Finished torrents that read 0 % are the lifecycle's**
    (e6face8, `_lifecycle_owns`): every file deselected (qBittorrent counts
    such a torrent finished and "seeds" it at 0 %) or missingFiles (the
    pipeline moved or deleted its files). Before, the lifecycle walked
    only progress 1.0 and the dead-grab reaper deleted both kinds 24 h
    after the add with their data, unread (8 missingFiles held songs not
    imported). Both reapers now leave a torrent that completed once. Left
    for the owner: the deselected or missingFiles torrents whose songs
    Lidarr does not hold (kept, 10 on 1 Nov, e.g. Safri Duo, Chambao, The
    Art of the Piano, Zwan), and 65 torrents at 100 % kept because Lidarr
    does not hold their albums complete (some since August): a rule for
    them is the owner's (keep for the WebUI, or remove after some days).
15. (1 Nov) **Held downloads nothing wants are deleted by the pipeline**
    (0b24018, `_auto_discard_held_unwanted` in the held curator; owner,
    asked about the 221 held downloads with no album in the library:
    "delete them"). A row goes the way the WebUI's Discard does (torrent
    removed, or only this album deselected in a bigger one; folder deleted;
    row dropped), 20 a pass, oldest first, only when: its library summary
    says not in the library; Lidarr, asked then, has no monitored album of
    it still missing tracks (a Lidarr failure keeps the row); the song
    harvest judged the folder as it is now (`HarvestLedger.judged`, the
    folder signature) and has nothing pending there (harvest off or dry
    run: no deletes); no torrent of any category still writing into it;
    not hand-added, not `_harvest_pending`, not a root. Its own switch,
    `held_auto_discard_unwanted` (Settings tab, on). Why they were held:
    downloads of albums the library does not have and Lidarr does not
    monitor (box sets, compilations, other editions grabbed for a song the
    harvest wanted), kept after the harvest took its songs. Left open: a
    download better than the library's copy should replace it track for
    track (title and duration within 3 s, no live or remix difference),
    and one the same or worse with nothing new should go on Lidarr's
    per-file verdict.
16. (1 Nov) **Held library copies with nothing better in them are deleted
    too** (dcae106, `_held_no_better_file`; the owner: "if library has
    better - then why are these downloaded", "if it is the same quality as
    the library why was it dowlnloaded", "if the download is better than
    the library - then it should overwrite it"). Read first through
    Lidarr's import preview (GETs only, 1 Nov 17:3x): none of the 43 rows
    whose summary said "in the library" was a better copy of a library
    album -- other albums or editions, partial copies, folders without
    audio; the summary's folder match is loose (Aretha's Gold [MFSL] was
    compared with "Aretha (1986)"). Such a row now goes under item 15's
    rules plus one: no file is better than the library's own file of the
    same song (titles agree, variant words agree, lengths within 3 s, any
    album of the artist with files; better = strictly higher in the
    artist's quality profile, Lidarr's parse against the library file's
    quality). A better file keeps the row; anything unknown keeps it; a
    multichannel download is kept (channels are not in the profile). At
    most 3 a pass (`held_auto_discard_library_max_per_pass`), a kept row
    checked again after 6 h or when its folder changes. Left open: the
    import of a kept better file over the library's (none seen yet).

---

## 7. Environment

| Thing | Value |
|---|---|
| PARK | `192.168.1.200`, key `C:\Users\zvani\.ssh\id_ed25519`, **bash over SSH** |
| Lidarr | `http://park:8686` (`park` resolves inside the container) |
| Prowlarr | `http://192.168.1.200:9696` |
| qBittorrent | `http://park:8080`, category **`lidarr`** — never touch others |
| LLM | `http://daniel:11434`, **HA's own** `huihui_ai/Qwen3.8-abliterated:27b` (31 Oct; was `Qwen3.6`, which DANIEL's Ollama no longer has: every ask got "model not found"), `num_ctx 16384`, `think false` — one runner serves both. Asked only when the GPU gate is open (HA sensors via `HA_URL`/`HA_TOKEN`); `keep_alive` 600 never shortens HA's; `warmup_on_start` false |
| WebUI | `http://192.168.1.200:8830` |
| Container limits | `--cpuset-cpus 1,3,7,9 --cpus 2.0 --cpu-shares 256 --memory 4g` |

**PARK's CPU map is not what an Unraid template implies.** Only cores 1,3 (and
their siblings 7,9) are free: BIT owns 2,8,4,10,5,11, Home Assistant owns
4,10,5,11, CPU 0/6 serve the host and NVMe, and **CPU 1 carries the array's SATA
interrupts**. Check `virsh dumpxml "<vm>" | grep vcpupin` (quote the name — the
VM is called `Home Assistant`) and `/proc/interrupts` before pinning anything.
Pinning without a quota is what took the whole box down on 31 Aug.

Memory: `anon` sits near 1 GB and is flat; `docker stats` shows ~3 GB because
page cache counts toward the cgroup and is reclaimable. `memory.events` oom = 0.

**Standing instructions from the user:** fix things *in the pipeline*, never by
hand. Keep answers short. Always test your work, and check it.
