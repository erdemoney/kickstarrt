import unittest
from pathlib import Path

from scripts.tailnet_startup import service_content


class TailnetStartupTests(unittest.TestCase):
    def test_service_uses_requested_user_and_checkout_path(self):
        service = service_content("eric", Path("/srv/apps/kickstarrt"))

        self.assertIn("User=eric\n", service)
        self.assertIn("WorkingDirectory=/srv/apps/kickstarrt\n", service)
        self.assertIn(
            "ExecStart=/usr/bin/docker compose -f stacks/traefik/compose.yaml "
            "up -d --remove-orphans traefik\n",
            service,
        )
        self.assertIn("ip -4 -o addr show dev tailscale0", service)

    def test_service_escapes_systemd_specifier_in_checkout_path(self):
        service = service_content("eric", Path("/srv/50% complete/kickstarrt"))

        self.assertIn("WorkingDirectory=/srv/50%% complete/kickstarrt\n", service)


if __name__ == "__main__":
    unittest.main()
