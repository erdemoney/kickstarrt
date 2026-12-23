---
title: Overview
nav_order: 1
---

# kickstArrt

The default deployment runs the media stack on a VPS with direct Traefik ingress. An optional
local-server deployment keeps the apps at home and uses Pangolin on a VPS for public access. Both
use this repo as the source of truth for Compose files, configs that live in code, and setup/ops
documentation.

The standard VPS-only path uses direct Traefik `:443` ingress (Cloudflare is DNS-only) and is
designed for CPU-only VPS hosts.

**Standard VPS-only deployment**

```text
           Internet                                                     Tailnet
               |                                                           |
         Cloudflare DNS                                                Tailscale
               |                                                           |
      VPS public endpoint                                        VPS tailnet endpoint
               |                                                           |
               +-----------------------------+-----------------------------+
                                             |
                                             v
                                          Traefik <----> CrowdSec
                                             |
                                             v
                                 Docker "internal" network
                               +-----------------------------+
                               | jellyfin                    |
                               | seerr      maintainerr      |
                               | radarr     sonarr           |
                               | prowlarr   bazarr           |
                               | recyclarr  infinidysk       |
                               +-----------------------------+
```

Media flow: Prowlarr finds Usenet releases → Sonarr/Radarr send them to InfiniDysk → it fetches
them from your Usenet provider and imports symlinks into the library → Jellyfin reads through
InfiniDysk's FUSE mount; Seerr handles user requests and Maintainerr can apply operator-defined
cleanup rules.

## VPS-only access model

In the standard VPS-only deployment, when public access is enabled, the box answers the public
internet from **exactly one serving port — `443` (Traefik)**, plus `80` as a pure `http → https`
redirect, and both are opened deliberately as the
[last setup step](quickstart#12-go-public-last). **The DNS resolver and all admin panels are
tailnet-only**; SSH follows the firewall policy you chose, reached by name via [Tailscale](tailscale).
The whole setup runs inside that private window — the reasoning behind these choices is collected
in the [FAQ](faq).

In the local-server deployment, Pangolin is the public edge on the VPS and Newt makes an outbound
tunnel to Jellyfin and Seerr at home. Local Traefik serves private access over Tailscale by default,
with optional direct access for LAN devices; see the [Local-server Quickstart](local-server-quickstart).

**HTTPS comes out of the box.** Traefik's ACME provider issues a **Let's Encrypt wildcard
certificate for `*.DOMAIN`** via the Cloudflare DNS-01 challenge (`CLOUDFLARE_DNS_TOKEN`),
renewed automatically. Every service's UI is available on the tailnet immediately; supported
user-facing services can be opted into public routing with `just public enable <service>`, then add
its [A record](cloudflare) and open the firewall separately. Admin panels, including Maintainerr,
remain tailnet-only. No per-app TLS configuration is involved.

## VPS sizing

A streaming-only setup like this doesn't need much. **2 vCPU / 4 GB RAM** handles a small
house; **4 vCPU / 8 GB** is comfortable if Jellyfin has to transcode to clients. The library stores
small symlink pointers rather than media, so disk is mostly the OS + config — 10–20 GB is plenty
(container images plus a bit of headroom).

VPS hosts are CPU-only, so Jellyfin transcodes in software there. On a local host with an Intel or
AMD GPU, `just init` can configure optional `/dev/dri` access for Jellyfin. Keep the VPS library
direct-play friendly (same codec/container as your clients) and you'll rarely transcode there
([FAQ](faq#why-does-jellyfin-transcode-in-software-no-gpu)).

## Operating system

**Debian** (stable) is the safe default — minimal, long support cycles, and every Docker
guide assumes it. Most providers offer a Debian 12 image out of the box; Oracle Cloud
doesn't, so use **Ubuntu 26.04 Minimal** there instead. The full Oracle walkthrough is in
[VPS Setup](vps-setup/oracle-cloud).

## Repository layout

```text
stacks/                  compose files (one folder per stack) + .env per stack
  traefik/               edge router on :443, CrowdSec container, CoreDNS, plugin + ACME
  media-server/          jellyfin, seerr, maintainerr, radarr, sonarr, prowlarr,
                         recyclarr, bazarr, infinidysk
data/                    runtime config that lives in code
  traefik/               traefik.yml, dynamic.yml
  crowdsec/              acquis.yaml
  coredns/               Corefile
  recyclarr/             shipped Direct Play (+ Sonarr Direct Play (Anime)) quality profiles + bootstrap (synced by recyclarr)
.github/                 CI checks (workflow) + Renovate pipeline (workflow + global config)
docs/                    this wiki (GitHub Pages)
justfile                 ops recipes (just up, just update-all, ...)
```

## Page map

Read the pages in order for a first deploy; after that they're reference.

| Page | What it covers |
| --- | --- |
| [VPS-only Quickstart](quickstart) | Ordered walkthrough for direct Traefik ingress on a VPS. |
| [Local-server Quickstart](local-server-quickstart) | Pangolin on a VPS, with the media stack and optional Newt connector at home. |
| [VPS Setup](vps-setup) | General provider checklist, [Oracle Cloud](vps-setup/oracle-cloud), and [other providers](vps-setup/other-providers). |
| [Tailscale](tailscale) | Private administration, tailnet access, and split DNS. |
| [Cloudflare](cloudflare) | Domain setup, DNS-only service records, and certificate API token. |
| [Service wiring](services/wiring) | `just wire`, internal app URLs and API keys, and cross-service integrations. |
| [Services](services) | Stack-specific notes and official references for each service. |
| [Providers](providers) | Recommended Usenet provider and indexer options. |
| [User guide](user-guide) | Jellyfin and Seerr instructions for end users. |
| [Adding services](services/extending) | How to extend the stack safely with more containers. |
| [Security](security) | Layered security model: Tailscale, firewall, Traefik, and CrowdSec. |
| [Maintenance](maintenance) | Day-to-day operations, [backups](maintenance/backups), [back-catalog hunting](maintenance/hunt), and [Updates & CI](maintenance/updates). |
| [FAQ](faq) | Design decisions and common questions. |

App config lives under the repo's own `data/` dir — `just init` writes the stack `.env`s and
`just prepare` creates each app's config subdirectory there. Jellyfin's temporary transcode files use
the container's disk-backed writable layer and are removed when the container is replaced. Media
streams from your Usenet provider, so `data/media` contains library symlinks and subtitles, not full
media.

## External references

- InfiniDysk docs: <https://www.infinidysk.com/getting-started/>
- Servarr wiki (Prowlarr quick start): <https://wiki.servarr.com/prowlarr/quick-start-guide>
- CrowdSec documentation: <https://docs.crowdsec.net>
- CoreDNS documentation: <https://coredns.io/manual/toc/>
- Tailscale documentation: <https://tailscale.com/kb/>
