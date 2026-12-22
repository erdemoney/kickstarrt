#!/usr/bin/env python3
"""Create and safely configure the stack environment files."""

from __future__ import annotations

import argparse
import getpass
import ipaddress
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .common import (
    EnvFile,
    ROOT,
    ScriptError,
    create_env,
    detect_public_ipv4,
    detect_tailscale_ipv4,
    validate_hostname,
    validate_subdomain,
)
from .stacks import stack_names


RESTIC_ENV = ROOT / ".env.restic"
HUNT_ENV = ROOT / ".env.hunt"
JELLYFIN_GPU_PATH = "/dev/dri"
JELLYFIN_CPU_PATH = "/dev/null"
JELLYFIN_DOCKER_MODS_KEY = "JELLYFIN_DOCKER_MODS"
JELLYFIN_OPENCL_INTEL_MOD = "linuxserver/mods:jellyfin-opencl-intel"
JELLYFIN_INTEL_VENDOR = "0x8086"
JELLYFIN_SUPPORTED_GPU_VENDORS = {"0x8086", "0x1002"}


def load_stack_envs() -> dict[str, EnvFile]:
    """Create and load private env files for manifest stacks with templates."""
    envs = {}
    for stack in stack_names():
        directory = ROOT / "stacks" / stack
        example = directory / ".env.example"
        if not example.is_file():
            continue
        destination = directory / ".env"
        create_env(example, destination)
        envs[stack] = EnvFile(destination)
    return envs


def require_stack_env(envs: dict[str, EnvFile], stack: str) -> EnvFile:
    try:
        return envs[stack]
    except KeyError as exc:
        raise ScriptError(
            f"stack {stack!r} needs stacks/{stack}/.env.example for `just init`"
        ) from exc


def stack_envs_with_key(envs: dict[str, EnvFile], key: str) -> list[EnvFile]:
    """Select stack env files whose template declares a shared setting."""
    return [
        env
        for env in envs.values()
        if EnvFile(env.path.with_name(".env.example")).contains(key)
    ]


def configure_domain(envs: Sequence[EnvFile], domain: str, changes: list[str]) -> None:
    """Keep the domain consistent across env files that declare DOMAIN."""
    for env in envs:
        if env.set("DOMAIN", domain):
            changes.append("DOMAIN")


@dataclass(frozen=True)
class Prompt:
    label: str
    explanation: str
    example: str
    doc: str


def prompt(
    details: Prompt,
    current: str = "",
    *,
    secret: bool = False,
    default: str = "",
    validator: Callable[[str], str] | None = None,
) -> str:
    """Prompt with inline help and retryable validation."""
    while True:
        if secret:
            suffix = (
                " [configured]" if current else (f" [{default}]" if default else "")
            )
        else:
            suffix = (
                f" [{current}]" if current else (f" [{default}]" if default else "")
            )
        try:
            answer = (
                getpass.getpass(f"{details.label}{suffix} (or ? for help): ")
                if secret
                else input(f"{details.label}{suffix} (or ? for help): ")
            )
        except EOFError:
            answer = ""
        if answer.strip() == "?":
            print(f"\n{details.label}")
            print(f"  {details.explanation}")
            print(f"  Example: {details.example}")
            print(f"  More help: {details.doc}\n")
            continue
        value = answer or current or default
        if not value and validator is None:
            return value
        if validator is None:
            return value
        try:
            return validator(value)
        except ScriptError as exc:
            print(f"Invalid value: {exc}")
            print(f"More help: {details.doc}")


def confirm(prompt: str, default: bool = False) -> bool:
    suffix = "Y/n" if default else "y/N"
    try:
        answer = input(f"{prompt} [{suffix}] ").strip().lower()
    except EOFError:
        return default
    return answer in {"y", "yes"} if answer else default


def valid_ip(value: str, label: str) -> str:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError as exc:
        raise ScriptError(f"invalid {label}: {value!r}") from exc


def valid_newt_value(value: str, label: str) -> str:
    value = value.strip()
    if not value:
        raise ScriptError(f"{label} must not be empty")
    return value


