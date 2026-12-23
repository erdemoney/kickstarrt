---
title: VPS-only Quickstart
nav_order: 2
---

# VPS-only Quickstart

This guide deploys the entire stack on a VPS with direct Traefik ingress. For the alternative
where media apps run on a local server behind Pangolin, use the
[Local-server Quickstart](local-server-quickstart).

The flow: bring up a fresh VPS, walk in over public SSH **once**, join the box to your
Tailscale tailnet, choose the firewall model, then build the stack and set it up privately over
the tailnet. Keep the application routers tailnet-only until you deliberately publish a service.

## Before you start

Before you start, have:

- **A VPS** — any provider, ≥ 2 vCPU / 4 GB RAM ([sizing](index)), with SSH access you can
  reach. Bring it up in the next section.
- **A domain you control** — used for every panel URL (`radarr.<DOMAIN>`, …) and the wildcard
  TLS cert, so pick something you can keep. It should be **served by Cloudflare** for DNS records
  and the DNS-01 certificate challenge. See [Cloudflare](cloudflare) for domain and token setup;
  Cloudflare R2 is an optional backup destination.
- **Cloudflare account** with the domain (and an API token made during configuration; **Cloudflare
  R2** for the optional restic backups).
- **Tailscale account** — you'll approve the box into your tailnet in the next section and
  register the DNS resolver in [§7](quickstart#7-register-the-tailnet-dns-resolver).
- **GitHub account** — the repo is meant to be forked ([§4](quickstart#4-fork-and-clone-the-repository)).
- **A workstation** on the tailnet with a browser — this is where the admin panels are set up.

## 1. Create the VPS

Any provider, any box with ≥ 2 vCPU / 4 GB RAM (sizing notes in the [overview](index)). Use a
**Debian 12** or **Ubuntu LTS** image — every command in this wiki is written for them. On
Oracle Cloud, use **Ubuntu 26.04 Minimal** instead (no Debian image there);
[VPS Setup → Oracle Cloud](vps-setup/oracle-cloud) walks through the creation, including the
`443`/`80` ingress rules you'll need much later.

The one thing you need from the provider: SSH access to the fresh box (a key you injected at
creation, or however the provider does first login).

## 2. Get in: join the tailnet

SSH in over the **public IP** — the one and only time you use it:

```bash
ssh <user>@<PUBLIC-IP>
```

Then bootstrap the box with this repo's setup script. It is **idempotent** (safe to re-run)
and cross-distro, and installs the prerequisites — `git`, `just`, Docker with the compose plugin,
and your user in the `docker` group — **and joins the box to your tailnet**:

```bash
curl -fsSL https://raw.githubusercontent.com/erdemoney/kickstarrt/main/scripts/bootstrap.sh | sudo bash
```

The script prints an **auth URL** and waits up to two minutes — open it in a browser and
approve the node. (Missed the window? `sudo tailscale up` prints it again.) It ends by
printing the box's **tailnet address** — a `100.x.y.z` from Tailscale's CGNAT range. That
address is your SSH address from now on.

The script leaves firewall setup untouched: it does not install UFW or `ufw-docker`, or change
firewall rules. Choose the firewall model in [§6](#6-choose-the-firewall-model).

### Set the host time zone

Set the host's time zone so systemd maintenance, hunt, and backup timers run at the intended
wall-clock time; their defaults are 03:00, 03:00, and 02:00 host-local time respectively
([maintenance](maintenance#scheduled-maintenance)). This is independent of the containers: Compose
passes the configured `TIMEZONE` as `TZ`, without mounting the host's `/etc/localtime`, and
`just init` defaults `TIMEZONE` to the host's current zone.

Set it now, before running `just init`:

```bash
sudo timedatectl set-timezone America/Los_Angeles   # your IANA zone, e.g. America/Los_Angeles or UTC
timedatectl                                         # confirm: Time zone + System clock synchronized
```

Use an **IANA time zone name**, not an offset or abbreviation. Choose `Etc/UTC` if you want the
host timers to run on UTC; otherwise use the IANA zone for your local wall-clock schedule.

## 3. Verify SSH over the tailnet

From your workstation:

```bash
ssh <user>@100.64.0.3     # the address the script printed
```

Once this works, the public SSH door has done its job — close the provider-side `22` rule in
UFW mode, or keep it deliberately open under your provider-firewall policy. If you use **MagicDNS**,
the box also answers at
`<node>.<tailnet>.ts.net`; fine for SSH, but the stack itself routes on `.DOMAIN` names, so
the `100.x.y.z` address is the one that matters later.

> **Set up your break-glass path now:** confirm that the provider offers a working web console,
> serial console, VNC console, or equivalent out-of-band access, and that its required
> credentials or console key are available. If the box loses Tailscale, this is how you get in
> and run `sudo tailscale up` again; do not rely on public SSH remaining available after
> host-firewall setup. If the provider's console uses a local OS password, set a long random one while
> tailnet SSH still works, without enabling SSH password authentication. On Oracle Cloud,
> Ubuntu images configure no console password by default; the [Oracle Cloud guide](vps-setup/oracle-cloud#3-recovery-the-console-break-glass)
> shows the one-time setup and recovery procedure.

## 4. Fork and clone the repository

Install and authenticate the GitHub CLI. It can create or upload the SSH key used to clone the
private fork:

```bash
sudo apt install gh        # other installers: https://cli.github.com
gh auth login              # choose GitHub.com → SSH; generate or upload a key when offered
```

This repo is meant to be **forked**. Create the fork, then clone it into the standard checkout
directory:

```bash
mkdir -p ~/docker
gh repo fork erdemoney/kickstarrt
gh repo clone <you>/kickstarrt ~/docker/kickstarrt
gh repo edit <you>/kickstarrt --visibility private     # public forks leak any secret you commit
# --- or fork it in the browser ---
```

If you fork in the browser instead, make the fork **private** (Settings → change visibility — a
secret committed to a public fork leaks it to the world), then clone it on the box:

```bash
git clone git@github.com:<you>/kickstarrt.git ~/docker/kickstarrt
cd ~/docker/kickstarrt
```

One housekeeping item first: the `docker` group the bootstrap script put you in only takes
effect in a **new SSH session** — reconnect, then `docker run --rm hello-world` should work
without sudo.

## 5. Configure the stack

Now run `just init` — it creates each stack's private `.env`, detects safe defaults, validates
the values it writes, and prompts only for the settings that need a decision. At any value prompt,
type `?` for a short explanation, an example, and the relevant documentation reference.

- At the end, init asks whether to enable Pangolin's Newt adapter. Answer yes when this server
  should connect to a Pangolin instance; on a fresh install, the default is no. Enabling it derives
  the endpoint from `DOMAIN`, prompts for the site ID and secret, and enables Newt.
- `TAILNET_IP` is auto-filled from `tailscale ip -4`; if the configured address later differs,
  init detects the drift and asks before updating it. Update the wildcard A record too.
- `TIMEZONE` is prompted with the host timezone as its default and passed as `TZ` to the containers;
  they do not depend on the host's `/etc/localtime`. If the host timezone later changes, init detects
  the drift and offers to update participating stack `.env`s; run `just up` to recreate containers
  with the new setting.
- `PUBLIC_BIND` is detected from the default route regardless of Newt; if it later differs, init
  asks before changing it. On Oracle Cloud this can be the private VCN/VNIC address, not the public
  address. With Newt enabled, routers remain tailnet-only by default; `just public enable <service>`
  opts the supported media apps into the `PUBLIC_BIND` entrypoint.
- `CROWDSEC_BOUNCER_API_KEY` is generated for you (random 32-byte key).
- `DOMAIN` is prompted once and synced to every participating stack. Service subdomains default
  to their app names in Compose; set a `SUB_DOMAIN_*` value in the relevant `.env` to override it.
- `ENV_PUID`/`ENV_PGID` use the running user's uid/gid, so container files match your user
  (fallback `1000` if you run as root). If an existing installation uses different IDs, init
  reports the mismatch and keeps them; `just init --force` can explicitly replace them.
- `JELLYFIN_DRI_PATH` is detected from `/dev/dri`: `just init` selects `/dev/null` without prompting
  when no render node exists. On first setup (or when forced), it prompts for a choice only when a
  render node is present, defaulting to the detected `/dev/dri/renderD*` node only when sysfs
  identifies an Intel or AMD render device. If a render node exists but its vendor is unknown or
  unsupported, you can explicitly select `/dev/dri` after verifying compatibility. Compose passes
  the selected render node into Jellyfin. When an Intel render node is selected, init also sets the
  LinuxServer Intel OpenCL mod for OpenCL tone mapping; AMD and CPU-only configurations leave it
  unset. Use `just init --force` to reselect after changing hosts or GPU hardware, then `just up` to
  recreate Jellyfin with the new settings. See
  [Jellyfin hardware acceleration](services/jellyfin#hardware-acceleration).
- An optional username/password prompt writes `TRAEFIK_DASHBOARD_CREDENTIALS` for the
  [Traefik dashboard](services/traefik#configuration-and-dashboard).
- `CLOUDFLARE_DNS_TOKEN` — enter it when ready; `just init` verifies it against Cloudflare.
  Leave it empty to do it later; setup is in [Cloudflare → API token](cloudflare#api-token-for-certificates).
- `INFINIDYSK_API_KEY` — the SAB-compatible key shared with the Arr download clients.
- `INFINIDYSK_ADMIN_API_KEY` — the admin API key `just wire` uses to register Arr instances.
- `RECYCLARR_API_KEY` — Recyclarr's API key for CLI use. The WebUI/API runs in no-auth mode; the
  reverse-proxy route is tailnet-only, and other containers on the shared internal network can also
  reach it.
- Configure the **Usenet provider** in the InfiniDysk UI after the first start; provider credentials
  are no longer managed by `just init`.
- Optionally sets up **restic backups to Cloudflare R2** — answer `y` to be prompted, or skip
  and fill `.env.restic` later ([Backups](maintenance/backups)).

It's safe to re-run: values that are already set are kept, so a re-run only asks for what's
missing (e.g. a restic step you deferred) or detects machine values that changed. To re-prompt
optional credentials, run `just init --force`. The full variable list, with comments, is in
`stacks/traefik/.env.example` and `stacks/media-server/.env.example`. The main secrets worth
understanding are:

### `CLOUDFLARE_DNS_TOKEN` — Cloudflare (wildcard TLS)

Traefik uses this scoped token for DNS-01 wildcard certificates. Follow the
[Cloudflare token setup](cloudflare#api-token-for-certificates); `just init` verifies the token
when entered.

### `TRAEFIK_DASHBOARD_CREDENTIALS` — htpasswd blob

A `user:hash` pair for `https://traefik.<DOMAIN>`, not a token:

```bash
docker run --rm httpd:2.4-alpine htpasswd -nbB user 'ChangeMe-strong-password'
```

`.env` gotcha: the `$2y$...` hash breaks compose interpolation — **quote the whole value in
single quotes**:

```
TRAEFIK_DASHBOARD_CREDENTIALS='user:$2y$05$abcdefghijklmnopqrstuvwxyz0123456789'
```

### `CROWDSEC_BOUNCER_API_KEY` — local random key

Already generated by `just init`; by hand it's `openssl rand -hex 32`. No dashboard to sign up
for — CrowdSec and Traefik use it to authenticate with each other. It must be set **before**
`just up`; after changing it, recreate the `crowdsec` and `traefik` containers
(`just update-all`). Details in [Security](security).

### Usenet account — the NNTP credentials

InfiniDysk downloads straight from your Usenet provider over NNTP. Configure the provider in the
InfiniDysk UI under Settings → Providers; provider credentials are no longer written by `just init`.
Use the **connection allowance from your plan** — a higher value only gets the provider to throttle
or block you. Prefer the TLS port your provider documents (`563` is common), and choose a transfer
allowance that suits your watching ([Provider data usage](services/infinidysk#provider-data-usage)).

## 6. Choose the firewall model

First check whether your VPS product includes a configurable provider/cloud firewall. Some
providers do not offer one, or offer it only for particular products or plans. A provider's
DDoS protection or general network filtering is not a substitute for a firewall whose inbound
rules you can configure.

The provider firewall and the host firewall are separate layers. If a configurable provider
firewall is available, it can replace UFW for filtering traffic at the provider perimeter. UFW
adds host-level defense in depth and is the required option when no provider firewall is
available. The stack's application routers remain tailnet-only by default either way.

### Provider firewall mode

Use this mode only when your provider offers a configurable inbound firewall and you have
confirmed how to manage its rules. It is suitable for provider-perimeter filtering, but it does
not provide every capability of a host firewall or protect traffic that does not pass through
the provider perimeter.

Deny public inbound `22`, `53`, `80`, and `443` in the provider firewall, except for any
deliberate temporary SSH access during setup. Open `80` and `443` there only when you publish
services in §12. Keep a working provider console as the break-glass path. If the provider does
not offer this firewall, use UFW mode instead.

This mode does not install UFW or change host firewall rules. `just health` reports that the host
firewall is not configured; it cannot inspect or verify the provider firewall.

### UFW mode

Use this mode when the provider has no configurable firewall, or for host-level defense in
depth before exposing services publicly. **Before
changing the firewall:** verify that you can access the provider's web, VNC, or serial console
and that its break-glass credentials work. If the tailnet or SSH session fails, that console is
the recovery path.

On Debian or Ubuntu, install UFW and its man-page dependency:

```bash
sudo apt update
sudo apt install -y ufw man-db
```

Apply the tailnet-only baseline. These are ordinary UFW commands and are intentionally shown
before they are run:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from 100.64.0.0/10 to any port 22 proto tcp
sudo ufw allow from 100.64.0.0/10 to any port 53 proto tcp
sudo ufw allow from 100.64.0.0/10 to any port 53 proto udp
sudo ufw allow from 100.64.0.0/10 to any port 443 proto tcp
sudo ufw --force enable
```

Docker-published ports use the `FORWARD` path, which UFW's normal incoming rules do not inspect.
Install the [ufw-docker](https://github.com/chaifeng/ufw-docker) integration, then verify it:

```bash
sudo curl -fsSL https://github.com/chaifeng/ufw-docker/raw/251123/ufw-docker -o /usr/bin/ufw-docker
sudo chmod 0755 /usr/bin/ufw-docker
sudo ufw-docker install --system
sudo systemctl restart ufw
sudo ufw-docker check
```

The `ufw-docker` executable is pinned to release `251123`; update the version in the download URL
deliberately when [upstream](https://github.com/chaifeng/ufw-docker/releases) publishes a newer
release. On a provider with a different package manager, install the equivalent UFW package first;
the executable download above is the same.

On **Oracle Cloud**, delete the wizard's default `22` ingress rule after tailnet SSH is confirmed
(VCN → Default Security List → the `TCP 22 / 0.0.0.0/0` rule → Delete). SSH then has exactly one
way in: your tailnet. In provider firewall mode, make the equivalent provider rule change
yourself and keep any deliberate public SSH access.

## 7. Set up tailnet DNS

Create a public wildcard record that points service names at the box's Tailscale IP. Since the record
is public, any recursive DNS resolver can look it up; no special Tailscale nameserver is required.
The DNS answer is public, but the `100.x` address is reachable only over the tailnet. The wildcard
is DNS-only, never proxied.
See [Cloudflare](cloudflare#tailnet-only-service-names) and [Tailscale](tailscale) for the details.

1. In your domain provider's DNS zone, add a DNS-only `A` record named `*` pointing to the
   output of `tailscale ip -4` on the server. With Cloudflare, make sure the proxy is **off**
   (grey cloud).
2. Keep or add explicit records for names that should resolve elsewhere. In particular,
   `pangolin.<DOMAIN>` must point to the Pangolin VPS's public IP; public service names must point
   to their public ingress IP. Explicit records take precedence over the wildcard.

Wait for DNS propagation; HTTPS works once Traefik starts after Tailscale assigns its IP. If a
device has a cached negative answer, flush its DNS cache. If its usual resolver filters `100.64.0.0/10`,
allow the domain through that resolver's rebinding protection or optionally configure a restricted
Tailscale nameserver for `DOMAIN` using a public resolver that returns the record (for example
Cloudflare `1.1.1.1` or Google `8.8.8.8`).

## 8. First boot

```bash
just deploy
just tailnet-startup-install
```

`just deploy` reruns `just init` (so missing values and detected changes can be handled), validates
the Compose files, and starts every stack. It then pauses for the app first-run setup described in
§9 and runs the interactive `just wire` review when you press Enter. If you stop at the pause, the
stack stays running; finish setup and run `just wire` later.

> **Under the hood:** `just up` first runs `just networks` and `just prepare`, then starts every
> stack. Both steps are safe to audit before they run: `just up --dry-run` reports on the network,
> the directories and `.env` values that would change, and Compose's plan for each stack — all
> without touching anything.
>
> `just tailnet-startup-install` generates and installs a systemd unit that waits for the Tailscale
> interface before starting Traefik after reboot. It uses this checkout's path, so the
> repository can be cloned anywhere. It requires systemd and sudo.
>
> If this is an existing installation, run `just tailnet-startup-install` again after updating the
> repository so the installed unit uses the current Compose service list and removes obsolete
> containers.

### Verify the first boot

`just up` runs preparation, creates the networks and runtime directories, and starts all stacks.
Traefik binds its tailnet entrypoint directly to `TAILNET_IP`. The DNS-only wildcard record maps
service hostnames to that address. Use the read-only health panel for the
routine checks:

```bash
just health
```

From a tailnet device, the expected result is that each configured hostname opens over HTTPS and
the wildcard certificate is valid. Continue with app setup even if Recyclarr is restarting because
its secrets do not exist yet; `just wire` writes them and the container then starts normally.

## 9. Set up the apps

Everything is reachable by name over the tailnet and **nothing is public yet** — that's the
window to do first-run setup, while no app can be reached by strangers. The order matters:
InfiniDysk first, because the \*arrs download through it.

1. **InfiniDysk** — sign in at `https://infinidysk.<DOMAIN>` with the imported admin account (or
   create one on a fresh install), then configure the Usenet provider in Settings. Imports use
   FUSE-backed symlinks → [InfiniDysk](services/infinidysk).
2. **\*arrs** — complete their first-run setup at the `just deploy` pause. Press Enter to continue;
   deploy runs `just wire`, which provisions root folders and the InfiniDysk download clients,
   Prowlarr sync, Bazarr connections, Recyclarr's API secrets, and the Sonarr/Radarr → Jellyfin scan
   connections (creating the Jellyfin admin account and API key on first run, or minting the key from
   the existing admin credentials). Finish language profiles in the GUI → [Bazarr](services/bazarr).
3. **Jellyfin** — a fresh `just wire` already created the admin account and API key, so finish the
   setup: add the libraries under `/mnt/media/library/shows` and
   `/mnt/media/library/movies` and set the transcode path → [Jellyfin](services/jellyfin).
4. **Seerr** — `just wire` completes first-run setup and configures its Jellyfin, Radarr, and
   Sonarr connections. Create Jellyfin libraries first → [Seerr setup](services/seerr).
5. **Indexers** — add a **Usenet** indexer (Newznab) in Prowlarr; `just wire` has already linked
   Prowlarr to both \*arrs → [Prowlarr](services/prowlarr).
6. **Maintainerr** — `just wire` configures its Jellyfin, Seerr, Radarr, and Sonarr connections.
   Define and test your own cleanup rules → [Maintainerr setup](services/maintainerr). Its UI has
   no built-in login; keep it reachable only over the tailnet.

`just wire --dry-run` previews the changes, and `just wire` lets you apply or skip each checkpoint;
enter `q` to stop reviewing. If you stopped `just deploy` at its first-run pause, run `just wire`
manually when ready.
Minimum before going public: each service you choose to publish has its admin account and
authentication configured — [the security gate](security#public-services). Maintainerr remains
tailnet-only because it has no built-in login.

## 10. Verify the security services

CrowdSec, Traefik, Tailscale, the selected host-firewall state, and the Docker forwarding gate
are checked by the same read-only panel:

```bash
just health
```

## 11. Backups and updates

Set up encrypted offsite backups before exposing the service publicly:

```bash
just init              # answer yes to the Cloudflare R2 backup step
just backup            # initializes the restic repository on first run, then snapshots
just backup-schedule   # optional daily systemd timer (backup + prune, 02:00 by default)
```

See [Backups](maintenance/backups) for R2 credentials, alternate backends, restores, and retention.

Enable the repository automation once on GitHub. Run this from the cloned repository — each `gh`
command picks up the repository from the checkout's remote, so no `--repo` flag is needed:

```bash
gh workflow enable ci.yml
gh workflow enable renovate.yml
gh workflow enable pages.yml
gh secret set RENOVATE_TOKEN
gh workflow run renovate.yml
```

If GitHub Pages has not been enabled for the fork, choose **GitHub Actions** under repository
**Settings → Pages → Build and deployment → Source**. For branch protection, Renovate details,
run monitoring, and the optional Pages API command, see [Updates & CI](maintenance/updates). Review Renovate
pull requests normally; after merging one, update the server with `git pull && just update-all`.

## 12. Go public (last)

When every app is set up and has auth on: add the two hostnames users actually need, then open
the serving ports — in that order.

1. Enable the public Traefik routers for the services you want to publish. The default is
   tailnet-only, and this changes routing only — it does not touch UFW or DNS:

```bash
just public enable jellyfin seerr
```

   Use `just public status` to review the current router selection. Add a DNS-only A record for
   each hostname you want to use, such as `requests.<DOMAIN>` and `watch.<DOMAIN>` (or the
   service-name aliases `seerr.<DOMAIN>` and `jellyfin.<DOMAIN>`), following
   [Cloudflare's public DNS instructions](cloudflare#public-dns-records). Then open the serving
   ports below; the [Traefik procedure](services/traefik#public-access) explains how the router,
   DNS record, and firewall fit together.
 2. In **UFW mode**, open the public ports separately:

```bash
sudo ufw allow 443/tcp
sudo ufw allow 80/tcp
```

These are the real network rules: `443` serves the enabled apps and `80` serves only the
http → https redirect. The A records above are the other half of the door. In provider firewall
mode, open the equivalent ports in the provider firewall instead. On Oracle Cloud, follow the
[OCI ingress-rule steps](vps-setup/oracle-cloud#opening-public-ingress-ports).

Because the [ufw-docker](https://github.com/chaifeng/ufw-docker) gate routes container traffic through UFW, these two rules are exactly
what lets Docker-forwarded `:443`/`:80` through — the same syntax that opened the tailnet
doors in §6.

That's it — the enabled services are public on their configured hostnames: Cloudflare DNS → VPS `:443` →
Traefik → CrowdSec → the apps. Admin hostnames also resolve publicly through the wildcard, but point
to the non-publicly-routable Tailscale IP and are reachable only over the tailnet
([Tailscale](tailscale)). To remove public access, delete the explicit public A record and remove the
corresponding provider/UFW port rules; the wildcard then points that name back to the tailnet IP.
To remove a public router, run `just public disable <service>`; this does not change the firewall.

From here: [Prowlarr](services/prowlarr) and [Services](services) can be set up any time after the
stack is up; [Updates & CI](maintenance/updates) and [Maintenance](maintenance) are the ongoing-ops pages.
