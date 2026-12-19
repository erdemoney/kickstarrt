import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.common import EnvFile, ScriptError
from scripts.init import (
    JELLYFIN_DUMMY_DEVICE,
    JELLYFIN_GPU_DEVICE,
    configure_jellyfin_device,
    detect_jellyfin_device,
    validate_jellyfin_device,
)


class JellyfinDeviceTests(unittest.TestCase):
    def test_missing_dri_directory_uses_dummy_mapping(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(
                detect_jellyfin_device(Path(temp_dir) / "missing"),
                JELLYFIN_DUMMY_DEVICE,
            )

    def test_render_node_selects_gpu_mapping(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dri_dir = Path(temp_dir)
            (dri_dir / "card0").touch()
            (dri_dir / "renderD128").touch()
            with patch.object(
                Path,
                "is_char_device",
                autospec=True,
                side_effect=lambda path: path.name == "renderD128",
            ):
                self.assertEqual(
                    detect_jellyfin_device(dri_dir),
                    JELLYFIN_GPU_DEVICE,
                )

    def test_card_without_render_node_uses_dummy_mapping(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dri_dir = Path(temp_dir)
            (dri_dir / "card0").touch()
            with patch.object(Path, "is_char_device", return_value=False):
                self.assertEqual(
                    detect_jellyfin_device(dri_dir),
                    JELLYFIN_DUMMY_DEVICE,
                )

    def test_gpu_choice_requires_detected_render_node(self):
        with self.assertRaises(ScriptError):
            validate_jellyfin_device("/dev/dri", JELLYFIN_DUMMY_DEVICE)

    def test_init_persists_detected_gpu_mapping(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_GPU_DEVICE,
                ),
                patch("scripts.init.prompt", return_value=JELLYFIN_GPU_DEVICE),
            ):
                configure_jellyfin_device(env, changes)
            self.assertEqual(env.get("JELLYFIN_DEVICE_MAP"), JELLYFIN_GPU_DEVICE)
            self.assertIn("JELLYFIN_DEVICE_MAP", changes)

    def test_init_defaults_to_dummy_mapping_without_gpu(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_DUMMY_DEVICE,
                ),
                patch(
                    "scripts.init.prompt",
                    side_effect=lambda _details, **kwargs: kwargs["validator"](
                        kwargs["default"]
                    ),
                ),
            ):
                configure_jellyfin_device(env, changes)
            self.assertEqual(env.get("JELLYFIN_DEVICE_MAP"), JELLYFIN_DUMMY_DEVICE)

    def test_init_keeps_explicit_cpu_choice_when_gpu_is_available(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DEVICE_MAP", JELLYFIN_DUMMY_DEVICE)
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_GPU_DEVICE,
                ),
                patch("scripts.init.prompt") as prompt,
            ):
                configure_jellyfin_device(env, changes)
            prompt.assert_not_called()
            self.assertEqual(env.get("JELLYFIN_DEVICE_MAP"), JELLYFIN_DUMMY_DEVICE)

    def test_force_reselects_mapping_when_host_gpu_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DEVICE_MAP", JELLYFIN_DUMMY_DEVICE)
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_GPU_DEVICE,
                ),
                patch("scripts.init.prompt", return_value=JELLYFIN_GPU_DEVICE),
            ):
                configure_jellyfin_device(env, changes, force=True)
            self.assertEqual(env.get("JELLYFIN_DEVICE_MAP"), JELLYFIN_GPU_DEVICE)


if __name__ == "__main__":
    unittest.main()
