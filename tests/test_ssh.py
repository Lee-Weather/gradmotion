"""Tests for SSH argv construction and error handling."""

from __future__ import annotations

import subprocess

import pytest

from core.exceptions import SshError
from core.ssh import build_scp_argv, build_ssh_argv, run_ssh
from core.ssh import test_passwordless_ssh as passwordless_ssh_works


def test_build_ssh_argv_includes_batch_mode(config) -> None:
    argv = build_ssh_argv(config, "echo connected")
    assert "-o" in argv
    assert "BatchMode=yes" in argv
    assert "robot@10.12.201.5" in argv


def test_build_scp_argv_uses_uppercase_port(config) -> None:
    argv = build_scp_argv(config, r"e:\project", "/home/robot/czy/exp1/exp_ts/")
    assert "-P" in argv
    assert "22" in argv
    assert argv[0] == "scp"
    assert "-r" in argv


def test_run_ssh_raises_on_nonzero(config, monkeypatch) -> None:
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 255, stdout="", stderr="denied")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(SshError):
        run_ssh(config, "echo connected")


def test_test_passwordless_ssh_requires_connected_in_output(config, monkeypatch) -> None:
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, stdout="nope\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert passwordless_ssh_works(config) is False


def test_run_ssh_accept_timeout(config, monkeypatch) -> None:
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_ssh(config, "nohup ...", timeout=1, accept_timeout=True)
    assert result.returncode == 124
