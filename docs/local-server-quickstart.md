---
title: Local-server Quickstart
nav_order: 3
---

# Local-server Quickstart

This deployment keeps the media stack on a local server and uses Pangolin on a public VPS for
internet access. Administrators use Tailscale by default; an optional LAN-only route is covered at
the end of this guide:

```text
Users → Pangolin VPS → outbound Newt tunnel → Jellyfin / Seerr at home
Admins → Tailscale → local Traefik → private app panels
```

Users open normal public URLs; they do not need to join your tailnet. The home router needs no
inbound port forwards. This is an alternative to the [VPS-only deployment](quickstart), not a
second public ingress on the same VPS: Pangolin's Traefik needs the VPS's ports `80` and `443`.

## Before you start

Before you start, have:

- **A local server** — always-on Debian or Ubuntu with enough storage and CPU/GPU for your media
  workload.
- **A public VPS** — Pangolin runs here; it needs a public IP and configurable firewall.
- **A domain you control** — hosted on Cloudflare. Public media records must be DNS-only; do not
  proxy video traffic through Cloudflare.
- **A Cloudflare account** — with a DNS API token for the local Traefik wildcard certificate.
  Cloudflare R2 is an optional backup destination.
- **A Tailscale account** — for private administration. Only administrators need Tailscale; viewers
  do not.
