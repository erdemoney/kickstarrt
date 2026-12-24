---
title: Maintenance
nav_order: 17
has_children: true
---

# Maintenance

Day-to-day operations for updating, checking, and operating the host. For encrypted snapshots and
restores, see [Backups](maintenance/backups); for GitHub automation and CI, see
[Updates & CI](maintenance/updates).

## Ops recipes (`justfile`)

| Command | What it does |
| --- | --- |
| `just init` | Create or reconcile `.env` files and fill interactive secrets. |
| `just deploy` | Run init, validate Compose, start every stack, pause for app first-run setup, then interactively run `just wire`. |
| `just up` / `just down` | Start or stop every stack. `just up --dry-run` previews changes. |
| `just update-all` / `just update <svc>` | Pull fresh images, recreate changed containers (removing orphans), then reclaim disk with `just clean`, or update one service. |
| `just clean` | Show Docker disk usage, then non-interactively prune unused images and build cache. Volumes are preserved. |
| `just maintenance-run` | Fast-forward Git and update all stacks. Run `just health` separately to inspect the host and services. |
| `just maintenance-schedule` | Install the overnight maintenance timer (default: 03:00 host-local time). |
| `just maintenance-status` / `just maintenance-unschedule` | Inspect or remove the maintenance timer. |
| `just health` | Read-only host, firewall, container, InfiniDysk FUSE-mount, and Restic-backup health panel (with disk/load/memory/IO-pressure checks). Pulls the pinned Restic image if backup checks are configured and the image is missing. |
| [Beszel](services/beszel) | Host and Docker container resource history, discovery, and alerts. |
| `just logs <stack>` / `just logs-svc <svc>` | Tail logs for a stack or service. |
| `just restart <stack>` | Restart a stack. |
| `just tailnet-startup-install` | Install or refresh a systemd unit that waits for the Tailscale interface before starting Traefik at boot. Re-run after updating this repo's startup unit. |
| `just validate` | Run `docker compose config -q` on every stack without writing `.env` files. |
| `just prepare` | Create media directories, app config directories, and `acme.json` (called by `just up`; supports `--dry-run`). |
| `just wire` | Reconcile app integrations and prepare the Beszel agent; use `--dry-run` to preview. |
| `just networks` | Create the shared `internal` network; supports `--dry-run`. |
| `just public enable <svc>` / `just public disable <svc>` | Change a user-facing service's public Traefik router, without changing DNS or firewall rules. |
| `just public status` | Show whether Jellyfin and Seerr are tailnet-only or also routed publicly. |

The deployable stack inventory lives in `stacks/manifest.txt`. Add a stack there only after its
Compose file and configuration are ready; lifecycle commands, health checks, and CI then include it.

Formatting and linting use **pre-commit** (`pre-commit install` once). The hooks check YAML/JSON,
formatting, large files, merge markers, case conflicts, private keys, and staged secrets; CI runs
the same checks plus a full-history secret scan.

## Scheduled maintenance

The optional systemd timer applies merged Renovate updates during a quiet window. Its default is
03:00 **host-local time**; the timer runs on the host and follows its time zone. The separate
restic backup timer defaults to 02:00 so the nightly backup and prune finish before the 03:00
maintenance window and the newest snapshot is the pre-update rollback point; see
[Backups](maintenance/backups). The host timezone determines the timers' local wall-clock times;
see the [VPS-only Quickstart](quickstart#set-the-host-time-zone).

```bash
just maintenance-schedule
just maintenance-status
```

Choose another systemd calendar expression when needed:

```bash
just maintenance-schedule "*-*-* 04:30:00"
```

Each run requires a clean Git worktree, uses `git pull --ff-only`, updates the stacks, then reclaims
disk from superseded images and build cache (`just clean`). Maintenance runs do not automatically
run health checks; run `just health` separately when you want to inspect the result. Because images
are pinned to version tags, each update leaves the previous version as an unused image; cleanup
reclaims it while keeping volumes and anything still referenced by a container. A lock prevents
unattended and manual runs from overlapping. Missed runs are not replayed after downtime. Inspect
output with:

```bash
journalctl -u kickstarrt-maintenance.service
```

Remove the timer with `just maintenance-unschedule`. If a run fails, inspect the journal and run
`just maintenance-run` after resolving the issue; automatic rollback is not attempted.

This updates the repository, container images, and unused-image/build-cache cleanup only. Keep the
host operating system, Docker Engine, Compose plugin, kernel, and other system packages current
separately through the host distribution's package manager. For hosts using UFW mode, `ufw-docker` is pinned to release tag
`251123` in the [UFW setup instructions](quickstart#ufw-mode) and is not managed by Renovate;
update it deliberately when [upstream](https://github.com/chaifeng/ufw-docker/releases) publishes
a newer release.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Renovate opened no PRs | See [Updates & CI](maintenance/updates#troubleshooting). |
| New indexer or app link fails | Check the URL and port against [Service wiring](services/wiring); revisit the API key. |
| InfiniDysk download client test fails | The Arr client and InfiniDysk must share `INFINIDYSK_API_KEY` from `stacks/media-server/.env`; see [InfiniDysk](services/infinidysk#troubleshooting). |
| Direct Play profile missing | Check `docker logs recyclarr`; if an Arr API key changed, run `just wire`. |
| CrowdSec bouncer is not blocking | Recreate CrowdSec and Traefik after a key change; inspect `cscli bouncers list`. |
| Traefik won't start after a repo change | First start downloads plugins; check outbound internet and run `just validate`. |
| One container has a problem | Try `just update <svc>` after a tag bump rather than taking down the stack. |

For DNS and edge setup, see [Cloudflare](cloudflare), [Tailscale](tailscale),
[CrowdSec](services/crowdsec), and [Traefik](services/traefik).
