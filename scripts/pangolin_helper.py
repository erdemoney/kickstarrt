#!/usr/bin/env python3
"""Install and update the Pangolin VPS stack with project defaults.

This file is intentionally self-contained so it can also be installed directly
as /usr/local/bin/pangolin-helper on a Pangolin VPS.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


DEFAULT_INSTALL_DIR = Path("/opt/pangolin")
DEFAULT_BACKUP_DIR = Path("/var/backups/pangolin")
DEFAULT_KEEP_BACKUPS = 5
INSTALLER_URL = "https://static.pangolin.net/get-installer.sh"
BACKUP_RE = re.compile(
    r"^pangolin-helper-(update|manual)-(\d{8}T\d{6}(?:\d{6})?Z)\.tar\.gz$"
)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)


class PangolinError(RuntimeError):
    """An expected, actionable failure."""


def fail(message: str) -> None:
    raise PangolinError(message)


def run(
    command: Sequence[str],
    label: str,
    *,
    cwd: Path | None = None,
    capture_output: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            text=True,
            check=False,
            capture_output=capture_output,
        )
    except OSError as exc:
        fail(f"could not run {label}: {exc}")
    if result.returncode:
        detail = ""
        if capture_output:
            detail = (result.stderr.strip() or result.stdout.strip())[-500:]
        fail(f"{label} failed{': ' + detail if detail else ''}")
    return result


def require_root() -> None:
    if os.name != "posix" or os.geteuid() != 0:
        fail("run this command with sudo; it needs root access to manage Pangolin")


def required_input(label: str) -> str:
    try:
        value = input(f"{label}: ").strip()
    except EOFError:
        fail(f"{label} is required")
    if not value:
        fail(f"{label} is required")
    return value


def confirm(prompt: str) -> bool | None:
    try:
        answer = input(f"{prompt} [y/N]: ").strip().lower()
    except EOFError:
        return None
    return answer in {"y", "yes"}


def validate_domain(value: str, label: str) -> str:
    value = value.strip().rstrip(".")
    if "." not in value or not HOSTNAME_RE.fullmatch(value):
        fail(f"invalid {label}: {value!r}")
    return value.lower()


def install_pangolin(args: argparse.Namespace) -> None:
    require_root()
    install_dir = (args.install_dir or DEFAULT_INSTALL_DIR).expanduser().absolute()
    if args.upstream and (
        args.domain
        or args.dashboard_domain
        or args.email
        or args.community
        or args.ipv6
        or not args.maxmind
        or not args.crowdsec
    ):
        fail("--upstream cannot be combined with project-default or domain options")
    if (install_dir / "docker-compose.yml").is_file():
        fail(
            f"a Pangolin Compose project already exists at {install_dir}; "
            "use `pangolin-helper update` instead"
        )

    if args.upstream:
        print("Starting the unmodified Pangolin upstream installer.")
        flags = ["--install-dir", str(install_dir)] if args.install_dir else []
        with operation_lock():
            launch_upstream_installer(install_dir, flags)
        return

    base_domain = args.domain or required_input("Base domain")
    base_domain = validate_domain(base_domain, "base domain")
    dashboard = args.dashboard_domain or f"pangolin.{base_domain}"
    dashboard = validate_domain(dashboard, "dashboard domain")
    email = args.email or required_input("Let's Encrypt email")
    if not EMAIL_RE.fullmatch(email):
        fail(f"invalid Let's Encrypt email: {email!r}")

    edition = "Community Edition" if args.community else "Enterprise Edition"
    settings = [
        ("Installation directory", str(install_dir)),
        ("Edition", edition),
        ("Base domain", base_domain),
        ("Dashboard domain", dashboard),
        ("Let's Encrypt email", email),
        ("Database", "SQLite"),
        ("Gerbil tunneling", "enabled"),
        ("SMTP email", "disabled"),
        ("IPv6", "enabled" if args.ipv6 else "disabled"),
        ("MaxMind databases", "enabled" if args.maxmind else "disabled"),
        ("CrowdSec", "enabled" if args.crowdsec else "disabled"),
        ("CrowdSec bot detection", "disabled"),
        ("Container runtime", "Docker"),
    ]
    print("\nPangolin project defaults:")
    for label, value in settings:
        print(f"  {label}: {value}")
    print(
        "\nThe Pangolin installer will still ask its CrowdSec setup questions "
        "when CrowdSec is enabled."
    )
    if args.community:
        print("Using Community Edition as requested.")
    else:
        print(
            "Enterprise Edition is free for personal use and businesses below "
            "Pangolin's published revenue threshold."
        )
    if not args.crowdsec:
        print(
            "WARNING: CrowdSec is disabled. This project recommends CrowdSec "
            "on the public Pangolin edge."
        )
    use_defaults = confirm("Use these project defaults?")
    if use_defaults is None:
        print("Installation cancelled.")
        return
    if not use_defaults:
        print("Continuing with Pangolin's regular installer and its own prompts.")
        flags = ["--install-dir", str(install_dir)] if args.install_dir else []
        with operation_lock():
            launch_upstream_installer(install_dir, flags)
        return

    flags = [
        f"--install-dir={install_dir}",
        "--container-type=docker",
        f"--enterprise={str(not args.community).lower()}",
        "--postgres=false",
        f"--base-domain={base_domain}",
        f"--dashboard-domain={dashboard}",
        f"--letsencrypt-email={email}",
        "--gerbil=true",
        "--email=false",
        f"--ipv6={str(args.ipv6).lower()}",
        f"--maxmind={str(args.maxmind).lower()}",
        "--start-containers=true",
    ]
    if args.crowdsec:
        flags.append("--crowdsec")
    with operation_lock():
        launch_upstream_installer(install_dir, flags)


def launch_upstream_installer(install_dir: Path, flags: list[str]) -> None:
    if shutil.which("curl") is None:
        fail("curl is required to download Pangolin's official installer")
    install_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pangolin-installer-") as temp_name:
        workdir = Path(temp_name)
        installer_script = workdir / "get-installer.sh"
        run(
            ("curl", "-fsSL", INSTALLER_URL, "-o", str(installer_script)),
            "download Pangolin's installer bootstrap",
        )
        run(
            ("bash", str(installer_script)),
            "download Pangolin's installer",
            cwd=workdir,
        )
        installer = workdir / "installer"
        if not installer.is_file():
            fail("Pangolin's installer bootstrap did not create an installer binary")
        if flags:
            verify_installer_flags(installer, flags, workdir)
        command = [str(installer), *flags]
        run(command, "Pangolin installer", cwd=workdir)


def verify_installer_flags(installer: Path, flags: list[str], cwd: Path) -> None:
    try:
        result = subprocess.run(
            (str(installer), "--help"),
            cwd=cwd,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        fail(f"could not check Pangolin installer options: {exc}")
    if result.returncode:
        fail(
            "could not read Pangolin installer options; run the upstream installer "
            "manually and check its --help output"
        )
    help_text = f"{result.stdout}\n{result.stderr}"
    available = set(
        re.findall(r"(?m)^\s+-{1,2}([a-z][a-z0-9-]*)\b", help_text)
    )
    required = {flag.partition("=")[0].lstrip("-") for flag in flags}
    missing = sorted(required - available)
    if missing:
        fail(
            "the downloaded Pangolin installer does not support required option(s): "
            + ", ".join(f"--{name}" for name in missing)
            + "; run the upstream installer manually or update this wrapper"
        )


def resolve_install_dir(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if resolved == Path("/") or not resolved.is_dir():
        fail(f"Pangolin install directory does not exist: {resolved}")
    if not (resolved / "docker-compose.yml").is_file():
        fail(f"{resolved}/docker-compose.yml was not found")
    return resolved


def compose_command(install_dir: Path, *args: str) -> list[str]:
    return ["docker", "compose", "-f", str(install_dir / "docker-compose.yml"), *args]


def compose_running(install_dir: Path) -> bool:
    result = run(
        compose_command(install_dir, "ps", "-q"),
        "inspect Pangolin containers",
        cwd=install_dir,
        capture_output=True,
    )
    return bool(result.stdout.strip())


def compose_down(install_dir: Path) -> None:
    run(
        compose_command(install_dir, "down"),
        "stop Pangolin",
        cwd=install_dir,
    )


def compose_up(install_dir: Path) -> None:
    run(
        compose_command(install_dir, "up", "-d"),
        "start Pangolin",
        cwd=install_dir,
    )


def backup_directory(path: Path, install_dir: Path) -> Path:
    destination = path.expanduser().resolve()
    try:
        destination.relative_to(install_dir)
    except ValueError:
        pass
    else:
        fail("backup directory must be outside the Pangolin install directory")
    return destination


def create_backup(
    install_dir: Path, backup_dir: Path, *, kind: str = "manual"
) -> Path:
    if kind not in {"manual", "update"}:
        fail(f"unsupported backup type: {kind}")
    destination = backup_directory(backup_dir, install_dir)
    try:
        if destination == Path("/"):
            fail("backup directory cannot be the filesystem root")
        if destination.exists():
            if not destination.is_dir():
                fail(f"backup path is not a directory: {destination}")
            if destination.stat().st_mode & 0o077:
                fail(
                    f"backup directory {destination} must be private; "
                    f"run `sudo chmod 700 {destination}`"
                )
        else:
            destination.mkdir(parents=True, mode=0o700)
            os.chmod(destination, 0o700)
    except OSError as exc:
        fail(f"could not prepare backup directory {destination}: {exc}")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive = destination / f"pangolin-helper-{kind}-{timestamp}.tar.gz"
    if archive.exists():
        fail(f"backup already exists: {archive}")
    temporary = destination / f".{archive.name}.{os.getpid()}.tmp"
    try:
        with tarfile.open(temporary, "w:gz", compresslevel=6) as output:
            output.add(
                install_dir,
                arcname=install_dir.name,
                recursive=True,
            )
        os.chmod(temporary, 0o600)
        os.replace(temporary, archive)
    except (OSError, tarfile.TarError) as exc:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()
        fail(f"could not create Pangolin backup: {exc}")
    print(f"Created backup: {archive}")
    return archive


def list_managed_backups(backup_dir: Path, *, kind: str = "all") -> list[Path]:
    if not backup_dir.is_dir():
        return []
    backups: list[Path] = []
    for path in backup_dir.iterdir():
        match = BACKUP_RE.fullmatch(path.name)
        if (
            path.is_symlink()
            or not path.is_file()
            or match is None
            or (kind != "all" and match.group(1) != kind)
        ):
            continue
        backups.append(path)
    return sorted(backups, key=lambda path: path.name, reverse=True)


def prune_backups(
    backup_dir: Path,
    keep: int,
    *,
    delete: bool,
    kind: str = "all",
) -> list[Path]:
    if keep < 1:
        fail("--keep-backups must be at least 1")
    backups = list_managed_backups(backup_dir, kind=kind)
    old_backups = backups[keep:]
    if not old_backups:
        print(f"No backups to prune; found {len(backups)}, keeping {keep}.")
        return []
    action = "Removing" if delete else "Would remove"
    for backup in old_backups:
        print(f"{action}: {backup}")
    if delete:
        for backup in old_backups:
            try:
                backup.unlink()
            except OSError as exc:
                fail(f"could not remove backup {backup}: {exc}")
    else:
        print("Run `pangolin-helper backup prune --yes` to remove these archives.")
    return old_backups


def backup_stack(args: argparse.Namespace) -> None:
    require_root()
    install_dir = resolve_install_dir(args.install_dir)
    backup_dir = backup_directory(args.backup_dir, install_dir)
    with operation_lock():
        was_running = compose_running(install_dir)
        try:
            if was_running:
                compose_down(install_dir)
            create_backup(install_dir, backup_dir)
        finally:
            if was_running:
                compose_up(install_dir)


def github_api_json(url: str) -> object:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "kickstarrt-pangolin-helper",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        fail(f"could not read GitHub release information: {exc}")


def github_latest_tag(repository: str) -> str:
    url = f"https://api.github.com/repos/{repository}/releases/latest"
    payload = github_api_json(url)
    if not isinstance(payload, dict):
        fail(f"GitHub returned invalid release information for {repository}")
    if payload.get("draft") or payload.get("prerelease"):
        fail(f"GitHub returned a non-stable release for {repository}")
    tag = payload.get("tag_name")
    if not isinstance(tag, str) or not tag:
        fail(f"GitHub did not return a release tag for {repository}")
    return tag


def next_pangolin_tag(current_tag: str) -> str:
    current_variant = pangolin_variant(current_tag)
    current_version = current_variant.partition("-")[0]
    current_parts = tuple(int(part) for part in current_version.split("."))
    candidates: list[tuple[tuple[int, int, int], str]] = []
    for page in range(1, 6):
        url = (
            "https://api.github.com/repos/fosrl/pangolin/releases"
            f"?per_page=100&page={page}"
        )
        payload = github_api_json(url)
        if not isinstance(payload, list):
            fail("GitHub returned invalid Pangolin release information")
        versions: list[tuple[tuple[int, int, int], str]] = []
        for release in payload:
            if not isinstance(release, dict) or release.get("draft") or release.get(
                "prerelease"
            ):
                continue
            tag = release.get("tag_name")
            if not isinstance(tag, str):
                continue
            try:
                version, _ = numeric_version(tag, "Pangolin")
            except PangolinError:
                continue
            parts = tuple(int(part) for part in version.split("."))
            versions.append((parts, version))
        candidates.extend(item for item in versions if item[0] > current_parts)
        if (
            not payload
            or len(payload) < 100
            or any(parts <= current_parts for parts, _ in versions)
        ):
            break
    if not candidates:
        return current_version
    return min(candidates, key=lambda item: item[0])[1]


def numeric_version(tag: str, label: str) -> tuple[str, bool]:
    has_v = tag.startswith("v")
    value = tag[1:] if has_v else tag
    if not re.fullmatch(r"\d+\.\d+\.\d+", value):
        fail(f"unsupported {label} release tag: {tag!r}")
    return value, has_v


def pangolin_variant(tag: str) -> str:
    """Return a version-first Pangolin tag preserving EE/DB variants."""
    parts = tag.split("-")
    suffixes = [part for part in parts if part in {"ee", "postgresql"}]
    versions = [part for part in parts if part not in {"ee", "postgresql"}]
    if len(versions) != 1:
        fail(f"unsupported Pangolin image tag: {tag!r}")
    version, _ = numeric_version(versions[0], "Pangolin")
    ordered = [name for name in ("ee", "postgresql") if name in suffixes]
    return version + "".join(f"-{name}" for name in ordered)


def service_block(lines: list[str], service: str) -> tuple[int, int]:
    services_start = next(
        (index for index, line in enumerate(lines) if line.strip() == "services:"),
        None,
    )
    if services_start is None:
        fail("Compose file has no services section")
    service_re = re.compile(r"^  " + re.escape(service) + r":\s*(?:#.*)?$")
    start = next(
        (
            index
            for index in range(services_start + 1, len(lines))
            if service_re.fullmatch(lines[index])
        ),
        None,
    )
    if start is None:
        fail(f"Compose file has no {service!r} service")
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if re.fullmatch(r"  [A-Za-z0-9_-]+:\s*(?:#.*)?", lines[index]):
            end = index
            break
    return start, end


IMAGE_RE = re.compile(
    r"^(?P<prefix>\s*image:\s*)(?P<quote>['\"]?)"
    r"(?P<image>[^\s'\"]+)(?P=quote)(?P<suffix>\s*(?:#.*)?)$"
)


def replace_service_image(
    compose: str, service: str, latest_tag: str, *, pangolin: bool = False
) -> tuple[str, str, str]:
    lines = compose.splitlines(keepends=True)
    start, end = service_block(lines, service)
    matches: list[tuple[int, re.Match[str]]] = []
    for index in range(start + 1, end):
        line = lines[index].rstrip("\n")
        match = IMAGE_RE.fullmatch(line)
        if match:
            matches.append((index, match))
    if len(matches) != 1:
        fail(f"expected exactly one image declaration for service {service!r}")
    index, match = matches[0]
    image = match.group("image")
    repository, separator, old_tag = image.rpartition(":")
    if not separator or not old_tag or "/" not in repository:
        fail(f"cannot parse {service} image reference: {image!r}")
    image_name = repository.rsplit("/", 1)[-1]
    expected_names = {
        "pangolin": {"pangolin"},
        "gerbil": {"gerbil"},
        "traefik": {"traefik"},
    }
    if image_name not in expected_names.get(service, {service}):
        fail(f"unexpected image for {service}: {image!r}")
    if pangolin:
        variant = pangolin_variant(old_tag)
        _, separator, suffix_value = variant.partition("-")
        suffix = f"-{suffix_value}" if separator else ""
        new_tag = f"{latest_tag}{suffix}"
    elif service == "traefik" and old_tag.startswith("v"):
        new_tag = f"v{latest_tag}"
    elif service == "gerbil" and old_tag.startswith("v"):
        new_tag = f"v{latest_tag}"
    else:
        new_tag = latest_tag
    new_image = f"{repository}:{new_tag}"
    updated = (
        f"{match.group('prefix')}{match.group('quote')}{new_image}"
        f"{match.group('quote')}{match.group('suffix')}"
    )
    lines[index] = updated + ("\n" if lines[index].endswith("\n") else "")
    return "".join(lines), image, new_image


def replace_badger_version(config: str, latest_tag: str) -> tuple[str, str, str]:
    lines = config.splitlines(keepends=True)
    badger_indexes = [
        index
        for index, line in enumerate(lines)
        if re.fullmatch(r"\s*badger:\s*(?:#.*)?(?:\n)?", line)
    ]
    if len(badger_indexes) != 1:
        fail("could not identify exactly one Badger plugin in Traefik config")
    start = badger_indexes[0]
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped and len(lines[index]) - len(lines[index].lstrip()) <= indent:
            end = index
            break
    version_re = re.compile(
        r"^(?P<prefix>\s*version:\s*)(?P<quote>['\"]?)"
        r"(?P<version>v?\d+\.\d+\.\d+)(?P=quote)(?P<suffix>\s*(?:#.*)?)$"
    )
    matches: list[tuple[int, re.Match[str]]] = []
    for index in range(start + 1, end):
        match = version_re.fullmatch(lines[index].rstrip("\n"))
        if match:
            matches.append((index, match))
    if len(matches) != 1:
        fail("could not identify exactly one Badger plugin version")
    index, match = matches[0]
    version = f"v{latest_tag}"
    updated = (
        f"{match.group('prefix')}{match.group('quote')}{version}"
        f"{match.group('quote')}{match.group('suffix')}"
    )
    lines[index] = updated + ("\n" if lines[index].endswith("\n") else "")
    return "".join(lines), match.group("version"), version


def atomic_write(path: Path, content: str) -> None:
    try:
        original_stat = path.stat()
        fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    except OSError as exc:
        fail(f"could not prepare to update {path}: {exc}")
    try:
        os.fchown(fd, original_stat.st_uid, original_stat.st_gid)
        os.fchmod(fd, original_stat.st_mode & 0o777)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write(content)
        os.replace(temp_name, path)
    except OSError as exc:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp_name)
        fail(f"could not update {path}: {exc}")


def container_statuses(install_dir: Path) -> dict[str, tuple[str, str]]:
    result = run(
        compose_command(install_dir, "ps", "--format", "json"),
        "check Pangolin health",
        cwd=install_dir,
        capture_output=True,
    )
    raw = result.stdout.strip()
    if not raw:
        return {}
    try:
        try:
            payload = json.loads(raw)
            items = payload if isinstance(payload, list) else [payload]
        except json.JSONDecodeError:
            items = [json.loads(line) for line in raw.splitlines() if line.strip()]
    except json.JSONDecodeError as exc:
        fail(f"Docker Compose returned invalid container status: {exc}")
    statuses: dict[str, tuple[str, str]] = {}
    for item in items:
        service = str(item.get("Service", item.get("Name", "")))
        statuses[service] = (
            str(item.get("State", "")).lower(),
            str(item.get("Health", "")).lower(),
        )
    return statuses


def wait_for_healthy_stack(install_dir: Path, timeout: int = 180) -> None:
    expected = run(
        compose_command(install_dir, "config", "--services"),
        "read Pangolin services",
        cwd=install_dir,
        capture_output=True,
    ).stdout.splitlines()
    deadline = time.monotonic() + timeout
    last_status: dict[str, tuple[str, str]] = {}
    while time.monotonic() < deadline:
        last_status = container_statuses(install_dir)
        failed = [
            f"{service} ({state or 'missing'}{', ' + health if health else ''})"
            for service in expected
            for state, health in [last_status.get(service, ("", ""))]
            if state in {"exited", "dead"} or health == "unhealthy"
        ]
        if failed:
            fail("updated stack is unhealthy: " + ", ".join(failed))
        if expected and all(
            last_status.get(service, ("", ""))[0] == "running"
            and last_status.get(service, ("", ""))[1] != "starting"
            for service in expected
        ):
            print("All Pangolin services are running.")
            return
        time.sleep(5)
    pending = [
        f"{service} ({state or 'missing'}{', ' + health if health else ''})"
        for service in expected
        for state, health in [last_status.get(service, ("", ""))]
        if state != "running" or health == "starting"
    ]
    fail(
        "timed out waiting for a healthy Pangolin stack"
        + (": " + ", ".join(pending) if pending else "")
    )


@contextlib.contextmanager
def operation_lock():
    lock_path = Path("/run/lock/pangolin-helper.lock")
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(lock_path, flags, 0o600)
        os.fchmod(descriptor, 0o600)
    except OSError as exc:
        fail(f"could not create operation lock: {exc}")
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("another pangolin-helper operation is already running")
        yield
    finally:
        os.close(descriptor)


def update_stack(args: argparse.Namespace) -> None:
    require_root()
    if args.keep_backups < 1:
        fail("--keep-backups must be at least 1")
    if args.yes and args.dry_run:
        fail("choose either --yes or --dry-run, not both")
    install_dir = resolve_install_dir(args.install_dir)
    backup_dir = backup_directory(args.backup_dir, install_dir)
    compose_path = install_dir / "docker-compose.yml"
    traefik_path = install_dir / "config/traefik/traefik_config.yml"
    if compose_path.is_symlink() or traefik_path.is_symlink():
        fail("refusing to update symlinked Pangolin configuration files")
    if not traefik_path.is_file():
        fail(f"{traefik_path} was not found; cannot safely update Badger")

    original_compose = compose_path.read_text(encoding="utf-8")
    original_traefik = traefik_path.read_text(encoding="utf-8")
    existing_pangolin_image = re.search(
        r"(?m)^\s*image:\s*['\"]?[^'\"\s]*fosrl/pangolin:([^'\"\s#]+)",
        original_compose,
    )
    if not existing_pangolin_image:
        fail("could not identify the Pangolin image version in docker-compose.yml")
    latest_pangolin = next_pangolin_tag(existing_pangolin_image.group(1))
    latest_gerbil, _ = numeric_version(github_latest_tag("fosrl/gerbil"), "Gerbil")
    latest_traefik, _ = numeric_version(
        github_latest_tag("traefik/traefik"), "Traefik"
    )
    latest_badger, _ = numeric_version(github_latest_tag("fosrl/badger"), "Badger")

    proposed_compose = original_compose
    changes: list[tuple[str, str, str]] = []
    for service, latest, pangolin in (
        ("pangolin", latest_pangolin, True),
        ("gerbil", latest_gerbil, False),
        ("traefik", latest_traefik, False),
    ):
        if service == "gerbil" and not re.search(
            r"(?m)^  gerbil:\s*(?:#.*)?$", proposed_compose
        ):
            continue
        proposed_compose, old, new = replace_service_image(
            proposed_compose, service, latest, pangolin=pangolin
        )
        if old != new:
            changes.append((service, old, new))
    proposed_traefik, old_badger, new_badger = replace_badger_version(
        original_traefik, latest_badger
    )
    if old_badger != new_badger:
        changes.append(("Badger plugin", old_badger, new_badger))
    if not changes:
        print(
            "Pangolin, Gerbil, Traefik, and Badger already use "
            "the latest stable versions."
        )
        return

    print("Update plan:")
    for name, old, new in changes:
        print(f"  {name}: {old} -> {new}")
    print(f"  Backup directory: {backup_dir}")
    print(f"  Backups retained after success: {args.keep_backups}")
    if args.dry_run:
        print("Dry run: no files changed and no containers stopped.")
        return
    if not args.yes and not confirm("Back up and update Pangolin now?"):
        print("Update cancelled.")
        return

    with operation_lock():
        if (
            compose_path.read_text(encoding="utf-8") != original_compose
            or traefik_path.read_text(encoding="utf-8") != original_traefik
        ):
            fail(
                "Pangolin configuration changed during the update preview; "
                "run update again"
            )
        was_running = compose_running(install_dir)
        try:
            if was_running:
                compose_down(install_dir)
            create_backup(install_dir, backup_dir, kind="update")
        except PangolinError:
            if was_running:
                compose_up(install_dir)
            raise

        starting = False
        try:
            atomic_write(compose_path, proposed_compose)
            atomic_write(traefik_path, proposed_traefik)
            run(
                compose_command(install_dir, "config", "-q"),
                "validate updated Compose configuration",
                cwd=install_dir,
            )
            run(
                compose_command(install_dir, "pull"),
                "pull updated Pangolin images",
                cwd=install_dir,
            )
            starting = True
            compose_up(install_dir)
            wait_for_healthy_stack(install_dir)
        except PangolinError:
            if not starting:
                try:
                    atomic_write(compose_path, original_compose)
                    atomic_write(traefik_path, original_traefik)
                    if was_running:
                        compose_up(install_dir)
                except PangolinError as restore_error:
                    print(
                        "Could not restore the previous Compose configuration: "
                        f"{restore_error}",
                        file=sys.stderr,
                    )
            print(
                "\nUpdate did not complete successfully. "
                f"The pre-update backup was kept at {backup_dir}. "
                "The script will not automatically downgrade Pangolin because "
                "startup migrations can make downgrades unsafe."
            )
            raise

        try:
            prune_backups(
                backup_dir, args.keep_backups, delete=True, kind="update"
            )
        except PangolinError as exc:
            print(
                f"Warning: update succeeded, but backup cleanup failed: {exc}",
                file=sys.stderr,
            )
        print("Pangolin update completed.")


def backup_prune_command(args: argparse.Namespace) -> None:
    require_root()
    if args.yes and args.dry_run:
        fail("choose either --yes or --dry-run, not both")
    requested_dir = args.backup_dir.expanduser()
    if requested_dir.is_symlink():
        fail("refusing to prune a symlinked backup directory")
    backup_dir = requested_dir.resolve()
    if backup_dir.exists():
        if backup_dir == Path("/") or not backup_dir.is_dir():
            fail(f"backup path is not a private directory: {backup_dir}")
        if backup_dir.stat().st_mode & 0o077:
            fail(f"backup directory {backup_dir} must be private (mode 0700)")
    with operation_lock():
        prune_backups(backup_dir, args.keep_backups, delete=args.yes)


def add_install_dir(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--install-dir",
        type=Path,
        default=DEFAULT_INSTALL_DIR,
        help=f"Pangolin installation directory (default: {DEFAULT_INSTALL_DIR})",
    )


def add_backup_dir(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=DEFAULT_BACKUP_DIR,
        help=f"directory for private backup archives (default: {DEFAULT_BACKUP_DIR})",
    )


def add_keep_backups(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--keep-backups",
        type=int,
        default=DEFAULT_KEEP_BACKUPS,
        help=f"successful-update backups to retain (default: {DEFAULT_KEEP_BACKUPS})",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pangolin-helper",
        description="Install, back up, and update a Pangolin VPS stack.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    install = commands.add_parser(
        "install", help="install Pangolin with project defaults"
    )
    install.add_argument(
        "--install-dir",
        type=Path,
        help=f"Pangolin installation directory (default: {DEFAULT_INSTALL_DIR})",
    )
    install.add_argument("--domain", help="base domain (prompted if omitted)")
    install.add_argument(
        "--dashboard-domain", help="dashboard hostname (defaults to pangolin.<domain>)"
    )
    install.add_argument("--email", help="Let's Encrypt email (prompted if omitted)")
    install.add_argument(
        "--upstream",
        action="store_true",
        help="run Pangolin's installer without project defaults",
    )
    install.add_argument(
        "--community",
        action="store_true",
        help="choose Community Edition instead of the default Enterprise Edition",
    )
    install.add_argument(
        "--ipv6", action="store_true", help="enable IPv6 (off by default)"
    )
    install.add_argument(
        "--no-maxmind",
        dest="maxmind",
        action="store_false",
        help="skip MaxMind databases",
    )
    install.add_argument(
        "--no-crowdsec",
        dest="crowdsec",
        action="store_false",
        help="do not install CrowdSec (not recommended for a public edge)",
    )
    install.set_defaults(maxmind=True, crowdsec=True, handler=install_pangolin)

    update = commands.add_parser(
        "update", help="back up and update the installed stack"
    )
    add_install_dir(update)
    add_backup_dir(update)
    add_keep_backups(update)
    update.add_argument(
        "--dry-run", action="store_true", help="show versions without changes"
    )
    update.add_argument(
        "--yes", action="store_true", help="skip the confirmation prompt"
    )
    update.set_defaults(handler=update_stack)

    backup = commands.add_parser("backup", help="create or prune Pangolin backups")
    backup.add_argument(
        "action",
        nargs="?",
        choices=("create", "prune"),
        default="create",
        help="create an archive (default) or preview/remove old archives",
    )
    add_install_dir(backup)
    add_backup_dir(backup)
    add_keep_backups(backup)
    backup.add_argument(
        "--yes",
        action="store_true",
        help="delete old backups when action is prune",
    )
    backup.add_argument(
        "--dry-run",
        action="store_true",
        help="explicitly preview pruning (the default unless --yes is used)",
    )
    backup.set_defaults(handler=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    if sys.version_info < (3, 8):
        print(
            "error: pangolin-helper requires Python 3.8 or newer",
            file=sys.stderr,
        )
        return 1
    args = build_parser().parse_args(argv)
    try:
        if args.command == "backup":
            if args.action == "prune":
                backup_prune_command(args)
            else:
                backup_stack(args)
        else:
            args.handler(args)
    except PangolinError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
