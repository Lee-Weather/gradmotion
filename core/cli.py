"""Command-line interface for the training pipeline."""

from __future__ import annotations

import argparse
import sys

from core.config import Config, load_config, ssh_target
from core.exceptions import GradMotionError, PipelineError, SshSetupError, ValidationError
from core.pipeline import (
    PipelineContext,
    PipelineStatus,
    TrainingPipeline,
    format_running_job_summary,
    list_remote_running_jobs,
    resolve_context_from_timestamp,
)
from core.ssh import test_passwordless_ssh
from core.ssh_setup import ensure_ssh_configured, setup_ssh_interactive


def _print_status(status: str, message: str) -> None:
    print(f"[{status}] {message}")


def _build_context_from_args(args: argparse.Namespace) -> PipelineContext:
    config = load_config()
    defaults = config.defaults
    resume = defaults.resume if args.resume is None else args.resume

    load_run = args.load_run if args.load_run is not None else defaults.load_run
    checkpoint = args.checkpoint if args.checkpoint is not None else defaults.checkpoint

    return PipelineContext(
        source_path=args.path or defaults.local_path,
        task=args.task or defaults.task,
        run_name=args.run_name or defaults.run_name,
        headless=args.headless if args.headless is not None else defaults.headless,
        resume=resume,
        load_run=load_run,
        checkpoint=checkpoint,
    )


def _require_ssh(config: Config) -> int | None:
    """Exit code when SSH is not ready; None when OK to proceed."""
    if ensure_ssh_configured(config):
        return None
    return 1


def cmd_setup_ssh(_args: argparse.Namespace) -> int:
    config = load_config()
    target = ssh_target(config)
    if test_passwordless_ssh(config):
        print(f"Passwordless SSH already works for {target}")
        return 0
    setup_ssh_interactive(config)
    return 0


def cmd_preflight(_args: argparse.Namespace) -> int:
    config = load_config()
    if (code := _require_ssh(config)) is not None:
        return code
    ctx = _build_context_from_args(_args)
    pipeline = TrainingPipeline(config, ctx, on_status=_print_status)
    pipeline._step_preflight()
    print("Preflight OK")
    return 0


def cmd_dry_run(args: argparse.Namespace) -> int:
    config = load_config()
    ctx = _build_context_from_args(args)
    pipeline = TrainingPipeline(config, ctx, on_status=_print_status)
    pipeline.run(dry_run=True)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    config = load_config()
    if (code := _require_ssh(config)) is not None:
        return code
    ctx = _build_context_from_args(args)
    pipeline = TrainingPipeline(config, ctx, on_status=_print_status)
    result = pipeline.run(force=args.force, watch=not args.no_watch)
    if result.status == PipelineStatus.FAILED:
        print(f"FAILED: {result.error}", file=sys.stderr)
        return 1
    if result.timestamp_dir:
        print(f"Experiment directory: {result.timestamp_dir}")
    if result.remote_pid:
        print(f"Remote PID: {result.remote_pid}")
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    config = load_config()
    if (code := _require_ssh(config)) is not None:
        return code
    ctx = resolve_context_from_timestamp(
        config,
        args.timestamp,
        run_name=args.run_name,
        task=args.task,
    )
    pipeline = TrainingPipeline(config, ctx, on_status=_print_status)
    pipeline._watch_running()
    return 0 if ctx.status != PipelineStatus.FAILED else 1


