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
/mnt/media/library/movies
/mnt/media/library/shows
```

Save each library, then scan. The shared bind is mounted at the same path in Jellyfin and the *arrs,
so no path mapping is needed.

The library entries are symlinks into InfiniDysk's FUSE mount at `/mnt/infinidysk/mount`. Compose
propagates the mount into Jellyfin; keep that mount path unchanged in the container. Jellyfin library
locations and indexed item paths use the canonical `/mnt/media` path shared with the Arrs.

## Hardware acceleration

`just init` selects a specific `/dev/dri/renderD*` node only when sysfs identifies it as Intel or
AMD. Other or unknown render devices default to `none`; you can explicitly choose `/dev/dri` if
you have verified that a render node and driver support Jellyfin's VA-API or Quick Sync path. The
selected render node, rather than the `/dev/dri` directory, is passed through to the container.
On CPU-only hosts Compose maps `/dev/null` to `/dev/null`; it does not expose a fake render device.
LinuxServer.io's image sets up access permissions for the mapped device, so no extra render-group
setting is needed.

On a GPU host, enable Intel Quick Sync or VA-API in Dashboard → **Playback** → **Transcoding** and
verify with a forced transcode. The GPU must first be available to the VM/host as `/dev/dri`; on
Proxmox, this can require PCI passthrough. If the stack is moved to a CPU-only host, disable hardware
acceleration in Jellyfin.

When `just init` selects an Intel render node, it also configures the LinuxServer Intel OpenCL Docker
Mod. This supplies the OpenCL runtime inside Jellyfin for OpenCL tone mapping, including Dolby Vision
Profile 5; it is not needed for Quick Sync or QSV VPP tone mapping. AMD and CPU-only configurations
leave the mod unset. After changing hosts or GPU selection with `just init`, run `just up` to recreate
Jellyfin with the updated device and mod settings. Jellyfin also receives the `DAC_OVERRIDE` capability
so the mod can install its OpenCL packages during container startup; other containers do not receive
this capability.
The host directory `data/jellyfin/modcache` is mounted at `/modcache` to persist downloaded mod layers
across container recreation. This lets LinuxServer apply the cached Intel OpenCL mod when the registry
is temporarily unavailable; the first successful download still requires registry access. This
rebuildable cache is excluded from Restic backups.
Compose sets `DOCKER_MODS_FORCE_REGISTRY=true` so the mod initializer fetches from Docker Hub directly,
avoiding the current LSCR OCI-index lookup failure.

## Transcoding path

Set Dashboard → **Playback** → **Transcoding path** to `/transcode` for both CPU and
hardware-accelerated transcoding. `/transcode` uses the Jellyfin container's writable layer, backed by
the host's Docker storage. These temporary files are removed when the container is replaced; they are
not stored in a host-mounted directory. HLS playback can retain generated segments during a session to
support seeking, so failed cleanup can consume host disk space.

## CPU-only playback

On a CPU-only host such as the VPS, disable video transcoding for every user: Dashboard → **Users** →
edit a user → **Access** → **Media playback**.

| Playback setting | Value |
| --- | --- |
| Allow video playback that requires transcoding | Off |
| Allow video playback that requires conversion without re-encoding (remux) | On |
| Allow audio playback that requires transcoding | On |

Repeat for each user; new users inherit the default, which allows video transcoding. With this policy,
video that needs re-encoding fails instead of consuming CPU, while remux and audio transcoding remain
available. The shipped **Direct Play** profiles in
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

The [Intro Skipper plugin](https://github.com/intro-skipper/intro-skipper) is not recommended here
because its FFmpeg/Chromaprint analysis would read media through FUSE, creating unnecessary Usenet
traffic and storing analysis data on Jellyfin's persistent config volume. TheIntroDB provides intro
markers without that local analysis overhead; this is a resource-use choice, not a known compatibility
limitation.

## Troubleshooting

If a library is empty or an import is missing, confirm the library path above, run **Scan All
Libraries**, then check that the files are visible in the container:

```bash
docker exec jellyfin ls -la /mnt/media/library/shows /mnt/media/library/movies
```

If a library item will not play, verify the symlink resolves and the FUSE mount is present from
inside Jellyfin:

```bash
docker exec jellyfin sh -c 'f=$(find /mnt/media/library -type l -print -quit); readlink "$f"; test -e "$f"'
docker exec jellyfin ls -la /mnt/infinidysk/mount
```

See [InfiniDysk troubleshooting](infinidysk#troubleshooting).

## Further reading

- [Jellyfin playback documentation](https://jellyfin.org/docs/general/clients/codec-support/)
