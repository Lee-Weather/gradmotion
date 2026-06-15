"""Tests for SSH key bootstrap and preflight gating."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from core.exceptions import SshSetupError
from core.ssh_setup import (
    ensure_ssh_configured,
    find_existing_key_pair,
    install_public_key_with_password,
    read_public_key_line,
    setup_ssh_interactive,
)


def test_passwordless_ssh_check_true(config, monkeypatch) -> None:
    from core.ssh import test_passwordless_ssh as passwordless_ssh_works

    def ok_ssh(cfg, cmd, *, timeout=15):
        import subprocess

        return subprocess.CompletedProcess([], 0, stdout="connected\n", stderr="")

    monkeypatch.setattr("core.ssh.run_ssh", ok_ssh)
    assert passwordless_ssh_works(config) is True


def test_passwordless_ssh_check_false(config, monkeypatch) -> None:
    from core.exceptions import SshError
    from core.ssh import test_passwordless_ssh as passwordless_ssh_works

    def fail_ssh(cfg, cmd, *, timeout=15):
        raise SshError(["ssh"], 255, "denied")

    monkeypatch.setattr("core.ssh.run_ssh", fail_ssh)
    assert passwordless_ssh_works(config) is False


def test_ensure_ssh_configured_already_ok(config, monkeypatch) -> None:
    monkeypatch.setattr("core.ssh_setup.test_passwordless_ssh", lambda _cfg: True)
    assert ensure_ssh_configured(config) is True


def test_ensure_ssh_configured_no_prompt(config, monkeypatch, capsys) -> None:
    monkeypatch.setattr("core.ssh_setup.test_passwordless_ssh", lambda _cfg: False)
    assert ensure_ssh_configured(config, prompt=False) is False
    err = capsys.readouterr().err
    assert "setup-ssh" in err


def test_ensure_ssh_configured_user_declines(config, monkeypatch, capsys) -> None:
    monkeypatch.setattr("core.ssh_setup.test_passwordless_ssh", lambda _cfg: False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "n")
    assert ensure_ssh_configured(config) is False
    assert "Aborted" in capsys.readouterr().err


def test_ensure_ssh_configured_runs_setup(config, monkeypatch) -> None:
    calls: list[str] = []

    monkeypatch.setattr("core.ssh_setup.test_passwordless_ssh", lambda _cfg: False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "y")
    monkeypatch.setattr(
        "core.ssh_setup.setup_ssh_interactive",
        lambda cfg: calls.append("setup"),
    )
    assert ensure_ssh_configured(config) is True
    assert calls == ["setup"]


def test_install_public_key_with_password(config, monkeypatch) -> None:
    executed: list[str] = []

    class FakeChannel:
        def recv_exit_status(self) -> int:
            return 0

    class FakeStdout:
        channel = FakeChannel()

        def read(self) -> bytes:
            return b""

    class FakeClient:
        def set_missing_host_key_policy(self, _policy) -> None:
            return None

        def connect(self, **kwargs) -> None:
            assert kwargs["password"] == "secret"
            assert kwargs["username"] == "robot"

        def exec_command(self, cmd: str):
            executed.append(cmd)
            return None, FakeStdout(), FakeStdout()

        def close(self) -> None:
            return None

    class FakeParamiko:
        SSHClient = FakeClient
        AutoAddPolicy = object

        class AuthenticationException(Exception):
            pass

        class SSHException(Exception):
            pass

    monkeypatch.setitem(__import__("sys").modules, "paramiko", FakeParamiko)
    install_public_key_with_password(config, "secret", "ssh-ed25519 AAAA gradmotion")
    assert executed
    assert "authorized_keys" in executed[0]
    assert "ssh-ed25519 AAAA gradmotion" in executed[0]


def test_setup_ssh_interactive_uses_existing_key(config, monkeypatch, tmp_path: Path) -> None:
    ssh_home = tmp_path / "ssh"
    ssh_home.mkdir()
    private_key = ssh_home / "id_ed25519"
    public_key = ssh_home / "id_ed25519.pub"
    private_key.write_text("priv", encoding="utf-8")
    public_key.write_text("ssh-ed25519 AAAAB3 gradmotion\n", encoding="utf-8")

    monkeypatch.setattr("core.ssh_setup.ssh_dir", lambda: ssh_home)
    monkeypatch.setattr(
        "core.ssh_setup.install_public_key_with_password",
        lambda cfg, pwd, line: None,
    )
    monkeypatch.setattr("core.ssh_setup.test_passwordless_ssh", lambda _cfg: True)

    setup_ssh_interactive(config, password="secret")


def test_read_public_key_line_empty(tmp_path: Path) -> None:
    path = tmp_path / "empty.pub"
    path.write_text("", encoding="utf-8")
    with pytest.raises(SshSetupError, match="empty"):
        read_public_key_line(path)


def test_cmd_run_blocks_without_ssh(config, monkeypatch, fake_project: Path) -> None:
    from core.cli import cmd_run

    monkeypatch.setattr("core.cli.load_config", lambda: config)
    monkeypatch.setattr("core.cli.ensure_ssh_configured", lambda _cfg: False)

    args = SimpleNamespace(
        path=str(fake_project),
        task=None,
        run_name=None,
        headless=None,
        resume=None,
        load_run=None,
        checkpoint=None,
        force=False,
        no_watch=True,
    )
    assert cmd_run(args) == 1


def test_cmd_setup_ssh_skips_when_ready(config, monkeypatch, capsys) -> None:
    from core.cli import cmd_setup_ssh

    monkeypatch.setattr("core.cli.load_config", lambda: config)
    monkeypatch.setattr("core.cli.test_passwordless_ssh", lambda _cfg: True)

    assert cmd_setup_ssh(SimpleNamespace()) == 0
    assert "already works" in capsys.readouterr().out


def test_find_existing_key_pair(tmp_path: Path, monkeypatch) -> None:
    ssh_home = tmp_path / "ssh"
    ssh_home.mkdir()
    (ssh_home / "id_ed25519").write_text("k", encoding="utf-8")
    (ssh_home / "id_ed25519.pub").write_text("pub", encoding="utf-8")
    monkeypatch.setattr("core.ssh_setup.ssh_dir", lambda: ssh_home)

    pair = find_existing_key_pair()
    assert pair is not None
    assert pair[1].name == "id_ed25519.pub"