def cmd_logs(args: argparse.Namespace) -> int:
    config = load_config()
    if (code := _require_ssh(config)) is not None:
        return code
    ctx = resolve_context_from_timestamp(
        config,
        args.timestamp,
        run_name=args.run_name,
        task=args.task,
    )
    pipeline = TrainingPipeline(config, ctx)
    print(pipeline.fetch_logs(lines=args.lines))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    config = load_config()
    if (code := _require_ssh(config)) is not None:
        return code
    if args.timestamp is None:
        jobs = list_remote_running_jobs(config)
        if not jobs:
            print("No running training jobs.")
            return 0
        print(f"Found {len(jobs)} running training job(s):\n")
        for index, job in enumerate(jobs, start=1):
            print(format_running_job_summary(job, index=index))
            if index < len(jobs):
                print()
        return 0

    ctx = resolve_context_from_timestamp(
        config,
        args.timestamp,
        run_name=args.run_name,
        task=args.task,
    )
    pipeline = TrainingPipeline(config, ctx)
    metrics, alive = pipeline.poll_once()
    print(f"alive={alive} pid={ctx.remote_pid}")
    for key, value in metrics.as_dict().items():
        print(f"{key}={value}")
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    config = load_config()
    if (code := _require_ssh(config)) is not None:
        return code
    ctx = resolve_context_from_timestamp(
        config,
        args.timestamp,
        run_name=args.run_name,
        task=args.task,
    )
    if args.pid:
        ctx.remote_pid = args.pid
    pipeline = TrainingPipeline(config, ctx, on_status=_print_status)
    pipeline.stop()
    return 0


def _add_train_args(parser: argparse.ArgumentParser) -> None:
    config = load_config()
    defaults = config.defaults
    parser.add_argument(
        "--path",
        help=f"Local project path (default: {defaults.local_path})",
    )
    parser.add_argument("--task", help=f"Training task (default: {defaults.task})")
    parser.add_argument("--run-name", help=f"Run name (default: {defaults.run_name})")
    parser.add_argument(
        "--headless",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Run training headless",
    )
    parser.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Resume from checkpoint",
    )
    parser.add_argument("--load-run", help="Load run name for resume")
    parser.add_argument("--checkpoint", type=int, help="Checkpoint index for resume")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Start even if remote train.py is already running",
    )


def _add_timestamp_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "timestamp",
        help="Experiment timestamp directory (e.g. exp_20260611_153045)",
    )
    parser.add_argument("--run-name", help="Override run name for log file path")
    parser.add_argument("--task", help="Override task name")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gradmotion-pipeline",
        description="Remote training pipeline for 10.12.201.5 (post-201.5 Skill)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    setup_ssh = sub.add_parser(
        "setup-ssh",
        help="Configure passwordless SSH (one-time password, then key auth)",
    )
    setup_ssh.set_defaults(func=cmd_setup_ssh)

    preflight = sub.add_parser("preflight", help="SSH and conda F1 check only")
    _add_train_args(preflight)
    preflight.set_defaults(func=cmd_preflight)

    dry_run = sub.add_parser("dry-run", help="Print pipeline commands without executing")
    _add_train_args(dry_run)
    dry_run.set_defaults(func=cmd_dry_run)

    run = sub.add_parser("run", help="Run full training pipeline")
    _add_train_args(run)
    run.add_argument(
        "--no-watch",
        action="store_true",
        help="Exit after starting training without polling logs",
    )
    run.set_defaults(func=cmd_run)

    watch = sub.add_parser("watch", help="Poll logs for an existing experiment")
    _add_timestamp_args(watch)
    watch.set_defaults(func=cmd_watch)

    logs = sub.add_parser("logs", help="Fetch training log tail once")
    _add_timestamp_args(logs)
    logs.add_argument("--lines", type=int, default=45, help="Number of log lines")
    logs.set_defaults(func=cmd_logs)

    status = sub.add_parser(
        "status",
        help="List all running trainings, or show one experiment by timestamp",
    )
    status.add_argument(
        "timestamp",
        nargs="?",
        default=None,
        help="Experiment directory (e.g. exp_20260611_153045); omit to list all running jobs",
    )
    status.add_argument("--run-name", help="Override run name for log file path")
    status.add_argument("--task", help="Override task name")
    status.set_defaults(func=cmd_status)

    stop = sub.add_parser("stop", help="Stop remote training process")
    _add_timestamp_args(stop)
    stop.add_argument("--pid", type=int, help="Explicit PID to kill")
    stop.set_defaults(func=cmd_stop)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        code = args.func(args)
    except ValidationError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        code = 1
    except PipelineError as exc:
        print(f"Pipeline error: {exc}", file=sys.stderr)
        code = 1
    except SshSetupError as exc:
        print(f"SSH setup error: {exc}", file=sys.stderr)
        code = 1
    except GradMotionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        code = 1
    sys.exit(code)


if __name__ == "__main__":
    main()
