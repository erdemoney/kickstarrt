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

If the Pangolin dashboard hostname is also under `DOMAIN`, set
`PANGOLIN_DASHBOARD_DOMAIN` and `PANGOLIN_VPS_TAILNET_IP` in `stacks/traefik/.env`. CoreDNS then
answers that exact hostname with the Pangolin VPS's tailnet IP instead. Public DNS for the dashboard
must still point to the VPS's public IP. Leave both settings blank when no exception is needed.
See [Tailscale](../tailscale) for client-side setup.

The tracked Corefile is `data/coredns/Corefile`. The container substitutes `DOMAIN` and
`TAILNET_IP` from its environment and binds DNS to `TAILNET_IP:53` only. The optional Pangolin
exception uses `PANGOLIN_DASHBOARD_DOMAIN` and `PANGOLIN_VPS_TAILNET_IP`. `just init` sets the local
tailnet address, and `just health` checks the Corefile and container state.

To verify from a tailnet device, resolve a service name, for example `radarr.<DOMAIN>`; it should
return this server's tailnet IP. When configured, the exact Pangolin dashboard hostname should
instead return the VPS's tailnet IP. The stack's split-DNS suffix is dedicated to this setup. DNS
lookups fail until the resolver is running after first boot.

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
