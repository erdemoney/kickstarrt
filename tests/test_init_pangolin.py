import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.common import EnvFile
from scripts.init import (
    NEWT_SECRET_PROMPT,
    configure_pangolin,
    prompt,
)


class PangolinInitTests(unittest.TestCase):
    def test_enabling_adapter_sets_profile_and_prompts_for_site_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            media = EnvFile(Path(temp_dir) / ".env")
            media.set("PANGOLIN_ENDPOINT", "https://old.example.com")
            changes = []
            answers = {
                "Pangolin site ID": "site-id",
                "Pangolin site secret": "site-secret",
            }
            labels = []

            def answer(details, _current="", **kwargs):
                labels.append(details.label)
                if details.label == "Pangolin site secret":
                    self.assertTrue(kwargs["secret"])
                return kwargs["validator"](answers[details.label])

            with (
                patch("scripts.init.confirm", return_value=True) as confirm_mock,
                patch("scripts.init.prompt", side_effect=answer),
            ):
                configure_pangolin(media, "example.com", changes, force=False)

            confirm_mock.assert_called_once_with(
                "Enable Pangolin's Newt adapter for this server?", default=False
            )
            self.assertEqual(media.get("COMPOSE_PROFILES"), "pangolin")
            self.assertEqual(
                media.get("PANGOLIN_ENDPOINT"), "https://pangolin.example.com"
            )
            self.assertEqual(media.get("NEWT_ID"), "site-id")
            self.assertEqual(media.get("NEWT_SECRET"), "site-secret")
            self.assertEqual(labels, ["Pangolin site ID", "Pangolin site secret"])
            self.assertEqual(
                changes,
                ["COMPOSE_PROFILES", "PANGOLIN_ENDPOINT", "NEWT_ID", "NEWT_SECRET"],
            )

    def test_disabling_adapter_unsets_profile_without_prompting_for_credentials(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            media = EnvFile(Path(temp_dir) / ".env")
            media.set("COMPOSE_PROFILES", "pangolin")
            media.set("NEWT_SECRET", "keep-existing-private-value")
            changes = []

            with (
                patch("scripts.init.confirm", return_value=False) as confirm_mock,
                patch("scripts.init.prompt") as prompt_mock,
            ):
                configure_pangolin(media, "example.com", changes, force=False)

            confirm_mock.assert_called_once_with(
                "Enable Pangolin's Newt adapter for this server?", default=True
            )
            prompt_mock.assert_not_called()
            self.assertFalse(media.contains("COMPOSE_PROFILES"))
            self.assertEqual(media.get("NEWT_SECRET"), "keep-existing-private-value")
            self.assertEqual(changes, ["COMPOSE_PROFILES"])

    def test_enabled_adapter_keeps_complete_configuration_without_reprompting(self):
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

            with (
                patch("scripts.init.confirm", return_value=True) as confirm_mock,
                patch("scripts.init.prompt") as prompt_mock,
            ):
                configure_pangolin(media, "example.com", changes, force=False)

            confirm_mock.assert_called_once_with(
                "Enable Pangolin's Newt adapter for this server?", default=True
            )
            prompt_mock.assert_not_called()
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
