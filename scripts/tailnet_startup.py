#!/usr/bin/env python3
"""Install the boot-time startup service for tailnet-bound containers."""

from __future__ import annotations

import getpass
import shutil
import subprocess
import sys
from pathlib import Path

from .common import ROOT, ScriptError, run


SERVICE_NAME = "kickstarrt-tailnet"
SERVICE_UNIT = Path(f"/etc/systemd/system/{SERVICE_NAME}.service")
LEGACY_TEMPLATE = Path("/etc/systemd/system/kickstarrt-tailnet@.service")


def service_content(user: str, repo_root: Path = ROOT) -> str:
    """Render a service that waits for Tailscale and starts the bound services."""
    for label, value in (("user", user), ("repository path", str(repo_root))):
        if any(char in value for char in ("\n", "\r", "\x00")):
            raise ScriptError(f"invalid newline or NUL in {label}")

    working_directory = str(repo_root).replace("%", "%%")
    return "\n".join(
        [
            "[Unit]",
            "Description=Start kickstArrt tailnet services",
            "Requires=docker.service tailscaled.service",
            "After=network-online.target docker.service tailscaled.service",
            "Wants=network-online.target",
            "StartLimitIntervalSec=0",
            "",
            "[Service]",
            "Type=oneshot",
            f"User={user}",
            f"WorkingDirectory={working_directory}",
            "ExecStartPre=/bin/sh -c 'until ip -4 -o addr show dev tailscale0 | grep -q \"inet \"; do sleep 1; done'",
            "ExecStart=/usr/bin/docker compose -f stacks/traefik/compose.yaml up -d traefik coredns",
            "TimeoutStartSec=5min",
            "Restart=on-failure",
            "RestartSec=15s",
            "RemainAfterExit=yes",
            "",
            "[Install]",
            "WantedBy=multi-user.target",
            "",
        ]
    )


def write_unit(path: Path, content: str) -> None:
    try:
        result = subprocess.run(
            ["sudo", "tee", str(path)],
            input=content,
            text=True,
            stdout=subprocess.DEVNULL,
            check=False,
        )
    except OSError as exc:
        raise ScriptError(f"could not write {path}: {exc}") from exc
    if result.returncode:
        raise ScriptError(f"could not write {path}")


def stop_legacy_unit(user: str) -> None:
    """Stop the earlier templated unit before replacing it with a generated unit."""
    legacy_instance = f"kickstarrt-tailnet@{user}.service"
    subprocess.run(
        ["sudo", "systemctl", "disable", "--now", legacy_instance],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    subprocess.run(
        ["sudo", "systemctl", "reset-failed", legacy_instance],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    run(("sudo", "rm", "-f", str(LEGACY_TEMPLATE)), "remove legacy tailnet unit")


def install() -> None:
    if shutil.which("systemctl") is None:
        raise ScriptError("systemd is unavailable")
    if shutil.which("sudo") is None:
        raise ScriptError("sudo not found - install sudo before enabling startup")

    user = getpass.getuser()
    content = service_content(user)
    print(
        "Tailnet startup service\n"
        f"  User    : {user}\n"
        f"  Workdir : {ROOT}\n"
        f"  Unit    : {SERVICE_UNIT}"
    )

    stop_legacy_unit(user)
    write_unit(SERVICE_UNIT, content)
    run(("sudo", "systemctl", "daemon-reload"), "reload systemd")
    run(("sudo", "systemctl", "enable", SERVICE_NAME), "enable tailnet startup")
    run(("sudo", "systemctl", "restart", SERVICE_NAME), "start tailnet startup")
    print(f"\ninstalled {SERVICE_NAME}.service - enabled and started")


def main(argv: list[str]) -> int:
    operation = argv[0] if argv else "install"
    if operation != "install":
        raise ScriptError(f"unknown tailnet startup operation: {operation}")
    install()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
