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
  streming tool and the ohter containers are supporting it. this has nothing to do wiht hackintosh." State 2026-12-19 10:49: answered and
  built (agent plexamp-taste done, notes `docs/claude/agents/plexamp-taste.md`); reported in chat. Open only: the cmdarr
  Daylist (needs Dan's cmdarr sign-in; the API takes a session or an API key whose hash only is stored).
- **2026-12-19 10:55 (Dan): discovery with a request trigger in Plexamp.** On "Aurral or cmdarr's Last.fm discovery pick
  similar artists ... Suggestions show up only after the download": "can we anebale thsi, but I wish there was a
  triggeer adn reflection on plex/plexamp to trigger the download, otheriwse there will be who knows how many things
  that are downloaded without being requested". Goal: suggested artists not in the library are visible in
  Plexamp first; a download starts only when the listener asks for it there. State: agent plexamp-request (Opus 5.5
  medium) designs and builds it; nothing downloads on its own.

## Now
- Containers on Park (read 2026-12-19 10:43): plex (linuxserver), cmdarr (ghcr.io/devianteng/cmdarr:develop), music-assistant,
  lidarr, cue_pipeline. cue_pipeline rule: only the pipeline fixes things (top-level HANDOFF.md).
- The listener is Eric (managed Plex Home user, account id 557026927): 153 rated tracks (129 liked = stored 10,
  7 disliked = stored 2), 1,739 plays. Plexamp like = 5 stars; ratings above 2.5 stars bias Radio and smart shuffle,
  Library Radio drops low-rated tracks; ratings do NOT make sonically similar tracks likelier, Mixes and Guest DJ ignore
  them (Elan Feingold on forums.plex.tv, checked 2026-12-19). Sonic analysis is per track (Music 99.97 % analysed,
  Classical 0 of 5,081).
- Built 2026-12-19 10:47 as Eric: smart playlists 1069718 "❤️ Liked Songs" (track.userRating>>=4, newest rated
  first, 146) and 1069719 "❤️ Liked, not lately" (+ not played for a month, random, 54). Undo: as Eric
  `DELETE http://192.168.4.6:32400/playlists/1069718` (and 1069719).
- cmdarr (Park :8081, br2.2 192.168.4.205): "[Cmdarr] [Eric] Local Discovery" runs nightly 02:00 fine
  (top_artists_count 1). Failing every night: discovery_lastfm (no Last.fm key), new_releases (Lidarr key empty in
  cmdarr), artist_events (no event keys), library_audit (/music not mounted). Keys are Dan's to enter.
- Staged: cmdarr Daylist for Eric (New Command -> Daylist, account Eric; singleton, none exists); optional
  top_artists_count 1 -> 5; optional sonic analysis of Classical (heavy, only if Eric listens to it).
