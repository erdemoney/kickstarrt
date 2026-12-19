---
title: Uptime Kuma
parent: Services
nav_order: 14
---

# Uptime Kuma

Uptime Kuma runs in the separate `monitoring` stack. Its dashboard is routed through Traefik on
the tailnet-only `https-tailnet` entrypoint at `https://status.<your-domain>` by default; change
`SUB_DOMAIN_UPTIME_KUMA` in `stacks/monitoring/.env` to use another hostname. Leave it blank to use
the default. The UI is not published on a host port.

## Set up Docker health monitoring

After `just init` and `just up`, open the dashboard and complete its first-run setup. Configure a
notification provider in **Settings → Notifications** and send a test notification before relying
on alerts.

Add a Docker host using the **HTTP** connection type and the URL
`http://docker-socket-proxy:2375`. Then add a **Docker Container** monitor for each container you
want to watch. Use the stable container names from the Compose files (for example, `jellyfin`,
`traefik`, and `infinidysk`). Set a few retries or a short retry interval to avoid notifying on
brief restarts during maintenance.

Docker monitors report container state and health when the image provides a Docker healthcheck.
Uptime Kuma's Docker monitor is not a replacement for the existing `just maintenance-run`
post-update health check; use both.

## Docker API access

Uptime Kuma reaches Docker through `docker-socket-proxy` on a dedicated, internal-only network.
The proxy allows container inspection but denies Docker API write methods (`POST=0`); its port is
not published on the host. The Beszel agent uses a separate restricted proxy over a private Unix
socket. The Docker socket remains a sensitive host interface: container inspection responses can
include environment variables and other configuration. Keep Uptime Kuma tailnet-only and use a
unique dashboard password. Do not attach unrelated services to `monitoring-docker`.

The local monitor cannot alert if the entire host or Uptime Kuma is unavailable. An external
heartbeat or uptime service is needed for that separate failure mode.

## Data and operations

Uptime Kuma state is stored in `data/uptime-kuma` and is included in the repository's encrypted
Restic backup. The stack is included in `just up`, `just update-all`, `just health`, and
`just validate` through `stacks/manifest.txt`.

Official documentation: <https://uptime.kuma.pet/docs/>
