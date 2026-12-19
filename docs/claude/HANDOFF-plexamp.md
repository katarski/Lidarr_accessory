# Plexamp listening and recommendations (topic handoff)

Topic: Plexamp on Dan's phones with Plex as the streaming server and the supporting containers on Park (cmdarr,
music-assistant, lidarr, cue_pipeline). Not the hackintosh. Log: `docs/claude/progress.md` (newest first).
Agent notes: `docs/claude/agents/plexamp-taste.md`.

## Dan's open orders
- **2026-12-19 10:43 (Dan): start a separate Opus agent on these comments** (a listener's comments Dan passed on): "well,
  playlists for one. another thing, spotify has "liked songs" which make a more personal smorgasboard (ut i also think
  its algo then curates music better catered to you. so like, a song make cross-populate a vibe more than their artist,
  because like a whitney pop hit is going to be different than a whitney deep track power ballad, do u understant the
  theory there? i rate songs on plexamp hoping to contribute but i dunno if that helps any". Dan: "THis is related to
  plexamp usage on my phones in connection wiht plex, cmdarr, music assistnt, lidarr, cue_pipeline where plex is the
  streming tool and the ohter containers are supporting it. this has nothing to do wiht hackintosh." State: agent
  plexamp-taste launched (Opus 5.5 medium).

## Now
- Containers on Park (read 2026-12-19 10:43): plex (linuxserver), cmdarr (ghcr.io/devianteng/cmdarr:develop), music-assistant,
  lidarr, cue_pipeline. cue_pipeline rule: only the pipeline fixes things (top-level HANDOFF.md).
