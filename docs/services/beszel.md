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
2. Add this host as a system. Set **Host / IP** to `/beszel_socket/beszel.sock`, as shown in the
   [Beszel local-agent instructions](https://www.beszel.dev/guide/agent-installation#connecting-to-a-local-agent).
3. Copy the `KEY` and `TOKEN` values Beszel provides into `BESZEL_AGENT_KEY` and
   `BESZEL_AGENT_TOKEN` in `stacks/monitoring/.env`. Quote the key value because it contains a
   space. If this file already existed before Beszel was added, add these variables and
   `COMPOSE_PROFILES` manually; `just init` does not overwrite existing `.env` files.
4. Set `COMPOSE_PROFILES=agent` in the same file, then run `just up` again.

The hub and agent share the `beszel_socket` Docker volume, which provides the local Unix socket at
`/beszel_socket/beszel.sock`. The agent uses host networking to collect host network-interface
statistics. The Beszel UI remains tailnet-only; its port 8090 is also bound to host loopback for the
agent's WebSocket connection.

For Docker container metrics, the agent connects to the existing `docker-socket-proxy` on
`127.0.0.1:2375`. That proxy also remains on the internal-only `monitoring-docker` network for
Uptime Kuma. It permits container inspection and denies write requests; no container mounts the
Docker socket directly except the proxy. The loopback port is not reachable from outside the host,
though local host processes can connect to it. Inspection data can contain container configuration,
so keep Beszel tailnet-only and do not attach unrelated services to `monitoring-docker`.

Configure notifications and resource alerts in Beszel before relying on them.

Uptime Kuma remains available for service-availability checks from its own network vantage point.
Beszel complements it with host and container resource history, alerts, and container discovery.

## Data and operations

Hub state is stored in `data/beszel`, and agent fingerprint state in `data/beszel-agent`; both and
`stacks/monitoring/.env` are included in encrypted Restic backups. The shared socket volume contains
only the transient local connection socket. The hub is included in `just up`, `just update-all`,
`just health`, and `just validate` with the monitoring stack. Once `COMPOSE_PROFILES=agent` is set,
the agent is included in those operations as well.

Official documentation: <https://www.beszel.dev/guide/getting-started>
