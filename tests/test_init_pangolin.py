import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.common import EnvFile, ScriptError
from scripts.init import (
    NEWT_SECRET_PROMPT,
    configure_pangolin,
    prompt,
    valid_deployment_mode,
    valid_pangolin_endpoint,
)


class PangolinInitTests(unittest.TestCase):
    def test_deployment_mode_validation(self):
        self.assertEqual(valid_deployment_mode("VPS"), "vps-only")
        self.assertEqual(valid_deployment_mode("local"), "local")
        with self.assertRaises(ScriptError):
            valid_deployment_mode("cloud")

    def test_pangolin_endpoint_validation(self):
        self.assertEqual(
            valid_pangolin_endpoint("https://Pangolin.example.com/"),
            "https://pangolin.example.com",
        )
        for endpoint in (
            "http://pangolin.example.com",
            "https://pangolin.example.com/path",
            "https://user:password@pangolin.example.com",
            "pangolin.example.com",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ScriptError):
                valid_pangolin_endpoint(endpoint)

    def test_local_mode_sets_profile_and_prompts_for_site_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            media = EnvFile(Path(temp_dir) / ".env")
            changes = []
            answers = {
                "Pangolin endpoint": "https://pangolin.example.com",
                "Pangolin site ID": "site-id",
                "Pangolin site secret": "site-secret",
            }
            labels = []

            def answer(details, _current="", **kwargs):
                labels.append(details.label)
                if details.label.startswith("Deployment mode"):
                    return "local"
                if details.label == "Pangolin site secret":
                    self.assertTrue(kwargs["secret"])
                return kwargs["validator"](answers[details.label])

            with patch("scripts.init.prompt", side_effect=answer):
                configure_pangolin(media, changes, force=False)

            self.assertEqual(media.get("COMPOSE_PROFILES"), "pangolin")
            self.assertEqual(
                media.get("PANGOLIN_ENDPOINT"), "https://pangolin.example.com"
            )
            self.assertEqual(media.get("NEWT_ID"), "site-id")
            self.assertEqual(media.get("NEWT_SECRET"), "site-secret")
            self.assertEqual(
                labels,
                [
                    "Deployment mode (vps-only or local)",
                    "Pangolin endpoint",
                    "Pangolin site ID",
                    "Pangolin site secret",
                ],
            )
            self.assertEqual(
                changes,
                ["COMPOSE_PROFILES", "PANGOLIN_ENDPOINT", "NEWT_ID", "NEWT_SECRET"],
            )

    def test_vps_mode_unsets_profile_without_prompting_for_credentials(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            media = EnvFile(Path(temp_dir) / ".env")
            media.set("COMPOSE_PROFILES", "pangolin")
            media.set("NEWT_SECRET", "keep-existing-private-value")
            changes = []

            with patch("scripts.init.prompt", return_value="vps-only") as prompt_mock:
                configure_pangolin(media, changes, force=False)

            prompt_mock.assert_called_once()
            self.assertFalse(media.contains("COMPOSE_PROFILES"))
            self.assertEqual(media.get("NEWT_SECRET"), "keep-existing-private-value")
            self.assertEqual(changes, ["COMPOSE_PROFILES"])

    def test_local_mode_keeps_complete_configuration_without_reprompting(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            media = EnvFile(Path(temp_dir) / ".env")
            for key, value in (
                ("COMPOSE_PROFILES", "pangolin"),
                ("PANGOLIN_ENDPOINT", "https://pangolin.example.com"),
                ("NEWT_ID", "site-id"),
                ("NEWT_SECRET", "site-secret"),
            ):
                media.set(key, value)
            changes = []

            with patch("scripts.init.prompt", return_value="local") as prompt_mock:
                configure_pangolin(media, changes, force=False)

            prompt_mock.assert_called_once()
            self.assertEqual(changes, [])

    def test_secret_prompt_never_displays_existing_secret(self):
        with patch("scripts.init.getpass.getpass", return_value="") as getpass_mock:
            result = prompt(
                NEWT_SECRET_PROMPT,
                current="private-site-secret",
                secret=True,
                validator=lambda value: value,
            )
        prompt_text = getpass_mock.call_args.args[0]
        self.assertIn("[configured]", prompt_text)
        self.assertNotIn("private-site-secret", prompt_text)
        self.assertEqual(result, "private-site-secret")


if __name__ == "__main__":
    unittest.main()
