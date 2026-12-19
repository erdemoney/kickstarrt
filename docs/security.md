---
title: Security
nav_order: 12
---

# Security overview

This deployment keeps routine administration private and makes public access an explicit choice.
Security comes from several layers working together: network access controls, HTTPS routing,
CrowdSec at the edge, and authentication in each application.

## Private administration, selective public access

Tailscale is the private route for SSH, DNS, the Traefik dashboard, and management panels. These
services are bound to the tailnet address and have no public routers. Some panels do not provide
application authentication, so tailnet access is their access gate; where app logins exist, keep
them enabled as an additional layer.

Only Jellyfin and Seerr can be published, when needed; their public routers are disabled by default.
Admin panels such as Radarr, Sonarr, Prowlarr, Bazarr, and InfiniDysk are always tailnet-only.
Enabling an eligible router, adding its DNS record, and opening the firewall are separate, deliberate
steps. Cloudflare provides DNS and certificate validation; public traffic goes directly to the VPS.

## What protects incoming traffic

- A provider firewall or UFW limits which network traffic can reach the host. In UFW mode,
  Docker's forwarded traffic is filtered as well.
- Traefik listens separately on the public and tailnet addresses and routes only configured
  services. It provides HTTPS using an automatically renewed wildcard certificate.
- CrowdSec analyzes Traefik access logs and blocks IPs identified as hostile. It is fail-open if
  unavailable, so it adds protection at the edge but does not replace the firewall or application
  authentication.

## Secrets and checks

Keep credentials in private, ignored configuration files and out of Git. Back up the repository
and application state with encrypted Restic backups, and use the read-only `just health` check
after setup or significant host and stack changes. It checks key network and container components,
the InfiniDysk FUSE mount, and (when configured) Restic snapshot freshness.

For operational details, see [Tailscale](tailscale), [Traefik](services/traefik),
[CrowdSec](services/crowdsec), [Maintenance](maintenance), and [Backups](maintenance/backups).
Uptime Kuma and the Beszel agent access Docker through restricted socket proxies; the Beszel proxy
uses a project-scoped Unix socket and has no network. See
[Uptime Kuma](services/uptime-kuma) and [Beszel](services/beszel) for the remaining Docker API
data-exposure considerations.
