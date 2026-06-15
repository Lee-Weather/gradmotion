"""Shared exceptions for the core pipeline."""


class GradMotionError(Exception):
    """Base error for gradmotion core."""


class ConfigError(GradMotionError):
    """Configuration loading or validation failed."""


class ValidationError(GradMotionError):
    """Local path or training parameter validation failed."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


class SshError(GradMotionError):
    """Remote command or SCP failed."""

    def __init__(self, command: list[str], returncode: int, stderr: str) -> None:
        self.command = command
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"SSH failed (exit {returncode}): {stderr.strip()}")


class PipelineError(GradMotionError):
    """Pipeline step failed."""


class SshSetupError(GradMotionError):
    """SSH key bootstrap or passwordless verification failed."""
