---
title: Beszel
parent: Services
nav_order: 15
---

# Beszel

Beszel runs alongside Uptime Kuma in the `monitoring` stack. Its hub is routed through Traefik on
the tailnet-only `https-tailnet` entrypoint at `https://beszel.<your-domain>` by default. Change
`SUB_DOMAIN_BESZEL` in `stacks/monitoring/.env` to use another hostname. The UI is not published on
a host port.

## Set up the hub and agent

After `just init`, run `just up`. The hub starts, but the agent is intentionally disabled until you
create its credentials:

1. Open the Beszel URL and create the administrator account.
2. Add this host as a system and choose the WebSocket connection method.
3. Copy the `KEY` and `TOKEN` values Beszel provides into `BESZEL_AGENT_KEY` and
   `BESZEL_AGENT_TOKEN` in `stacks/monitoring/.env`. Quote the key value because it contains a
   space. If this file already existed before Beszel was added, add these variables and
   `COMPOSE_PROFILES` manually; `just init` does not overwrite existing `.env` files.
4. Set `COMPOSE_PROFILES=agent` in the same file, then run `just up` again.

The agent connects to the hub over a private stack network. Its Docker API requests go through the
existing `docker-socket-proxy` on the internal-only `monitoring-docker` network. The proxy permits
container inspection and denies write requests; its socket and port are not exposed to the host.
Inspection data can contain container configuration, so keep the hub tailnet-only and do not attach
unrelated services to `monitoring-docker`.

The agent runs without host networking to keep its access limited. It reports host CPU and memory
plus per-container statistics, but does not collect host network-interface statistics. Configure
notifications and resource alerts in Beszel before relying on them.

Uptime Kuma remains available for service-availability checks from its own network vantage point.
Beszel complements it with host and container resource history, alerts, and container discovery.

## Data and operations

Hub state is stored in `data/beszel`; it and `stacks/monitoring/.env` are included in encrypted
Restic backups. The hub is included in `just up`, `just update-all`, `just health`, and
`just validate` with the monitoring stack. Once `COMPOSE_PROFILES=agent` is set, the agent is
included in those operations as well.

Official documentation: <https://www.beszel.dev/guide/getting-started>