def configure_pangolin(
    media: EnvFile, domain: str, changes: list[str], *, force: bool
) -> None:
    """Ask whether to configure the optional Pangolin Newt connector."""
    enabled = confirm(
        "Enable Pangolin's Newt adapter for this server?",
        default=media.get("COMPOSE_PROFILES") == "pangolin",
    )
    if not enabled:
        if media.unset("COMPOSE_PROFILES"):
            changes.append("COMPOSE_PROFILES")
        return

    if media.set("COMPOSE_PROFILES", "pangolin"):
        changes.append("COMPOSE_PROFILES")
    endpoint = f"https://pangolin.{domain}"
    if media.set("PANGOLIN_ENDPOINT", endpoint):
        changes.append("PANGOLIN_ENDPOINT")

    settings = (
        (
            "NEWT_ID",
            NEWT_ID_PROMPT,
            lambda value: valid_newt_value(value, "Pangolin site ID"),
            False,
        ),
        (
            "NEWT_SECRET",
            NEWT_SECRET_PROMPT,
            lambda value: valid_newt_value(value, "Pangolin site secret"),
            True,
        ),
    )
    for key, details, validator, secret in settings:
        current = media.get(key)
        if current and not force:
            try:
                validator(current)
            except ScriptError as exc:
                print(f"Invalid existing value for {key}: {exc}")
            else:
                continue
        value = prompt(
            details,
            current=current,
            secret=secret,
            validator=validator,
        )
        if media.set(key, value):
            changes.append(key)


def configure_public_bind(traefik: EnvFile, changes: list[str]) -> None:
    """Configure the public bind from the host's default-route address."""
    public_bind = traefik.get("PUBLIC_BIND")
    detected_public_bind = detect_public_bind()
    if not public_bind:
        public_bind = detected_public_bind
    if not public_bind:
        public_bind = prompt(
            PUBLIC_BIND_PROMPT, validator=lambda value: valid_ip(value, "PUBLIC_BIND")
        )
    else:
        try:
            public_bind = valid_ip(public_bind, "PUBLIC_BIND")
        except ScriptError as exc:
            print(f"Invalid existing value: {exc}")
            public_bind = prompt(
                PUBLIC_BIND_PROMPT,
                public_bind,
                validator=lambda value: valid_ip(value, "PUBLIC_BIND"),
            )
        if detected_public_bind and public_bind != detected_public_bind:
            print(
                f"Detected public bind address {detected_public_bind}, but PUBLIC_BIND is {public_bind}."
            )
            if confirm("Update PUBLIC_BIND to the detected address?", False):
                public_bind = detected_public_bind
    if traefik.set("PUBLIC_BIND", public_bind):
        changes.append("PUBLIC_BIND")


def valid_timezone(value: str) -> str:
    value = value.strip()
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ScriptError(f"invalid IANA timezone: {value!r}") from exc
    return value


