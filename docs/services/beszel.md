---
title: Beszel
parent: Services
nav_order: 15
---

# Beszel

Beszel runs in the `monitoring` stack. Its hub is routed through Traefik on the tailnet-only
`https-tailnet` entrypoint at `https://beszel.<your-domain>` by default. Change `SUB_DOMAIN_BESZEL`
in `stacks/monitoring/.env` to use another hostname. The UI is not published on a host port.

## Set up the hub and agent

After `just init`, run `just up`. The hub starts, but the agent is intentionally disabled until you
create its credentials:

1. Open the Beszel URL and create the administrator account.
2. Add this host as a system. Set **Host / IP** to `/beszel_socket/beszel.sock`, as shown in the
   [Beszel local-agent instructions](https://www.beszel.dev/guide/agent-installation#connecting-to-a-local-agent).
3. Copy the `KEY` value Beszel provides into `BESZEL_AGENT_KEY` in `stacks/monitoring/.env`. Quote
   the key value because it contains a space. This local socket connection uses SSH authentication;
   it does not need a WebSocket token or `HUB_URL`. If this file already existed before Beszel was
   added, add `BESZEL_AGENT_KEY` and `COMPOSE_PROFILES` manually; `just init` does not overwrite
   existing `.env` files.
4. Set `COMPOSE_PROFILES=agent` in the same file, then run `just up` again.

The hub and agent share the project-scoped `beszel_socket` Docker volume, which provides the local
Unix socket at `/beszel_socket/beszel.sock`. Only those two services mount it. The agent uses host
networking to collect host network-interface statistics. The hub remains reachable through the
tailnet-only Traefik route; no host ports are published.

For Docker container metrics, the agent connects through a restricted socket proxy over the
project-scoped `beszel_docker_api_socket` Unix volume. That proxy has no network and only the proxy
and agent mount this volume. It permits container inspection and denies write requests. Inspection
data can contain container configuration, so keep Beszel tailnet-only.

Configure notifications and resource alerts in Beszel before relying on them.

## Data and operations

Hub state is stored in `data/beszel`, and agent fingerprint state in `data/beszel-agent`; both and
`stacks/monitoring/.env` are included in encrypted Restic backups. The project-scoped volumes contain
only transient sockets and are not backed up. The hub is included in `just up`, `just update-all`,
`just health`, and `just validate` with the monitoring stack. Once `COMPOSE_PROFILES=agent` is set,
the agent and its proxy are included in those operations as well.

Official documentation: <https://www.beszel.dev/guide/getting-started>
