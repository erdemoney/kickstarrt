---
title: Jellyfin
parent: Services
nav_order: 1
---

# Jellyfin: playback setup

On a fresh install, `just wire` completes Jellyfin's first-run wizard and creates a `Kickstarrt` API
key. It also configures Sonarr and Radarr to trigger a library scan after imports. See
[Service wiring](wiring#automated-wiring).

## Libraries

In Dashboard → **Libraries** → **Add Media Library**, create a Movies library and a Shows library.
For each one, choose the matching folder:

```text
/mnt/usenet/library/movies
/mnt/usenet/library/shows
```

Save each library, then scan. The shared bind is mounted at the same path in Jellyfin and the *arrs,
so no path mapping is needed.

The library entries are symlinks into InfiniDysk's FUSE mount at `/mnt/infinidysk/mount`. Compose
propagates the mount into Jellyfin; keep that mount path unchanged in the container.

## Hardware acceleration

`just init` detects a DRM render node under `/dev/dri` and prompts for Jellyfin's GPU device mapping.
Choose `/dev/dri` to pass the device directory into the LinuxServer.io Jellyfin container, or `none`
for a CPU-only host. On CPU-only hosts Compose maps `/dev/null` to an unused placeholder path; it does
not expose a fake render device. LinuxServer.io's image sets up access permissions for the mapped
device, so no extra render-group setting is needed.

On a GPU host, enable Intel Quick Sync or VA-API in Dashboard → **Playback** → **Transcoding** and
verify with a forced transcode. The GPU must first be available to the VM/host as `/dev/dri`; on
Proxmox, this can require PCI passthrough. If the stack is moved to a CPU-only host, disable hardware
acceleration in Jellyfin.

## Transcoding path

Set Dashboard → **Playback** → **Transcoding path** to `/transcode` for both CPU and
hardware-accelerated transcoding. This path is a tmpfs limited to 4 GiB and owned by the configured
media UID/GID. The tmpfs uses host memory as files are written; it does not reserve the full 4 GiB up
front. If it fills, transcoding can fail, but it will not consume additional root-disk space. HLS
playback can retain generated segments during a session to support seeking.

When migrating from the former disk-backed path, Compose leaves its old host directory and files in
place. After Jellyfin has been recreated with the tmpfs, remove stale files from
`/var/cache/kickstarrt/jellyfin-transcode` to reclaim that disk space; do not remove files from the
directory while the old Jellyfin container is still using it.

## CPU-only playback

On a CPU-only host such as the VPS, disable video transcoding for every user: Dashboard → **Users** →
edit a user → **Access** → **Media playback**.

| Playback setting | Value |
| --- | --- |
| Allow video playback that requires transcoding | Off |
| Allow video playback that requires conversion without re-encoding (remux) | On |
| Allow audio playback that requires transcoding | On |

Repeat for each user; new users inherit the default, which allows video transcoding. With this policy,
video that needs re-encoding fails instead of consuming CPU and filling the transcode tmpfs, while
remux and audio transcoding remain available. The shipped **Direct Play** profiles in
[Recyclarr](recyclarr) favor formats compatible with this policy.

## Chapter images and Trickplay

Both features are disabled for the Movies and Shows libraries. Their FFmpeg jobs read from the
FUSE-backed media files, so bulk extraction can generate additional Usenet traffic and disk I/O.

Chapter-image extraction creates a still for each chapter and stores the images with Jellyfin's
metadata under `/config`; they are not transcode files. The server's chapter-image resolution is
currently `MatchSource`, which can produce full-resolution images. If enabling this feature, use a
smaller resolution such as 480p or 720p and keep **Extract chapter images during the library scan**
off so extraction does not extend normal library scans.

Trickplay extraction is also disabled. The current server settings use 10-second intervals and
320-pixel thumbnails, with keyframe-only extraction off. A bulk generation can read each source
video through FUSE and leave generated data on Jellyfin's persistent config volume. Only enable it
if the provider traffic, CPU/I/O load, and config-volume space are acceptable.

## Intro skipping

The [TheIntroDB Jellyfin plugin](https://github.com/TheIntroDB/jellyfin-plugin) is the configured
media-segment provider. Its coverage depends on entries in TheIntroDB's catalogue.

The standard Intro Skipper plugin is not installed. The earlier STRM-based setup exposed media as
HTTP inputs; the current symlinks expose FUSE-backed file paths instead. Intro Skipper compatibility
has not been validated here. Its FFmpeg/Chromaprint analysis can read media through FUSE, so test a
single season and monitor provider traffic before enabling broad analysis or scheduled scans.

## Troubleshooting

If a library is empty or an import is missing, confirm the library path above, run **Scan All
Libraries**, then check that the files are visible in the container:

```bash
docker exec jellyfin ls -la /mnt/usenet/library/shows /mnt/usenet/library/movies
```

If a library item will not play, verify the symlink resolves and the FUSE mount is present from
inside Jellyfin:

```bash
docker exec jellyfin sh -c 'f=$(find /mnt/usenet/library -type l -print -quit); readlink "$f"; test -e "$f"'
docker exec jellyfin ls -la /mnt/infinidysk/mount
```

See [InfiniDysk troubleshooting](infinidysk#troubleshooting).

## Further reading

- [Jellyfin playback documentation](https://jellyfin.org/docs/general/clients/codec-support/)
