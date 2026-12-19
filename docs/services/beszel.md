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

After `just init`, run `just up` to start the Hub. The tracked
[`data/beszel/config.yml`](../../data/beszel/config.yml) declares the local system using the shared
Unix socket; Compose mounts it read-only at Beszel's expected `/beszel_data/config.yml` path. Do not
add the system separately in the UI.

1. Open the Beszel URL and create the administrator account.
2. Restart the monitoring stack with `just restart monitoring`. Beszel loads the YAML at startup;
   this restart also associates the declared system with the first user.
3. Run `just wire` and approve its Beszel checkpoint. It derives the public SSH key from the Hub's
   stored identity, updates `BESZEL_AGENT_KEY`, and enables the `agent` profile in
   `stacks/monitoring/.env`. The private key is not written to the host, and no Hub login credentials
   or WebSocket token are needed. `just wire` does not start the agent.
4. Run `just up` again to start the agent.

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
only transient sockets and are not backed up. The tracked `data/beszel/config.yml` is authoritative
for the Hub's system list: add future systems there, because systems created only in the UI are
removed on Hub restart. The Hub's database, key, and other runtime files remain ignored in
`data/beszel` beside the tracked YAML. Restart the monitoring stack after editing the YAML. The Hub
is included in `just up`,
`just update-all`, `just health`, and `just validate` with the monitoring stack. `just wire` syncs
the agent key and enables its profile; run `just up` afterward to start the agent and its proxy.

Official documentation: <https://www.beszel.dev/guide/getting-started>
