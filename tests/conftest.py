"""Shared pytest fixtures."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest
import yaml

from core.config import Config, load_config

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYTEST_TMP = PROJECT_ROOT / ".pytest_tmp"


@pytest.fixture
def tmp_path() -> Path:
    """Project-local temp dirs (avoids system Temp permission issues on Windows)."""
    PYTEST_TMP.mkdir(exist_ok=True)
    path = PYTEST_TMP / f"test_{uuid.uuid4().hex[:8]}"
    path.mkdir()
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def sample_config_yaml(tmp_path: Path) -> Path:
    data = {
        "remote": {
            "host": "10.12.201.5",
            "user": "robot",
            "port": 22,
            "exp_base": "/home/robot/czy/exp1",
            "project_name": "agibot_x1_train-runner",
        },
        "conda": {
            "init_script": "/home/robot/Anaconda/etc/profile.d/conda.sh",
            "env": "F1",
        },
        "ssh": {"batch_mode": True, "strict_host_key_checking": False},
        "transfer": {"method": "scp", "post_clean_dirs": ["skills", "czy/data"]},
        "defaults": {
            "local_path": str(tmp_path / "project"),
            "task": "x1_dh_stand",
            "run_name": "test_20_video",
            "headless": True,
            "resume": True,
            "load_run": "run1",
            "checkpoint": 6000,
        },
        "server": {"host": "127.0.0.1", "port": 8080, "poll_interval_sec": 15},
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.dump(data), encoding="utf-8")
    return path


@pytest.fixture
def config(sample_config_yaml: Path) -> Config:
    return load_config(sample_config_yaml)


@pytest.fixture
def fake_project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    train_script = root / "humanoid" / "scripts"
    train_script.mkdir(parents=True)
    (train_script / "train.py").write_text("# train\n", encoding="utf-8")
    ckpt = (
        root
        / "logs"
        / "x1_dh_stand"
        / "exported_data"
        / "run1"
        / "model_6000.pt"
    )
    ckpt.parent.mkdir(parents=True)
    ckpt.write_bytes(b"ckpt")
    return root


@pytest.fixture
def mock_run_ssh(monkeypatch):
    calls: list[tuple] = []

    def _fake_run_ssh(config, remote_command, *, timeout=30, accept_timeout=False):
        import subprocess

        calls.append((remote_command, timeout, accept_timeout))
        stdout = ""
        if remote_command == "echo connected":
            stdout = "connected\n"
        elif "python --version" in remote_command:
            stdout = "Python 3.8.20\nF1_OK\n"
        elif "MKDIR_OK" in remote_command:
            stdout = "MKDIR_OK\n"
        elif "CLEANED" in remote_command:
            stdout = "CLEANED\n"
        elif "train.py" in remote_command and "test -f" in remote_command:
            stdout = "OK\n"
        elif "CKPT_OK" in remote_command:
            stdout = "CKPT_OK\n"
        elif "pip install" in remote_command:
            stdout = "Successfully installed humanoid\n"
        elif "nohup" in remote_command:
            stdout = "STARTED_PID=9999\n"
        elif "grep train.py" in remote_command:
            stdout = "robot  12345  ... python humanoid/scripts/train.py\n===== LOG =====\nLearning iteration 1/5000\n"
        elif "tail -n" in remote_command:
            stdout = "Learning iteration 142/5000\nMean reward: 12.34\n"
        elif remote_command.startswith("kill"):
            stdout = ""
        return subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")

    def _fake_scp(config, local_path, remote_dest, *, timeout=None):
        calls.append(("scp", local_path, remote_dest))

    import core.ssh as ssh_mod

    monkeypatch.setattr(ssh_mod, "run_ssh", _fake_run_ssh)
    monkeypatch.setattr(ssh_mod, "run_scp_local_to_remote", _fake_scp)
    return calls
