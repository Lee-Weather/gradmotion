"""Local project path and checkpoint validation."""

from __future__ import annotations

from pathlib import Path

from core.exceptions import ValidationError

TRAIN_SCRIPT_REL = Path("humanoid/scripts/train.py")


def checkpoint_rel_path(task: str, load_run: str, checkpoint: int) -> Path:
    """Return checkpoint path relative to project root (includes exported_data/)."""
    return Path("logs") / task / "exported_data" / load_run / f"model_{checkpoint}.pt"


def validate_train_params(
    *,
    resume: bool,
    load_run: str | None,
    checkpoint: int | None,
) -> None:
    if resume:
        if not load_run:
            raise ValidationError("load_run", "required when resume is enabled")
        if checkpoint is None:
            raise ValidationError("checkpoint", "required when resume is enabled")


def validate_project_path(path: str) -> Path:
    root = Path(path).expanduser()
    if not root.exists():
        raise ValidationError("source_path", f"path does not exist: {path}")
    if not root.is_dir():
        raise ValidationError("source_path", f"not a directory: {path}")

    train_script = root / TRAIN_SCRIPT_REL
    if not train_script.is_file():
        raise ValidationError(
            "source_path",
            f"missing {TRAIN_SCRIPT_REL.as_posix()} under {root}",
        )
    return root.resolve()


def validate_checkpoint(
    project_root: Path,
    task: str,
    load_run: str,
    checkpoint: int,
) -> Path:
    ckpt_path = project_root / checkpoint_rel_path(task, load_run, checkpoint)
    if not ckpt_path.is_file():
        raise ValidationError(
            "checkpoint",
            f"checkpoint not found: {ckpt_path}",
        )
    return ckpt_path
