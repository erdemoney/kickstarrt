import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.common import EnvFile
from scripts.init import configure_public_bind


class PublicBindInitTests(unittest.TestCase):
    def test_defaults_to_detected_route_address(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            traefik = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with patch(
                "scripts.init.detect_public_bind", return_value="192.168.1.20"
            ):
                with patch("scripts.init.prompt") as prompt:
                    configure_public_bind(traefik, changes)

            prompt.assert_not_called()
            self.assertEqual(traefik.get("PUBLIC_BIND"), "192.168.1.20")
            self.assertEqual(changes, ["PUBLIC_BIND"])

    def test_existing_bind_is_preserved_when_different_from_detected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            traefik = EnvFile(Path(temp_dir) / ".env")
            traefik.set("PUBLIC_BIND", "192.168.1.20")
            changes = []
            with (
                patch("scripts.init.detect_public_bind", return_value="192.168.1.21"),
                patch("scripts.init.confirm", return_value=False) as confirm,
            ):
                configure_public_bind(traefik, changes)

            confirm.assert_called_once()
            self.assertEqual(traefik.get("PUBLIC_BIND"), "192.168.1.20")
            self.assertEqual(changes, [])

    def test_accepts_detected_bind_address_change(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            traefik = EnvFile(Path(temp_dir) / ".env")
            traefik.set("PUBLIC_BIND", "192.168.1.20")
            changes = []
            with (
                patch("scripts.init.detect_public_bind", return_value="192.168.1.21"),
                patch("scripts.init.confirm", return_value=True),
            ):
                configure_public_bind(traefik, changes)

            self.assertEqual(traefik.get("PUBLIC_BIND"), "192.168.1.21")
            self.assertEqual(changes, ["PUBLIC_BIND"])

    def test_prompts_when_no_bind_address_can_be_detected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            traefik = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with (
                patch("scripts.init.detect_public_bind", return_value=""),
                patch(
                    "scripts.init.prompt",
                    return_value="192.168.1.20",
                ) as prompt,
            ):
                configure_public_bind(traefik, changes)

            prompt.assert_called_once()
            self.assertEqual(traefik.get("PUBLIC_BIND"), "192.168.1.20")
            self.assertEqual(changes, ["PUBLIC_BIND"])


if __name__ == "__main__":
    unittest.main()
