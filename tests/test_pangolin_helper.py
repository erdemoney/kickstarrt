import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import pangolin_helper


class PangolinHelperTests(unittest.TestCase):
    def test_pangolin_variant_preserves_current_edition_and_database(self):
        cases = {
            "1.28.3-ee": "1.29.0-ee",
            "1.28.3-ee-postgresql": "1.29.0-ee-postgresql",
            "1.28.3-postgresql": "1.29.0-postgresql",
            "ee-1.27.0": "1.29.0-ee",
            "postgresql-1.27.0": "1.29.0-postgresql",
        }
        for current, expected in cases.items():
            with self.subTest(current=current):
                variant = pangolin_helper.pangolin_variant(current)
                _, separator, suffix = variant.partition("-")
                updated = f"1.29.0{'-' + suffix if separator else ''}"
                self.assertEqual(updated, expected)

    def test_next_pangolin_release_advances_one_stable_release(self):
        releases = [
            {"tag_name": "v1.30.0", "draft": False, "prerelease": False},
            {"tag_name": "v1.29.0", "draft": False, "prerelease": False},
            {"tag_name": "v1.28.3", "draft": False, "prerelease": False},
            {"tag_name": "v1.31.0-beta.1", "draft": False, "prerelease": True},
        ]
        with patch.object(pangolin_helper, "github_api_json", return_value=releases):
            self.assertEqual(
                pangolin_helper.next_pangolin_tag("1.28.3-ee"), "1.29.0"
            )

    def test_replace_service_image_updates_only_requested_service(self):
        compose = (
            "services:\n"
            "  pangolin:\n"
            "    image: docker.io/fosrl/pangolin:1.28.3-ee # pinned\n"
            "  gerbil:\n"
            "    image: docker.io/fosrl/gerbil:1.6.0\n"
            "  traefik:\n"
            '    image: "docker.io/traefik:v3.7.20"\n'
        )

        updated, old, new = pangolin_helper.replace_service_image(
            compose, "pangolin", "1.29.0", pangolin=True
        )

        self.assertEqual(old, "docker.io/fosrl/pangolin:1.28.3-ee")
        self.assertEqual(new, "docker.io/fosrl/pangolin:1.29.0-ee")
        self.assertIn("image: docker.io/fosrl/pangolin:1.29.0-ee # pinned", updated)
        self.assertIn("image: docker.io/fosrl/gerbil:1.6.0", updated)
        self.assertIn('image: "docker.io/traefik:v3.7.20"', updated)

    def test_replace_traefik_and_badger_versions_preserves_formatting(self):
        compose = (
            "services:\n"
            "  traefik:\n"
            "    image: docker.io/traefik:v3.7.20\n"
        )
        updated_compose, _, image = pangolin_helper.replace_service_image(
            compose, "traefik", "3.8.0"
        )
        self.assertEqual(image, "docker.io/traefik:v3.8.0")
        self.assertIn("traefik:v3.8.0", updated_compose)

        traefik_config = (
            "experimental:\n"
            "  plugins:\n"
            "    badger:\n"
            '      moduleName: "github.com/fosrl/badger"\n'
            '      version: "v1.7.0" # old\n'
            "log:\n"
            '  level: "INFO"\n'
        )
        updated, old, new = pangolin_helper.replace_badger_version(
            traefik_config, "1.8.0"
        )
        self.assertEqual((old, new), ("v1.7.0", "v1.8.0"))
        self.assertIn('version: "v1.8.0" # old', updated)
        self.assertIn('level: "INFO"', updated)

    def test_backup_captures_whole_install_tree_with_private_archive(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            install = root / "pangolin"
            backup_dir = root / "backups"
            (install / "config" / "db").mkdir(parents=True)
            (install / "docker-compose.yml").write_text("services: {}\n")
            (install / "config" / "db" / "pangolin.db").write_bytes(b"database")

            archive = pangolin_helper.create_backup(install, backup_dir)

            self.assertEqual(archive.parent, backup_dir)
            self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
            self.assertEqual(backup_dir.stat().st_mode & 0o777, 0o700)
            with tarfile.open(archive, "r:gz") as backup:
                self.assertEqual(
                    set(backup.getnames()),
                    {
                        "pangolin",
                        "pangolin/docker-compose.yml",
                        "pangolin/config",
                        "pangolin/config/db",
                        "pangolin/config/db/pangolin.db",
                    },
                )

    def test_prune_preview_and_delete_only_managed_archives(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            backup_dir = Path(temp_dir)
            names = [
                f"pangolin-helper-update-2026010{day}T000000Z.tar.gz"
                for day in range(1, 4)
            ]
            for name in names:
                (backup_dir / name).touch()
            manual = backup_dir / "pangolin-helper-manual-20260104T000000Z.tar.gz"
            manual.touch()
            unrelated = backup_dir / "manual-backup.tar.gz"
            unrelated.touch()

            with patch("builtins.print") as print_mock:
                preview = pangolin_helper.prune_backups(
                    backup_dir, 2, delete=False, kind="update"
                )

            self.assertEqual([path.name for path in preview], [names[0]])
            self.assertTrue((backup_dir / names[0]).exists())
            self.assertTrue(manual.exists())
            print_mock.assert_any_call(
                "Run `pangolin-helper backup prune --yes` to remove these archives."
            )

            removed = pangolin_helper.prune_backups(
                backup_dir, 2, delete=True, kind="update"
            )
            self.assertEqual([path.name for path in removed], [names[0]])
            self.assertFalse((backup_dir / names[0]).exists())
            self.assertTrue(manual.exists())
            self.assertTrue(unrelated.exists())

    def test_backup_directory_cannot_be_inside_install(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            install = root / "pangolin"
            install.mkdir()
            with self.assertRaisesRegex(
                pangolin_helper.PangolinError, "must be outside"
            ):
                pangolin_helper.backup_directory(install / "backups", install)

    def test_backup_refuses_to_make_an_existing_shared_directory_private(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            install = root / "pangolin"
            install.mkdir()
            backup_dir = root / "backups"
            backup_dir.mkdir(mode=0o755)
            backup_dir.chmod(0o755)

            with self.assertRaisesRegex(
                pangolin_helper.PangolinError, "must be private"
            ):
                pangolin_helper.create_backup(install, backup_dir)

            self.assertEqual(backup_dir.stat().st_mode & 0o777, 0o755)

    def test_backup_prune_cli_defaults_to_preview(self):
        args = pangolin_helper.build_parser().parse_args(
            ["backup", "prune", "--dry-run"]
        )
        self.assertEqual(args.action, "prune")
        self.assertFalse(args.yes)
        self.assertTrue(args.dry_run)

    def test_update_dry_run_fetches_plan_without_touching_install(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install = Path(temp_dir)
            compose_path = install / "docker-compose.yml"
            compose_path.write_text(
                "services:\n"
                "  pangolin:\n"
                "    image: docker.io/fosrl/pangolin:1.28.3-ee\n"
                "  gerbil:\n"
                "    image: docker.io/fosrl/gerbil:1.6.0\n"
                "  traefik:\n"
                "    image: docker.io/traefik:v3.7.20\n"
            )
            config_path = install / "config/traefik/traefik_config.yml"
            config_path.parent.mkdir(parents=True)
            config_path.write_text(
                "experimental:\n"
                "  plugins:\n"
                "    badger:\n"
                "      version: v1.7.0\n"
            )
            args = pangolin_helper.build_parser().parse_args(
                ["update", "--install-dir", str(install), "--dry-run"]
            )

            def releases(url):
                if "/fosrl/pangolin/releases?" in url:
                    return [
                        {"tag_name": "v1.29.0", "draft": False, "prerelease": False},
                        {"tag_name": "v1.28.3", "draft": False, "prerelease": False},
                    ]
                if "/fosrl/gerbil/" in url:
                    return {"tag_name": "v1.7.0", "draft": False, "prerelease": False}
                if "/traefik/traefik/" in url:
                    return {"tag_name": "v3.8.0", "draft": False, "prerelease": False}
                if "/fosrl/badger/" in url:
                    return {"tag_name": "v1.8.0", "draft": False, "prerelease": False}
                self.fail(f"unexpected release URL {url}")

            with (
                patch.object(pangolin_helper, "require_root"),
                patch.object(pangolin_helper, "github_api_json", side_effect=releases),
                patch.object(pangolin_helper, "run") as run_mock,
                patch("builtins.print"),
            ):
                args.handler(args)

            self.assertIn("pangolin:1.28.3-ee", compose_path.read_text())
            self.assertIn("version: v1.7.0", config_path.read_text())
            run_mock.assert_not_called()

    def test_backup_archive_retention_ignores_symlinks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            backup_dir = Path(temp_dir)
            managed = backup_dir / "pangolin-helper-update-20260101T000000Z.tar.gz"
            managed.touch()
            symlink = backup_dir / "pangolin-helper-update-20260102T000000Z.tar.gz"
            try:
                symlink.symlink_to(managed)
            except OSError:
                self.skipTest("symlinks are unavailable")
            self.assertEqual(pangolin_helper.list_managed_backups(backup_dir), [managed])

    def test_project_install_flags_preseed_upstream_installer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = Path(temp_dir) / "pangolin"
            args = pangolin_helper.build_parser().parse_args(
                [
                    "install",
                    "--install-dir",
                    str(install_dir),
                    "--domain",
                    "example.com",
                    "--email",
                    "admin@example.com",
                ]
            )
            with (
                patch.object(pangolin_helper, "require_root"),
                patch.object(pangolin_helper, "confirm", return_value=True),
                patch.object(pangolin_helper, "operation_lock"),
                patch.object(pangolin_helper, "launch_upstream_installer") as launch,
                patch("builtins.print"),
            ):
                args.handler(args)

            flags = launch.call_args.args[1]
            self.assertIn("--enterprise=true", flags)
            self.assertIn("--postgres=false", flags)
            self.assertIn("--gerbil=true", flags)
            self.assertIn("--ipv6=false", flags)
            self.assertIn("--maxmind=true", flags)
            self.assertIn("--crowdsec", flags)
            self.assertIn("--base-domain=example.com", flags)
            self.assertIn("--dashboard-domain=pangolin.example.com", flags)
            self.assertIn("--letsencrypt-email=admin@example.com", flags)

    def test_declining_project_defaults_runs_upstream_installer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            install_dir = Path(temp_dir) / "pangolin"
            args = pangolin_helper.build_parser().parse_args(
                [
                    "install",
                    "--install-dir",
                    str(install_dir),
                    "--domain",
                    "example.com",
                    "--email",
                    "admin@example.com",
                ]
            )
            with (
                patch.object(pangolin_helper, "require_root"),
                patch.object(pangolin_helper, "confirm", return_value=False),
                patch.object(pangolin_helper, "operation_lock"),
                patch.object(pangolin_helper, "launch_upstream_installer") as launch,
                patch("builtins.print"),
            ):
                args.handler(args)

            launch.assert_called_once_with(
                install_dir.absolute(), ["--install-dir", str(install_dir.absolute())]
            )

    def test_installer_flag_check_fails_before_using_removed_options(self):
        result = subprocess.CompletedProcess(
            args=["installer", "--help"],
            returncode=0,
            stdout="-base-domain string\n-letsencrypt-email string\n",
            stderr="",
        )
        with patch.object(pangolin_helper.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(pangolin_helper.PangolinError, "--enterprise"):
                pangolin_helper.verify_installer_flags(
                    Path("installer"),
                    ["--base-domain=example.com", "--enterprise=true"],
                    Path("."),
                )


if __name__ == "__main__":
    unittest.main()
