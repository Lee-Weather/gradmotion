"""Load and expose application configuration from YAML files."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from core.exceptions import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class RemoteConfig:
    host: str
    user: str
    port: int
    exp_base: str
    project_name: str


@dataclass(frozen=True)
class CondaConfig:
    init_script: str
    env: str


@dataclass(frozen=True)
class SshConfig:
    batch_mode: bool
    strict_host_key_checking: bool


@dataclass(frozen=True)
class TransferConfig:
    method: str
    post_clean_dirs: list[str]


@dataclass(frozen=True)
class TrainDefaults:
    local_path: str
    task: str
    run_name: str
    headless: bool
    resume: bool
    load_run: str | None
    checkpoint: int | None


@dataclass(frozen=True)
class ServerConfig:
    host: str
    port: int
    poll_interval_sec: int


@dataclass(frozen=True)
class Config:
    remote: RemoteConfig
    conda: CondaConfig
    ssh: SshConfig
    transfer: TransferConfig
    defaults: TrainDefaults
    server: ServerConfig


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _require(data: dict[str, Any], *keys: str, section: str) -> None:
    for key in keys:
        if key not in data:
            raise ConfigError(f"Missing required field '{section}.{key}'")


def _apply_env_overrides(data: dict[str, Any]) -> dict[str, Any]:
    result = dict(data)
    remote = dict(result.get("remote", {}))
    defaults = dict(result.get("defaults", {}))

    if host := os.environ.get("GRADMOTION_REMOTE_HOST"):
        remote["host"] = host
    if local_path := os.environ.get("GRADMOTION_LOCAL_PATH"):
        defaults["local_path"] = local_path

    if remote:
        result["remote"] = remote
    if defaults:
        result["defaults"] = defaults
    return result


def load_config(config_path: Path | None = None) -> Config:
    """Load config.yaml, merge config.local.yaml and env overrides."""
    root = PROJECT_ROOT
    main_path = config_path or root / "config.yaml"
    if not main_path.exists():
        raise ConfigError(f"Config file not found: {main_path}")

    with main_path.open(encoding="utf-8") as handle:
        data: dict[str, Any] = yaml.safe_load(handle) or {}

    local_path = root / "config.local.yaml"
    if local_path.exists():
        with local_path.open(encoding="utf-8") as handle:
            local_data = yaml.safe_load(handle) or {}
        data = _deep_merge(data, local_data)

    data = _apply_env_overrides(data)

    remote_raw = data.get("remote", {})
    conda_raw = data.get("conda", {})
    ssh_raw = data.get("ssh", {})
    transfer_raw = data.get("transfer", {})
    defaults_raw = data.get("defaults", {})
    server_raw = data.get("server", {})

    _require(remote_raw, "host", "user", "port", "exp_base", "project_name", section="remote")
    _require(conda_raw, "init_script", "env", section="conda")
    _require(defaults_raw, "local_path", "task", "run_name", section="defaults")

    return Config(
        remote=RemoteConfig(
            host=str(remote_raw["host"]),
            user=str(remote_raw["user"]),
            port=int(remote_raw["port"]),
            exp_base=str(remote_raw["exp_base"]).rstrip("/"),
            project_name=str(remote_raw["project_name"]),
        ),
        conda=CondaConfig(
            init_script=str(conda_raw["init_script"]),
            env=str(conda_raw["env"]),
        ),
        ssh=SshConfig(
            batch_mode=bool(ssh_raw.get("batch_mode", True)),
            strict_host_key_checking=bool(ssh_raw.get("strict_host_key_checking", False)),
        ),
        transfer=TransferConfig(
            method=str(transfer_raw.get("method", "scp")),
            post_clean_dirs=list(transfer_raw.get("post_clean_dirs", ["skills", "czy/data"])),
        ),
        defaults=TrainDefaults(
            local_path=str(defaults_raw["local_path"]),
            task=str(defaults_raw["task"]),
            run_name=str(defaults_raw["run_name"]),
            headless=bool(defaults_raw.get("headless", True)),
            resume=bool(defaults_raw.get("resume", True)),
            load_run=defaults_raw.get("load_run"),
            checkpoint=defaults_raw.get("checkpoint"),
        ),
        server=ServerConfig(
            host=str(server_raw.get("host", "127.0.0.1")),
            port=int(server_raw.get("port", 8080)),
            poll_interval_sec=int(server_raw.get("poll_interval_sec", 15)),
        ),
    )


def ssh_target(config: Config) -> str:
    return f"{config.remote.user}@{config.remote.host}"


def remote_conda_prefix(config: Config) -> str:
    return f"source {config.conda.init_script} && conda activate {config.conda.env}"


def log_filename(run_name: str) -> str:
    return f"train_{run_name}.log"
