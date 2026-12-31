#!/usr/bin/env python3
"""Run the repository's restic backup operations in a container."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

from .common import ROOT, ScriptError, capture, run


IMAGE = os.environ.get("RESTIC_IMAGE", "restic/restic:0.19.1")
ENV_FILE = ROOT / ".env.restic"
CACHE_VOLUME = "restic-cache:/root/.cache/restic"
SERVICE_UNIT = "/etc/systemd/system/kickstarrt-restic-backup.service"
TIMER_UNIT = "/etc/systemd/system/kickstarrt-restic-backup.timer"
DEFAULT_SCHEDULE = "*-*-* 02:00:00"
BACKUP_HOST = "kickstarrt"
# Rebuildable caches/logs/blobs that are large and churn-heavy. Keep DBs, config,
# stacks/*/.env, and other runtime state needed to recover the working tree.
# `**` matches any number of path components (restic-specific extension).
BACKUP_EXCLUDES = [
    "/repo/data/**/cache",
    "/repo/data/jellyfin/modcache",
    "/repo/data/**/log",
    "/repo/data/**/logs",
    "/repo/data/**/transcodes",
    "/repo/data/**/trickplay",
    "/repo/data/recyclarr/resources/config-templates/git",
    "/repo/data/recyclarr/resources/trash-guides/git",
]


def env_value(key: str) -> str:
    if not ENV_FILE.is_file():
        raise ScriptError("no .env.restic - configure restic first")
    prefix = f"{key}="
    value = ""
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith(prefix):
            value = line.split("=", 1)[1].strip()
    return value.strip("'\"")


def require_config() -> None:
    env_value("RESTIC_REPOSITORY")
    env_value("RESTIC_PASSWORD")


def restic_command(
    *args: str,
    repo_mount: str | None = None,
    read_only: bool = False,
    use_cache: bool = True,
    read_only_container: bool = False,
) -> list[str]:
    command = ["docker", "run", "--rm"]
    if read_only_container:
        command.extend(
            [
                # Health queries must still work after `just clean` prunes images.
                "--pull=missing",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=64m",
            ]
        )
    command.extend(
        ["--env-file", str(ENV_FILE), "-v", "/etc/localtime:/etc/localtime:ro"]
    )
    if use_cache:
        command.extend(["-v", CACHE_VOLUME])
    if repo_mount:
        mount = f"{repo_mount}:/repo{':ro' if read_only else ''}"
        command.extend(["-v", mount])
    command.extend([IMAGE, *args])
    return command


def restic(*args: str, repo_mount: str | None = None, read_only: bool = False) -> None:
    run(
        restic_command(*args, repo_mount=repo_mount, read_only=read_only),
        f"restic {' '.join(args)}",
    )


def repository_initialized() -> bool:
    command = restic_command("snapshots")
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise ScriptError(f"could not check restic repository: {exc}") from exc
    if result.returncode == 0:
        return True
    if result.returncode == 10:
        return False
    detail = result.stderr.strip() or result.stdout.strip() or "command failed"
    raise ScriptError(f"could not check restic repository: {detail}")


def initialize_repository_if_needed() -> bool:
    if repository_initialized():
        return False
    print("initializing restic repository ...")
    restic("init")
    return True


def backup_init() -> None:
    require_config()
    repository = env_value("RESTIC_REPOSITORY")
    if not initialize_repository_if_needed():
        print(f"repository already initialized at {repository}")


def backup() -> None:
    require_config()
    initialize_repository_if_needed()
    # A run killed during prune can leave an exclusive lock that would block the
    # next backup forever, because prune only runs after a successful backup.
    restic("unlock")
    exclude_args = [
        arg for pattern in BACKUP_EXCLUDES for arg in ("--exclude", pattern)
    ]
    restic(
        "backup",
        "--host",
        BACKUP_HOST,
        # Parent lookup by path, not host: snapshots written by older runs used
        # a random container hostname and would otherwise never be a parent.
        "--group-by",
        "paths",
        *exclude_args,
        "/repo",
        repo_mount=str(ROOT),
        read_only=True,
    )


def backup_list() -> None:
    require_config()
    restic("snapshots")


def backup_check() -> None:
    require_config()
    restic("check")


def latest_snapshot_time() -> datetime | None:
    """Return the newest snapshot timestamp without changing the repo or local cache."""
    require_config()
    command = restic_command(
        "--no-cache",
        "--no-lock",
        "--json",
        "snapshots",
        "--latest",
        "1",
        use_cache=False,
        read_only_container=True,
    )
    try:
        snapshots = json.loads(capture(command, "Restic snapshot query", timeout=45))
        if not snapshots:
            return None
        # Restic's --latest applies per host and path, so select the newest across
        # the resulting groups rather than assuming the first result is newest.
        times = [
            datetime.fromisoformat(snapshot["time"].replace("Z", "+00:00"))
            for snapshot in snapshots
        ]
        return max(times)
    except (ScriptError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ScriptError(
            "Restic snapshot query failed or returned invalid data; "
            "try `just backup-list` for details"
        ) from exc


def backup_prune() -> None:
    require_config()
    # Clear locks from an interrupted run (for example a host reboot). Restic
    # only treats a lock as stale after its threshold, so a live backup is safe.
    restic("unlock")
    keep_args: list[str] = []
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"RESTIC_KEEP_([A-Z]+)=([0-9]+)", line)
        if match and int(match.group(2)) > 0:
            keep_args.extend([f"--keep-{match.group(1).lower()}", match.group(2)])
    # Group by paths, not host: older snapshots were written under a random
    # container hostname per run, and grouping by host would keep one snapshot
    # from every run forever. Grouping by paths lets --keep-daily collapse them.
    restic("forget", "--prune", "--group-by", "paths", *keep_args)


def backup_restore(snapshot: str) -> None:
    require_config()
    print("previewing what the restore would change (dry run; nothing is written) ...")
    restic(
        "restore",
        snapshot,
        "--target",
        "/",
        "--dry-run",
        "-vv",
        repo_mount=str(ROOT),
        read_only=True,
    )
    print()
    print(
        f"Files not in the snapshot are kept; the rest get overwritten in place. Restore {snapshot} into {ROOT}/? ",
        end="",
        flush=True,
    )
    try:
        confirmation = input()
    except EOFError:
        confirmation = ""
    if confirmation.lower() not in {"y", "yes"}:
        print("aborted - nothing was restored.")
        raise ScriptError("restore aborted")
    print()
    print(f"restoring {snapshot} into {ROOT}/ ...")
    restic("restore", snapshot, "--target", "/", repo_mount=str(ROOT))


def write_unit(path: str, content: str) -> None:
    try:
        result = subprocess.run(
            ["sudo", "tee", path],
            input=content,
            text=True,
            stdout=subprocess.DEVNULL,
            check=False,
        )
    except OSError as exc:
        raise ScriptError(f"could not write {path}: {exc}") from exc
    if result.returncode:
        raise ScriptError(f"could not write {path}")


def backup_schedule(calendar: str) -> None:
    if shutil.which("systemctl") is None:
        print(
            "no systemd (systemctl not found) - run the backup via cron instead, e.g.:"
        )
        print(
            f"  0 2 * * * cd '{ROOT}' && $(command -v just || echo 'just') backup && $(command -v just || echo 'just') backup-prune"
        )
        print("(or your NAS scheduler; see docs/maintenance.md)")
        raise ScriptError("systemd is unavailable")
    if shutil.which("sudo") is None:
        raise ScriptError("sudo not found - install sudo or run these commands as root")
    if shutil.which("just") is None:
        raise ScriptError("'just' not on PATH - install just before scheduling")
    require_config()

    just_bin = shutil.which("just")
    print(
        "Backup timer\n"
        f"  Command : {just_bin} backup && {just_bin} backup-prune\n"
        f"  Workdir : {ROOT}\n"
        f"  Schedule: {calendar}\n"
        "  Behavior: prune runs only after a successful backup\n"
        f"  Units   : {TIMER_UNIT}\n"
        f"            {SERVICE_UNIT}"
    )
    try:
        confirmation = input("Proceed? [y/N] ")
    except EOFError:
        confirmation = ""
    if confirmation.lower() not in {"y", "yes"}:
        raise ScriptError("aborted")

    service = "\n".join(
        [
            "[Unit]",
            "Description=Restic backup of the media repo",
            "After=network-online.target",
            "Wants=network-online.target",
            "",
            "[Service]",
            "Type=oneshot",
            f"WorkingDirectory={ROOT}",
            f"ExecStart={just_bin} backup",
            f"ExecStart={just_bin} backup-prune",
            "",
        ]
    )
    timer = "\n".join(
        [
            "[Unit]",
            "Description=Run the restic repo backup daily",
            "",
            "[Timer]",
            f"OnCalendar={calendar}",
            "Persistent=true",
            "Unit=kickstarrt-restic-backup.service",
            "",
            "[Install]",
            "WantedBy=timers.target",
            "",
        ]
    )
    write_unit(SERVICE_UNIT, service)
    write_unit(TIMER_UNIT, timer)
    run(["sudo", "systemctl", "daemon-reload"], "reload systemd")
    run(
        ["sudo", "systemctl", "enable", "kickstarrt-restic-backup.timer"],
        "enable backup timer",
    )
    # enable --now is a no-op when the timer is already active, which would
    # leave an old OnCalendar in effect. Restart so the new schedule is loaded.
    run(
        ["sudo", "systemctl", "restart", "kickstarrt-restic-backup.timer"],
        "restart backup timer",
    )
    print(
        "\ninstalled kickstarrt-restic-backup.{service,timer} - timer enabled and active; each run backs up then prunes."
    )
    run(
        ["systemctl", "list-timers", "kickstarrt-restic-backup.timer", "--no-pager"],
        "list backup timer",
    )
    print("remove it later with 'just backup-unschedule'.")


def backup_unschedule() -> None:
    if shutil.which("systemctl") is None:
        print("no systemd - nothing to uninstall")
        return
    if shutil.which("sudo") is None:
        raise ScriptError("sudo not found - run these commands as root")
    subprocess.run(
        ["sudo", "systemctl", "disable", "--now", "kickstarrt-restic-backup.timer"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    subprocess.run(
        ["sudo", "systemctl", "reset-failed", "kickstarrt-restic-backup.timer"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    run(["sudo", "rm", "-f", TIMER_UNIT, SERVICE_UNIT], "remove backup units")
    run(["sudo", "systemctl", "daemon-reload"], "reload systemd")
    print("removed kickstarrt-restic-backup.{timer,service} and stopped the timer.")


def main(argv: list[str]) -> int:
    if not argv:
        raise ScriptError("missing backup operation")
    operation = argv[0]
    if operation == "init":
        backup_init()
    elif operation == "backup":
        backup()
    elif operation == "list":
        backup_list()
    elif operation == "check":
        backup_check()
    elif operation == "prune":
        backup_prune()
    elif operation == "restore":
        backup_restore(argv[1] if len(argv) > 1 else "latest")
    elif operation == "schedule":
        backup_schedule(argv[1] if len(argv) > 1 else DEFAULT_SCHEDULE)
    elif operation == "unschedule":
        backup_unschedule()
    else:
        raise ScriptError(f"unknown backup operation: {operation}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
