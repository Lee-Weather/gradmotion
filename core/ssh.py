"""SSH and SCP helpers with BatchMode defaults."""

from __future__ import annotations

import logging
import os
import subprocess
from typing import TYPE_CHECKING

from core.exceptions import SshError

if TYPE_CHECKING:
    from core.config import Config

logger = logging.getLogger(__name__)


def _ssh_options(config: Config) -> list[str]:
    options = []
    if config.ssh.batch_mode:
        options.extend(["-o", "BatchMode=yes"])
    if not config.ssh.strict_host_key_checking:
        options.extend(["-o", "StrictHostKeyChecking=no"])
    return options


def build_ssh_argv(config: Config, remote_command: str) -> list[str]:
    """Build ssh argument list for inspection and testing."""
    return [
        "ssh",
        "-p",
        str(config.remote.port),
        *_ssh_options(config),
        ssh_target(config),
        remote_command,
    ]


def build_scp_argv(config: Config, local_path: str, remote_dest: str) -> list[str]:
    """Build scp argument list for recursive copy to remote."""
    destination = f"{ssh_target(config)}:{remote_dest}"
    return [
        "scp",
        "-r",
        "-P",
        str(config.remote.port),
        *_ssh_options(config),
        local_path,
        destination,
    ]


def ssh_target(config: Config) -> str:
    from core.config import ssh_target as _ssh_target

    return _ssh_target(config)


def run_ssh(
    config: Config,
    remote_command: str,
    *,
    timeout: float | None = 30,
    accept_timeout: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Execute a remote command over SSH."""
    argv = build_ssh_argv(config, remote_command)
    if os.environ.get("GRADMOTION_LOG") == "DEBUG":
        logger.debug("run_ssh argv: %s", argv)

    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        if accept_timeout:
            return subprocess.CompletedProcess(argv, 124, stdout=exc.stdout or "", stderr=exc.stderr or "")
        raise

    if result.returncode != 0:
        raise SshError(argv, result.returncode, result.stderr or result.stdout or "")
    return result


def test_passwordless_ssh(config: Config, *, timeout: float = 15) -> bool:
    """Return True if BatchMode key authentication to the configured host works."""
    try:
        result = run_ssh(config, "echo connected", timeout=timeout)
    except SshError:
        return False
    return "connected" in result.stdout


def run_scp_local_to_remote(
    config: Config,
    local_path: str,
    remote_dest: str,
    *,
    timeout: float | None = None,
) -> None:
    """Recursively copy a local directory to a remote destination."""
    argv = build_scp_argv(config, local_path, remote_dest)
    if os.environ.get("GRADMOTION_LOG") == "DEBUG":
        logger.debug("run_scp argv: %s", argv)

    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SshError(argv, 124, str(exc)) from exc

    if result.returncode != 0:
        raise SshError(argv, result.returncode, result.stderr or result.stdout or "")
