"""Tests for local validation helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.exceptions import ValidationError
from core.validators import (
    checkpoint_rel_path,
    validate_checkpoint,
    validate_project_path,
    validate_train_params,
)


def test_validate_project_path_ok(fake_project: Path) -> None:
    result = validate_project_path(str(fake_project))
    assert result == fake_project.resolve()


def test_validate_project_path_missing() -> None:
    with pytest.raises(ValidationError, match="does not exist"):
        validate_project_path("/nonexistent/path/xyz")


def test_validate_project_path_no_train_py(tmp_path: Path) -> None:
    root = tmp_path / "empty"
    root.mkdir()
    with pytest.raises(ValidationError, match="train.py"):
        validate_project_path(str(root))


def test_checkpoint_exists(fake_project: Path) -> None:
    path = validate_checkpoint(fake_project, "x1_dh_stand", "run1", 6000)
    assert path.name == "model_6000.pt"


def test_checkpoint_missing_exported_data_layer(tmp_path: Path) -> None:
    root = tmp_path / "project"
    train = root / "humanoid" / "scripts"
    train.mkdir(parents=True)
    (train / "train.py").write_text("x", encoding="utf-8")
    wrong = root / "logs" / "x1_dh_stand" / "run1" / "model_6000.pt"
    wrong.parent.mkdir(parents=True)
    wrong.write_bytes(b"x")
    with pytest.raises(ValidationError, match="checkpoint not found"):
        validate_checkpoint(root, "x1_dh_stand", "run1", 6000)


def test_resume_requires_load_run() -> None:
    with pytest.raises(ValidationError, match="load_run"):
        validate_train_params(resume=True, load_run=None, checkpoint=6000)


def test_checkpoint_rel_path_format() -> None:
    rel = checkpoint_rel_path("x1_dh_stand", "2026-01-14_09-58-10test_20_video", 6000)
    assert rel.as_posix() == (
        "logs/x1_dh_stand/exported_data/2026-01-14_09-58-10test_20_video/model_6000.pt"
    )
