"""Shared deploy-kit execution helpers for DDNS Clienter deployment."""

from functools import partial
from pathlib import Path

from deploy_kit.execution import CommandExecutor, redact_secrets, say_it
from deploy_kit.execution import remote_output as _remote_output
from deploy_kit.execution import run_checked as _run_checked
from deploy_kit.execution import run_local as _run_local
from deploy_kit.execution import run_local_warn as _run_local_warn
from deploy_kit.execution import run_warn as _run_warn

__all__ = [
    "EXECUTOR",
    "REPO_ROOT",
    "redact_secrets",
    "remote_output",
    "run_checked",
    "run_local",
    "run_local_warn",
    "run_warn",
    "say_it",
]

REPO_ROOT = Path(__file__).resolve().parents[2]
EXECUTOR = CommandExecutor(REPO_ROOT)
run_local = partial(_run_local, executor=EXECUTOR)
run_local_warn = partial(_run_local_warn, executor=EXECUTOR)
run_checked = partial(_run_checked, executor=EXECUTOR)
run_warn = partial(_run_warn, executor=EXECUTOR)
remote_output = partial(_remote_output, executor=EXECUTOR)
