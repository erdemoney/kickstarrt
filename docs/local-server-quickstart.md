---
title: Local-server Quickstart
nav_order: 3
---

# Local-server Quickstart

This deployment keeps the media stack on a local server and uses Pangolin on a public VPS for
internet access:

```text
Users → Pangolin VPS → outbound Newt tunnel → Jellyfin / Seerr at home
Admins → Tailscale → local Traefik → private app panels
```

Users open normal public URLs; they do not need to join your tailnet. The home router needs no
inbound port forwards. This is an alternative to the [VPS-only deployment](quickstart), not a
second public ingress on the same VPS: Pangolin's Traefik needs the VPS's ports `80` and `443`.

## Before you start

- An always-on Debian or Ubuntu local server with enough storage and CPU/GPU for your media workload.
- A public VPS for Pangolin, with a public IP and a configurable firewall.
- A Cloudflare-hosted domain and a DNS API token for the local Traefik wildcard certificate.
  Public media records must be DNS-only; do not proxy video traffic through Cloudflare.
- A Tailscale account for private administration. Only administrators need Tailscale; viewers do not.
- A private GitHub fork of this repository, as described in the
  [VPS-only Quickstart](quickstart#4-fork-and-clone-the-repository).

Pangolin's dashboard hostname should be **outside** the media `DOMAIN` suffix. The local CoreDNS
service answers every name under `DOMAIN` with the local server's tailnet IP, so a Pangolin dashboard
inside that suffix would resolve to the home server for tailnet clients.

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

Use Pangolin's [official Quick Install](https://docs.pangolin.net/self-host/quick-install). The
installer creates and starts the Pangolin, Gerbil, and Pangolin Traefik containers; it is not a
single runtime binary. Choose Community Edition, enable tunneling/Gerbil, and enter:

- The parent/base domain for the public resources.
- The dashboard hostname, chosen outside the local `DOMAIN` suffix.
- An email address for Let's Encrypt.

Run the installer as described in Pangolin's guide:

```bash
curl -fsSL https://static.pangolin.net/get-installer.sh | bash
sudo ./installer
```

Complete Pangolin's initial admin setup at the URL printed by the installer. If you need the
one-time setup token again, run `sudo docker compose logs pangolin` from Pangolin's install
directory. Keep its generated Compose files and configuration there (typically `/opt/pangolin`);
this repository only configures the local Newt connector.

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

`just init` detects the local Tailscale address, configures the service domain, and creates the
private stack `.env` files. In `stacks/traefik/.env`, set:

```dotenv
PUBLIC_BIND=127.0.0.1
```

This keeps the local Traefik public entrypoint bound to loopback; its private entrypoint remains
available on `TAILNET_IP`. Do not enable the local Traefik public routers with `just public` in this
deployment.

## 3. Point private administration at the local server

The local Traefik/CoreDNS stack provides private access to admin panels over Tailscale. Run:

```bash
just dns
```

In the Tailscale admin console, set the `DOMAIN` split-DNS nameserver to the local server's
`TAILNET_IP`, restricted to that domain. If you previously used the VPS-only deployment, replace
its nameserver for this suffix with the local server's address.

## 4. Connect the local server to Pangolin

In the Pangolin dashboard, create a site and copy its endpoint, ID, and secret. Add these values to
`stacks/media-server/.env`:

```dotenv
COMPOSE_PROFILES=pangolin
PANGOLIN_ENDPOINT=https://<pangolin-dashboard-hostname>
NEWT_ID=<site-id>
NEWT_SECRET=<site-secret>
```

Keep this file private; it is ignored by Git. The `pangolin` profile starts Newt and attaches it to
the dedicated `pangolin-media` network shared only with Jellyfin and Seerr. The admin apps remain on
the existing private network. Do not use host networking or configure Pangolin resources for home-LAN
subnets.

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

Add DNS-only A records for the public Jellyfin and Seerr hostnames, pointing them to the Pangolin
VPS (for example, `watch.<DOMAIN>` and `requests.<DOMAIN>`). Do not enable the local Traefik public
routers or forward ports from your home router.

Keep Jellyfin and Seerr authentication enabled. Pangolin's default SSO may not work with native
Jellyfin TV/mobile clients; test those clients and configure the Jellyfin resource's Pangolin auth
policy accordingly.

On tailnet devices, CoreDNS resolves names under `DOMAIN` directly to the local server. That is a
private bypass to local Traefik; public users resolve the DNS-only records to Pangolin and traverse
Newt. Test the public route from a device that is **not** on your tailnet, including actual playback.

For ongoing updates, keep `COMPOSE_PROFILES=pangolin` set on the local server so `just update-all`
includes Newt. The Pangolin VPS stack is updated separately using its generated Compose project.