- **A GitHub account** and private fork of this repository, as described in the
  [VPS-only Quickstart](quickstart#4-fork-and-clone-the-repository).
- **A workstation** with a browser on the tailnet for private app administration.

Use `pangolin.<DOMAIN>` for the Pangolin dashboard hostname. CoreDNS forwards that exact name to
public DNS, so tailnet clients resolve it to the VPS's public IP while other names under `DOMAIN`
continue to resolve to the local server.

## 1. Install Pangolin on the VPS

First point the Pangolin dashboard hostname to the VPS public IP with a DNS-only A record. Permit
these inbound ports at the VPS firewall:

| Port | Purpose |
| --- | --- |
| TCP 80, 443 | Pangolin web ingress and HTTPS certificates |
| UDP 51820 | Newt site tunnel |
| UDP 21820 | Only needed if you later use Pangolin client relay |

If this VPS currently runs this project's public Traefik stack, stop that stack before installing
Pangolin. They cannot both own the same public ports. The VPS-only deployment remains available as
an alternative; do not run both public edges on this VPS at once.

Install this project's small wrapper on the Pangolin VPS. It installs the wrapper as
`/usr/local/bin/pangolin-helper`, so the command is available on `PATH`:

```bash
sudo curl -fsSL \
  https://raw.githubusercontent.com/erdemoney/kickstarrt/main/scripts/pangolin_helper.py \
  -o /usr/local/bin/pangolin-helper
sudo chmod 0755 /usr/local/bin/pangolin-helper
```

The helper requires Python 3.8 or newer and uses only the Python standard library.

Run the guided setup:

```bash
sudo pangolin-helper install
```

Enter the base domain and Let's Encrypt email when prompted, then review the settings summary. The
project defaults are Enterprise Edition, SQLite, Gerbil tunneling, no SMTP, IPv6 disabled, MaxMind
databases enabled, and CrowdSec enabled with bot detection disabled. Enterprise Edition is free for
personal use and businesses below Pangolin's published revenue threshold; use
`sudo pangolin-helper install --community` if Community Edition is appropriate instead. The Pangolin
installer still asks its CrowdSec setup questions. For this deployment, keep CrowdSec enabled:
public requests reach the VPS before they reach your local server, so the local Traefik/CrowdSec
stack cannot protect Pangolin's public ingress.

The wrapper accepts `--domain`, `--dashboard-domain`, and `--email` to supply values without the
initial prompts. `--upstream` delegates to Pangolin's normal installer without project defaults.
See `sudo pangolin-helper --help` and Pangolin's [Quick Install](https://docs.pangolin.net/self-host/quick-install)
for details.

Complete Pangolin's initial admin setup at the URL printed by the installer. If you need the
one-time setup token again, run `sudo docker compose logs pangolin` from Pangolin's install
directory. Keep its generated Compose files and configuration there (typically `/opt/pangolin`);
this repository only configures the local Newt connector.

### Update and back up Pangolin

The wrapper updates the Pangolin, Gerbil, Traefik, and Badger versions in the generated project.
Review the proposed stable versions first:

```bash
sudo pangolin-helper update --dry-run
sudo pangolin-helper update
```

An update stops the stack long enough to archive the whole install directory, then updates the pinned
versions, pulls the images, starts the services, and checks their status. The private archive is
stored in `/var/backups/pangolin` by default. After a successful, healthy update, the wrapper keeps
the five most recent managed update archives and prunes older ones. A failed update keeps its backup
and does not automatically downgrade Pangolin because startup migrations can make downgrades unsafe.
To follow Pangolin's recommendation to update incrementally, each run advances Pangolin by one stable
release; rerun the update command to continue if more releases are available.

Create a standalone backup with `sudo pangolin-helper backup`; these manual archives are not removed
automatically. To preview cleanup of old wrapper-created archives, run
`sudo pangolin-helper backup prune`; add `--yes` to remove the listed archives. The archives contain
Pangolin secrets and database files, so keep the backup directory private and include it in off-host
backups.

To restore a backup manually, stop Pangolin, move the current install aside, and extract the complete
archive into its parent directory. For the default `/opt/pangolin` install:

```bash
sudo docker compose -f /opt/pangolin/docker-compose.yml down
sudo mv /opt/pangolin /opt/pangolin.failed
sudo tar -xzf /var/backups/pangolin/<backup-archive>.tar.gz -C /opt
sudo docker compose -f /opt/pangolin/docker-compose.yml up -d
```

Replace `<backup-archive>` with the archive filename. Restore the whole install, including its
database, rather than pairing an older image with a database already migrated by a newer Pangolin.

Pangolin's CrowdSec integration is documented as a community guide. Enabling it also turns on
Traefik access logging for CrowdSec; see Pangolin's
[CrowdSec guide](https://docs.pangolin.net/self-host/community-guides/crowdsec) for setup and log
rotation details.

## 2. Prepare the local server

If the server does not already have the required tools, run the repository bootstrap script. It
installs Tailscale, Git, `just`, Docker Compose, and joins the server to your tailnet:

```bash
curl -fsSL https://raw.githubusercontent.com/erdemoney/kickstarrt/main/scripts/bootstrap.sh | sudo bash
```

Approve the Tailscale node when prompted. If Tailscale is already installed and connected, the
script leaves the existing membership in place. Log in again after Docker adds your user to its
group, then verify `docker run --rm hello-world`.

Clone your private fork over SSH onto the local server and enter the checkout:

```bash
mkdir -p ~/docker
git clone git@github.com:YOUR-USERNAME/kickstarrt.git ~/docker/kickstarrt
cd ~/docker/kickstarrt
```

Replace `YOUR-USERNAME` with your GitHub username.

Set the host timezone as described in the
[VPS-only Quickstart](quickstart#set-the-host-time-zone) so systemd timers follow your intended
wall-clock time. Containers use `TIMEZONE` passed as `TZ`, not a host timezone mount; `just init`
defaults it from the host. Then initialize the stack. Enter the Cloudflare DNS token when prompted;
local Traefik still uses it for HTTPS on the tailnet, while Pangolin terminates TLS for public
resources.

```bash
just init
```

At the end of `just init`, choose yes when asked whether to enable Pangolin's Newt adapter. Init
detects the local Tailscale address, configures the service domain, creates the private stack `.env`
files, and derives the Pangolin endpoint as `https://pangolin.<DOMAIN>`. It prompts for the site ID
and site secret; the secret is entered without echo. `PUBLIC_BIND` uses the same default-route
detection as the VPS deployment, so it typically selects the local server's LAN address. Newt does
not change this binding. The app routers still remain tailnet-only unless you explicitly enable
them; see the optional LAN access section below.

## 3. Point private administration at the local server

The local Traefik/CoreDNS stack provides private access to admin panels over Tailscale. Run:

```bash
just dns
```

In the Tailscale admin console, set the `DOMAIN` split-DNS nameserver to the local server's
`TAILNET_IP`, restricted to that domain. If you previously used the VPS-only deployment, replace
its nameserver for this suffix with the local server's address.

No extra CoreDNS settings are needed for Pangolin. Its dashboard hostname is `pangolin.<DOMAIN>` and
the tracked CoreDNS config forwards that exact name to public DNS. Ensure the dashboard's public A
record is DNS-only and points to the Pangolin VPS's public IP. Tailnet clients use that public route
for the dashboard; the remaining names under `DOMAIN` continue to resolve to the local server.

## 4. Connect the local server to Pangolin

In the Pangolin dashboard, create a site. When you enable Newt at the end of `just init`, enter the
site ID and secret. The endpoint is derived from `DOMAIN` as `https://pangolin.<DOMAIN>`. These
values are stored in the ignored `stacks/media-server/.env` file:

```dotenv
COMPOSE_PROFILES=pangolin
PANGOLIN_ENDPOINT=https://pangolin.<DOMAIN>
NEWT_ID=<site-id>
NEWT_SECRET=<site-secret>
```

Keep this file private; it is ignored by Git. The `pangolin` profile starts Newt on the existing
`internal` Docker network shared with the stack's services. Configure Pangolin resources only for
Jellyfin and Seerr; Newt can reach other services on that network, so keep admin apps private through
Pangolin configuration and their own authentication. Do not use host networking or configure
Pangolin resources for home-LAN subnets.

Start the stack:

```bash
just up
just logs-svc newt
```

Newt establishes outbound connections to Pangolin over TCP 443 and UDP 51820. No inbound port
forwarding is needed at home. See the [Pangolin connector notes](services/pangolin) for network and
authentication details. Run `just health` to check the local stack and private ingress.

## 5. Configure the apps

Use the [VPS-only Quickstart app setup](quickstart#9-set-up-the-apps) to configure InfiniDysk, the
Arr apps, Jellyfin, Seerr, indexers, and Maintainerr. They are initially available to administrators
over Tailscale only. Set up encrypted backups using the
[backup guide](maintenance/backups).

## 6. Publish Jellyfin and Seerr through Pangolin

Create two HTTP(S) resources in Pangolin and set their targets to:

| Resource | Target |
| --- | --- |
| Jellyfin | `http://jellyfin:8096` |
| Seerr | `http://seerr:5055` |

For **each public resource**, verify that SSL is enabled in Pangolin. With SSL enabled, Pangolin
serves the resource over HTTPS and redirects HTTP requests to HTTPS; if it is disabled, the resource
may be available over plain HTTP. This setting is separate from the internal target URLs above,
which remain HTTP over the Newt tunnel. It applies to resources published through Pangolin, not
services kept internal.

Add DNS-only A records for the public Jellyfin and Seerr hostnames, pointing them to the Pangolin
VPS (for example, `watch.<DOMAIN>` and `requests.<DOMAIN>`). For this Internet ingress path, leave
the local Traefik public routers disabled and do not forward ports from your home router. For
optional direct LAN access, see the next section.

Keep Jellyfin and Seerr authentication enabled. Pangolin's default SSO may not work with native
Jellyfin TV/mobile clients; test those clients and configure the Jellyfin resource's Pangolin auth
policy accordingly.

On tailnet devices, CoreDNS resolves names under `DOMAIN` directly to the local server. That is a
private bypass to local Traefik; public users resolve the DNS-only records to Pangolin and traverse
Newt. Test the public route from a device that is **not** on your tailnet, including actual playback.

## 7. Optional: LAN access without Tailscale

This gives devices on your trusted home LAN a direct route through local Traefik. Internet users
still reach Pangolin; this setup does not require a home-router port-forward. Leave any such
forwarding disabled.

If a LAN device uses the public `watch.<DOMAIN>` hostname without a local DNS override, it reaches
the Pangolin VPS. Jellyfin's video then crosses your home internet connection to the VPS and back to
the player, using home upload and download bandwidth. A typical home router cannot bypass that route:
the hostname points to the remote VPS, not to the router. The LAN DNS overrides below keep local
playback on your home network; public DNS and Internet users continue to use Pangolin.

1. Give the local server a stable, private LAN IPv4 address (for example, with a DHCP reservation).
2. Check that `PUBLIC_BIND` in `stacks/traefik/.env` is set to that LAN address, such as
   `192.168.1.20`. If it is different, update it; do not use `0.0.0.0` or a public address. Apply
   the port binding:

   ```bash
   just up
   ```

3. Enable the Jellyfin and Seerr routers on local Traefik:

   ```bash
   just public enable jellyfin seerr
   ```

   This enables the `https` and `https-tailnet` entrypoints for those apps. Despite the command's
   “public” name, the `https` listener is bound only to the LAN address you configured.
4. Configure your LAN DNS resolver (such as your router or Pi-hole) with local overrides mapping
   `watch.<DOMAIN>` and `requests.<DOMAIN>` to the server's LAN address. Keep the public Cloudflare
   records pointing to the Pangolin VPS. Tailscale devices continue to use CoreDNS and the server's
   `TAILNET_IP`.
5. If a host firewall is enabled, allow TCP `80` and `443` only from your trusted LAN subnet; Docker
   published ports may need Docker-aware firewall rules. See the
   [VPS-only Quickstart's UFW notes](quickstart#6-choose-the-firewall-model) and adapt the source
   range. Do not add home-router port forwards.

Test the LAN URLs from a device that is not connected to Tailscale. Keep Jellyfin and Seerr
authentication enabled; LAN reachability is not a substitute for application authentication.

For ongoing updates, keep `COMPOSE_PROFILES=pangolin` set on the local server so `just update-all`
includes Newt. Update Pangolin on the VPS separately with `sudo pangolin-helper update`.
