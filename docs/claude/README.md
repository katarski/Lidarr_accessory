# Claude's cue_pipeline notes

Dan, 2026-11-21: "Can you make sure the que work goes in its own repository". From now on every piece of Claude's
cue_pipeline work goes into this repository only (code, tools, notes, logs); the lab repo keeps none of it.

- `progress.md`: Claude's work log on the pipeline, 2026-10-31 to 2026-11-04 (newest first), moved from the lab
  repo's `windows/progress.md`.
- `agents/`: the helper agents' own notes for three changes (hand-added torrents, the SACD chain, the multi-release
  repair).
- `lidarr-metadata-before-20261031.json`: Lidarr's metadata settings before the images were turned off (2026-10-31
  23:34; undo: those four fields back to true).
- `../../tools/cue-picture-count.py`: a read-only count of torrents with pictures still to download; runs inside the
  `cue_pipeline` container (usage in its header).

The pipeline's own state and rules stay in the top-level `HANDOFF.md` (THE RULE: only the pipeline fixes things).
