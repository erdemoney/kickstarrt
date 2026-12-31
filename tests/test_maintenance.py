import unittest
from unittest.mock import call, patch

from scripts import maintenance
from scripts.backup import BACKUP_EXCLUDES, IMAGE, restic_command


class MaintenanceTests(unittest.TestCase):
    @patch("scripts.maintenance.run")
    @patch("scripts.maintenance.commit", side_effect=("before", "after"))
    @patch("scripts.maintenance.require_just", return_value="/usr/bin/just")
    @patch("scripts.maintenance.require_clean_tree")
    def test_run_updates_stacks_without_running_health_checks(
        self, _clean_tree, _just, _commit, run
    ):
        maintenance.run_maintenance()

        self.assertEqual(
            run.call_args_list,
            [
                call(("git", "pull", "--ff-only"), "pull latest main branch"),
                call(("/usr/bin/just", "update-all"), "update all stacks"),
            ],
        )

    def test_read_only_restic_query_pulls_image_if_missing(self):
        command = restic_command(
            "--no-cache",
            "--no-lock",
            "snapshots",
            read_only_container=True,
        )

        self.assertIn("--pull=missing", command)
        self.assertIn(IMAGE, command)
        self.assertIn("--read-only", command)

    def test_backup_excludes_jellyfin_mod_cache(self):
        self.assertIn("/repo/data/jellyfin/modcache", BACKUP_EXCLUDES)


if __name__ == "__main__":
    unittest.main()
