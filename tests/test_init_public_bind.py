import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.common import EnvFile
from scripts.init import configure_public_bind


class PublicBindInitTests(unittest.TestCase):
    def test_local_mode_defaults_to_loopback_without_detection_or_prompt(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            traefik = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with (
                patch("scripts.init.detect_public_bind") as detect,
                patch("scripts.init.prompt") as prompt,
            ):
                configure_public_bind(traefik, changes, local_mode=True)

            detect.assert_not_called()
            prompt.assert_not_called()
            self.assertEqual(traefik.get("PUBLIC_BIND"), "127.0.0.1")
            self.assertEqual(changes, ["PUBLIC_BIND"])

    def test_local_mode_preserves_explicit_lan_bind_without_drift_prompt(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            traefik = EnvFile(Path(temp_dir) / ".env")
            traefik.set("PUBLIC_BIND", "192.168.1.20")
            changes = []
            with (
                patch("scripts.init.detect_public_bind") as detect,
                patch("scripts.init.confirm") as confirm,
            ):
                configure_public_bind(traefik, changes, local_mode=True)

            detect.assert_not_called()
            confirm.assert_not_called()
            self.assertEqual(traefik.get("PUBLIC_BIND"), "192.168.1.20")
            self.assertEqual(changes, [])

    def test_vps_mode_uses_detected_bind_address(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            traefik = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with patch(
                "scripts.init.detect_public_bind", return_value="203.0.113.10"
            ):
                configure_public_bind(traefik, changes, local_mode=False)

            self.assertEqual(traefik.get("PUBLIC_BIND"), "203.0.113.10")
            self.assertEqual(changes, ["PUBLIC_BIND"])


if __name__ == "__main__":
    unittest.main()
