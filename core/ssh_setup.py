"""One-time SSH key bootstrap: password login once, then key-based auth."""

from __future__ import annotations

import getpass
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from core.config import ssh_target
from core.exceptions import SshSetupError
from core.ssh import test_passwordless_ssh

if TYPE_CHECKING:
    from core.config import Config

_KEY_CANDIDATES = ("id_ed25519", "id_rsa")


def ssh_dir() -> Path:
    return Path.home() / ".ssh"


def find_existing_key_pair() -> tuple[Path, Path] | None:
    """Return (private_key, public_key) if a usable pair exists locally."""
    for name in _KEY_CANDIDATES:
        private_key = ssh_dir() / name
        public_key = ssh_dir() / f"{name}.pub"
        if private_key.is_file() and public_key.is_file():
            return private_key, public_key
    return None


def generate_key_pair() -> tuple[Path, Path]:
    """Create a new ed25519 key pair under ~/.ssh."""
    directory = ssh_dir()
    directory.mkdir(parents=True, exist_ok=True)
    private_key = directory / "id_ed25519"
    if private_key.exists():
        raise SshSetupError(f"Refusing to overwrite existing key: {private_key}")

    subprocess.run(
        [
            "ssh-keygen",
            "-t",
            "ed25519",
            "-f",
            str(private_key),
            "-N",
            "",
            "-C",
            "gradmotion",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    public_key = private_key.with_name(f"{private_key.name}.pub")
    if not public_key.is_file():
        raise SshSetupError("ssh-keygen did not create a .pub file")
    return private_key, public_key


def read_public_key_line(public_key: Path) -> str:
    line = public_key.read_text(encoding="utf-8").strip()
    if not line:
        raise SshSetupError(f"Public key file is empty: {public_key}")
    return line


def install_public_key_with_password(
    config: Config,
    password: str,
    public_key_line: str,
) -> None:
    """Log in with password once and append the public key to authorized_keys."""
    try:
        import paramiko
    except ImportError as exc:
        raise SshSetupError(
            "paramiko is required for SSH setup. Install with: pip install -e ."
        ) from exc

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            hostname=config.remote.host,
            port=config.remote.port,
            username=config.remote.user,
            password=password,
            timeout=30,
            look_for_keys=False,
            allow_agent=False,
        )
    except paramiko.AuthenticationException as exc:
        raise SshSetupError(
            "Authentication failed (wrong password or password login disabled on server)"
        ) from exc
    except paramiko.SSHException as exc:
        raise SshSetupError(f"SSH connection failed: {exc}") from exc

    escaped_key = public_key_line.replace("'", "'\"'\"'")
    remote_cmd = (
        "mkdir -p ~/.ssh && chmod 700 ~/.ssh && "
        "touch ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && "
        f"grep -qF '{escaped_key}' ~/.ssh/authorized_keys 2>/dev/null || "
        f"echo '{escaped_key}' >> ~/.ssh/authorized_keys"
    )
    try:
        _stdin, stdout, stderr = client.exec_command(remote_cmd)
        exit_status = stdout.channel.recv_exit_status()
        if exit_status != 0:
            detail = stderr.read().decode("utf-8", errors="replace").strip()
            raise SshSetupError(f"Failed to install public key on server: {detail}")
    finally:
        client.close()


def setup_ssh_interactive(
    config: Config,
    *,
    password: str | None = None,
) -> None:
    """Generate or reuse a local key and install it on the remote server."""
    target = ssh_target(config)
    print(f"Setting up passwordless SSH for {target} ...")

    pair = find_existing_key_pair()
    if pair is None:
        print("No SSH key found; generating ~/.ssh/id_ed25519 ...")
        pair = generate_key_pair()
    else:
        print(f"Using existing public key: {pair[1]}")

    public_key_line = read_public_key_line(pair[1])

    if password is None:
        password = getpass.getpass(f"Password for {target}: ")
    if not password:
        raise SshSetupError("Password cannot be empty")

    install_public_key_with_password(config, password, public_key_line)
    print("Public key installed on server.")

    if not test_passwordless_ssh(config):
        raise SshSetupError(
            "Key was installed but passwordless login still failed. "
            "Ensure the server allows public-key auth, then try:\n"
            f"  ssh -o BatchMode=yes {target} echo connected"
        )
    print(f"Passwordless SSH OK for {target}")


def ensure_ssh_configured(config: Config, *, prompt: bool = True) -> bool:
    """
    Return True when BatchMode key auth works.

    If not configured and prompt is True, offer interactive setup on a TTY.
    """
    if test_passwordless_ssh(config):
        return True

    target = ssh_target(config)
    print(
        f"SSH key authentication is not configured for {target}.",
        file=sys.stderr,
    )

    if not prompt:
        print("Run: gradmotion-pipeline setup-ssh", file=sys.stderr)
        return False

    if not sys.stdin.isatty():
        print(
            "Non-interactive session: run gradmotion-pipeline setup-ssh first.",
            file=sys.stderr,
        )
        return False

    answer = input("Configure passwordless SSH now? [Y/n]: ").strip().lower()
    if answer in ("n", "no"):
        print("Aborted. Run gradmotion-pipeline setup-ssh when ready.", file=sys.stderr)
        return False

    try:
        setup_ssh_interactive(config)
    except SshSetupError as exc:
        print(f"SSH setup failed: {exc}", file=sys.stderr)
        return False
    return True
