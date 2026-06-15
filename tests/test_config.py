"""Tests for configuration loading."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from core.config import load_config, ssh_target
from core.exceptions import ConfigError


def test_load_default_fields(config) -> None:
    assert config.remote.host == "10.12.201.5"
    assert config.remote.user == "robot"
    assert config.conda.env == "F1"


def test_local_yaml_override(tmp_path: Path) -> None:
    main = tmp_path / "config.yaml"
    main.write_text(
        yaml.dump(
            {
                "remote": {
                    "host": "h",
                    "user": "u",
                    "port": 22,
                    "exp_base": "/exp",
                    "project_name": "p",
                },
                "conda": {"init_script": "/c.sh", "env": "F1"},
                "defaults": {
                    "local_path": "/old",
                    "task": "t",
                    "run_name": "r",
                },
            }
        ),
        encoding="utf-8",
    )
    # load_config only merges config.local.yaml from PROJECT_ROOT, so test merge directly
    from core.config import _deep_merge

    override = {"defaults": {"local_path": "/new/path"}}
    with main.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    merged = _deep_merge(data, override)
    assert merged["defaults"]["local_path"] == "/new/path"


def test_missing_remote_host_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.dump({"remote": {"user": "robot"}, "defaults": {"local_path": "x", "task": "t", "run_name": "r"}}),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="remote.host"):
        load_config(path)


def test_env_override_remote_host(sample_config_yaml: Path, monkeypatch) -> None:
    monkeypatch.setenv("GRADMOTION_REMOTE_HOST", "192.168.1.1")
    cfg = load_config(sample_config_yaml)
    # env override is applied in load_config via _apply_env_overrides on merged data
    # but load_config reads from file only - env applies when loading from main path
    from core.config import _apply_env_overrides
    import yaml

    with sample_config_yaml.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    monkeypatch.setenv("GRADMOTION_REMOTE_HOST", "192.168.1.1")
    updated = _apply_env_overrides(data)
    assert updated["remote"]["host"] == "192.168.1.1"


def test_ssh_target(config) -> None:
    assert ssh_target(config) == "robot@10.12.201.5"
