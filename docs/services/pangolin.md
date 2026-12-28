---
title: Pangolin connector
parent: Services
nav_order: 14
---

# Pangolin connector: optional Newt profile

This page covers the local-server connector. See the [Local-server Quickstart](../local-server-quickstart)
for the end-to-end setup, including Pangolin's VPS installer. The normal VPS-only deployment remains
unchanged: its media-server `.env` leaves `COMPOSE_PROFILES` unset, so `just up` does not start Newt
or require Pangolin credentials.

## What the profile does

The optional `pangolin` Compose profile starts Newt, which makes an outbound connection from the
local server to your Pangolin node (TCP 443 for control traffic and UDP 51820 for the site tunnel).
No inbound home-router ports or user VPN are required. Pangolin public resources should target only
Jellyfin and Seerr:

| Service | Target |
| --- | --- |
| Jellyfin | `http://jellyfin:8096` |
| Seerr | `http://seerr:5055` |

Newt shares the existing `internal` Docker network with the other stack services. Configure
Pangolin resources only for Jellyfin and Seerr; network membership itself does not restrict which
internal services Newt can reach. Keep the admin apps private through Pangolin configuration and
their own authentication. Do not use host networking or configure Pangolin resources for home-LAN
subnets.

The `internal` network does not publish host ports. Newt itself remains stopped unless the profile
is explicitly enabled.

Compose reports Newt healthy when it is connected to Pangolin; this does not check whether individual
Pangolin resource targets are healthy.

## Configure Newt

1. In Pangolin, create a site and copy its ID and secret.
2. At the end of `just init`, choose yes when asked whether to enable Pangolin's Newt adapter. It
   derives `PANGOLIN_ENDPOINT=https://pangolin.<DOMAIN>`, stores it with the site ID and secret in
   the ignored `stacks/media-server/.env` file, and sets `COMPOSE_PROFILES=pangolin`. The site secret
   is entered without echo. Choose no to disable the connector profile; the prompt defaults to the
   current setting when re-running init.
   `just init --force` re-prompts the site ID and secret.
3. Create two HTTP(S) resources in Pangolin, targeting the service names and ports above. **Enable
   SSL on both public resources**: Pangolin then serves them over HTTPS and redirects HTTP requests
   to HTTPS. With SSL disabled, a resource may be available over plain HTTP. This setting is
   separate from the internal HTTP target URLs and applies only to resources published through
   Pangolin. Point their public DNS records at the Pangolin VPS.
4. Start the stack normally. The `COMPOSE_PROFILES` setting opts Newt into the standard workflow:

   ```bash
   just up
   ```

Check the connector logs:

```bash
just logs-svc newt
```

With the profile active, the regular `just update-all` workflow updates Newt too; `just update newt`
can update it individually. `just down` tears down all stacks, including services started through
optional Compose profiles. To disable Newt, remove `COMPOSE_PROFILES=pangolin`, then run `just down`
and `just up`.

No public Traefik routers or app ports on the home server are needed for this path. Keep Jellyfin
and Seerr authentication enabled. Pangolin's default SSO may not work with native Jellyfin clients,
so test your clients and configure the Pangolin resource's auth policy accordingly.

For this deployment, CrowdSec at the Pangolin edge is required: public traffic reaches Pangolin
before it reaches the local server. The local Traefik/CrowdSec stack remains useful for private
access, but cannot block requests before they reach Pangolin. The project's
[`pangolin-helper` installer](../local-server-quickstart#5-optional-add-public-access-with-pangolin)
enables CrowdSec by default; complete the upstream CrowdSec setup prompts. If using Pangolin's
installer directly, pass `--crowdsec`. Pangolin's
[CrowdSec integration](https://docs.pangolin.net/self-host/community-guides/crowdsec) is a community
guide, even though we require it for this deployment. Enabling it turns on Traefik access logging;
follow Pangolin's guidance for log rotation.

See Pangolin's [Quick Install](https://docs.pangolin.net/self-host/quick-install) for the VPS
installer and [Newt installation guide](https://docs.pangolin.net/manage/sites/install-newt) for
connector details.
