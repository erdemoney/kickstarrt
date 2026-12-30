import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import health


class JellyfinOpenCLHealthTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.env_file = Path(self.temp_dir.name) / ".env"
        self.env_file.write_text(
            "JELLYFIN_DOCKER_MODS=linuxserver/mods:jellyfin-opencl-intel\n"
            "JELLYFIN_DRI_PATH=/dev/dri/renderD128\n",
            encoding="utf-8",
        )

    def test_skips_when_intel_opencl_mod_is_not_configured(self):
        self.env_file.write_text(
            "JELLYFIN_DOCKER_MODS=\nJELLYFIN_DRI_PATH=/dev/null\n",
            encoding="utf-8",
        )
        results = []

        with (
            patch.object(health, "MEDIA_SERVER_ENV_FILE", self.env_file),
            patch.object(health, "command_output") as command_output,
        ):
            health.check_jellyfin_opencl(results)

        self.assertEqual(results, [])
        command_output.assert_not_called()

    def test_reports_opencl_available_when_ffmpeg_probe_succeeds(self):
        results = []
        expected_command = (
            "docker",
            "exec",
            "jellyfin",
            "/usr/lib/jellyfin-ffmpeg/ffmpeg",
            "-hide_banner",
            "-v",
            "error",
            "-init_hw_device",
            "vaapi=va:/dev/dri/renderD128,driver=iHD",
            "-init_hw_device",
            "opencl=ocl@va",
            "-f",
            "lavfi",
            "-i",
            "color=size=16x16:rate=1",
            "-frames:v",
            "1",
            "-f",
            "null",
            "-",
        )

        with (
            patch.object(health, "MEDIA_SERVER_ENV_FILE", self.env_file),
            patch.object(health, "command_output", return_value=(True, "")) as probe,
        ):
            health.check_jellyfin_opencl(results)

        probe.assert_called_once_with(expected_command, timeout=15)
        self.assertEqual(
            results, [("Jellyfin Intel OpenCL", health.OK, "Intel OpenCL available")]
        )

    def test_reports_probe_error(self):
        results = []

        with (
            patch.object(health, "MEDIA_SERVER_ENV_FILE", self.env_file),
            patch.object(
                health,
                "command_output",
                return_value=(False, "No OpenCL platforms"),
            ),
        ):
            health.check_jellyfin_opencl(results)

        self.assertEqual(
            results, [("Jellyfin Intel OpenCL", health.FAIL, "No OpenCL platforms")]
        )

    def test_fails_when_mod_is_enabled_without_a_render_device(self):
        self.env_file.write_text(
            "JELLYFIN_DOCKER_MODS=linuxserver/mods:jellyfin-opencl-intel\n"
            "JELLYFIN_DRI_PATH=/dev/null\n",
            encoding="utf-8",
        )
        results = []

        with (
            patch.object(health, "MEDIA_SERVER_ENV_FILE", self.env_file),
            patch.object(health, "command_output") as command_output,
        ):
            health.check_jellyfin_opencl(results)

        self.assertEqual(
            results,
            [
                (
                    "Jellyfin Intel OpenCL",
                    health.FAIL,
                    "Intel OpenCL mod is enabled but no render device is configured",
                )
            ],
        )
        command_output.assert_not_called()


if __name__ == "__main__":
    unittest.main()
