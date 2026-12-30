#!/usr/bin/env python3
"""Read-only health checks for the host, firewall, and running stacks."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .backup import ENV_FILE as RESTIC_ENV_FILE, latest_snapshot_time
from .common import EnvFile, ROOT, ScriptError, capture
from .stacks import stack_names


OK = "OK"
WARN = "WARN"
FAIL = "FAIL"

DISK_WARN_PERCENT = 80
DISK_FAIL_PERCENT = 90
MEM_AVAIL_WARN_PERCENT = 15
MEM_AVAIL_FAIL_PERCENT = 5
MEM_AVAIL_WARN_MIB = 2048
MEM_AVAIL_FAIL_MIB = 1024
LOAD_WARN_PER_CORE = 1.5
LOAD_FAIL_PER_CORE = 2.5
IO_SOME_WARN_AVG10 = 30.0
IO_SOME_FAIL_AVG10 = 60.0
IO_FULL_WARN_AVG10 = 10.0
IO_FULL_FAIL_AVG10 = 25.0
BACKUP_MAX_AGE_HOURS = 36
MEDIA_SERVER_ENV_FILE = ROOT / "stacks" / "media-server" / ".env"
JELLYFIN_OPENCL_INTEL_MOD = "linuxserver/mods:jellyfin-opencl-intel"


def command_output(
    command: tuple[str, ...], *, timeout: float | None = None
) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        detail = (
            f"command timed out after {timeout:g}s"
            if timeout is not None
            else "command timed out"
        )
        return False, detail
    except OSError as exc:
        return False, str(exc)
    detail = (result.stdout.strip() or result.stderr.strip()).strip()
    return result.returncode == 0, detail


def check_command(
    label: str,
    command: tuple[str, ...],
    results: list[tuple[str, str, str]],
    *,
    success_detail: str | None = "ok",
) -> None:
    if not shutil.which(command[0]):
        results.append((label, FAIL, f"{command[0]} is not installed"))
        return
    ok, detail = command_output(command)
    if ok:
        detail = (
            detail.splitlines()[0]
            if success_detail is None and detail
            else success_detail or "ok"
        )
    else:
        detail = detail[-240:] if detail else "command failed"
    results.append((label, OK if ok else FAIL, detail))


def compose_services(stack: str, results: list[tuple[str, str, str]]) -> None:
    compose = ROOT / "stacks" / stack / "compose.yaml"
    try:
        expected = capture(
            ("docker", "compose", "-f", str(compose), "config", "--services"),
            f"load {stack} services",
        ).splitlines()
        raw = capture(
            ("docker", "compose", "-f", str(compose), "ps", "--format", "json"),
            f"inspect {stack} services",
        )
        if not raw:
            containers = []
        else:
            try:
                containers = json.loads(raw)
            except json.JSONDecodeError:
                containers = [
                    json.loads(line) for line in raw.splitlines() if line.strip()
                ]
        if isinstance(containers, dict):
            containers = [containers]
        by_service = {
            item.get("Service", item.get("Name", "")): item for item in containers
        }
        for service in expected:
            item = by_service.get(service)
            if item is None:
                results.append((f"{stack}/{service}", FAIL, "not running"))
                continue
            state = str(item.get("State", "")).lower()
            health = str(item.get("Health", "")).lower()
            if state != "running" or health in {"unhealthy", "dead"}:
                status = FAIL
            elif health in {"starting"}:
                status = WARN
            else:
                status = OK
            detail = state or "unknown"
            if health:
                detail += f", {health}"
            results.append((f"{stack}/{service}", status, detail))
    except (ScriptError, json.JSONDecodeError) as exc:
        results.append((f"{stack} services", FAIL, str(exc)))


def check_host_firewall(results: list[tuple[str, str, str]]) -> None:
    """Check UFW when selected, without pretending to inspect a provider firewall."""
    if not shutil.which("ufw"):
        results.append(("Host firewall", OK, "UFW not installed (provider mode)"))
        return

    ok, detail = command_output(("sudo", "ufw", "status"))
    if not ok:
        results.append(("Host firewall", FAIL, detail or "cannot read UFW status"))
        return
    if "Status: active" not in detail:
        results.append(("Host firewall", OK, "UFW inactive (provider mode)"))
        return

    results.append(("Host firewall", OK, "UFW active"))
    check_command(
        "Docker firewall gate",
        ("sudo", "ufw-docker", "check"),
        results,
        success_detail="configured",
    )


def check_fuse_mount(results: list[tuple[str, str, str]]) -> None:
    """Check that Jellyfin sees the propagated InfiniDysk FUSE mount."""
    mounted, _ = command_output(
        (
            "docker",
            "exec",
            "jellyfin",
            "sh",
            "-c",
            "grep -Eq ' /mnt/infinidysk/mount .* - fuse[^ ]* ' /proc/self/mountinfo",
        )
    )
    results.append(
        (
            "InfiniDysk FUSE",
            OK if mounted else FAIL,
            "mounted and visible in Jellyfin" if mounted else "not mounted in Jellyfin",
        )
    )


def check_jellyfin_opencl(results: list[tuple[str, str, str]]) -> None:
    """Probe Intel OpenCL only when Jellyfin is configured to use its Intel mod."""
    env = EnvFile(MEDIA_SERVER_ENV_FILE)
    mods = env.get("JELLYFIN_DOCKER_MODS")
    if JELLYFIN_OPENCL_INTEL_MOD not in {mod.strip() for mod in mods.split("|")}:
        return

    dri_path = env.get("JELLYFIN_DRI_PATH", "/dev/null")
    if not dri_path or dri_path == "/dev/null":
        results.append(
            (
                "Jellyfin Intel OpenCL",
                FAIL,
                "Intel OpenCL mod is enabled but no render device is configured",
            )
        )
        return

    command = (
        "docker",
        "exec",
        "jellyfin",
        "/usr/lib/jellyfin-ffmpeg/ffmpeg",
        "-hide_banner",
        "-v",
        "error",
        "-init_hw_device",
        f"vaapi=va:{dri_path},driver=iHD",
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
    ok, detail = command_output(command, timeout=15)
    if ok:
        results.append(("Jellyfin Intel OpenCL", OK, "Intel OpenCL available"))
        return

    results.append(
        (
            "Jellyfin Intel OpenCL",
            FAIL,
            detail[-240:] if detail else "FFmpeg OpenCL initialization failed",
        )
    )


def _format_age(seconds: float) -> str:
    hours = max(1, int((seconds + 3599) // 3600))
    if hours >= 24:
        return f"{hours // 24}d {hours % 24}h"
    return f"{hours}h"


def check_backup(results: list[tuple[str, str, str]]) -> None:
    """Report Restic snapshot freshness when backups have been configured."""
    env = EnvFile(RESTIC_ENV_FILE)
    if not env.get("RESTIC_REPOSITORY") or not env.get("RESTIC_PASSWORD"):
        results.append(("Restic backup", WARN, "not configured"))
        return

    try:
        max_age_hours = int(
            env.get("HEALTH_MAX_BACKUP_AGE_HOURS", str(BACKUP_MAX_AGE_HOURS))
        )
    except ValueError:
        results.append(("Restic backup", FAIL, "invalid HEALTH_MAX_BACKUP_AGE_HOURS"))
        return
    if not 1 <= max_age_hours <= 87600:
        results.append(
            ("Restic backup", FAIL, "HEALTH_MAX_BACKUP_AGE_HOURS must be 1–87600")
        )
        return

    try:
        snapshot_time = latest_snapshot_time()
    except ScriptError as exc:
        results.append(("Restic backup", FAIL, str(exc)))
        return
    if snapshot_time is None:
        results.append(("Restic backup", FAIL, "repository has no snapshots"))
        return

    if snapshot_time.tzinfo is None:
        snapshot_time = snapshot_time.replace(tzinfo=timezone.utc)
    snapshot_time = snapshot_time.astimezone(timezone.utc)
    age_seconds = (datetime.now(timezone.utc) - snapshot_time).total_seconds()
    if age_seconds < 0:
        results.append(
            (
                "Restic backup",
                WARN,
                "latest snapshot timestamp is in the future; check the host clock",
            )
        )
        return

    timestamp = snapshot_time.isoformat(timespec="seconds").replace("+00:00", "Z")
    age = _format_age(age_seconds)
    stale = age_seconds > max_age_hours * 3600
    status = FAIL if stale else OK
    detail = (
        f"latest snapshot {timestamp} is {age} old"
        if stale
        else f"latest snapshot {timestamp} ({age} old)"
    )
    if stale:
        detail += f" (limit {max_age_hours}h)"
    results.append(("Restic backup", status, detail))


def _format_gib(mib: float) -> str:
    return f"{mib / 1024:.1f}Gi"


def _percent(used: float, total: float) -> float:
    return (used / total) * 100 if total else 0.0


def _status_by_thresholds(value: float, warn: float, fail: float) -> str:
    if value >= fail:
        return FAIL
    if value >= warn:
        return WARN
    return OK


def _meminfo() -> dict[str, int]:
    info: dict[str, int] = {}
    try:
        lines = Path("/proc/meminfo").read_text(encoding="utf-8").splitlines()
    except OSError:
        return info
    for line in lines:
        key, _, rest = line.partition(":")
        if not rest:
            continue
        parts = rest.strip().split()
        if parts:
            try:
                info[key] = int(parts[0])  # kB
            except ValueError:
                continue
    return info


def _loadavg() -> tuple[float, float, float] | None:
    try:
        parts = Path("/proc/loadavg").read_text(encoding="utf-8").split()
        return float(parts[0]), float(parts[1]), float(parts[2])
    except (OSError, IndexError, ValueError):
        return None


def _io_pressure() -> dict[str, float] | None:
    try:
        text = Path("/proc/pressure/io").read_text(encoding="utf-8")
    except OSError:
        return None
    result: dict[str, float] = {}
    for line in text.splitlines():
        kind, _, rest = line.partition(" ")
        for token in rest.split():
            if token.startswith("avg10="):
                try:
                    result[f"{kind}_avg10"] = float(token.split("=", 1)[1])
                except ValueError:
                    pass
    return result if result else None


def check_host_resources(results: list[tuple[str, str, str]]) -> None:
    usage = shutil.disk_usage("/")
    used = usage.used
    total = usage.total
    percent = _percent(used, total)
    disk_status = _status_by_thresholds(percent, DISK_WARN_PERCENT, DISK_FAIL_PERCENT)
    results.append(
        (
            "Disk /",
            disk_status,
            f"{_format_gib(used / (1024 * 1024))}/{_format_gib(total / (1024 * 1024))} used ({percent:.0f}%)",
        )
    )

    load = _loadavg()
    cores = os.cpu_count() or 1
    if load is None:
        results.append(("Load average", WARN, "unavailable"))
    else:
        load1, load5, load15 = load
        per_core = load1 / cores
        status = _status_by_thresholds(per_core, LOAD_WARN_PER_CORE, LOAD_FAIL_PER_CORE)
        results.append(
            (
                "Load average",
                status,
                f"1m={load1:.2f} 5m={load5:.2f} 15m={load15:.2f} ({per_core:.2f}/core, {cores} cores)",
            )
        )

    meminfo = _meminfo()
    if not meminfo or "MemTotal" not in meminfo or "MemAvailable" not in meminfo:
        results.append(("Memory", WARN, "unavailable"))
    else:
        total_mib = meminfo["MemTotal"] / 1024
        available_mib = meminfo["MemAvailable"] / 1024
        used_mib = total_mib - available_mib
        avail_percent = _percent(available_mib, total_mib)
        if (
            available_mib <= MEM_AVAIL_FAIL_MIB
            or avail_percent <= MEM_AVAIL_FAIL_PERCENT
        ):
            status = FAIL
        elif (
            available_mib <= MEM_AVAIL_WARN_MIB
            or avail_percent <= MEM_AVAIL_WARN_PERCENT
        ):
            status = WARN
        else:
            status = OK
        swap_total_mib = meminfo.get("SwapTotal", 0) / 1024
        swap_free_mib = meminfo.get("SwapFree", 0) / 1024
        swap_used_mib = max(swap_total_mib - swap_free_mib, 0)
        swap_detail = (
            f"swap {_format_gib(swap_used_mib)} used / {_format_gib(swap_total_mib)} total"
            if swap_total_mib
            else "swap none"
        )
        results.append(
            (
                "Memory",
                status,
                f"{_format_gib(used_mib)}/{_format_gib(total_mib)} used ({avail_percent:.0f}% avail, {swap_detail})",
            )
        )

    pressure = _io_pressure()
    if pressure is None:
        results.append(
            ("IO pressure", OK, "unavailable (/proc/pressure/io not present)")
        )
    else:
        some = pressure.get("some_avg10", 0.0)
        full = pressure.get("full_avg10", 0.0)
        if full >= IO_FULL_FAIL_AVG10 or some >= IO_SOME_FAIL_AVG10:
            status = FAIL
        elif full >= IO_FULL_WARN_AVG10 or some >= IO_SOME_WARN_AVG10:
            status = WARN
        else:
            status = OK
        results.append(
            (
                "IO pressure",
                status,
                f"some avg10={some:.1f}% full avg10={full:.1f}%",
            )
        )


def main(argv: list[str] | None = None) -> int:
    deployment_only = argv is not None and "--deployment" in argv
    results: list[tuple[str, str, str]] = []

    check_command("Docker", ("docker", "info"), results, success_detail="available")
    check_host_resources(results)
    check_fuse_mount(results)
    if not deployment_only:
        check_command(
            "Tailscale", ("tailscale", "ip", "-4"), results, success_detail=None
        )
        check_host_firewall(results)
        check_backup(results)
        check_jellyfin_opencl(results)
        check_command(
            "internal network",
            ("docker", "network", "inspect", "internal"),
            results,
            success_detail="available",
        )
        if shutil.which("docker"):
            ok, bouncers = command_output(
                ("docker", "exec", "crowdsec", "cscli", "bouncers", "list")
            )
            registered = "traefik" in bouncers.lower()
            detail = (
                "registered"
                if ok and registered
                else bouncers[-240:]
                if bouncers
                else "traefik bouncer unavailable"
            )
            results.append(
                ("CrowdSec bouncer", OK if ok and registered else FAIL, detail)
            )
        else:
            results.append(("CrowdSec bouncer", FAIL, "docker is not installed"))

    try:
        stacks = stack_names()
    except ScriptError as exc:
        results.append(("stack manifest", FAIL, str(exc)))
    else:
        for stack in stacks:
            compose_services(stack, results)

    use_color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    colors = {OK: "\033[32m", WARN: "\033[33m", FAIL: "\033[31m"}
    reset = "\033[0m"

    def paint(status: str) -> str:
        if not use_color:
            return status
        return f"{colors.get(status, '')}{status}{reset}"

    print("kickstArrt health\n")
    check_width = max(len("CHECK"), *(len(label) for label, _, _ in results))
    print(f"{'STATUS':<6}  {'CHECK':<{check_width}}  DETAILS")
    for label, status, detail in results:
        detail = " ".join(detail.split()) or "-"
        # keep STATUS column width stable regardless of ANSI codes
        padding = " " * max(0, 6 - len(status))
        print(f"{paint(status)}{padding}  {label:<{check_width}}  {detail}")
    failures = sum(status == FAIL for _, status, _ in results)
    warnings = sum(status == WARN for _, status, _ in results)
    summary = f"{len(results) - failures}/{len(results)} checks passed"
    if warnings:
        summary += f", {warnings} warning{'s' if warnings != 1 else ''}"
    print(f"\n{summary}.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
