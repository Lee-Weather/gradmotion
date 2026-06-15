"""Parse training metrics from log tail output."""

from __future__ import annotations

import re
from dataclasses import dataclass

_ITERATION_RE = re.compile(r"Learning iteration\s+(\d+/\d+)", re.IGNORECASE)
_REWARD_RE = re.compile(r"Mean reward:\s+([-\d.]+)", re.IGNORECASE)
_EPISODE_LENGTH_RE = re.compile(r"Mean episode length:\s+([-\d.]+)", re.IGNORECASE)


@dataclass
class TrainMetrics:
    learning_iteration: str | None = None
    mean_reward: str | None = None
    mean_episode_length: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "learning_iteration": self.learning_iteration,
            "mean_reward": self.mean_reward,
            "mean_episode_length": self.mean_episode_length,
        }


def _last_match(pattern: re.Pattern[str], text: str) -> str | None:
    matches = pattern.findall(text)
    return matches[-1] if matches else None


def parse_metrics(log_tail: str) -> TrainMetrics:
    """Extract the latest metrics from log tail (training logs repeat these lines)."""
    if not log_tail.strip():
        return TrainMetrics()
    return TrainMetrics(
        learning_iteration=_last_match(_ITERATION_RE, log_tail),
        mean_reward=_last_match(_REWARD_RE, log_tail),
        mean_episode_length=_last_match(_EPISODE_LENGTH_RE, log_tail),
    )
