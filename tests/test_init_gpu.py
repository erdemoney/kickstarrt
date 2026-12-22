import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.common import EnvFile, ScriptError
from scripts.init import (
    JELLYFIN_CPU_PATH,
    JELLYFIN_DOCKER_MODS_KEY,
    JELLYFIN_GPU_PATH,
    JELLYFIN_OPENCL_INTEL_MOD,
    configure_jellyfin_device,
    configure_jellyfin_opencl_mod,
    detect_jellyfin_device,
    validate_jellyfin_device,
)


class JellyfinDeviceTests(unittest.TestCase):
    def test_selected_intel_render_node_enables_opencl_mod(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            dri_dir = temp_root / "dri"
            sysfs_root = temp_root / "sysfs"
            dri_dir.mkdir()
            render_node = dri_dir / "renderD128"
            render_node.touch()
            vendor_file = sysfs_root / "renderD128" / "device" / "vendor"
            vendor_file.parent.mkdir(parents=True)
            vendor_file.write_text("0x8086\n", encoding="ascii")
            env = EnvFile(temp_root / ".env")
            env.set("JELLYFIN_DRI_PATH", "/dev/dri/renderD128")
            changes = []

            with patch.object(Path, "is_char_device", return_value=True):
                configure_jellyfin_opencl_mod(
                    env, changes, dri_dir=dri_dir, sysfs_root=sysfs_root
                )

            self.assertEqual(
                env.get(JELLYFIN_DOCKER_MODS_KEY), JELLYFIN_OPENCL_INTEL_MOD
            )
            self.assertIn(JELLYFIN_DOCKER_MODS_KEY, changes)

    def test_selected_amd_render_node_does_not_enable_intel_opencl_mod(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            dri_dir = temp_root / "dri"
            sysfs_root = temp_root / "sysfs"
            dri_dir.mkdir()
            intel_node = dri_dir / "renderD128"
            amd_node = dri_dir / "renderD129"
            intel_node.touch()
            amd_node.touch()
            for node, vendor in ((intel_node, "0x8086"), (amd_node, "0x1002")):
                vendor_file = sysfs_root / node.name / "device" / "vendor"
                vendor_file.parent.mkdir(parents=True)
                vendor_file.write_text(f"{vendor}\n", encoding="ascii")
            env = EnvFile(temp_root / ".env")
            env.set("JELLYFIN_DRI_PATH", "/dev/dri/renderD129")
            env.set(JELLYFIN_DOCKER_MODS_KEY, JELLYFIN_OPENCL_INTEL_MOD)
            changes = []

            with patch.object(Path, "is_char_device", return_value=True):
                configure_jellyfin_opencl_mod(
                    env, changes, dri_dir=dri_dir, sysfs_root=sysfs_root
                )

            self.assertEqual(env.get(JELLYFIN_DOCKER_MODS_KEY), "")
            self.assertIn(JELLYFIN_DOCKER_MODS_KEY, changes)

    def test_cpu_only_selection_clears_previous_opencl_mod(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DRI_PATH", JELLYFIN_CPU_PATH)
            env.set(JELLYFIN_DOCKER_MODS_KEY, JELLYFIN_OPENCL_INTEL_MOD)
            changes = []

            configure_jellyfin_opencl_mod(
                env, changes, dri_dir=Path(temp_dir) / "missing"
            )

            self.assertEqual(env.get(JELLYFIN_DOCKER_MODS_KEY), "")
            self.assertIn(JELLYFIN_DOCKER_MODS_KEY, changes)

    def test_missing_dri_directory_uses_null_device_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(
                detect_jellyfin_device(Path(temp_dir) / "missing"),
                JELLYFIN_CPU_PATH,
            )

    def test_render_node_selects_gpu_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            dri_dir = temp_root / "dri"
            sysfs_root = temp_root / "sysfs"
            dri_dir.mkdir()
            (dri_dir / "card0").touch()
            (dri_dir / "renderD128").touch()
            vendor_file = sysfs_root / "renderD128" / "device" / "vendor"
            vendor_file.parent.mkdir(parents=True)
            vendor_file.write_text("0x8086\n", encoding="ascii")
            with patch.object(
                Path,
                "is_char_device",
                autospec=True,
                side_effect=lambda path: path.name == "renderD128",
            ):
                self.assertEqual(
                    detect_jellyfin_device(dri_dir, sysfs_root),
                    str(dri_dir / "renderD128"),
                )

    def test_amd_render_node_selects_gpu_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            dri_dir = temp_root / "dri"
            sysfs_root = temp_root / "sysfs"
            dri_dir.mkdir()
            render_node = dri_dir / "renderD128"
            render_node.touch()
            vendor_file = sysfs_root / "renderD128" / "device" / "vendor"
            vendor_file.parent.mkdir(parents=True)
            vendor_file.write_text("0x1002\n", encoding="ascii")
            with patch.object(Path, "is_char_device", return_value=True):
                self.assertEqual(
                    detect_jellyfin_device(dri_dir, sysfs_root),
                    str(render_node),
                )

    def test_virtio_render_node_defaults_to_null_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            dri_dir = temp_root / "dri"
            sysfs_root = temp_root / "sysfs"
            dri_dir.mkdir()
            (dri_dir / "renderD128").touch()
            vendor_file = sysfs_root / "renderD128" / "device" / "vendor"
            vendor_file.parent.mkdir(parents=True)
            vendor_file.write_text("0x1af4\n", encoding="ascii")
            with patch.object(Path, "is_char_device", return_value=True):
                self.assertEqual(
                    detect_jellyfin_device(dri_dir, sysfs_root),
                    JELLYFIN_CPU_PATH,
                )

    def test_unknown_vendor_defaults_to_null_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            dri_dir = temp_root / "dri"
            sysfs_root = temp_root / "sysfs"
            dri_dir.mkdir()
            (dri_dir / "renderD128").touch()
            with patch.object(Path, "is_char_device", return_value=True):
                self.assertEqual(
                    detect_jellyfin_device(dri_dir, sysfs_root),
                    JELLYFIN_CPU_PATH,
                )

    def test_card_without_render_node_uses_null_device_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dri_dir = Path(temp_dir)
            (dri_dir / "card0").touch()
            with patch.object(Path, "is_char_device", return_value=False):
                self.assertEqual(
                    detect_jellyfin_device(dri_dir),
                    JELLYFIN_CPU_PATH,
                )

    def test_gpu_choice_requires_detected_render_node(self):
        with self.assertRaises(ScriptError):
            validate_jellyfin_device("/dev/dri", render_node_available=False)

    def test_gpu_choice_can_be_explicit_for_unrecognized_vendor(self):
        self.assertEqual(
            validate_jellyfin_device("/dev/dri", render_node_available=True),
            JELLYFIN_GPU_PATH,
        )

    def test_explicit_render_node_path_is_accepted(self):
        self.assertEqual(
            validate_jellyfin_device("/dev/dri/renderD129", render_node_available=True),
            "/dev/dri/renderD129",
        )

    def test_init_persists_detected_gpu_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value="/dev/dri/renderD128",
                ),
                patch(
                    "scripts.init.jellyfin_render_nodes",
                    return_value=[Path("/dev/dri/renderD128")],
                ),
                patch("scripts.init.prompt", return_value=JELLYFIN_GPU_PATH),
            ):
                configure_jellyfin_device(env, changes)
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), "/dev/dri/renderD128")
            self.assertIn("JELLYFIN_DRI_PATH", changes)

    def test_init_migrates_directory_mapping_to_detected_render_node(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DRI_PATH", JELLYFIN_GPU_PATH)
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value="/dev/dri/renderD128",
                ),
                patch(
                    "scripts.init.jellyfin_render_nodes",
                    return_value=[Path("/dev/dri/renderD128")],
                ),
                patch("scripts.init.prompt") as prompt,
            ):
                configure_jellyfin_device(env, changes)
            prompt.assert_not_called()
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), "/dev/dri/renderD128")
            self.assertIn("JELLYFIN_DRI_PATH", changes)

    def test_init_skips_prompt_and_defaults_to_null_path_without_gpu(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_CPU_PATH,
                ),
                patch("scripts.init.jellyfin_render_nodes", return_value=[]),
                patch("scripts.init.prompt") as prompt,
            ):
                configure_jellyfin_device(env, changes)
            prompt.assert_not_called()
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), JELLYFIN_CPU_PATH)
            self.assertIn("JELLYFIN_DRI_PATH", changes)

    def test_force_skips_prompt_without_render_node_and_disables_old_gpu_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DRI_PATH", JELLYFIN_GPU_PATH)
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_CPU_PATH,
                ),
                patch("scripts.init.jellyfin_render_nodes", return_value=[]),
                patch("scripts.init.prompt") as prompt,
            ):
                configure_jellyfin_device(env, changes, force=True)
            prompt.assert_not_called()
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), JELLYFIN_CPU_PATH)
            self.assertIn("JELLYFIN_DRI_PATH", changes)

    def test_init_defaults_to_none_for_unrecognized_render_node(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_CPU_PATH,
                ),
                patch(
                    "scripts.init.jellyfin_render_nodes",
                    return_value=[Path("/dev/dri/renderD128")],
                ),
                patch(
                    "scripts.init.prompt",
                    side_effect=lambda _details, **kwargs: kwargs["validator"](
                        kwargs["default"]
                    ),
                ) as prompt,
            ):
                configure_jellyfin_device(env, changes)
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), JELLYFIN_CPU_PATH)
            self.assertEqual(prompt.call_args.kwargs["default"], "none")

    def test_init_keeps_explicit_cpu_choice_when_gpu_is_available(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DRI_PATH", JELLYFIN_CPU_PATH)
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value="/dev/dri/renderD128",
                ),
                patch(
                    "scripts.init.jellyfin_render_nodes",
                    return_value=[Path("/dev/dri/renderD128")],
                ),
                patch("scripts.init.prompt") as prompt,
            ):
                configure_jellyfin_device(env, changes)
            prompt.assert_not_called()
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), JELLYFIN_CPU_PATH)

    def test_init_offers_to_disable_previous_unsupported_gpu_choice(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DRI_PATH", JELLYFIN_GPU_PATH)
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value=JELLYFIN_CPU_PATH,
                ),
                patch(
                    "scripts.init.jellyfin_render_nodes",
                    return_value=[Path("/dev/dri/renderD128")],
                ),
                patch("scripts.init.confirm", return_value=True),
            ):
                configure_jellyfin_device(env, changes)
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), JELLYFIN_CPU_PATH)
            self.assertIn("JELLYFIN_DRI_PATH", changes)

    def test_force_reselects_path_when_host_gpu_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = EnvFile(Path(temp_dir) / ".env")
            env.set("JELLYFIN_DRI_PATH", JELLYFIN_CPU_PATH)
            changes = []
            with (
                patch(
                    "scripts.init.detect_jellyfin_device",
                    return_value="/dev/dri/renderD128",
                ),
                patch(
                    "scripts.init.jellyfin_render_nodes",
                    return_value=[Path("/dev/dri/renderD128")],
                ),
                patch("scripts.init.prompt", return_value=JELLYFIN_GPU_PATH),
            ):
                configure_jellyfin_device(env, changes, force=True)
            self.assertEqual(env.get("JELLYFIN_DRI_PATH"), "/dev/dri/renderD128")


if __name__ == "__main__":
    unittest.main()
