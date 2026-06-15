"""Integration tests for TrainingPipeline with mocked SSH."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from core.exceptions import PipelineError, SshError
from core.pipeline import (
    PipelineContext,
    PipelineStatus,
    TrainingPipeline,
    _parse_running_jobs_output,
    format_running_job_summary,
)


def _ctx(source: Path) -> PipelineContext:
    return PipelineContext(
        source_path=source,
        task="x1_dh_stand",
        run_name="test_20_video",
        headless=True,
        resume=True,
        load_run="run1",
        checkpoint=6000,
    )


def test_dry_run_does_not_call_ssh(config, fake_project: Path, monkeypatch) -> None:
    calls: list = []

    def spy(*args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess([], 0, stdout="")

    import core.ssh as ssh_mod

    monkeypatch.setattr(ssh_mod, "run_ssh", spy)
    monkeypatch.setattr(ssh_mod, "run_scp_local_to_remote", spy)

    pipeline = TrainingPipeline(config, _ctx(fake_project))
    pipeline.run(dry_run=True)
    assert len(calls) == 0


def test_dry_run_prints_commands(config, fake_project: Path, capsys) -> None:
    pipeline = TrainingPipeline(config, _ctx(fake_project))
    pipeline.run(dry_run=True)
    out = capsys.readouterr().out
    assert "mkdir -p" in out
    assert "nohup" in out
    assert "CKPT_OK" in out or "model_6000" in out


def test_preflight_failure(config, fake_project: Path, monkeypatch) -> None:
    def fail_ssh(*args, **kwargs):
        raise SshError(["ssh"], 255, "connection refused")

    import core.ssh as ssh_mod

    monkeypatch.setattr(ssh_mod, "run_ssh", fail_ssh)
    pipeline = TrainingPipeline(config, _ctx(fake_project))
    result = pipeline.run(force=True, watch=False)
    assert result.status == PipelineStatus.FAILED


def test_full_pipeline_mock(config, fake_project: Path, mock_run_ssh, monkeypatch) -> None:
    monkeypatch.setattr("core.pipeline.time.sleep", lambda _: None)
    pipeline = TrainingPipeline(config, _ctx(fake_project))
    result = pipeline.run(force=True, watch=False)
    assert result.status == PipelineStatus.RUNNING
    assert result.remote_pid == 12345
    assert result.timestamp_dir is not None
    assert any("scp" in str(c) for c in mock_run_ssh)


def test_verify_ckpt_missing_fails(config, fake_project: Path, monkeypatch) -> None:
    def ssh_side_effect(config, remote_command, *, timeout=30, accept_timeout=False):
        stdout = ""
        if remote_command == "echo connected":
            stdout = "connected\n"
        elif "python --version" in remote_command:
            stdout = "Python 3.8.20\nF1_OK\n"
        elif "MKDIR_OK" in remote_command:
            stdout = "MKDIR_OK\n"
        elif "CLEANED" in remote_command:
            stdout = "CLEANED\n"
        elif "train.py" in remote_command:
            stdout = "OK\n"
        elif "CKPT" in remote_command:
            stdout = "CKPT_MISSING\n"
        return subprocess.CompletedProcess([], 0, stdout=stdout)

    import core.ssh as ssh_mod

    monkeypatch.setattr(ssh_mod, "run_ssh", ssh_side_effect)
    monkeypatch.setattr(ssh_mod, "run_scp_local_to_remote", lambda *a, **k: None)

    pipeline = TrainingPipeline(config, _ctx(fake_project))
    result = pipeline.run(force=True, watch=False)
    assert result.status == PipelineStatus.FAILED
    assert "Checkpoint" in (result.error or "")


def test_rejects_remote_process_without_force(config, fake_project: Path, monkeypatch) -> None:
    def ps_ssh(config, remote_command, *, timeout=30, accept_timeout=False):
        if "grep train.py" in remote_command:
            return subprocess.CompletedProcess(
                [], 0, stdout="robot 99999 python train.py\n"
            )
        return subprocess.CompletedProcess([], 0, stdout="connected\n")

    import core.ssh as ssh_mod

    monkeypatch.setattr(ssh_mod, "run_ssh", ps_ssh)
    pipeline = TrainingPipeline(config, _ctx(fake_project))
    with pytest.raises(PipelineError, match="already running"):
        pipeline.run(watch=False)


def test_starting_timeout_still_runs(config, fake_project: Path, monkeypatch) -> None:
    call_count = {"n": 0}

    def ssh_side_effect(config, remote_command, *, timeout=30, accept_timeout=False):
        call_count["n"] += 1
        if remote_command == "echo connected":
            return subprocess.CompletedProcess([], 0, stdout="connected\n")
        if "python --version" in remote_command:
            return subprocess.CompletedProcess([], 0, stdout="Python 3.8.20\nF1_OK\n")
        if "MKDIR_OK" in remote_command:
            return subprocess.CompletedProcess([], 0, stdout="MKDIR_OK\n")
        if "CLEANED" in remote_command:
            return subprocess.CompletedProcess([], 0, stdout="CLEANED\n")
        if "test -f" in remote_command and "train.py" in remote_command:
            return subprocess.CompletedProcess([], 0, stdout="OK\n")
        if "CKPT" in remote_command:
            return subprocess.CompletedProcess([], 0, stdout="CKPT_OK\n")
        if "pip install" in remote_command:
            return subprocess.CompletedProcess([], 0, stdout="Successfully installed humanoid\n")
        if "nohup" in remote_command:
            return subprocess.CompletedProcess([], 124, stdout="", stderr="timeout")
        if "grep train.py" in remote_command:
            return subprocess.CompletedProcess(
                [], 0, stdout="robot 55555 python train.py\n===== LOG =====\n"
            )
        return subprocess.CompletedProcess([], 0, stdout="")

    import core.ssh as ssh_mod

    monkeypatch.setattr(ssh_mod, "run_ssh", ssh_side_effect)
    monkeypatch.setattr(ssh_mod, "run_scp_local_to_remote", lambda *a, **k: None)
    monkeypatch.setattr("core.pipeline.time.sleep", lambda _: None)

    pipeline = TrainingPipeline(config, _ctx(fake_project))
    result = pipeline.run(force=True, watch=False)
    assert result.status == PipelineStatus.RUNNING


def test_parse_running_jobs_output() -> None:
    stdout = """JOB_START
