---
title: Traefik
parent: Services
nav_order: 11
---

# Traefik: HTTPS routing and certificates

Traefik is the stack's HTTPS entrypoint. It routes by hostname to services on the shared `internal`
Docker network and binds its public and tailnet entrypoints to separate host IPs. Public routers
are opt-in; management services remain tailnet-only. For the complete security model, see
[Security](../security) and [Tailscale](../tailscale).

This page's Internet-public routing instructions apply to the **VPS-only deployment**. In
local-server mode, Pangolin handles Internet access while local Traefik serves tailnet access by
default; direct LAN access is an optional configuration in the
[Local-server Quickstart](../local-server-quickstart#4-optional-enable-direct-home-network-access).

## Public access

Public traffic follows **Cloudflare DNS-only record → VPS public IP `:443` → Traefik → service**.
Cloudflare provides DNS and the DNS-01 certificate challenge; it does not proxy video. Port `80`
only redirects HTTP to HTTPS. See [Cloudflare](../cloudflare) for DNS setup and the
[FAQ](../faq#why-cant-i-proxy-media-through-cloudflare) for the DNS-only requirement.

Only Jellyfin and Seerr are eligible for public routing. Complete the service's first-run setup and
authentication, then:

1. Enable its Traefik router: `just public enable <service>`.
2. Add a DNS-only A record for `<service>.<DOMAIN>` following [Cloudflare's instructions](../cloudflare#public-dns-records).
3. Open TCP ports `443` and `80` in the selected firewall. In UFW mode:

   ```bash
   sudo ufw allow 443/tcp
   sudo ufw allow 80/tcp
   ```

These are separate controls: disabling a router does not change DNS or firewall rules. The full
sequence and rollback guidance are in [Quickstart: Go public](../quickstart#12-go-public-last).

## Certificates

Traefik's ACME provider uses the Cloudflare DNS-01 challenge and `CLOUDFLARE_DNS_TOKEN` to issue a
Let's Encrypt wildcard certificate for `*.DOMAIN`. Issuance and renewal are automatic; no public
DNS record or inbound port is needed for the challenge. Configure the token as described in
[Cloudflare](../cloudflare#api-token-for-certificates). The certificate can be checked in the
Traefik dashboard.

There is no Let's Encrypt account to create ([FAQ](../faq#why-is-there-no-lets-encrypt-account-to-create)).
For testing, the staging CA can be set in `data/traefik/traefik.yml`:

```yaml
caServer: https://acme-staging-v02.api.letsencrypt.org/directory
```

Staging certificates are untrusted. Before switching back to production, remove the staging
account storage and restart:

```bash
just down && rm -f data/traefik/acme.json && just up
```

## Configuration and dashboard

Edit tracked `data/traefik/traefik.yml` for static configuration and `data/traefik/dynamic.yml` for
dynamic configuration. Compose publishes the HTTPS entrypoints on `PUBLIC_BIND` and `TAILNET_IP`;
they are not bound to every host address. CrowdSec's bouncer and security headers apply to both
entrypoints ([CrowdSec](crowdsec)); the generic request-rate limit applies only to public HTTPS.
Tailnet traffic relies on tailnet access controls rather than that rate limit.

The dashboard is at `https://traefik.<DOMAIN>`, protected by basic auth and available only over the
tailnet. It shows active routers, certificate status, and service health. See [Tailscale](../tailscale)
for private access and [Cloudflare](../cloudflare) for the wildcard DNS record.

Traefik accesses Docker through its own `traefik-docker-socket-proxy` over a private Unix socket.
The proxy has no network and grants container discovery and event access while denying write
requests; Traefik does not mount the host Docker socket directly. Beszel uses a separate proxy.

## Further reading

- [Traefik documentation](https://doc.traefik.io/traefik/)
