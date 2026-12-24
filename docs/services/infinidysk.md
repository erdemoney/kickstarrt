---
title: InfiniDysk
parent: Services
nav_order: 3
---

# InfiniDysk (Usenet streaming gateway)

InfiniDysk is the download and streaming layer: Sonarr and Radarr hand it releases over a
SABnzbd-compatible API, and it fetches article payloads from the Usenet provider. Jellyfin reads
library symlinks through InfiniDysk's FUSE mount. The media itself does not land on the VPS
([Provider data usage](#provider-data-usage)).

The active config is `data/infinidysk`, mounted at `/config`. The host library is `data/media`,
mounted at `/mnt/media`. InfiniDysk mounts its FUSE filesystem at `/mnt/infinidysk/mount`; Jellyfin,
Sonarr, Radarr, and Bazarr receive that mount at the same container path. All media apps use
`/mnt/media` as the canonical library path.

Imports use the `symlinks` strategy. Compose gives InfiniDysk `/dev/fuse`, `SYS_ADMIN`, and
`apparmor:unconfined`; media readers receive the shared mount as a slave. The container runs with
the image's default user; `PUID` and `PGID` set ownership for entries exposed by the mount.
Compose also binds `/sys/devices/virtual/bdi` read-write so InfiniDysk can apply its FUSE read-ahead
setting. This is a narrowly scoped sysfs bind; it assumes rootful Docker. Rootless Docker may not be
able to write host-owned tuning files, even with this bind.

The 1.x admin login and settings were imported. The provider is configured in the InfiniDysk UI.

## Configuration

| Setting | Value | Why |
| --- | --- | --- |
| `TZ` | `TIMEZONE` from `just init` | maintenance schedule and file dates; defaults to UTC if unset |
| `sab.categories` | `["tv","movies"]` | matches Sonarr and Radarr |
| `sab.api_key` | private `.env` key | shared with the Arr download clients |
| `INFINIDYSK__IMPORTS__STRATEGY` | `symlinks` | environment-locked in Compose so all imports use FUSE-backed symlinks |
| `imports.library_dirs` | `/mnt/media/library` | library tree health checks walk |
| `network.public_url` | `http://infinidysk:3000` | reachable from Jellyfin and the Arrs |
| `health.import_check_percent` | `100` | retain complete article checks before imports |
| `health.check_percent` | `100` | retain the 1.x `complete` routine health-check depth |
| `performance.disk_cache_enabled` | off (default) | disk caching is not enabled; the in-memory cache remains enabled |
| `performance.fuse_max_readahead_kb` | selected by the Performance preset | larger read-ahead windows can improve sequential playback; the sysfs bind lets InfiniDysk apply the setting |
| `mount.dir` | `/mnt/infinidysk/mount` | shared FUSE mount path |
| `mount.fuse` | `true` | serve symlink targets through the built-in FUSE filesystem |

The read-ahead bind is an optional playback optimization, not a mount requirement. If InfiniDysk
cannot apply it, the FUSE mount still works with the kernel default; check the service logs for a
readahead warning. The setting is controlled by the Performance preset (or
`performance.fuse_max_readahead_kb`), not by the bind itself.

The article-existence check is the one setting worth understanding. With it on, InfiniDysk
statistics every article of a release before reporting success, so a truncated or partially
removed download **fails the grab** and the Arr can blocklist it and search for a replacement,
instead of importing a file that breaks later. The cost is provider traffic and a slower grab.
If that is too slow for your connection, set the check mode to `sampled` — first, last and evenly
spaced segments per file, which still catches most truncation.

The check does **not** try to repair what it finds. PAR2 reconstruction is a post-mount mechanism,
triggered by health checks and streaming failures, so a release with a handful of
missing articles is failed at grab time, the Arr blocklists it and searches for a replacement, and
the parity that could have fixed it is never used. In practice that costs less than it sounds,
because PAR2 repair is itself narrowly scoped: at most **8 missing slices** per recovery, a **16
GiB** source-volume ceiling checked before any content read, **256 MiB** of repair memory, a **4
GiB** patch store, and no more than three provider attempts per job. A 4K remux is typically
40–80 GB, so UHD remuxes sit outside that release-size cap and PAR2 cannot help them at all. The
strict check therefore rejects mostly genuinely dead postings. `sampled` would admit more releases,
but it also misses truncation in the middle of a file — importing media that only breaks once
someone plays it — so it trades false failures for false passes.

One caveat in the other direction: a full sweep is a long in-queue phase, and the stuck-item
watchdog fails an item after three cumulative stalls of five minutes without progress. If large
season packs start failing in the queue, adjust the watchdog threshold in the Settings UI before
blaming a release. Keep `queue.worker-count` at 1 — extra workers share the same connection pool and
add no provider capacity.

## Container paths

Compose mounts `data/media` at `/mnt/media` for Jellyfin, Sonarr, Radarr, Bazarr, and InfiniDysk.
Persisted library paths in each app must use this same container path. Library symlinks continue to
target `/mnt/infinidysk/mount`; changing a path does not copy or rewrite host files.

Before changing a container-visible library path, update saved paths through the app's supported
API or UI and verify its records. Jellyfin item paths are indexed; changing a library root requires
a controlled scan and a user-data preservation plan. Do not edit application databases with
text replacement.

`just prepare` creates and owns `data/media`, which Compose mounts as `/mnt/media`; Arr and Jellyfin
library paths should use this container path. It also prepares the dedicated host mount parent
`/mnt/infinidysk`, outside the project backup tree.

Two path invariants matter: Sonarr and Radarr must see InfiniDysk's `completed-symlinks` directory
at the same container path InfiniDysk reports, and every app following a library symlink must see
`/mnt/infinidysk/mount` at that same path. Compose keeps the library at `/mnt/media` and propagates
the FUSE mount to Jellyfin and the Arrs without host-published ports.

## Import strategy

Compose locks `imports.strategy` to `symlinks` with `INFINIDYSK__IMPORTS__STRATEGY`. This keeps new
imports in the same form as the converted library; do not override the strategy in InfiniDysk's
settings UI. Every library symlink resolves through the FUSE mount, so keep that mount available at
the same container path in Jellyfin, Sonarr, Radarr, and Bazarr.

## The \*arr side

The download clients themselves are in Sonarr/Radarr; they continue to use
`InfiniDysk (Usenet)` at `infinidysk:3000` with the SAB API key from the private `.env`. `just wire`
reads the Sonarr/Radarr API keys from their configs and reconciles the Arr registrations through
InfiniDysk's V2 admin API. The admin API key is separate from the SAB key and is generated by
`just init`.

Enable **automatic redownload of failed downloads** in each Arr's download-client settings: when
InfiniDysk rejects a release, that failure is the signal the Arr uses to search for a better one.

### Automatic queue management

V2's built-in queue management handles known failed-import cases. `just wire` enables it while
registering the two Arr instances. V1's per-message `QueueRules` are not a V2 setting; do not put
the old JSON back into Compose. Review and manage any held queue items from the InfiniDysk UI.

## Provider data usage

Full media is not stored, so the provider's transfer allowance is consumed mainly by **watching**,
not by adding anything to the library. InfiniDysk keeps recently read segments in memory; disk
caching is disabled.

| Stage | Provider traffic |
| --- | --- |
| Search | none — the indexer is queried, not Usenet |
| Grab | an article **STAT** sweep of the release plus a head-and-tail **BODY** read of the video: a few MB, and up to 32 MiB for a single read when a whole PAR2 slice must be verified. No copy of the release is made. |
| Playback | Jellyfin's range requests fetch articles on demand; the in-memory cache can serve recently read segments, but no disk cache is retained |

Ballpark for a two-hour watch: **5–15 GB** for 1080p WEB, **50–90 GB** for a 4K remux. Pick a
provider allowance to match, bearing in mind the shipped Direct Play profile deliberately prefers
UHD remuxes.

Shared streams (on by default) collapse the probe request and the playback request onto one fetch
and keep a stream briefly warm after the last reader disconnects. The in-memory cache can help with
recent repeats, but it does not persist across restarts; disk caching is disabled.

## Health and the database

The health worker checks the organized library and records missing or degraded articles. The
configuration retains complete health and import checks; inspect the Health and Arr pages
for files that need attention. Legacy repair candidates imported from 1.x remain listed until they
are verified or dismissed.

The active database and settings live in `data/infinidysk` and are included in Restic. The upgrade
leftovers scan identified and removed the imported V1 database files and blobs after playback
validation.

## Archives

Multi-volume RAR and 7z releases are mounted and streamed from inside the archive, including many
password-protected ones, without extracting the whole set to disk. RAR is parsed lazily, so only
the parts a stream actually touches are decoded, and PAR2 repair works on missing articles inside
RAR releases too.

The one unsupported layout is **RAR volumes stored inside a 7z archive**: those mount as archive
files instead of expanding to the inner video, so an NZB made up only of that layout fails the
`api.ensure-importable-video` media check with an explanation rather than importing nothing. A
mixed release with reachable media still succeeds. Choose a release with top-level media or a
top-level archive.

## Troubleshooting

- **Container starts but is unhealthy during the 1.x import** — the V2 health endpoint reports
  `import: pending` while migration runs. Check
  `docker compose -f stacks/media-server/compose.yaml logs --tail=100 infinidysk`; large imports
  can exceed the image's 10-minute startup grace period.
- **The Arr download client test fails** — check `INFINIDYSK_API_KEY` against the V2
  `sab.api_key`, and check `just wire` can reach the V2 admin API using
  `INFINIDYSK_ADMIN_API_KEY`.
- **A library symlink will not play** — verify the target resolves from Jellyfin and the FUSE mount
  is visible: `docker exec jellyfin ls -la /mnt/infinidysk/mount`. The target must resolve to a file
  there.
- **It plays, then dies partway with nothing obviously wrong** — check the container. Matroska
  (`.mkv`) and MPEG-TS (`.ts`) resync past small holes and fast-start or fragmented MP4 usually
  tolerates them, but **moov-at-end MP4 is fatal on any segment loss** and is not covered by the
  degraded-damage tolerance. Re-grab a Matroska source; no setting recovers it.
- **The Usenet provider cannot be resolved** — look for `Temporary failure in name resolution` in
  the InfiniDysk logs and test `docker exec infinidysk getent ahostsv4 <provider-host>`. The media
  stack sets explicit public DNS upstreams so container lookups do not depend on the host resolver's
  boot timing.
- **The Usenet provider resolves but is unreachable** — check the provider settings in the InfiniDysk
  UI and ensure the host can reach `news.example.net:563` outbound. Try it from the box:
  `openssl s_client -connect <host>:563`.

## Further reading

- [InfiniDysk V2 Docker install](https://www.infinidysk.com/v2/install/docker/)
- [V2 import strategies](https://www.infinidysk.com/v2/install/import-strategy/)
- [V2 environment variables](https://www.infinidysk.com/v2/reference/environment/)
- [V2 health checks and repair](https://www.infinidysk.com/v2/how-it-works/health/)
