---
title: Other providers
parent: VPS Setup
nav_order: 2
---

# Other VPS providers

The stack is not tied to a specific host. Choose a VPS with at least **2 vCPU and 4 GB RAM**, a
Debian 12 or Ubuntu LTS image, and a public IPv4 address. Check whether the provider keeps an
automatically assigned IP through stops and rebuilds; if not, reserve a static IP before creating
DNS records. Confirm that the provider supports the container architectures used by the stack.

Before deploying, check that you have:

- SSH key-based access and a provider console or other recovery route.
- A configurable provider firewall, or permission to manage the host firewall with UFW.
- Outbound internet access for pulling images and reaching your Usenet provider.
- A way to open inbound TCP ports `80` and `443` when you deliberately publish services. For the
  Pangolin local-server deployment, also allow UDP `51820` for the Newt site tunnel; UDP `21820`
  is only needed if you enable Pangolin Client Relay. See the
  [Local-server Quickstart](../local-server-quickstart#5-optional-add-public-access-with-pangolin).

If the provider maps a public address to a private VPS address, Traefik binds to the local address
while Cloudflare records use the public address; the
[VPS-only Quickstart](../quickstart) explains the
`PUBLIC_BIND` setting.

Follow the [VPS-only Quickstart](../quickstart) for bootstrap, firewall selection, and deployment.
For Cloudflare DNS records and certificate tokens, see [Cloudflare](../cloudflare). The
[Oracle Cloud guide](oracle-cloud) shows one provider-specific setup and recovery flow.