def detect_timezone() -> str:
    """Resolve the host timezone, preferring the target of /etc/localtime."""
    localtime = Path("/etc/localtime")
    try:
        target = localtime.resolve(strict=True).as_posix()
    except OSError:
        target = ""
    marker = "/zoneinfo/"
    if marker in target:
        value = target.split(marker, 1)[1]
        for prefix in ("posix/", "right/"):
            if value.startswith(prefix):
                value = value.removeprefix(prefix)
        try:
            return valid_timezone(value)
        except ScriptError:
            pass

    try:
        value = Path("/etc/timezone").read_text(encoding="utf-8").strip()
    except OSError:
        value = ""
    if value:
        try:
            return valid_timezone(value)
        except ScriptError:
            pass

    try:
        result = subprocess.run(
            ["timedatectl", "show", "--property=Timezone", "--value"],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        result = None
    if result and result.returncode == 0 and result.stdout.strip():
        try:
            return valid_timezone(result.stdout.strip())
        except ScriptError:
            pass
    return "Etc/UTC"


DOMAIN_PROMPT = Prompt(
    "Domain",
    "The base domain used for every service hostname and TLS certificate.",
    "example.com",
    "docs/quickstart.md#4-fork-clone-and-fill-the-secrets",
)
NEWT_ID_PROMPT = Prompt(
    "Pangolin site ID",
    "The site ID from the Newt configuration in Pangolin.",
    "paste the site ID",
    "docs/services/pangolin.md#configure-newt",
)
NEWT_SECRET_PROMPT = Prompt(
    "Pangolin site secret",
    "The secret from the Newt configuration in Pangolin. It is stored in the private media-server .env.",
    "paste the site secret",
    "docs/services/pangolin.md#configure-newt",
)
TAILNET_PROMPT = Prompt(
    "Tailscale IPv4 address",
    "The VPS address reachable through Tailscale; admin panels and DNS use this address.",
    "100.64.0.3",
    "docs/tailscale.md",
)
PUBLIC_BIND_PROMPT = Prompt(
    "Public bind IPv4 address",
    "The host address for Traefik's non-tailnet entrypoints. On a VPS this may be the "
    "private VCN address; at home it is usually the LAN address.",
    "203.0.113.10 or 10.0.0.5",
    "docs/services/traefik.md#public-access",
)
JELLYFIN_DEVICE_PROMPT = Prompt(
    "Jellyfin GPU device (/dev/dri or none)",
    "Enable a render node in LinuxServer Jellyfin only if it supports "
    "VA-API or Quick Sync; otherwise choose none.",
    "/dev/dri or none",
    "docs/services/jellyfin.md#hardware-acceleration",
)
TIMEZONE_PROMPT = Prompt(
    "Timezone",
    "The IANA timezone used by scheduled jobs, file dates, and local timestamps. Defaults to the host timezone.",
    "America/Los_Angeles",
    "docs/quickstart.md#5-configure-the-stack",
)
DASHBOARD_USER_PROMPT = Prompt(
    "Dashboard username",
    "The username required to open the Traefik dashboard over the tailnet.",
    "admin",
    "docs/services/traefik.md#configuration-and-dashboard",
)
DASHBOARD_PASSWORD_PROMPT = Prompt(
    "Dashboard password",
    "A strong password for the Traefik dashboard. It is stored only as a hash.",
    "a unique password",
    "docs/services/traefik.md#configuration-and-dashboard",
)
CLOUDFLARE_PROMPT = Prompt(
    "Cloudflare DNS API token (blank to skip)",
    "A least-privilege token with Zone Read and DNS Edit for your domain, used for wildcard certificates.",
    "paste the token from Cloudflare",
    "docs/cloudflare.md#api-token-for-certificates",
)
R2_ACCOUNT_PROMPT = Prompt(
    "R2 account ID",
    "The Cloudflare account ID shown under R2 Usage and Account Details.",
    "0123456789abcdef0123456789abcdef",
    "docs/maintenance.md#cloudflare-r2-the-documented-path",
)
R2_BUCKET_PROMPT = Prompt(
    "R2 bucket",
    "The existing R2 bucket that will store encrypted restic snapshots.",
    "media-server-restic",
    "docs/maintenance.md#cloudflare-r2-the-documented-path",
)
R2_ACCESS_PROMPT = Prompt(
    "R2 access key ID",
    "The access key from a Cloudflare R2 API token with Object Read & Write permission.",
    "paste the access key ID",
    "docs/maintenance.md#cloudflare-r2-the-documented-path",
)
R2_SECRET_PROMPT = Prompt(
    "R2 secret access key",
    "The secret paired with the R2 access key. It is stored in the private .env.restic file.",
    "paste the secret access key",
    "docs/maintenance.md#cloudflare-r2-the-documented-path",
)
RESTIC_PASSWORD_PROMPT = Prompt(
    "Restic encryption password",
    "The password needed to decrypt every backup. Store it safely outside this server.",
    "a unique backup password",
    "docs/maintenance.md#cloudflare-r2-the-documented-path",
)


def valid_id(value: str, label: str) -> str:
    if not value.isdigit() or not 0 <= int(value) <= 65535:
        raise ScriptError(
            f"invalid {label}: {value!r}; expected an integer from 0 to 65535"
        )
    return value


def configure_infinidysk_keys(media: EnvFile, changes: list[str]) -> None:
    """Seed the SAB-compatible Arr client key and InfiniDysk admin key."""
    for key, description in (
        ("INFINIDYSK_API_KEY", "InfiniDysk SAB API key"),
        ("INFINIDYSK_ADMIN_API_KEY", "InfiniDysk admin API key"),
    ):
        if not media.get(key):
            media.set(key, secrets.token_urlsafe(32))
            changes.append(description)


def configure_recyclarr(media: EnvFile, changes: list[str]) -> None:
    if not media.get("RECYCLARR_API_KEY"):
        media.set("RECYCLARR_API_KEY", secrets.token_hex(32))
        changes.append("Recyclarr API key")


def configure_timezone(envs: Sequence[EnvFile], changes: list[str]) -> None:
    """Keep env files that declare TIMEZONE on one host-defaulted timezone."""
    if not envs:
        return

    configured = {env.get("TIMEZONE") for env in envs if env.get("TIMEZONE")}
    if len(configured) > 1:
        locations = ", ".join(
            f"{env.path.relative_to(ROOT)}={env.get('TIMEZONE')}"
            for env in envs
            if env.get("TIMEZONE")
        )
        raise ScriptError(
            f"TIMEZONE differs across stack env files ({locations}); "
            "make them match before running just init"
        )

    detected = detect_timezone()
    timezone = next(iter(configured), "")
    if timezone:
        try:
            timezone = valid_timezone(timezone)
        except ScriptError as exc:
            print(f"Invalid existing value: {exc}")
            timezone = ""

    if not timezone:
        timezone = prompt(TIMEZONE_PROMPT, default=detected, validator=valid_timezone)
    elif timezone != detected:
        print(f"Detected host timezone {detected}, but TIMEZONE is {timezone}.")
        if confirm("Update TIMEZONE to the detected timezone?", True):
            timezone = detected

    for env in envs:
        if env.set("TIMEZONE", timezone):
            changes.append("TIMEZONE")


def configure_subdomains(envs: dict[str, EnvFile], changes: list[str]) -> None:
    """Validate non-empty subdomain overrides declared by stack templates."""
    for env in envs.values():
        template = EnvFile(env.path.with_name(".env.example"))
        for key in template.keys("SUB_DOMAIN_"):
            value = env.get(key)
            if value:
                value = validate_subdomain(value, key)
                if env.set(key, value):
                    changes.append(key)


def detected_ids() -> tuple[str, str]:
    uid = os.getuid() or 1000
    gid = os.getgid() or 1000
    if uid == 0:
        uid = 1000
    if gid == 0:
        gid = 1000
    return str(uid), str(gid)


def detect_tailscale() -> str:
    return detect_tailscale_ipv4()


def detect_public_bind() -> str:
    return detect_public_ipv4()


def jellyfin_render_nodes(dri_dir: Path = Path("/dev/dri")) -> list[Path]:
    """Return available DRM render nodes."""
    try:
        return [
            device
            for device in sorted(dri_dir.iterdir())
            if device.name.startswith("renderD") and device.is_char_device()
        ]
    except OSError:
        return []


def jellyfin_render_vendor_ids(
    render_nodes: Sequence[Path], sysfs_root: Path = Path("/sys/class/drm")
) -> set[str]:
    """Read PCI vendor IDs associated with render nodes when sysfs exposes them."""
    vendors = set()
    for node in render_nodes:
        try:
            vendor = (sysfs_root / node.name / "device" / "vendor").read_text(
                encoding="ascii"
            )
        except OSError:
            continue
        vendors.add(vendor.strip().lower())
    return vendors


def detect_jellyfin_device(
    dri_dir: Path = Path("/dev/dri"),
    sysfs_root: Path = Path("/sys/class/drm"),
) -> str:
    """Return a supported render-node path, or the CPU-only device path."""
    nodes = jellyfin_render_nodes(dri_dir)
    for node in nodes:
        if (
            jellyfin_render_vendor_ids([node], sysfs_root)
            & JELLYFIN_SUPPORTED_GPU_VENDORS
        ):
            return str(node)
    return JELLYFIN_CPU_PATH


def jellyfin_device_label(device_path: str) -> str:
    """Return the short, user-facing choice for a Jellyfin device path."""
    return (
        "/dev/dri"
        if device_path == JELLYFIN_GPU_PATH
        or device_path.startswith("/dev/dri/renderD")
        else "none"
    )


def parse_jellyfin_device(value: str) -> str:
    """Translate a configured or prompted Jellyfin device choice into a device path."""
    choice = value.strip()
    if choice.lower() in {"none", "cpu", JELLYFIN_CPU_PATH}:
        return JELLYFIN_CPU_PATH
    if choice == JELLYFIN_GPU_PATH:
        return JELLYFIN_GPU_PATH
    if (
        choice.startswith("/dev/dri/renderD")
        and choice.removeprefix("/dev/dri/renderD").isdigit()
    ):
        return choice
    raise ScriptError("enter /dev/dri or none")


def validate_jellyfin_device(value: str, render_node_available: bool) -> str:
    """Translate a prompt choice and reject GPU selection when no render node exists."""
    device_path = parse_jellyfin_device(value)
    if device_path != JELLYFIN_CPU_PATH and not render_node_available:
        raise ScriptError("no /dev/dri render device was detected; choose none")
    return device_path


def configure_jellyfin_device(
    media: EnvFile, changes: list[str], *, force: bool = False
) -> None:
    """Configure Jellyfin's optional DRM device path, tracking host-device changes."""
    detected = detect_jellyfin_device()
    render_nodes = jellyfin_render_nodes()
    render_node_available = bool(render_nodes)
    configured = media.get("JELLYFIN_DRI_PATH")
    current = ""
    if configured:
        try:
            current = parse_jellyfin_device(configured)
        except ScriptError:
            print(f"Invalid existing JELLYFIN_DRI_PATH: {configured!r}")

    def selected_path(choice: str) -> str:
        if choice != JELLYFIN_GPU_PATH:
            return choice
        if detected != JELLYFIN_CPU_PATH:
            return detected
        return str(render_nodes[0])

    if (
        render_node_available
        and detected == JELLYFIN_CPU_PATH
        and (force or current != JELLYFIN_GPU_PATH)
    ):
        print(
            "A /dev/dri render node was found, but it was not "
            "identified as Intel or AMD; defaulting to none."
        )

    if not render_node_available:
        if current == JELLYFIN_GPU_PATH:
            print(
                "Jellyfin is configured for /dev/dri, but no render node was detected; "
                "defaulting to none."
            )
        device_path = JELLYFIN_CPU_PATH
    elif force:
        if current:
            print(f"Current Jellyfin GPU choice: {jellyfin_device_label(current)}.")
        device_path = selected_path(
            prompt(
                JELLYFIN_DEVICE_PROMPT,
                default=jellyfin_device_label(detected),
                validator=lambda value: validate_jellyfin_device(
                    value, render_node_available
                ),
            )
        )
    elif not current:
        device_path = selected_path(
            prompt(
                JELLYFIN_DEVICE_PROMPT,
                default=jellyfin_device_label(detected),
                validator=lambda value: validate_jellyfin_device(
                    value, render_node_available
                ),
            )
        )
    elif current == JELLYFIN_GPU_PATH and detected == JELLYFIN_CPU_PATH:
        if render_node_available:
            print(
                "Jellyfin is configured for /dev/dri, but the render node was not "
                "identified as Intel or AMD."
            )
        else:
            print(
                "Jellyfin is configured for /dev/dri, but no "
                "render device was detected."
            )
        if confirm("Update JELLYFIN_DRI_PATH to the detected setting?", True):
            device_path = detected
        else:
            device_path = str(render_nodes[0])
    elif current == JELLYFIN_GPU_PATH:
        device_path = detected
    else:
        device_path = current

    if media.set("JELLYFIN_DRI_PATH", device_path):
        changes.append("JELLYFIN_DRI_PATH")


def configure_jellyfin_opencl_mod(
    media: EnvFile,
    changes: list[str],
    *,
    dri_dir: Path = Path("/dev/dri"),
    sysfs_root: Path = Path("/sys/class/drm"),
) -> None:
    """Enable Intel's OpenCL runtime mod only for Jellyfin's selected Intel GPU."""
    device_path = media.get("JELLYFIN_DRI_PATH", JELLYFIN_CPU_PATH)
    render_nodes = jellyfin_render_nodes(dri_dir)
    if device_path == JELLYFIN_GPU_PATH:
        selected_nodes = render_nodes
    elif device_path.startswith("/dev/dri/renderD"):
        selected_name = Path(device_path).name
        selected_nodes = [node for node in render_nodes if node.name == selected_name]
    else:
        selected_nodes = []

    vendor_ids = jellyfin_render_vendor_ids(selected_nodes, sysfs_root)
    docker_mods = (
        JELLYFIN_OPENCL_INTEL_MOD if JELLYFIN_INTEL_VENDOR in vendor_ids else ""
    )
    if media.set(JELLYFIN_DOCKER_MODS_KEY, docker_mods):
        changes.append(JELLYFIN_DOCKER_MODS_KEY)


def verify_cloudflare(token: str) -> bool:
    request = urllib.request.Request(
        "https://api.cloudflare.com/client/v4/user/tokens/verify",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return b'"status":"active"' in response.read()
    except (OSError, urllib.error.URLError):
        return False


def hash_dashboard_password(user: str, password: str) -> str:
    try:
        result = subprocess.run(
            ("openssl", "passwd", "-apr1", "-stdin"),
            input=password + "\n",
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"'{user}:{result.stdout.strip()}'"
    except OSError:
        pass
    try:
        result = subprocess.run(
            (
                "docker",
                "run",
                "--rm",
                "-i",
                "httpd:2.4-alpine",
                "htpasswd",
                "-niB",
                user,
            ),
            input=password + "\n",
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise ScriptError(f"could not hash dashboard password: {exc}") from exc
    if result.returncode != 0 or ":" not in result.stdout:
        raise ScriptError(
            "could not hash dashboard password; install openssl or Docker"
        )
    return f"'{result.stdout.strip()}'"


def configure_env(force: bool) -> list[str]:
    stack_envs = load_stack_envs()
    traefik = require_stack_env(stack_envs, "traefik")
    media = require_stack_env(stack_envs, "media-server")
    create_env(ROOT / ".env.restic.example", RESTIC_ENV)
    create_env(ROOT / ".env.hunt.example", HUNT_ENV)
    restic = EnvFile(RESTIC_ENV)
    changes: list[str] = []

    domain = traefik.get("DOMAIN")
    if not domain:
        domain = prompt(
            DOMAIN_PROMPT, validator=lambda value: validate_hostname(value, "domain")
        )
    else:
        try:
            domain = validate_hostname(domain, "domain")
        except ScriptError as exc:
            print(f"Invalid existing value: {exc}")
            domain = prompt(
                DOMAIN_PROMPT,
                domain,
                validator=lambda value: validate_hostname(value, "domain"),
            )
    configure_domain(stack_envs_with_key(stack_envs, "DOMAIN"), domain, changes)
    configure_timezone(stack_envs_with_key(stack_envs, "TIMEZONE"), changes)

    tailnet = traefik.get("TAILNET_IP")
    detected_tailnet = detect_tailscale()
    if not tailnet:
        tailnet = detected_tailnet
    if not tailnet:
        tailnet = prompt(
            TAILNET_PROMPT, validator=lambda value: valid_ip(value, "TAILNET_IP")
        )
    else:
        try:
            tailnet = valid_ip(tailnet, "TAILNET_IP")
        except ScriptError as exc:
            print(f"Invalid existing value: {exc}")
            tailnet = prompt(
                TAILNET_PROMPT,
                tailnet,
                validator=lambda value: valid_ip(value, "TAILNET_IP"),
            )
        if detected_tailnet and tailnet != detected_tailnet:
            print(
                f"Detected Tailscale address {detected_tailnet}, but TAILNET_IP is {tailnet}."
            )
            if confirm("Update TAILNET_IP to the detected address?", True):
                tailnet = detected_tailnet
                print(
                    "Afterward, update the Tailscale split-DNS nameserver if the address changed."
                )
    if traefik.set("TAILNET_IP", tailnet):
        changes.append("TAILNET_IP")

    if not traefik.get("CROWDSEC_BOUNCER_API_KEY"):
        traefik.set("CROWDSEC_BOUNCER_API_KEY", secrets.token_hex(32))
        changes.append("CROWDSEC_BOUNCER_API_KEY")

    configure_subdomains(stack_envs, changes)

    detected_uid, detected_gid = detected_ids()
    configured_uid = media.get("ENV_PUID")
    configured_gid = media.get("ENV_PGID")
    uid = valid_id(configured_uid, "ENV_PUID") if configured_uid else detected_uid
    gid = valid_id(configured_gid, "ENV_PGID") if configured_gid else detected_gid
    if configured_uid and configured_gid and (uid, gid) != (detected_uid, detected_gid):
        print(
            f"Configured container identity: {uid}:{gid}\n"
            f"Current user identity:        {detected_uid}:{detected_gid}\n"
            "Keeping the configured identity is usually correct for an existing install.\n"
            "See the service setup guide for container ownership details."
        )
        if force and confirm(
            "Replace the configured container identity with the current user?", False
        ):
            uid, gid = detected_uid, detected_gid
            print(
                "warning: run just prepare after changing container ownership settings"
            )
    if media.set("ENV_PUID", uid):
        changes.append("ENV_PUID")
    if media.set("ENV_PGID", gid):
        changes.append("ENV_PGID")

    configure_jellyfin_device(media, changes, force=force)
    configure_jellyfin_opencl_mod(media, changes)
    configure_infinidysk_keys(media, changes)
    configure_recyclarr(media, changes)

    if force or not traefik.get("TRAEFIK_DASHBOARD_CREDENTIALS"):
        if confirm(
            "Configure the Traefik dashboard credentials?",
            bool(traefik.get("TRAEFIK_DASHBOARD_CREDENTIALS")),
        ):
            user = prompt(
                DASHBOARD_USER_PROMPT,
                default="admin",
                validator=lambda value: validate_subdomain(value, "dashboard username"),
            )
            password = prompt(DASHBOARD_PASSWORD_PROMPT, secret=True)
            if password:
                traefik.set(
                    "TRAEFIK_DASHBOARD_CREDENTIALS",
                    hash_dashboard_password(user, password),
                )
                changes.append("TRAEFIK_DASHBOARD_CREDENTIALS")

    if not traefik.get("CLOUDFLARE_DNS_TOKEN") or force:
        token = prompt(CLOUDFLARE_PROMPT, secret=True)
        if token:
            if not verify_cloudflare(token):
                raise ScriptError("Cloudflare token could not be verified as active")
            traefik.set("CLOUDFLARE_DNS_TOKEN", token)
            changes.append("CLOUDFLARE_DNS_TOKEN")

    if not restic.get("RESTIC_REPOSITORY") or not restic.get("RESTIC_PASSWORD"):
        if confirm("Configure Cloudflare R2 restic backups now?", False):
            account = prompt(R2_ACCOUNT_PROMPT, restic.get("R2_ACCOUNT_ID"))
            bucket = prompt(R2_BUCKET_PROMPT, restic.get("R2_BUCKET"))
            access = prompt(R2_ACCESS_PROMPT, restic.get("AWS_ACCESS_KEY_ID"))
            secret = prompt(R2_SECRET_PROMPT, secret=True)
            password = prompt(RESTIC_PASSWORD_PROMPT, secret=True)
            if secret:
                restic.set("AWS_SECRET_ACCESS_KEY", secret)
            if password:
                restic.set("RESTIC_PASSWORD", password)
            restic.set("R2_ACCOUNT_ID", account)
            restic.set("R2_BUCKET", bucket)
            restic.set("AWS_ACCESS_KEY_ID", access)
            restic.set("AWS_DEFAULT_REGION", "auto")
            restic.set(
                "RESTIC_REPOSITORY",
                f"s3:https://{account}.r2.cloudflarestorage.com/{bucket}",
            )
            restic.write()
            changes.append("restic configuration")

    configure_pangolin(media, domain, changes, force=force)
    configure_public_bind(traefik, changes)

    for env in stack_envs.values():
        env.write()
    return changes


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create and configure stack environment files"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-prompt optional secrets and host-specific settings",
    )
    args = parser.parse_args()
    try:
        print(
            "kickstArrt setup\n"
            "  Private stack environment files will be created or updated.\n"
            "  Enter ? at any prompt for help.\n"
            "  Docs: docs/quickstart.md | docs/services/traefik.md | docs/maintenance.md\n"
        )
        changes = configure_env(args.force)
        print(f"init complete; updated {len(changes)} value(s).")
        print("Review stacks/*/.env, then run: just validate && just up")
        return 0
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
