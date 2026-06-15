"""Remote training pipeline orchestration (aligned with post-201.5 Skill)."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from core.config import Config, log_filename, remote_conda_prefix
from core.exceptions import PipelineError, SshError, ValidationError
from core.log_parser import TrainMetrics, parse_metrics
from core import ssh as ssh_module
from core.validators import (
    validate_checkpoint,
    validate_project_path,
    validate_train_params,
)

if TYPE_CHECKING:
    pass


class PipelineStatus(str, Enum):
    PENDING = "pending"
    PREFLIGHT = "preflight"
    MKDIR = "mkdir"
    TRANSFERRING = "transferring"
    VERIFYING = "verifying"
    INSTALLING = "installing"
    STARTING = "starting"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STOPPED = "stopped"


StatusCallback = Callable[[PipelineStatus, str], None]


@dataclass
class PipelineContext:
    source_path: Path
    task: str
    run_name: str
    headless: bool
    resume: bool
    load_run: str | None = None
    checkpoint: int | None = None
    timestamp_dir: str | None = None
    remote_exp_path: str | None = None
    remote_project_path: str | None = None
    remote_pid: int | None = None
    log_file: str | None = None
    status: PipelineStatus = PipelineStatus.PENDING
    last_message: str = ""
    error: str | None = None
    _last_log_tail: str = field(default="", repr=False)


def build_train_command(ctx: PipelineContext) -> str:
    parts = [
        "python humanoid/scripts/train.py",
        f"--task={ctx.task}",
        f"--run_name={ctx.run_name}",
    ]
    if ctx.headless:
        parts.append("--headless")
    if ctx.resume:
        parts.extend(
            [
                "--resume",
                f"--load_run={ctx.load_run}",
                f"--checkpoint={ctx.checkpoint}",
            ]
        )
    return " ".join(parts)


class TrainingPipeline:
    def __init__(
        self,
        config: Config,
        ctx: PipelineContext,
        *,
        on_status: StatusCallback | None = None,
    ) -> None:
        self.config = config
        self.ctx = ctx
        self._on_status = on_status

    def _emit(self, status: PipelineStatus, message: str) -> None:
        self.ctx.status = status
        self.ctx.last_message = message
        if self._on_status:
            self._on_status(status, message)

    def _fail(self, status: PipelineStatus, message: str) -> PipelineContext:
        self.ctx.status = PipelineStatus.FAILED
        self.ctx.error = message
        self.ctx.last_message = message
        if self._on_status:
            self._on_status(PipelineStatus.FAILED, message)
        return self.ctx

    def validate_local(self) -> None:
        validate_train_params(
            resume=self.ctx.resume,
            load_run=self.ctx.load_run,
            checkpoint=self.ctx.checkpoint,
        )
        self.ctx.source_path = validate_project_path(str(self.ctx.source_path))
        if self.ctx.resume:
            assert self.ctx.load_run is not None
            assert self.ctx.checkpoint is not None
            validate_checkpoint(
                self.ctx.source_path,
                self.ctx.task,
                self.ctx.load_run,
                self.ctx.checkpoint,
            )

    def check_remote_training_process(self) -> int | None:
        cmd = (
            "ps aux | grep train.py | grep -v grep | grep -v 'bash -c' | head -1"
        )
        try:
            result = ssh_module.run_ssh(self.config, cmd, timeout=30)
        except SshError:
            return None
        return _parse_pid_from_ps(result.stdout)

    def run(self, *, dry_run: bool = False, force: bool = False, watch: bool = True) -> PipelineContext:
        try:
            self.validate_local()
        except ValidationError as exc:
            return self._fail(PipelineStatus.PENDING, str(exc))

        if not dry_run and not force:
            existing = self.check_remote_training_process()
            if existing is not None:
                raise PipelineError(
                    f"Remote train.py already running (PID {existing}). Use --force to continue."
                )

        steps = [
            (PipelineStatus.PREFLIGHT, self._step_preflight),
            (PipelineStatus.MKDIR, self._step_mkdir),
            (PipelineStatus.TRANSFERRING, self._step_transferring),
            (PipelineStatus.VERIFYING, self._step_verifying),
            (PipelineStatus.INSTALLING, self._step_installing),
            (PipelineStatus.STARTING, self._step_starting),
        ]

        if dry_run:
            self._print_dry_run()
            return self.ctx

        for status, step in steps:
            self._emit(status, f"starting {status.value}")
            try:
                step()
            except (SshError, PipelineError) as exc:
                return self._fail(status, str(exc))

        if watch:
            self._watch_running()
        return self.ctx

    def _print_dry_run(self) -> None:
        ts = "exp_YYYYMMDD_HHMMSS"
        exp_base = self.config.remote.exp_base
        project = self.config.remote.project_name
        remote_exp = f"{exp_base}/{ts}"
        remote_project = f"{remote_exp}/{project}"
        conda = remote_conda_prefix(self.config)
        log_file = log_filename(self.ctx.run_name)
        train_cmd = build_train_command(self.ctx)

        commands = [
            ("preflight", "echo connected"),
            ("preflight", f"{conda} && python --version && echo F1_OK"),
            ("mkdir", f"mkdir -p {remote_exp} && echo MKDIR_OK"),
            ("transferring", f"scp -r {self.ctx.source_path} -> {remote_exp}/"),
            (
                "transferring",
                f"rm -rf {remote_project}/skills {remote_project}/czy/data && echo CLEANED",
            ),
            (
                "verifying",
                f"test -f {remote_project}/humanoid/scripts/train.py && echo OK",
            ),
            (
                "verifying",
                f"test -f {remote_project}/logs/.../model_{self.ctx.checkpoint}.pt && echo CKPT_OK",
            ),
            (
                "installing",
                f"{conda} && cd {remote_project} && pip install -e . 2>&1 | tail -n 5",
            ),
            (
                "starting",
                f"{conda} && cd {remote_project} && nohup {train_cmd} > {log_file} 2>&1 & echo STARTED_PID=$!",
            ),
        ]
        for step, command in commands:
            print(f"[{step}] {command}")

    def _step_preflight(self) -> None:
        result = ssh_module.run_ssh(self.config, "echo connected", timeout=30)
        if "connected" not in result.stdout:
            raise PipelineError("SSH preflight failed: missing 'connected'")

        conda_cmd = (
            f"{remote_conda_prefix(self.config)} && python --version && echo F1_OK"
        )
        result = ssh_module.run_ssh(self.config, conda_cmd, timeout=30)
        output = result.stdout
        if "F1_OK" not in output:
            raise PipelineError("SSH preflight failed: F1 environment not OK")
        if "Python 3.8" not in output:
            raise PipelineError(f"Unexpected Python version in preflight: {output.strip()}")
        self._emit(PipelineStatus.PREFLIGHT, "F1_OK")

    def _step_mkdir(self) -> None:
        self.ctx.timestamp_dir = "exp_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        self.ctx.remote_exp_path = f"{self.config.remote.exp_base}/{self.ctx.timestamp_dir}"
        self.ctx.remote_project_path = (
            f"{self.ctx.remote_exp_path}/{self.config.remote.project_name}"
        )
        self.ctx.log_file = log_filename(self.ctx.run_name)

        cmd = f"mkdir -p {self.ctx.remote_exp_path} && echo MKDIR_OK"
        result = ssh_module.run_ssh(self.config, cmd, timeout=10)
        if "MKDIR_OK" not in result.stdout:
            raise PipelineError("Failed to create remote directory")
        self._emit(PipelineStatus.MKDIR, self.ctx.timestamp_dir)

    def _step_transferring(self) -> None:
        assert self.ctx.remote_exp_path is not None
        remote_dest = f"{self.ctx.remote_exp_path}/"
        ssh_module.run_scp_local_to_remote(
            self.config,
            str(self.ctx.source_path),
            remote_dest,
            timeout=None,
        )

        assert self.ctx.remote_project_path is not None
        clean_parts = [
            f"{self.ctx.remote_project_path}/{d}"
            for d in self.config.transfer.post_clean_dirs
        ]
        clean_cmd = f"rm -rf {' '.join(clean_parts)} && echo CLEANED"
        result = ssh_module.run_ssh(self.config, clean_cmd, timeout=60)
        if "CLEANED" not in result.stdout:
            raise PipelineError("Remote cleanup after scp did not complete")
        self._emit(PipelineStatus.TRANSFERRING, "CLEANED")

    def _step_verifying(self) -> None:
        assert self.ctx.remote_project_path is not None
        train_test = (
            f"test -f {self.ctx.remote_project_path}/humanoid/scripts/train.py "
            "&& echo OK || echo MISSING"
        )
        result = ssh_module.run_ssh(self.config, train_test, timeout=30)
        if "OK" not in result.stdout or "MISSING" in result.stdout:
            raise PipelineError("train.py missing on remote after transfer")

        if self.ctx.resume:
            assert self.ctx.load_run is not None
            assert self.ctx.checkpoint is not None
            ckpt = (
                f"{self.ctx.remote_project_path}/logs/{self.ctx.task}/exported_data/"
                f"{self.ctx.load_run}/model_{self.ctx.checkpoint}.pt"
            )
            ckpt_test = f"test -f {ckpt} && echo CKPT_OK || echo CKPT_MISSING"
            result = ssh_module.run_ssh(self.config, ckpt_test, timeout=30)
            if "CKPT_OK" not in result.stdout:
                raise PipelineError(f"Checkpoint missing on remote: {ckpt}")
            self._emit(PipelineStatus.VERIFYING, "CKPT_OK")
        else:
            self._emit(PipelineStatus.VERIFYING, "OK")

    def _step_installing(self) -> None:
        assert self.ctx.remote_project_path is not None
        cmd = (
            f"{remote_conda_prefix(self.config)} && "
            f"cd {self.ctx.remote_project_path} && "
            "pip install -e . 2>&1 | tail -n 5"
        )
        result = ssh_module.run_ssh(self.config, cmd, timeout=300)
        output = (result.stdout or "") + (result.stderr or "")
        if "Successfully installed" not in output and "Requirement already satisfied" not in output:
            raise PipelineError(f"pip install failed: {output.strip()}")
        self._emit(PipelineStatus.INSTALLING, "pip install OK")

    def _step_starting(self) -> None:
        assert self.ctx.remote_project_path is not None
        assert self.ctx.log_file is not None
        train_cmd = build_train_command(self.ctx)
        cmd = (
            f"{remote_conda_prefix(self.config)} && "
            f"cd {self.ctx.remote_project_path} && "
            f"nohup {train_cmd} > {self.ctx.log_file} 2>&1 & echo STARTED_PID=$!"
        )
        try:
            ssh_module.run_ssh(self.config, cmd, timeout=120, accept_timeout=True)
        except SshError:
            pass

        time.sleep(45)
        pid = self._resolve_train_pid()
        if pid is None:
            log_tail = self.fetch_logs(lines=50)
            raise PipelineError(
                f"Training process not found after start. Log tail:\n{log_tail}"
            )
        self.ctx.remote_pid = pid
        self._emit(PipelineStatus.RUNNING, f"remote_pid={pid}")

    def _resolve_train_pid(self) -> int | None:
        if self.ctx.remote_pid is not None:
            return self.ctx.remote_pid
        return self.check_remote_training_process()

    def _watch_running(self) -> None:
        interval = self.config.server.poll_interval_sec
        while True:
            metrics, alive = self.poll_once()
            if metrics.learning_iteration:
                print(
                    f"[running] iteration={metrics.learning_iteration} "
                    f"reward={metrics.mean_reward} ep_len={metrics.mean_episode_length}"
                )
            if not alive:
                if "Traceback" in self.ctx._last_log_tail:
                    self._fail(PipelineStatus.RUNNING, "Training crashed (see logs)")
                else:
                    self.ctx.status = PipelineStatus.COMPLETED
                    self._emit(PipelineStatus.COMPLETED, "Training process ended")
                break
            time.sleep(interval)

    def poll_once(self) -> tuple[TrainMetrics, bool]:
        assert self.ctx.remote_project_path is not None
        assert self.ctx.log_file is not None
        cmd = (
            "ps aux | grep train.py | grep -v grep | grep -v 'bash -c' | head -1; "
            "echo '===== LOG ====='; "
            f"tail -n 45 {self.ctx.remote_project_path}/{self.ctx.log_file}"
        )
        result = ssh_module.run_ssh(self.config, cmd, timeout=30)
        parts = result.stdout.split("===== LOG =====", 1)
        ps_line = parts[0].strip()
        log_tail = parts[1] if len(parts) > 1 else ""
        self.ctx._last_log_tail = log_tail
        pid = _parse_pid_from_ps(ps_line)
        alive = pid is not None
        if pid is not None:
            self.ctx.remote_pid = pid
        return parse_metrics(log_tail), alive

    def fetch_logs(self, lines: int = 45) -> str:
        assert self.ctx.remote_project_path is not None
        assert self.ctx.log_file is not None
        cmd = f"tail -n {lines} {self.ctx.remote_project_path}/{self.ctx.log_file}"
        result = ssh_module.run_ssh(self.config, cmd, timeout=30)
        return result.stdout

    def stop(self) -> None:
        pid = self.ctx.remote_pid or self.check_remote_training_process()
        if pid is None:
            self.ctx.status = PipelineStatus.STOPPED
            self._emit(PipelineStatus.STOPPED, "no running process")
            return
        ssh_module.run_ssh(self.config, f"kill {pid}", timeout=10)
        time.sleep(2)
        if self.check_remote_training_process() is None:
            self.ctx.status = PipelineStatus.STOPPED
            self._emit(PipelineStatus.STOPPED, f"killed pid {pid}")
        else:
            raise PipelineError(f"Failed to stop process {pid}")


def _parse_pid_from_ps(ps_line: str) -> int | None:
    if not ps_line.strip():
        return None
    match = re.search(r"^\S+\s+(\d+)", ps_line.strip())
    if match:
        return int(match.group(1))
    return None


_TIMESTAMP_RE = re.compile(r"exp_\d{8}_\d{6}")


@dataclass
class RemoteRunningJob:
    pid: int
    remote_project_path: str
    timestamp_dir: str | None = None
    run_name: str | None = None
    task: str | None = None
    log_file: str | None = None
    metrics: TrainMetrics = field(default_factory=TrainMetrics)


def _build_list_running_jobs_remote_command() -> str:
    return (
        "ps aux | grep '[h]umanoid/scripts/train.py' | while read -r _user pid _rest; do "
        'cwd=$(readlink -f /proc/$pid/cwd 2>/dev/null); '
        'args=$(ps -p $pid -o args= 2>/dev/null); '
        """run_name=$(echo "$args" | sed -n 's/.*--run_name=\\([^ ]*\\).*/\\1/p'); """
        """task=$(echo "$args" | sed -n 's/.*--task=\\([^ ]*\\).*/\\1/p'); """
        'if [ -n "$run_name" ]; then log_file="train_${run_name}.log"; '
        'else log_file=$(ls -t "$cwd"/train_*.log 2>/dev/null | head -1); '
        'log_file=$(basename "$log_file" 2>/dev/null); fi; '
        'echo "JOB_START"; '
        'echo "PID=$pid"; '
        'echo "CWD=$cwd"; '
        'echo "RUN_NAME=$run_name"; '
        'echo "TASK=$task"; '
        'echo "LOG_FILE=$log_file"; '
        'if [ -n "$log_file" ] && [ -f "$cwd/$log_file" ]; then '
        'tail -n 15 "$cwd/$log_file"; '
        'fi; '
        'echo "JOB_END"; '
        "done"
    )


def _parse_running_jobs_output(stdout: str) -> list[RemoteRunningJob]:
    jobs: list[RemoteRunningJob] = []
    for block in stdout.split("JOB_START"):
        if "PID=" not in block:
            continue
        fields: dict[str, str] = {}
        log_lines: list[str] = []
        in_log = False
        for line in block.splitlines():
            if line.strip() == "JOB_END":
                break
            if line.startswith("PID="):
                fields["pid"] = line[4:].strip()
                in_log = False
            elif line.startswith("CWD="):
                fields["cwd"] = line[4:].strip()
                in_log = False
            elif line.startswith("RUN_NAME="):
                fields["run_name"] = line[9:].strip()
                in_log = False
            elif line.startswith("TASK="):
                fields["task"] = line[5:].strip()
                in_log = False
            elif line.startswith("LOG_FILE="):
                fields["log_file"] = line[9:].strip()
                in_log = True
            elif in_log:
                log_lines.append(line)

        if "pid" not in fields or "cwd" not in fields:
            continue
        cwd = fields["cwd"]
        timestamp_match = _TIMESTAMP_RE.search(cwd)
        run_name = fields.get("run_name") or None
        task = fields.get("task") or None
        log_file = fields.get("log_file") or None
        if run_name == "":
            run_name = None
        if task == "":
            task = None
        if log_file == "":
            log_file = None

        jobs.append(
            RemoteRunningJob(
                pid=int(fields["pid"]),
                remote_project_path=cwd,
                timestamp_dir=timestamp_match.group(0) if timestamp_match else None,
                run_name=run_name,
                task=task,
                log_file=log_file,
                metrics=parse_metrics("\n".join(log_lines)),
            )
        )
    return jobs


def list_remote_running_jobs(config: Config) -> list[RemoteRunningJob]:
    """List all remote humanoid train.py processes with log metrics."""
    cmd = _build_list_running_jobs_remote_command()
    result = ssh_module.run_ssh(config, cmd, timeout=60)
    return _parse_running_jobs_output(result.stdout)


def format_running_job_summary(job: RemoteRunningJob, *, index: int | None = None) -> str:
    header = job.timestamp_dir or job.remote_project_path
    if index is not None:
        title = f"--- [{index}] {header} ---"
    else:
        title = f"--- {header} ---"
    lines = [
        title,
        f"pid={job.pid}",
    ]
    if job.task:
        lines.append(f"task={job.task}")
    if job.run_name:
        lines.append(f"run_name={job.run_name}")
    lines.append(f"project_path={job.remote_project_path}")
    if job.log_file:
        lines.append(f"log_file={job.log_file}")
    for key, value in job.metrics.as_dict().items():
        if value is not None:
            lines.append(f"{key}={value}")
    return "\n".join(lines)


def resolve_context_from_timestamp(
    config: Config,
    timestamp_dir: str,
    *,
    run_name: str | None = None,
    task: str | None = None,
) -> PipelineContext:
    """Rebuild a minimal context for watch/logs/stop subcommands."""
    remote_exp = f"{config.remote.exp_base}/{timestamp_dir}"
    remote_project = f"{remote_exp}/{config.remote.project_name}"
    defaults = config.defaults
    rn = run_name or defaults.run_name
    return PipelineContext(
        source_path=Path(defaults.local_path),
        task=task or defaults.task,
        run_name=rn,
        headless=defaults.headless,
        resume=defaults.resume,
        load_run=defaults.load_run,
        checkpoint=defaults.checkpoint,
        timestamp_dir=timestamp_dir,
        remote_exp_path=remote_exp,
        remote_project_path=remote_project,
        log_file=log_filename(rn),
        status=PipelineStatus.RUNNING,
    )
