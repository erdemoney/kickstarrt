---
title: Cloudflare
nav_order: 6
---

# Cloudflare: DNS and certificates

This stack uses Cloudflare for authoritative DNS and Traefik's DNS-01 certificate challenge.
Public service records must be **DNS only** (grey cloud), so video traffic goes directly to the
VPS rather than through Cloudflare's proxy. See the [FAQ](faq#why-cant-i-proxy-media-through-cloudflare)
for the reason.

## Prepare the domain

Add your domain to Cloudflare and use Cloudflare's assigned nameservers at your registrar. Keep the
domain in this account; the API token below is scoped to this zone and is used by Traefik for
certificate challenges.

## API token for certificates

Traefik uses a Cloudflare API token to create and remove the `_acme-challenge` TXT record for the
Let's Encrypt wildcard certificate. Create a custom token in
[Cloudflare API Tokens](https://dash.cloudflare.com/profile/api-tokens) with:

- **Zone → Zone → Read**
- **Zone → DNS → Edit**
- **Zone Resources → Include → Specific zone** → select your domain

Enter the token as `CLOUDFLARE_DNS_TOKEN` during `just init`; init verifies it. It can be entered
later if skipped. See [Traefik certificates](services/traefik#certificates) for issuance and
renewal behavior.

## Tailnet-only service names

Create one public wildcard record so all service hostnames resolve to the stack host's Tailscale
address:

1. In [Cloudflare DNS → Records](https://dash.cloudflare.com/?to=/:account/dns), add an `A` record
   named `*` with the address returned by `tailscale ip -4` on the server.
2. Set **Proxy status** to **DNS only** (grey cloud). Cloudflare's HTTP proxy cannot reach a
   Tailscale address.

The wildcard is publicly resolvable, so hostnames are not secret. The address is in Tailscale's
non-publicly-routable `100.64.0.0/10` range; actual access is still enforced by the tailnet and
Traefik's tailnet-only entrypoint. Some recursive resolvers apply DNS-rebinding protection and filter
these answers.
Tailscale documents this public-record approach in its
[DNS guide](https://tailscale.com/docs/reference/dns-in-tailscale#public-dns-records).

No Tailscale nameserver change is normally needed: any recursive resolver can look up a public DNS
record. If a client resolver filters the Tailscale address range, allow the domain through its
rebinding protection or optionally add a restricted Tailscale nameserver for `DOMAIN` using a
public resolver such as Cloudflare `1.1.1.1` or Google `8.8.8.8`.

Specific records override the wildcard. Keep `pangolin.<DOMAIN>` pointed at the Pangolin VPS's
public IP, and add explicit public-IP records for any services you intentionally publish.

## Public DNS records

After enabling a service's public Traefik router, add a DNS record for each hostname you want to
use. Jellyfin accepts both `watch` and `jellyfin`; Seerr accepts both `requests` and `seerr`.

1. Open [Cloudflare DNS → Records](https://dash.cloudflare.com/?to=/:account/dns) and choose **Add record**.
2. Set **Type** to `A`, **Name** to the hostname (for example `watch`, `jellyfin`, `requests`, or
   `seerr`), and **IPv4 address** to the VPS's public IP.
3. Set **Proxy status** to **DNS only** (grey cloud), then save.

The VPS public IP must remain assigned for these records to keep working. If your provider does not
keep an automatically assigned IP through stops or rebuilds, reserve a static IP before creating the
records; otherwise, update the records if the address changes. These explicit records override the
wildcard tailnet record. DNS records do not enable a router or open firewall ports; follow
[Traefik's public access procedure](services/traefik#public-access) for the complete sequence.

## DNS-only media traffic

Do not orange-cloud media hostnames. Cloudflare's proxy is not used for this stack's video traffic;
records point directly to the VPS. Cloudflare DNS remains involved in certificate challenges, but
does not carry the media stream.