PID=12345
CWD=/home/robot/czy/exp1/exp_20260611_153045/agibot_x1_train-runner
RUN_NAME=test_20_video
TASK=x1_dh_stand
LOG_FILE=train_test_20_video.log
Learning iteration 140/5000
Mean reward: 11.20
Mean episode length: 1200.0
Learning iteration 142/5000
Mean reward: 12.34
Mean episode length: 1288.0
JOB_END
JOB_START
PID=67890
CWD=/tmp/other/train
RUN_NAME=
TASK=
LOG_FILE=
JOB_END
"""
    jobs = _parse_running_jobs_output(stdout)
    assert len(jobs) == 2
    assert jobs[0].pid == 12345
    assert jobs[0].timestamp_dir == "exp_20260611_153045"
    assert jobs[0].run_name == "test_20_video"
    assert jobs[0].task == "x1_dh_stand"
    assert jobs[0].metrics.learning_iteration == "142/5000"
    assert jobs[0].metrics.mean_reward == "12.34"
    assert jobs[1].pid == 67890
    assert jobs[1].timestamp_dir is None


def test_format_running_job_summary() -> None:
    from core.log_parser import TrainMetrics
    from core.pipeline import RemoteRunningJob

    job = RemoteRunningJob(
        pid=12345,
        remote_project_path="/home/robot/czy/exp1/exp_20260611_153045/agibot_x1_train-runner",
        timestamp_dir="exp_20260611_153045",
        run_name="test_20_video",
        task="x1_dh_stand",
        log_file="train_test_20_video.log",
        metrics=TrainMetrics(learning_iteration="142/5000", mean_reward="12.34"),
    )
    text = format_running_job_summary(job, index=1)
    assert "exp_20260611_153045" in text
    assert "pid=12345" in text
    assert "learning_iteration=142/5000" in text


def test_list_remote_running_jobs(config, monkeypatch) -> None:
    sample = """JOB_START
PID=111
CWD=/home/robot/czy/exp1/exp_20260101_120000/agibot_x1_train-runner
RUN_NAME=run_a
TASK=x1_dh_stand
LOG_FILE=train_run_a.log
JOB_END
"""

    def fake_ssh(cfg, cmd, *, timeout=30, accept_timeout=False):
        return subprocess.CompletedProcess([], 0, stdout=sample)

    import core.ssh as ssh_mod

    from core.pipeline import list_remote_running_jobs

    monkeypatch.setattr(ssh_mod, "run_ssh", fake_ssh)
    jobs = list_remote_running_jobs(config)
    assert len(jobs) == 1
    assert jobs[0].timestamp_dir == "exp_20260101_120000"


def test_stop_marks_stopped(config, fake_project: Path, mock_run_ssh, monkeypatch) -> None:
    monkeypatch.setattr("core.pipeline.time.sleep", lambda _: None)
    pipeline = TrainingPipeline(config, _ctx(fake_project))
    pipeline.run(force=True, watch=False)

    def no_process(*args, **kwargs):
        if "grep train.py" in args[1]:
            return subprocess.CompletedProcess([], 0, stdout="")
        return subprocess.CompletedProcess([], 0, stdout="")

    import core.ssh as ssh_mod

    monkeypatch.setattr(ssh_mod, "run_ssh", no_process)
    pipeline.stop()
    assert pipeline.ctx.status == PipelineStatus.STOPPED
