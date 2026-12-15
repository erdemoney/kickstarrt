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
so no path mapping is needed. Do not add `/mnt/usenet/completed-downloads`; that is InfiniDysk's
staging area, not library content.

The library entries are symlinks into InfiniDysk's FUSE mount at `/mnt/infinidysk/mount`. Compose
propagates the mount into Jellyfin; keep that mount path unchanged in the container.

## CPU-only playback

The VPS has no GPU. Set Dashboard → **Playback** → **Transcoding path** to `/transcode`, a tmpfs
limited to 4 GiB and owned by the configured media UID/GID. The tmpfs uses host memory as files are
written; it does not reserve the full 4 GiB up front. If it fills, transcoding can fail, but it will
not consume additional root-disk space. HLS playback can retain generated segments during a session
to support seeking. Then disable video transcoding for every user: Dashboard → **Users** → edit a user
→ **Access** → **Media playback**.

| Playback setting | Value |
| --- | --- |
| Allow video playback that requires transcoding | Off |
| Allow video playback that requires conversion without re-encoding (remux) | On |
| Allow audio playback that requires transcoding | On |

Repeat for each user; new users inherit the default, which allows video transcoding. With this policy,
video that needs re-encoding fails instead of consuming CPU and filling the transcode tmpfs, while
remux and audio transcoding remain available. The shipped **Direct Play** profiles in
[Recyclarr](recyclarr) favor formats compatible with this policy.

When migrating from the former disk-backed path, Compose leaves its old host directory and files in
place. After Jellyfin has been recreated with the tmpfs, remove stale files from
`/var/cache/kickstarrt/jellyfin-transcode` to reclaim that disk space; do not remove files from the
directory while the old Jellyfin container is still using it.

## Intro skipping

The standard Intro Skipper plugin does not work with this setup. To enable intro skipping, use
[TheIntroDB's Jellyfin plugin](https://github.com/TheIntroDB/jellyfin-plugin) instead.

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
