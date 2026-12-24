---
title: Tailscale
nav_order: 5
---

# Tailscale: private access to the stack

Tailscale provides the private network used to administer the VPS and reach its management
interfaces. SSH, the Traefik dashboard, and admin panels are restricted to the tailnet; the
public entrypoint is configured separately. The tailnet does not replace application login:
keep each app's authentication enabled.

## Connect the host and devices

Each Quickstart installs and authenticates Tailscale on the stack host. Use the same tailnet on the
devices that administer the stack. Verify connectivity with `tailscale status` on the host. For the
VPS-only path, confirm SSH works from a tailnet device before changing the firewall
([VPS-only Quickstart](quickstart#2-get-in-join-the-tailnet)).

MagicDNS provides each tailnet device with its Tailscale name. Service names under `DOMAIN` use a
public DNS-only wildcard A record pointing to the stack host's tailnet IP. Any recursive resolver can
look up this public record; no special Tailscale nameserver setting is normally needed. Run
`tailscale ip -4` on the server to find the address for the DNS record; see
[Cloudflare](cloudflare#tailnet-only-service-names).

## Service access

From a tailnet device, open services at `https://<service>.<DOMAIN>`. The wildcard DNS answer is
publicly visible, but it points to a non-publicly-routable Tailscale address. Traefik accepts
management traffic only on its tailnet-bound HTTPS entrypoint ([Traefik](services/traefik)). Public
access, when enabled, uses explicit DNS records and is a separate opt-in for selected services.

Keep `DOMAIN` dedicated to this stack. The wildcard answers otherwise-unconfigured subdomains with the
stack host's tailnet IP. Explicit DNS records override it: `pangolin.<DOMAIN>` points to the Pangolin
VPS, and any publicly enabled service points to its public ingress. The wildcard record is public and
DNS-only; it does not make the Tailscale IP routable from the Internet. Some non-tailnet resolvers may
filter these answers as DNS rebinding.

Tailscale normally keeps a node's IP stable across restarts; no separate reservation is needed. If
the node is deleted/recreated or its IP otherwise changes, `just init` detects the new address and
you must update the wildcard A record. If a client resolver filters `100.64.0.0/10`, allow the domain
through its rebinding protection or add an optional restricted Tailscale nameserver for `DOMAIN`
using a public resolver such as Cloudflare `1.1.1.1` or Google `8.8.8.8`. For local DNS cache issues,
reconnect the client to the tailnet or flush its DNS cache. From a tailnet device, verify with
the operating system's resolver (`getent ahostsv4 traefik.<DOMAIN>` on Linux;
`dscacheutil -q host -a name traefik.<DOMAIN>` on macOS). It should return `TAILNET_IP`; then open
the dashboard URL.

For Tailscale ACLs, client setup, and account administration, see the
[official Tailscale documentation](https://tailscale.com/kb/).
