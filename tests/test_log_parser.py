"""Tests for log metric parsing."""

from __future__ import annotations

from pathlib import Path

from core.log_parser import parse_metrics


def test_parse_sample_log() -> None:
    log_path = Path(__file__).parent / "fixtures" / "sample_train.log"
    text = log_path.read_text(encoding="utf-8")
    metrics = parse_metrics(text)
    assert metrics.learning_iteration == "142/5000"
    assert metrics.mean_reward == "12.34"
    assert metrics.mean_episode_length == "1288.0"


def test_parse_empty_string() -> None:
    metrics = parse_metrics("")
    assert metrics.learning_iteration is None
    assert metrics.mean_reward is None
    assert metrics.mean_episode_length is None


def test_parse_takes_last_iteration() -> None:
    text = "Learning iteration 1/100\nLearning iteration 99/100\n"
    assert parse_metrics(text).learning_iteration == "99/100"


def test_parse_partial_metrics() -> None:
    text = "Learning iteration 5/100\n"
    metrics = parse_metrics(text)
    assert metrics.learning_iteration == "5/100"
    assert metrics.mean_reward is None
