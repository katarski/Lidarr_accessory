# Lidarr Accessory (`cue_pipeline`)

A companion service for **Lidarr** that handles what Lidarr itself won't: disc
images, exotic formats, discography torrents, albums whose folder name matches
nothing in any script, and gaps that sit missing forever. It runs as a container
beside Lidarr (or as a Windows service) and has its own web UI on port **8830**.

Lidarr decides *what* belongs in the library. This decides *how to get it in
there* when the normal path fails, and it is deliberately conservative: when it
cannot tell two things apart it downloads rather than deletes, and keeps rather
than discards.

---

## Contents

- [What it actually does](#what-it-actually-does)
- [Web UI](#web-ui)
- [The passes](#the-passes)
- [How an album is identified](#how-an-album-is-identified)
- [The converter](#the-converter)
- [Safety rules](#safety-rules)
- [Install](#install)
- [Configuration](#configuration)
- [Deploying a code change](#deploying-a-code-change)
- [State files](#state-files)
- [HTTP API](#http-api)
- [Troubleshooting](#troubleshooting)

---

## What it actually does

**Imports what Lidarr can't.** Splits `.cue` disc images with ffmpeg, decodes
DTS-CD and DSD, extracts SACD and DVD-Audio ISOs, unpacks archives, transcodes
APE/WavPack/ALAC/WAV to FLAC, and — when the folder name and the tags are both
useless — identifies an album from its **song titles**.

**Finds music Lidarr left missing.** Searches per album first; only when an
album can't be found alone does it fall back to the artist scope and consider a
discography. Candidates are verified inside qBittorrent before they count.

**Keeps discography torrents lean.** Deselects albums you already own — whole
folders, not just the audio — so a 40 GB discography downloads only the gaps.

**Registers music that's already on disk.** A library folder can hold files
Lidarr has no record of; the audit finds and imports them by explicit track id.

**Assembles albums that exist only in pieces.** Works out which songs of a
missing album sit inside compilations you already have.

**Hands you the rest.** Anything it won't decide alone lands in **Needs
attention** with the evidence.

An LLM (Ollama, or any OpenAI-compatible endpoint) is optional and now used in
only three places — cue repair, artist/album parsing, and confirming an album
match. Everything else is deterministic. With the LLM off, every one of those
paths still works.

**The LLM shares a GPU politely.** Point it at the same model and `num_ctx` as
your Home Assistant agent and one runner in VRAM serves both. A question is
asked only while the GPU is idle (read from Home Assistant's sensors for the
PC that runs Ollama); if Home Assistant is not answering at all, the model is
ours to load. A question that cannot be asked comes back *unavailable* — it is
**deferred**, never recorded as a "no": the folder, CUE or torrent waits and is
re-examined the moment the LLM can answer, while everything that does not need
the LLM carries on. A model this container loaded is released early when the
GPU is wanted elsewhere. See `llm_gate.py`.

**Titles in any script.** One fold (`titlematch.py`) is used wherever names
are compared: accents stripped where they are decoration and kept where they
change the letter (kana voicing, Indic vowel signs), Cyrillic and Greek
transliterated, and the letters of every other script kept rather than
deleted — an `[a-z0-9]` filter once made every Japanese, Arabic and Korean
title the empty string, so they all compared equal.

---

## Web UI

Port **8830**.

| Tab | What it's for |
|---|---|
| **Needs attention** | Albums needing a decision, with a track-level comparison against the library. Add to library / Overwrite / Discard, per row or in bulk. |
| **Assembly** | Missing albums buildable from songs you already own: percent assembled, which songs are still missing, and which are already in the library. |
| **Converter** | Library browser + transcoder, with live progress. |
| **Log** | Tail of `pipeline.log`, with a **Clear** button that also removes the rotated copies. |
| **Settings** | Every tunable below, grouped, saved to `webui_overrides.json`. |

The Converter's controls: **Convert**, **Clear** (empties the queue; anything
already encoding finishes), **Pause/Resume**. Progress is shown as one total bar
at the top plus a bar per section, and the queue is grouped **by album** — a
whole-library run is ~86,000 files and no flat list of those is readable.

---

## The passes

Each runs on its own schedule; all are individually switchable.

| Pass | Job |
|---|---|
| **Cue watcher + worker** | Watches `/downloads` for `.cue`, splits disc images, hands the result to Lidarr. |
| **Cueless sweep** | Folders with no `.cue`: pre-split albums, ISOs, archives, DSD/DTS. |
| **Library audit** | Walks the library itself for albums Lidarr has wrong, missing or **under-registered**. |
| **Reconcile** | Asks Lidarr for its own missing list and re-probes `/downloads` for anything that fits. |
| **Interactive search** | Grabs releases for monitored albums that are still missing. |
| **qBittorrent deselect** | Trims discography torrents down to what you don't own. |
| **Lifecycle / reapers** | Removes fully-imported torrents, dead grabs, stalled downloads. |
| **Lossless search** | Looks for lossless releases of albums that had lost their lossless files. Off by default. |
| **Song harvest** | Pulls individual missing songs out of compilations already on disk. |
| **Album assembly** | Builds a missing album from songs scattered across other releases. |
| **External audit** | Compares Lidarr against MusicBrainz for albums it has no record of. |

---

## How an album is identified

This is the part that took the most work, because names are the least reliable
thing in a music library. The chain, in order:

1. **Lidarr's own matcher** (`manualimport`). If it accepts with no rejections,
   done.
2. **Tag album + folder name**, normalised: accents folded, `&`→`and`, editions
   and year suffixes stripped.
3. **Cyrillic transliteration** — `Азис` == `Azis`, `Лили Иванова` ==
   `Lili Ivanova`.
4. **Mojibake repair** — Cyrillic written as cp1251 and read as latin-1
   (`Ëèëè Èâàíîâà` → `Лили Иванова`) is endemic in older rips. The test is
   strict, so `Beyoncé` and `Motörhead` are untouched.
5. **Romanisation variants** — `Dimash Kudaibergen` → `Dimash Qudaibergen`,
   accepted only at ≥0.90 similarity with a clear margin over the runner-up.
6. **MusicBrainz aliases** — the authoritative answer. `Lauryn Hill` →
   `Ms. Lauryn Hill`, and it covers stage names and misspellings. Only an exact
   normalised hit on a name, sort-name or alias is accepted; results are cached
   including misses, because MusicBrainz allows about one request a second.
5b. **Stage prefixes** — `DJ Tiesto` → `Tiësto`, `MC`/`VJ`/`Dr` likewise.
   Only a normalised-exact hit on the stripped name is accepted, never a fuzzy
   one, so it can add a correct match but not invent a wrong one.
7. **Song titles** — when no name test can work, compare the folder's songs to
   each incomplete album's track list. Accepted on *either* ≥60% of the album's
   tracks being present, *or* essentially every FILE being a track of that
   album — the second is what lets one disc of a two-disc set resolve, since it
   can only ever cover half the album.
8. **What the grab was FOR** — when the pipeline itself grabbed the torrent it
   recorded which album it wanted (infohash → album), and that recorded fact
   outranks every name test above. Lidarr's own queue attribution is used as a
   fallback, but only when the folder's song titles agree with it.

Some things that fall out of this:

- **Same-titled albums are told apart by year.** Weezer has seven albums called
  *Weezer*. If the year can't decide and any of them is incomplete, the answer
  is "not owned" — deselecting on a coin flip is how the one album you're
  missing stops downloading.
- **Non-Latin names get distinct keys.** Arabic and CJK names used to fold to
  the empty string and collide with each other.
- **Multi-disc albums stay one album.** `12 Vinyl 01`, `Enhanced CD 02`,
  `Hybrid SACD (SACD layer, 2 channels) 02` are *media*, not albums.
- **Files are mapped to tracks by three indexes** — `(medium, track)`, ordered
  position, then title — because a multi-disc release numbers tracks both ways
  and files follow either convention.

---

## How a release is chosen

Names are unreliable on the indexer side too, so a candidate has to survive all
of this before it is grabbed:

- **Whose record is it?** The indexer reports an artist (`artistName`); that is
  asked first, and a release credited to someone else is refused outright. It
  is the difference between Lidarr's `Allred` keeping 3 of 16 candidates
  instead of all 16 — the rest were David, Loren, Daniel, John, Joseph, Nephi
  and Jason Andrew Allred.
- **A parenthetical is an alias, not a second artist.** `Tiësto (Tiesto)` and
  `Tiësto (aka Tiesto)` are the same act; reading them whole rejected the
  artist's own albums.
- **When no artist is reported** — every free-text Prowlarr result — the artist
  must at least appear in the title, or an "Artist - Album" query matches on
  the album words alone (`Bellini - Festival` → `OperaCompactFestival03`).
- **Self-titled albums need the artist named twice.** Otherwise every release
  by that artist contains every word being matched and scores a perfect 1.0.
- **The album has to be named, not just the artist.** At the artist scope a
  long artist name alone could carry the score, so any album answered for any
  gap: searching *The East Bay Sessions* grabbed *All Star Multitrack*.
- **A release named after an album you have complete is passed over** when it does
  not name the gap: the 25th anniversary edition of *Jagged Little Pill* is not
  its cast recording, however alike the titles are.
- **A release that gives another year, or no word of the album's title, is
  another record**: the 1996 *Da Bomb* is not the one of 2011.
- **A wrong record is not taken twice.** When every file of a download is, by its
  sound, something else than the album it was fetched for, that release is never
  taken for that album again (for its own album it may be). One torrent of the
  1995 *Jagged Little Pill* had been fetched 38 times for the cast recording.
- **What lies in the album's folder is not fetched.** A missing song whose own
  recording is there, only linked to an edition Lidarr does not follow or to
  nothing, is linked by the audit and left out of the search.
- **A discography must be the artist's own**, judged on its first credit — a
  guest appearance is not a discography.
- **Dead swarms are rejected.** No file list inside the metadata wait means no
  peers, not "accept and hope".
- **Seeders decide within a title band**, rather than being summed into one
  score where 0.10 of title relation outweighed ten seeders.
- **Cost and content ceilings**: a per-album GB cap, video payloads refused,
  placeholder artists (VA/Soundtrack) never artist-searched.

When Lidarr's own search finds nothing, the same indexers are queried directly
through Prowlarr with the ASCII-folded `Artist - Album` — Lidarr can only ask
in its own spelling, and a tracker holding the folded one answers nothing.
`Tiësto - In My Memory` returned nothing; `Tiesto - In My Memory` returned the
FLAC CD at 11 seeders on the same indexer, same moment.

---

## The converter

A library browser that transcodes to MP3 / AAC / Opus / FLAC / WAV with
dbPoweramp-style per-codec settings.

| Option | Meaning |
|---|---|
| **Output to** | Beside the original, or any unassigned drive (free space shown). |
| **Root folder** | Folder under that drive everything goes into — picked from what's already there, or created with **+**. |
| **Skip already converted** | Don't re-encode when the output exists. Off, you get `(1)`, `(2)`, `(3)` copies on every run. |
| **Copy lossy instead of skipping** | With *lossless sources only*, carry already-lossy files across untouched so the destination holds the whole selection. |
| **Lossless sources only** | Skip sources that are already lossy. |
| **Delete original** | Replace the source after a **verified** encode. Ignored when writing to another drive. |
| **Bit depth** | `original` / 16 / 24 (FLAC), plus 32 for WAV. No 32-bit FLAC — the encoder silently writes 24. |

**It yields to the pipeline.** A manual conversion is the lowest-priority work
on the box: it holds its queue while a cue split or SACD/DVD-Audio extraction is
running, and its ffmpeg runs under `ionice -c 3 nice -n 15`. Override with
`CONVERT_NICE`.

**The queue survives a restart** (`convert_queue.json`). Anything mid-encode
comes back queued, never resumed — a half-written output was never committed.

---

## Safety rules

These are load-bearing. Most exist because something went wrong once.

- **A source folder is never deleted while its audio is still in it.** A real
  import MOVES the files out, so audio still sitting there means nothing was
  imported. `_delete_source_folder` -- which every automated caller goes
  through -- refuses unless the caller supplies proof, or the library check
  confirms Lidarr holds the album; with no evidence at all it refuses. The two
  WebUI actions (resolve, discard) bypass it on purpose: a human has decided.
  This exists because 10 mp3s were deleted seven seconds after a 10/10
  content-identify, leaving the album at 0/10 and no audio anywhere.
- **A bigger source is never deleted.** If the disc image holds more tracks than
  Lidarr's edition, the source stays.
- **`replaceExistingFiles` is not available.** Combined with `importMode=move`
  on a file already inside the library, Lidarr moves the file onto itself and
  deletes the "existing" copy. With the recycle bin off that is permanent, and
  it destroyed an album. The capability is gone from the client entirely.
- **Prefer-lossless quarantines, it doesn't delete.** The redundant lossy twin
  is moved to `<album>/.superseded_by_lossless/`, but only once no song in
  Lidarr plays it: the lossless file is linked to the song first. The folder's
  name starts with a dot because Lidarr's scans and Plex skip such folders. The
  old one, `_superseded_by_lossless`, was scanned, and 393 songs ended up on a
  file put aside in it; the audit empties the old folders, a few per pass. A
  file without a copy of its title and length in the album stays there.
- **A lossless twin may carry another number or lie in another disc folder.**
  Then the title with its version, the length and the sound must agree before
  the song gets it, one album per pass (`library_audit_relink_albums`). Not
  sure (two mixes of one song, a title twice on the release) = nothing changes.
- **The quarantine cannot nest inside itself.** Quarantined paths are excluded
  both when the audit collects an album's files and inside the mover, so no
  caller can reintroduce it. It once reached 71 levels deep, with ~1.9k
  character paths, and made a Jellyfin validation worker spin a core for 13h.
- **A lossy file with no lossless twin is kept.**
- **Lossless takes precedence, and nothing is deleted for it.** A lossless file is
  never "already owned" because of a lossy one, and a clean-up never takes the
  only lossless take of a song. A held download with a song in lossless that the
  library has lossy: the file is copied beside the lossy one, read and heard
  again, then linked; the audit puts the lossy one aside afterwards
  (`lossless_files_max_per_pass`). Lidarr's own import would delete first.
  A lossless disc image (.ape/.flac + .cue) of an album the library has complete
  but lossy is split and goes the same way instead of being deleted as "already
  in the library"; the clean-up by name leaves a folder that has such a song.
- **A held download is judged by its sound, not by its name** (`by_sound.py`):
  each file is a copy of a song the library plays, a better one, one Lidarr
  misses, a live take / remix / edit nothing wants, another known song, or
  unknown. Only a folder of copies (and unwanted versions) goes, whatever it is
  called (`held_sound_discard_max_per_pass`); one better, wanted, other or
  unknown file keeps all of it.
- **A torrent whose files the pipeline took leaves qBittorrent without its data**
  after `spent_after_hours`, at most `spent_per_pass` a pass; not when files are
  missing in many torrents at once (a disk that is away).
- **A loading torrent nothing needs goes** (`unneeded_loads_max_per_pass`): its
  release was rejected since, or the one album it was fetched for is complete in
  lossless.
- **A folder in `.set_aside` gives back what was the album's own**
  (`set_aside_return_max_per_pass`): files that are the recordings the album
  misses, under whatever name.
- **All five are 0 at first**: then the log only says "would remove", "would
  file" or "would bring back", with the proof.
- **Ambiguity favours downloading.** Two artists with the same album title, a
  title matching several albums, an unreadable folder — all resolve to "keep".
- **Mis-parses err toward KEEP**, never toward deselecting something you don't
  have.
- **"Redundant" means Lidarr said so, file by file.** A download is thrown
  away as already-owned only when Lidarr's ManualImport maps EVERY file to a
  track and rejects each as "Not an upgrade for existing track file(s)". A
  track count is never enough: it deleted a song Lidarr did not know, and a
  lossless copy of an album the library held as MP3. The pipeline's pre-split
  check and the imported-downloads purge share this one test.
- **One redundant album never takes its neighbours.** A single-album torrent
  is blocklisted by its download id; an album inside a discography is
  deselected, and the release is never blocklisted.
- **One worker per folder.** A folder being processed is claimed
  (`claims.py`); nothing else in the process deletes it or removes its
  torrent until the claim is released.
- **Nothing concluded during an outage is recorded.** Lidarr's client counts
  its own failures; a hand-off in which a Lidarr call failed records only
  facts (an import, a proven redundancy) and is tried again later.
- **An encode only ever appears complete.** FLAC is written to `.partial`,
  verified and tagged, then renamed; a DVD-Audio disc is published whole or
  not at all.
- **An unanswered LLM question is not a "no".** See the GPU gate above.

### What it refuses to grab

- **Anything for an unmonitored album or artist.** Lidarr will not import into
  an unmonitored album either, so the download is paid for and then sits there
  -- an unmonitored ABBA took a 6 GB DSD that way. Fails open: with no id to
  check, or a lookup that errors, the grab proceeds.
- **Video releases** — BDRip, Blu-ray, HDTV, x264, 720p/1080p, mkv. DVD-Audio,
  Blu-ray Audio and SACD are exempt: those are music.
- **Non-audio payloads** — 3D model packs, ebooks, software.
- **Oversized releases** — more than `max_gb_per_album` (default 2.5 GB) per
  album it would actually fill. Stops a 27 GB discography being grabbed to fill
  one album.
- **Placeholder artists** — `Various Artists`, `VA`, `Soundtrack`, `Unknown`.
  Their names appear in most compilation titles, so an artist-scope search on
  one matches nearly anything.
- **Short artist names that only match mid-title** — `M.I.A.` must not match
  `A.R.M.I.A`.

---

## Install

### Docker (Unraid)

```bash
docker run -d --name cue_pipeline --user 99:100 \
  -p 8830:8830 \
  -v /mnt/cache/appdata/cue_pipeline:/config \
  -v "/path/to/downloads":/downloads \
  -v /mnt/user/Audio:/music \
  -v /mnt/cache/appdata/lidarr/logs:/lidarr-logs:ro \
  -v /mnt/disks:/unassigned \
  cue_pipeline:latest
```

Every mount must be non-empty at start. An empty `/downloads` reads as "every
torrent was already imported" — that once removed 85 torrents.

### Windows service

`install_service.bat` (uninstall with `uninstall_service.bat`). Needs Python
3.11+, ffmpeg/ffprobe on `PATH`, and `pip install -r requirements.txt`.

---

## Configuration

`config.yaml` is the base; the Settings tab writes `webui_overrides.json`, which
wins. Environment variables sit in between.

> **Adding a setting takes three edits** — the `OrchestratorConfig` field, the
> settings-registry tuple *and* its group entry, and the `OrchestratorConfig(...)`
> call in `main.py`. Miss the third and the UI shows your saved value while the
> pipeline runs the default, with no error.

Settings are grouped in the UI as: *Finding missing music*, *Which release to
accept*, *Importing*, *Torrents*, *Needs attention & Assembly*, *Library &
sweeps*. Selected ones:

| Setting | Default | What it does |
|---|---|---|
| `interactive_search_enabled` | on | Grab releases for missing albums. |
| `interactive_search_max_gb_per_album` | 2.5 | Cost ceiling per album filled. |
| `interactive_search_skip_placeholder_artists` | on | Never artist-search Various Artists. |
| `interactive_search_min_seeders` | 1 | Skip dead swarms. |
| `interactive_search_refuse_unofficial` | on | Refuse live/compilation/remix unless the album is one. |
| `strict_import_only` | on | Never move files into the library behind Lidarr's back. |
| `verify_library_after_import` | on | Confirm the album really landed. |
| `prefer_lossless_over_lossy` | on | Quarantine a lossy twin when a lossless exists. |
| `delete_source_folder_on_success` | off | Remove the download after a verified import. |
| `cue_ledger_enabled` | on | Remember each `.cue`'s verdict so a restart never re-splits. |
| `cue_ledger_max_attempts` | 3 | Retries before a failed cue is left for you. |
| `sweep_ledger_enabled` | on | Same for cueless folders. |

---

## Deploying a code change

The image is **built locally**; there is no registry. `docker restart` does
**not** pick up new code — a container is pinned to the image id it was created
from.

```bash
cd /mnt/user/appdata/cue_pipeline_src && git fetch -q origin && git reset -q --hard origin/main
rm -rf /tmp/cuebuild && mkdir -p /tmp/cuebuild
cp *.py /tmp/cuebuild/ && cp -r tools /tmp/cuebuild/
printf 'FROM cue_pipeline:latest\nRUN find /app -maxdepth 1 -name "*.py" -delete && rm -rf /app/tools\nCOPY *.py /app/\nCOPY tools/ /app/tools/\n' > /tmp/cuebuild/Dockerfile.inc
cd /tmp/cuebuild && DOCKER_BUILDKIT=1 docker build -f Dockerfile.inc -t cue_pipeline:latest .
docker rm -f cue_pipeline && bash /tmp/gen2.cmd
```

- A **full** `docker build` stalls (it re-downloads ffmpeg's ~200-package tree).
  Always build incrementally from `cue_pipeline:latest`.
- **Never use Unraid's Docker UI → Edit → Apply.** Apply tries to *pull* the
  local tag and deletes it. Recover by retagging the dangling image.
- The WebUI takes 30–60 s to bind. Poll until 200 before calling it broken.
- After every recreate: mounts non-empty, `--user 99:100`, the dockerman label,
  WebUI 200, zero tracebacks.
- Editing the inline JS in `webui.py`? `py_compile` proves nothing about it —
  extract the `<script>` blocks and `node --check` them.

---

## State files

All under `/config`, all safe to delete (they rebuild).

| File | Holds |
|---|---|
| `cue_seen.json` | Per-`.cue` verdict + attempts, so a restart never re-splits. |
| `sweep_seen.json` | Cueless folders already handled. |
| `convert_queue.json` | Pending conversions, so a deploy doesn't lose them. |
| `held_items.json` | The Needs-attention list. |
| `assembly.json` | Album-assembly plans. |
| `interactive_search.json` | Per-album missing clock, cooldowns, blocklisted guids. |
| `library_audit.csv` | Last audit report. |
| `rejected_releases.json` | Releases that were rejected, and those that are another record than an album (`wrong_for`). |
| `lossless_wanted.json` | Not rebuilt: songs whose lossless file a lossy one had replaced, by album; `lossless_search_per_day` of them are searched for a day. |
| `external_album_audit.json` | Albums MusicBrainz has that Lidarr doesn't. |
| `ledger.csv` | Every outcome, appended. |
| `manualimport_cache.json` | Lidarr's answer per download folder, keyed on a folder fingerprint. A probe costs Lidarr 10-20s. |
| `acoustid_cache.json` | Fingerprint identifications. Only real answers are stored, never a failed lookup. |
| `embedded_cue_cache.json` | Whether each audio file carries an embedded cuesheet. The sweep asks this about thousands of files every 60s. |
| `pipeline.log` | Rotating log (5 MB × 4). |

---

## HTTP API

```
GET  /api/held            /api/assembly        /api/progress
GET  /api/settings        /api/log             /api/tree
GET  /api/library/ls      /api/library/tracks  /api/audio/info
GET  /api/convert/options /api/convert/folders
POST /api/held/keep|move|discard
POST /api/assembly/add|find|comp|remove
POST /api/convert/start|pause|resume|cancel|cleardone|mkdir
POST /api/settings        /api/log/clear
POST /api/restart         /api/shutdown
GET  /healthz             /api/token
```

Every POST must send the header `X-CUE-Token` with the value from
`GET /api/token` (the page does this itself; the token changes on every
restart), and a POST whose `Origin`/`Referer` names another site is refused
with 403. The WebUI has no login, so without this any web page open in a LAN
browser could post to it.

---

## Troubleshooting

**An album reads 0/N but the files are right there.** The audit's
under-registered check imports them by explicit track id. If it hasn't yet, its
pass runs every `library_audit_interval_seconds`.

**A song plays another song.** When its file is more than 5 s off the song and
named otherwise, and one unfiled file of the album's folder has the song's title
and length, the audit links that one (`library_audit_relink_albums` albums per
pass, 0 = off; the passes go on until nothing is left, though nothing changes on
disk). Where names do not settle it, AcoustID does: the wrong file bears the
song's name (Lidarr renames it so after a wrong link), the right one only nearly,
several fit, or the songs of an album play one another. Then the right file must
be known as the song's own recording. A file AcoustID knows as another song is never
taken for it, whatever its name. One that another song has goes to its song
only when that other song gets a file in the same import: its own, or when that is
not in the folder one that is left over (it plays another song before and after).
Albums without a spare file are looked into too, 300 a pass. Without AcoustID such
songs stay as they are. No song's file is moved or deleted; Lidarr rewrites the linked
file's tags, as it does for every file it links, and drops its own `.xml` beside a file it
takes from another song until its next scan. AcoustID down: such an album is asked again
after a week. Songs that play a file in an old
`_superseded_by_lossless` folder get their lossless one the same way.

**A cue splits over and over.** It shouldn't — `cue_seen.json` records each
verdict. If it does, check whether the `.cue` file's size/mtime is changing.

**Settings save but nothing changes.** The three-edit trap above.

**Lidarr shows fewer tracks than the folder holds.** Under-registration. It also
makes the interactive search treat those tracks as missing and re-download them.

**A torrent downloads albums you already own.** Check the deselect's log lines:
`HAVE ... -> deselect` versus `KEEP ... (not in library)`. A `KEEP` for
something you own means the artist couldn't be resolved from the folder name.

**Conversions are slow while the pipeline works.** By design — the converter
yields.

---

## Performance

Measured on the live box, because the obvious guesses were wrong twice.

| operation | cost |
|---|---|
| `/api/v1/manualimport` for one folder | 10-20 s -- Lidarr parses every file before answering |
| `RefreshArtist` | 2.5 s, and everything else queues behind it |
| `mutagen.File(p)` sniffing a FLAC | 631 ms, versus 264 ms when the parser is named |
| `fpcalc` fingerprint | ~0.37 s per file |
| FLAC encode at level 8 vs 5 | 2.1 s vs 1.2 s per track, for 1.35% more size |
| `list_albums_for_artist` | 0.02 s -- already cached per artist |
| the whole on-disk library walk | under a minute |
| the sweep's embedded-cuesheet check | 3,515 files x ~42 ms = 149 s per pass, on a 60 s timer -- now cached to ~1 s |

So: the probe is cached per folder (invalidated by a fingerprint of file count,
total size and newest mtime), a RefreshArtist is skipped only while the previous
one for that artist is still running, AcoustID results persist, and every
mutagen open names its parser via `audio_open`. The library audit was NOT the
bottleneck -- its Lidarr lookups were already batched.

Profile before optimising: `py-spy dump --pid <pid>` from a throwaway container
with `--pid=host --cap-add SYS_PTRACE` is what showed four of five worker
threads sitting in mutagen's format scorer.

---

## Layout

```
main.py             entry point, threads, config assembly
orchestrator.py     the passes, import strategies, audit, matching
lidarr.py           Lidarr API client + name normalisation
qbt_deselect.py     discography trimming
dedup_downloads.py  library-completeness checks
converter.py        library tree + transcoder
assembly.py         album assembly planner
splitter.py         cue splitting
cue_parser.py       cue parsing (+ optional LLM repair)
llm_gate.py         GPU gate + LLM client factory (ask only when the GPU is idle)
ollama_client.py    the LLM questions; UNAVAILABLE is never a "no"
titlematch.py       one fold and one set of word rules for every script
claims.py           in-process claims: one worker per folder
tests/              unit tests (run in the image, see Deploying a code change)
song_harvest.py     per-track harvesting
musicbrainz.py      MusicBrainz client (aliases, release groups)
audio_open.py       mutagen opener that names the parser instead of sniffing
prowlarr.py         indexer search
webui.py            the web UI and HTTP API
```
