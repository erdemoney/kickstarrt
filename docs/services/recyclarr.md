---
title: Recyclarr
parent: Services
nav_order: 9
---

# Recyclarr: quality profiles

Recyclarr synchronizes the tracked quality profiles into Radarr and Sonarr. The container runs the
Recyclarr server, which reads `data/recyclarr/configs/radarr.yml` and `sonarr.yml`, creates the
profiles on the first run, and syncs them daily on its built-in schedule. There is nothing to paste
into either Arr UI. `just init` generates the server API key in `stacks/media-server/.env`; the
schedule and console log format live in
`data/recyclarr/settings.yml`.

## Admin web UI

The WebUI is available without sign-in at `https://recyclarr.<DOMAIN>` through a tailnet-only
Traefik router. `RECYCLARR_AUTH_DISABLED=true` disables both UI sign-in and API-key enforcement;
the API key remains configured for CLI compatibility but does not authenticate requests. Traefik
terminates TLS before forwarding to the container's HTTP port. The service also shares the internal
Docker network, so containers attached to that network can reach its unauthenticated API directly.
Do not add a public router for this service.

## Why these profiles are custom

The stack is designed for a CPU-only VPS and remote Usenet streaming. **Direct Play** therefore
optimizes for files clients can play without video re-encoding:

- The quality ladder favors Remux, WEB, and Blu-ray releases at 2160p and 1080p. Radarr scores
  Remux, WEB, and HD/UHD Blu-ray release-group tiers; Sonarr scores the tiers configured for its
  regular and anime profiles.
- Quality definitions keep TRaSH's minimum sizes but cap files at **450 MB/min** (about
  **60 Mbps average**), with the preferred size just below that ceiling. This intentional,
  per-quality file-size limit is shared by all profiles in each Arr instance to accommodate slower
  streaming connections; it does not cap instantaneous bitrate or re-encode media.
- Radarr keeps 4K HEVC eligible while rejecting 720p/1080p x265; UHD releases commonly use HEVC.
  Sonarr keeps HEVC eligible.
- Audio is not penalized because audio transcoding is comparatively inexpensive.
- Radarr and Sonarr use TRaSH naming formats with quality/release metadata in filenames and
  Jellyfin-compatible TMDb/TVDb IDs in movie/series folders.
- Availability is not asserted at the indexer; InfiniDysk verifies the release against your
  Usenet provider at grab time, and repairs it in the background afterwards
  ([InfiniDysk](infinidysk)).
- Disk images, Dolby Vision without an HDR10 fallback, generated dynamic HDR, 3D, upscaled releases,
  extras, sing-along versions, AV1, VP9, VC-1, MPEG-2, HD x265, and bad-title releases receive
  `-10000` and are never grabbed. The Obfuscated custom format scores `0`: its markers can appear on
  readable Usenet releases that are still playable, as confirmed by testing. Generic TRaSH LQ groups
  remain hard-rejected for regular TV, but score `-10` for anime so other release preferences can
  still make them eligible.
- Both Recyclarr configs set **Do Not Prefer** for Propers and Repacks; the Repack/Proper custom
  formats (+5/+6/+7) supply those preferences. `just wire` sets Radarr's language to **Original**
  per [TRaSH's Radarr guide](https://trash-guides.info/Radarr/radarr-setup-quality-profiles/), since
  Recyclarr does not manage language on this manual profile.

The regular-TV minimum format score is `0`; the anime minimum is `-10` to allow generic LQ-group
releases at a lower rank. `-10000` scores remain hard exclusions.

All three profiles allow score-based upgrades up to a custom-format score of `10000`, even after
the quality cutoff is met. A candidate must improve the current score by at least `10` points to
trigger a score-based upgrade. This filters small version/repack score changes while allowing
meaningful release-group and audio-preference improvements. Quality ordering still takes priority,
and Arr only acts on releases it encounters during a search.

### Completion first, then 4K

The quality ladders are completion-first: they run down to **SDTV** (Sonarr) / **DVD-R** (Radarr),
so a monitored missing episode or movie is *always* grabbable instead of staying empty while waiting
for a 4K release. Both Sonarr profiles also enable **Unknown** below SDTV as their final catch-all
quality for releases Sonarr cannot classify. In both Sonarr profiles, DVD ranks below WEB 480p and
above SDTV. This makes it a low-tier fallback for older DVD-only content and preferable to generic
SDTV releases. Once a low-tier landing fills the gap, subsequent searches upgrade it toward the
profile ceiling for free over Usenet. The `until_quality` ceilings are untouched, so 4K is still
chased - just never allowed to leave a gap behind.

Sonarr's season packs carry a large preference bonus (`+5000`) so a grabbable pack always beats
scattered individual-episode grabs. Note this cannot override Sonarr's built-in all-or-nothing pack
rule - a pack is only grabbed when it upgrades *every* episode or the whole season is missing -
so partially-filled mixed-quality seasons still fill episode-by-episode.

## Anime profile

Sonarr also receives **Direct Play (Anime)**. It uses the TRaSH anime recipe but is adapted to the
same playback policy:

- Blu-ray remux and Blu-ray 1080p are one quality tier and form the ceiling.
- Anime WEB releases that identify as HDTV are folded into the WEB tiers.
- DVD is enabled below WEB 480p and above SDTV as a fallback for older DVD-only anime.
- SeaDex anime BD/Web release-group tiers determine preference.
- Explicit `Dual Audio` title tags add `+50`; Sonarr-detected English and Japanese release
  languages each add `+50`, so a release parsed as both receives `+100` from the language rules.
  These language signals come from release metadata; they do not verify the media's actual audio
  tracks. With the `10`-point minimum upgrade step, these preferences can trigger score-based
  upgrades when a qualifying release is found.
- **Unknown** is the final fallback for releases Sonarr cannot classify; subsequent searches can
  still upgrade them toward the profile ceiling.
- Raw, anime-specific LQ-group, dubs-only, and French-only releases are rejected for this household.
  Generic LQ-group matches receive the small penalty above, not a hard rejection.

Set the Sonarr series type to **Anime** and choose this profile for anime. Regular series should
use **Direct Play**.

## Tuning and synchronization

Edit the YAML under `data/recyclarr/configs/` when changing scores, quality tiers, or exclusions.
Local custom formats live under `data/recyclarr/custom-formats/` and are registered in
`data/recyclarr/settings.yml`. The comments in the config files explain the corresponding TRaSH IDs
and local rules. Recyclarr syncs the naming settings but does not bulk-rename files already in the
library; use the Arr rename-files action if you want existing files to adopt the new format. The
shipped `settings.yml` schedules a sync once a day (`server.schedule.cron: "@daily"`, using
`TIMEZONE`) and keeps `docker logs` readable (`server.logging.format: text`).
Config file edits reload automatically; changes to `settings.yml` need a container restart. Force a
sync after editing:

```bash
docker compose -f stacks/media-server/compose.yaml exec recyclarr recyclarr sync
```

If a profile is missing or an Arr API key was regenerated, run `just wire`, then inspect:

```bash
docker logs recyclarr
```

Recyclarr 9 validates every configuration file at startup and stops when any is invalid, which shows
up as a restart loop. A missing `secrets.yml` before the first `just wire` run is expected;
`docker logs recyclarr` names the failing file and line.

## Further reading

- [Official Recyclarr documentation](https://recyclarr.dev/wiki/)
