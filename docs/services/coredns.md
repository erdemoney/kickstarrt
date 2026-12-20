---
title: CoreDNS
parent: Services
nav_order: 13
---

# CoreDNS

CoreDNS is the small DNS resolver in the `traefik` stack. Tailscale split DNS sends lookups for
`DOMAIN` to this resolver, which answers the apex and names below it with this server's tailnet IP.
This lets tailnet devices open services at `https://<service>.<DOMAIN>`; it does not publish public
DNS records.

The exact hostname `pangolin.<DOMAIN>` is forwarded to Cloudflare's public DNS resolvers instead of
the host resolver. The host resolver may route `DOMAIN` back to this CoreDNS instance through
Tailscale split DNS, which would create a forwarding loop. Public DNS can then direct tailnet clients
to the Pangolin VPS's public IP without extra per-host settings. Keep its public A record DNS-only and
pointing to the VPS. Other names under `DOMAIN` continue to resolve to this server's tailnet IP. See
[Tailscale](../tailscale) for client-side setup.

The tracked Corefile is `data/coredns/Corefile`. The container substitutes `DOMAIN` and
`TAILNET_IP` from its environment and binds DNS to `TAILNET_IP:53` only. `just init` sets the local
tailnet address, and `just health` checks the Corefile and container state.

To verify from a tailnet device, resolve a service name, for example `radarr.<DOMAIN>`; it should
return this server's tailnet IP. `pangolin.<DOMAIN>` should resolve using the public DNS record to the
VPS's public IP. The stack's split-DNS suffix is dedicated to this setup. DNS lookups fail until the
resolver is running after first boot.

If resolution fails, confirm CoreDNS is running with:

```bash
docker compose -f stacks/traefik/compose.yaml ps coredns
just health
```

In UFW mode, DNS port `53` must be allowed from the tailnet and Docker-forwarded traffic must pass
through the configured `ufw-docker` gate. Provider-firewall mode relies on the provider's inbound
rules.

## Further reading

- [CoreDNS documentation](https://coredns.io/manual/toc/)
