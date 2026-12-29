"""Tests for the deploy-kit based DDNS Clienter deployment tool."""

from dataclasses import replace
from pathlib import Path
from typing import Self

import pytest
from click.testing import CliRunner
from deploy_kit import pipeline
from deploy_kit.config import (
    DEFAULT_BASE_IMAGE,
    DEFAULT_CONTAINER_ENV_FILE,
    DEFAULT_CONTAINER_PLATFORM,
    DEFAULT_CONTAINER_RESTART_POLICY,
    ContainerDeliveryOverrideConfigAbc,
    ContainerMount,
    DeliveryMode,
    EnvContainerConfigAbc,
    EnvContainerOverridesConfigAbc,
    PullPolicy,
)
from deploy_kit.docker import render_run_command
from deploy_kit.docker import resolve_container_spec as resolve_kit_container_spec
from deploy_kit.errors import CommandError, ConfigError, ValidationError

from ddns_clienter import __version__
from tools.deploy import cli as cli_mod
from tools.deploy import containers, operations, runtime
from tools.deploy.cli import cli
from tools.deploy.cli_args import DEFAULT_ENV
from tools.deploy.config import DeployConfig

_REGISTRY_HOST = "registry.example.com"
_REGISTRY_NAMESPACE = "example"
_PROJECT_NAME = "ddns-clienter"
_APP_ROLE = "app"
_SSH_HOST = "prd.example.com"
_SSH_PORT = 22
_SSH_USER = "user"
_WORKPATH = "/srv/ddns-clienter"
_CONTAINER_NAME = f"{_PROJECT_NAME}-prd-{_APP_ROLE}"
_CONTAINER_COMMAND = ("/app/entrypoint.sh",)
_CONTAINER_NETWORK = "test-network"
_CONTAINER_IP = "172.20.0.122"
_CONTAINER_PUBLISH = "127.0.0.1:8000:8000"
_CONTAINER_MOUNT_SOURCE = "/srv/ddns-clienter/app.toml"
_CONTAINER_MOUNT_TARGET = "/etc/app.toml"
_CONTAINER_RO_MOUNT_SOURCE = "/srv/ddns-clienter/resolv.conf"
_CONTAINER_RO_MOUNT_TARGET = "/etc/resolv.conf"
_TILDE_MOUNT_SOURCE = "~/app/extra.conf"
_TILDE_MOUNT_TARGET = "/etc/extra.conf"
_REMOTE_PLATFORM = "linux/amd64"
_BUILD_ENV = "test-build-env"
_EXAMPLE_WORKPATH = "/srv/ddns-clienter"
_EXAMPLE_CONTAINER_NETWORK = "example-network"
_EXAMPLE_CONTAINER_IP = "172.20.0.100"
_EXAMPLE_BUILD_ENV = "example"
_EXAMPLE_MOUNT_SOURCE = "/srv/ddns-clienter/ddns-clienter.toml"
_EXAMPLE_MOUNT_TARGET = "/etc/ddns-clienter.toml"
_EXAMPLE_RESOLV_SOURCE = "/srv/ddns-clienter/resolv.conf"
_EXAMPLE_RESOLV_TARGET = "/etc/resolv.conf"
_EXAMPLE_SSH_HOST = "prd.example.com"
_EXAMPLE_SSH_USER = "user"
_ENV = "prd"
_COMMANDS = ("build", "push", "send", "deploy")
_ERROR_MESSAGE = "boom"
_INVALID_IP = "not-an-ip"
_COLON_PATH = "/srv/ddns-clienter:ro"
_RELATIVE_WORKPATH = "relative/ddns-clienter"
_UNKNOWN_ROLE = "other"
_UNKNOWN_ENV = "staging"
_REMOTE_LOAD_COMMAND = "gunzip -c | docker load"
_PUSH_CALL = "push"
_PULL_CALL = "pull"
_STREAM_CALL = "stream"
_PREFLIGHT_CALL = "preflight"
_RECREATE_CALL = "recreate"
_PREFLIGHT_TIMEOUT = 30.0

_BASE_CONFIG = f"""
name = "{_PROJECT_NAME}"

[container]
roles = ["{_APP_ROLE}"]

[container.registry]
host = "{_REGISTRY_HOST}"
namespace = "{_REGISTRY_NAMESPACE}"
image = "{_PROJECT_NAME}"
untagged_env = "prd"

[container.build]
base_image = "{DEFAULT_BASE_IMAGE}"
platform = "{_REMOTE_PLATFORM}"
build_args = {{ BUILD_ENV = "{_BUILD_ENV}" }}
pull_base = "warn"
inspect_base = true
prune = "warn"

[container.delivery]
mode = "registry"
remote_pull = true
remote_pull_platform = "{_REMOTE_PLATFORM}"

[env.prd]
workpath = "{_WORKPATH}"
container_network = "{_CONTAINER_NETWORK}"

[env.prd.containers.app]
command = ["{_CONTAINER_COMMAND[0]}"]
ip = "{_CONTAINER_IP}"
publish = ""

[[env.prd.containers.app.mounts]]
source = "{_CONTAINER_MOUNT_SOURCE}"
target = "{_CONTAINER_MOUNT_TARGET}"

[[env.prd.containers.app.mounts]]
source = "{_CONTAINER_RO_MOUNT_SOURCE}"
target = "{_CONTAINER_RO_MOUNT_TARGET}"
read_only = true

[env.prd.ssh]
host = "{_SSH_HOST}"
port = {_SSH_PORT}
user = "{_SSH_USER}"
"""

_DELIVERY_OVERRIDE_HEADER = "[env.prd.container.delivery]\n"


def _write_config(tmp_path: Path, content: str) -> Path:
    config_path = tmp_path / "deploy.toml"
    config_path.write_text(content, encoding="utf-8")
    return config_path


def _config_with_delivery(tmp_path: Path, extra: str) -> DeployConfig:
    content = f"{_BASE_CONFIG}\n{_DELIVERY_OVERRIDE_HEADER}{extra}\n"
    return DeployConfig.from_toml(_write_config(tmp_path, content), env=_ENV)


@pytest.fixture
def cfg(tmp_path: Path) -> DeployConfig:
    return DeployConfig.from_toml(_write_config(tmp_path, _BASE_CONFIG), env=_ENV)


def _with_container(cfg: DeployConfig, **changes: object) -> DeployConfig:
    container = replace(cfg.env.containers[_APP_ROLE], **changes)
    return replace(
        cfg,
        env=replace(cfg.env, containers={_APP_ROLE: container}),
    )


class _FakeSshConnection:
    instances: list[_FakeSshConnection] = []

    def __init__(self, target: object) -> None:
        self.target = target
        self.closed = False
        self.instances.append(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self.closed = True


def _reset_fake_ssh() -> None:
    _FakeSshConnection.instances = []


def _patch_pipeline(
    monkeypatch: pytest.MonkeyPatch, events: list[tuple[str, object]]
) -> None:
    monkeypatch.setattr(
        pipeline,
        "push_image",
        lambda image, **kwargs: events.append((_PUSH_CALL, (image, kwargs))),
    )
    monkeypatch.setattr(
        pipeline,
        "pull_image",
        lambda conn, image, **kwargs: events.append(
            (_PULL_CALL, (conn, image, kwargs))
        ),
    )
    monkeypatch.setattr(
        pipeline,
        "stream_image",
        lambda conn, image, **kwargs: events.append(
            (_STREAM_CALL, (conn, image, kwargs))
        ),
    )
    monkeypatch.setattr(
        pipeline,
        "recreate_container",
        lambda conn, spec, **kwargs: events.append(
            (_RECREATE_CALL, (conn, spec, kwargs))
        ),
    )


def test_cli_help_lists_all_commands() -> None:
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    for name in _COMMANDS:
        assert name in result.output


def test_cli_without_command_prints_help() -> None:
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0
    for name in _COMMANDS:
        assert name in result.output


def test_cli_rejects_unknown_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_config(tmp_path, _BASE_CONFIG)
    monkeypatch.setattr(runtime, "REPO_ROOT", tmp_path)
    result = CliRunner().invoke(cli, ["--env", _UNKNOWN_ENV, "deploy"])
    assert result.exit_code != 0
    message = str(result.exception)
    assert _UNKNOWN_ENV in message
    assert _ENV in message


def test_default_env_matches_config_env() -> None:
    assert DEFAULT_ENV == _ENV


def test_load_config_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="configuration file not found"):
        DeployConfig.from_toml(tmp_path / "deploy.toml", env=_ENV)


def test_load_config_prd(cfg: DeployConfig) -> None:
    assert cfg.name == _PROJECT_NAME
    assert cfg.env.name == _ENV
    assert cfg.env.ssh.host == _SSH_HOST
    assert cfg.env.ssh.port == _SSH_PORT
    assert cfg.env.ssh.user == _SSH_USER
    assert cfg.env.workpath == _WORKPATH
    assert cfg.ssh_target.host == _SSH_HOST
    assert cfg.image_full_name == (
        f"{_REGISTRY_HOST}/{_REGISTRY_NAMESPACE}/{_PROJECT_NAME}"
    )
    assert cfg.roles == (_APP_ROLE,)
    assert cfg.container.build.build_args == (("BUILD_ENV", _BUILD_ENV),)
    assert cfg.env.container_env_file == DEFAULT_CONTAINER_ENV_FILE
    assert cfg.env.container_network == _CONTAINER_NETWORK
    assert cfg.env.container_platform == DEFAULT_CONTAINER_PLATFORM
    assert cfg.env.container_restart_policy == DEFAULT_CONTAINER_RESTART_POLICY
    container = cfg.env.containers[_APP_ROLE]
    assert isinstance(container, EnvContainerConfigAbc)
    assert container.command == _CONTAINER_COMMAND
    assert container.env_file is None
    assert container.network is None
    assert container.platform is None
    assert container.restart_policy is None
    assert container.ip == _CONTAINER_IP
    assert container.publish == ""
    assert container.mounts == (
        ContainerMount(_CONTAINER_MOUNT_SOURCE, _CONTAINER_MOUNT_TARGET),
        ContainerMount(_CONTAINER_RO_MOUNT_SOURCE, _CONTAINER_RO_MOUNT_TARGET, True),
    )
    assert cfg.delivery.mode is DeliveryMode.REGISTRY
    assert cfg.delivery.remote_pull is True
    assert cfg.delivery.remote_pull_platform == _REMOTE_PLATFORM
    assert cfg.delivery.restart_command == ""


def test_load_config_build_defaults(tmp_path: Path) -> None:
    content = f"""
name = "{_PROJECT_NAME}"

[container]
roles = ["{_APP_ROLE}"]

[container.registry]
host = "{_REGISTRY_HOST}"
namespace = "{_REGISTRY_NAMESPACE}"
image = "{_PROJECT_NAME}"

[env.prd]
workpath = "{_WORKPATH}"

[env.prd.containers.app]
command = ["{_CONTAINER_COMMAND[0]}"]
"""
    cfg = DeployConfig.from_toml(_write_config(tmp_path, content), env=_ENV)
    build = cfg.container.build
    assert build.base_image == ""
    assert build.build_args == ()
    assert build.pull_base is PullPolicy.WARN
    assert build.inspect_base is False
    assert build.prune is PullPolicy.SKIP


def test_load_config_example_file() -> None:
    example = Path(__file__).resolve().parents[2] / "deploy.toml.example"
    cfg = DeployConfig.from_toml(example, env=_ENV)
    assert cfg.name == _PROJECT_NAME
    assert cfg.env.workpath == _EXAMPLE_WORKPATH
    assert cfg.container.build.build_args == (("BUILD_ENV", _EXAMPLE_BUILD_ENV),)
    assert cfg.env.ssh.host == _EXAMPLE_SSH_HOST
    assert cfg.env.ssh.user == _EXAMPLE_SSH_USER
    assert cfg.env.container_env_file == DEFAULT_CONTAINER_ENV_FILE
    assert cfg.env.container_network == _EXAMPLE_CONTAINER_NETWORK
    assert cfg.env.container_platform == DEFAULT_CONTAINER_PLATFORM
    assert cfg.env.container_restart_policy == DEFAULT_CONTAINER_RESTART_POLICY
    container = cfg.env.containers[_APP_ROLE]
    assert container.command == _CONTAINER_COMMAND
    assert container.ip == _EXAMPLE_CONTAINER_IP
    assert container.publish == ""
    assert container.mounts == (
        ContainerMount(_EXAMPLE_MOUNT_SOURCE, _EXAMPLE_MOUNT_TARGET, True),
        ContainerMount(_EXAMPLE_RESOLV_SOURCE, _EXAMPLE_RESOLV_TARGET, True),
    )
    assert cfg.delivery.mode is DeliveryMode.REGISTRY
    assert cfg.delivery.restart_command == ""


def test_load_config_requires_project_name(tmp_path: Path) -> None:
    content = _BASE_CONFIG.replace(f'name = "{_PROJECT_NAME}"\n', "")
    with pytest.raises(ConfigError, match="name: required"):
        DeployConfig.from_toml(_write_config(tmp_path, content), env=_ENV)


def test_load_config_rejects_container_name_field(tmp_path: Path) -> None:
    content = _BASE_CONFIG.replace(
        f'command = ["{_CONTAINER_COMMAND[0]}"]',
        f'name = "{_CONTAINER_NAME}"\ncommand = ["{_CONTAINER_COMMAND[0]}"]',
    )
    with pytest.raises(ConfigError, match=r"containers\.app\.name: unknown key"):
        DeployConfig.from_toml(_write_config(tmp_path, content), env=_ENV)


def test_cli_dispatches_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    loaded: list[tuple[object, str]] = []
    calls: list[tuple[str, object]] = []

    monkeypatch.setattr(runtime, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        DeployConfig,
        "from_toml",
        classmethod(lambda cls, path, *, env: loaded.append((path, env)) or cfg),
    )
    for command in _COMMANDS:
        monkeypatch.setattr(
            operations,
            f"cmd_{command}",
            lambda config, name=command: calls.append((name, config)),
        )
        result = CliRunner().invoke(cli, [command])
        assert result.exit_code == 0, result.output

    assert loaded == [
        (tmp_path / "deploy.toml", _ENV),
    ] * len(_COMMANDS)
    assert calls == [(name, cfg) for name in _COMMANDS]


def test_build_image_passes_package_version(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[dict[str, object]] = []
    image = cfg.image_ref

    monkeypatch.setattr(
        containers,
        "build_env",
        lambda config, **kwargs: calls.append({"config": config, **kwargs}) or image,
    )
    monkeypatch.setattr(runtime, "say_it", lambda message: None)

    assert containers.build_image(cfg) == image
    assert calls == [
        {
            "config": cfg,
            "executor": runtime.EXECUTOR,
            "extra_build_args": {containers.IMAGE_VERSION_ARG: __version__},
        }
    ]


def test_push_calls_push_image(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[tuple[object, object]] = []
    monkeypatch.setattr(
        containers,
        "push_image",
        lambda image, *, executor: calls.append((image, executor)),
    )
    monkeypatch.setattr(runtime, "say_it", lambda message: None)

    containers.push(cfg)
    assert calls == [(cfg.image_ref, runtime.EXECUTOR)]


def test_send_streams_image_via_ssh(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    _reset_fake_ssh()
    streamed: list[tuple[object, object, dict[str, object]]] = []

    def fake_stream(conn: object, image: object, **kwargs: object) -> None:
        streamed.append((conn, image, kwargs))

    monkeypatch.setattr(containers, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(containers, "stream_image", fake_stream)
    monkeypatch.setattr(runtime, "say_it", lambda message: None)

    containers.send(cfg)
    assert [conn.target for conn in _FakeSshConnection.instances] == [cfg.ssh_target]
    assert len(streamed) == 1
    conn, image, kwargs = streamed[0]
    assert isinstance(conn, _FakeSshConnection)
    assert image == cfg.image_ref
    assert kwargs == {
        "executor": runtime.EXECUTOR,
        "compressor": cfg.delivery.compressor,
        "remote_load_command": None,
    }


def test_container_spec_uses_kit_container_config(cfg: DeployConfig) -> None:
    container = cfg.env.containers[_APP_ROLE]
    spec = resolve_kit_container_spec(cfg, _APP_ROLE)
    assert spec.image == cfg.image_full_name
    assert spec.name == _CONTAINER_NAME
    assert spec.command == _CONTAINER_COMMAND
    assert spec.network == _CONTAINER_NETWORK
    assert spec.ip == _CONTAINER_IP
    assert spec.platform == DEFAULT_CONTAINER_PLATFORM
    assert spec.env_file == DEFAULT_CONTAINER_ENV_FILE
    assert spec.env_vars == ()
    assert spec.publish == ""
    assert spec.restart_policy == DEFAULT_CONTAINER_RESTART_POLICY
    assert spec.mounts == container.mounts
    command = render_run_command(spec, workdir=_WORKPATH)
    assert command.startswith(f"cd {_WORKPATH} && docker run")
    assert f"--network {_CONTAINER_NETWORK} --ip {_CONTAINER_IP}" in command
    assert f"--env-file {DEFAULT_CONTAINER_ENV_FILE}" in command
    assert f"-v {_CONTAINER_MOUNT_SOURCE}:{_CONTAINER_MOUNT_TARGET}" in command
    assert f"-v {_CONTAINER_RO_MOUNT_SOURCE}:{_CONTAINER_RO_MOUNT_TARGET}:ro" in command
    assert f"--name {_CONTAINER_NAME}" in command
    assert "--restart unless-stopped" in command
    assert f"--platform={DEFAULT_CONTAINER_PLATFORM}" in command
    assert f"{cfg.image_full_name} {_CONTAINER_COMMAND[0]}" in command
    assert " -p " not in command
    assert " -e " not in command


def test_container_spec_renders_configured_publish_and_rw_mount(
    cfg: DeployConfig,
) -> None:
    publish_cfg = _with_container(cfg, publish=_CONTAINER_PUBLISH)
    publish_spec = resolve_kit_container_spec(publish_cfg, _APP_ROLE)
    command = render_run_command(publish_spec, workdir=_WORKPATH)
    assert f"-p {_CONTAINER_PUBLISH}" in command

    rw_mount = ContainerMount(_CONTAINER_MOUNT_SOURCE, _CONTAINER_MOUNT_TARGET, False)
    mount_cfg = _with_container(cfg, mounts=(rw_mount,))
    mount_spec = resolve_kit_container_spec(mount_cfg, _APP_ROLE)
    mount_command = render_run_command(mount_spec, workdir=_WORKPATH)
    assert (
        f"-v {_CONTAINER_MOUNT_SOURCE}:{_CONTAINER_MOUNT_TARGET} "
        in f"{mount_command} "
    )
    assert f"{_CONTAINER_MOUNT_TARGET}:ro" not in mount_command


def test_container_name_follows_project_env_and_role(
    cfg: DeployConfig,
) -> None:
    renamed_project = replace(cfg, name="other-project-name")
    spec = resolve_kit_container_spec(renamed_project, _APP_ROLE)
    assert spec.name == f"other-project-name-{_ENV}-{_APP_ROLE}"


@pytest.mark.parametrize(
    ("change", "error_type", "match"),
    [
        (
            lambda cfg: replace(cfg, name=""),
            ConfigError,
            "name: required",
        ),
        (
            lambda cfg: replace(cfg, container=replace(cfg.container, roles=())),
            ConfigError,
            r"container\.roles: required",
        ),
        (
            lambda cfg: replace(cfg, env=replace(cfg.env, containers={})),
            ConfigError,
            r"containers: no deployable roles",
        ),
        (
            lambda cfg: replace(
                cfg,
                env=replace(
                    cfg.env,
                    containers={_UNKNOWN_ROLE: cfg.env.containers[_APP_ROLE]},
                ),
            ),
            ConfigError,
            rf"containers\.{_UNKNOWN_ROLE}: unknown role",
        ),
        (
            lambda cfg: _with_container(cfg, command=()),
            ConfigError,
            r"containers\.app\.command: required",
        ),
        (
            lambda cfg: _with_container(cfg, ip=_INVALID_IP),
            ValidationError,
            "container ip",
        ),
        (
            lambda cfg: replace(cfg, env=replace(cfg.env, workpath=_RELATIVE_WORKPATH)),
            ConfigError,
            r"env\.prd\.workpath",
        ),
        (
            lambda cfg: _with_container(
                cfg,
                mounts=(ContainerMount("relative/path", _CONTAINER_MOUNT_TARGET),),
            ),
            ValidationError,
            "container mount source",
        ),
        (
            lambda cfg: _with_container(
                cfg,
                mounts=(ContainerMount(_CONTAINER_MOUNT_SOURCE, "relative/path"),),
            ),
            ValidationError,
            "container mount target",
        ),
        (
            lambda cfg: _with_container(
                cfg,
                mounts=(ContainerMount(_COLON_PATH, _CONTAINER_MOUNT_TARGET),),
            ),
            ValidationError,
            "container mount source",
        ),
    ],
)
def test_deploy_rejects_invalid_config_before_side_effects(
    monkeypatch: pytest.MonkeyPatch,
    cfg: DeployConfig,
    change: object,
    error_type: type[Exception],
    match: str,
) -> None:
    invalid_cfg = change(cfg)  # type: ignore[operator]
    events: list[tuple[str, object]] = []
    _reset_fake_ssh()
    _patch_pipeline(monkeypatch, events)
    monkeypatch.setattr(containers, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(
        pipeline,
        "run_checked",
        lambda *args, **kwargs: events.append((_PREFLIGHT_CALL, (args, kwargs))),
    )

    with pytest.raises(error_type, match=match):
        containers.deploy_image(invalid_cfg)
    assert events == []
    assert _FakeSshConnection.instances == []


def test_required_remote_files_uses_container_config(cfg: DeployConfig) -> None:
    assert pipeline.required_remote_files(cfg) == (
        f"{_WORKPATH}/{DEFAULT_CONTAINER_ENV_FILE}",
        _CONTAINER_MOUNT_SOURCE,
        _CONTAINER_RO_MOUNT_SOURCE,
    )

    tilde_mount = ContainerMount(_TILDE_MOUNT_SOURCE, _TILDE_MOUNT_TARGET, True)
    tilde_cfg = _with_container(cfg, mounts=(tilde_mount,))
    assert pipeline.required_remote_files(tilde_cfg) == (
        f"{_WORKPATH}/{DEFAULT_CONTAINER_ENV_FILE}",
        _TILDE_MOUNT_SOURCE,
    )


def test_deploy_registry_pushes_pulls_and_recreates(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    events: list[tuple[str, object]] = []
    commands: list[str] = []
    _reset_fake_ssh()
    _patch_pipeline(monkeypatch, events)
    monkeypatch.setattr(containers, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(runtime, "say_it", lambda message: None)

    def fake_run_checked(conn: object, command: str, **kwargs: object) -> object:
        commands.append(command)
        events.append((_PREFLIGHT_CALL, (conn, command, kwargs)))
        return object()

    monkeypatch.setattr(pipeline, "run_checked", fake_run_checked)

    containers.deploy_image(cfg)

    assert [event[0] for event in events] == [
        _PUSH_CALL,
        _PREFLIGHT_CALL,
        _PULL_CALL,
        _RECREATE_CALL,
    ]
    assert len(_FakeSshConnection.instances) == 1
    connection = _FakeSshConnection.instances[0]
    assert connection.target == cfg.ssh_target
    assert connection.closed is True
    assert len(commands) == 1
    for expected_path in (
        f"{_WORKPATH}/{DEFAULT_CONTAINER_ENV_FILE}",
        _CONTAINER_MOUNT_SOURCE,
        _CONTAINER_RO_MOUNT_SOURCE,
    ):
        assert f"test -f {expected_path}" in commands[0]
    push_image, push_kwargs = events[0][1]  # type: ignore[misc]
    assert push_image == cfg.image_ref
    assert push_kwargs == {"executor": runtime.EXECUTOR}
    preflight_args = events[1][1]  # type: ignore[index]
    assert preflight_args[0] is connection
    assert preflight_args[2] == {
        "executor": runtime.EXECUTOR,
        "timeout": _PREFLIGHT_TIMEOUT,
        "quiet": True,
        "sudo": False,
    }
    pull_conn, pull_image, pull_kwargs = events[2][1]  # type: ignore[misc]
    assert pull_conn is connection
    assert pull_image == cfg.image_ref
    assert pull_kwargs == {
        "executor": runtime.EXECUTOR,
        "platform": cfg.delivery.remote_pull_platform,
    }
    recreate_conn, spec, recreate_kwargs = events[3][1]  # type: ignore[misc]
    assert recreate_conn is connection
    assert spec.name == _CONTAINER_NAME
    assert spec.command == _CONTAINER_COMMAND
    assert spec.network == _CONTAINER_NETWORK
    assert spec.ip == _CONTAINER_IP
    assert recreate_kwargs == {
        "executor": runtime.EXECUTOR,
        "workdir": _WORKPATH,
    }


def test_deploy_preflight_expands_tilde_mount_path(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    commands: list[str] = []
    tilde_mount = ContainerMount(_TILDE_MOUNT_SOURCE, _TILDE_MOUNT_TARGET, True)
    tilde_cfg = _with_container(cfg, mounts=(tilde_mount,))
    events: list[tuple[str, object]] = []
    _reset_fake_ssh()
    _patch_pipeline(monkeypatch, events)
    monkeypatch.setattr(containers, "SshConnection", _FakeSshConnection)

    def fake_run_checked(conn: object, command: str, **kwargs: object) -> object:
        commands.append(command)
        return object()

    monkeypatch.setattr(pipeline, "run_checked", fake_run_checked)

    containers.deploy_image(tilde_cfg)

    assert len(commands) == 1
    assert 'test -f "$HOME"/app/extra.conf' in commands[0]


def test_deploy_stops_after_preflight_failure(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    events: list[tuple[str, object]] = []
    _reset_fake_ssh()
    _patch_pipeline(monkeypatch, events)
    monkeypatch.setattr(containers, "SshConnection", _FakeSshConnection)

    def fail_run_checked(conn: object, command: str, **kwargs: object) -> object:
        events.append((_PREFLIGHT_CALL, (conn, command, kwargs)))
        raise CommandError(command, 1)

    monkeypatch.setattr(pipeline, "run_checked", fail_run_checked)

    with pytest.raises(CommandError):
        containers.deploy_image(cfg)
    assert [event[0] for event in events] == [_PUSH_CALL, _PREFLIGHT_CALL]
    assert len(_FakeSshConnection.instances) == 1
    assert _FakeSshConnection.instances[0].closed is True


def test_deploy_stream_override_uses_configured_delivery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stream_cfg = _config_with_delivery(
        tmp_path,
        f'mode = "stream"\ncompressor = "gzip"\n'
        f'remote_load_command = "{_REMOTE_LOAD_COMMAND}"\n',
    )
    events: list[tuple[str, object]] = []
    _reset_fake_ssh()
    _patch_pipeline(monkeypatch, events)
    monkeypatch.setattr(containers, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(
        pipeline,
        "run_checked",
        lambda *args, **kwargs: events.append((_PREFLIGHT_CALL, (args, kwargs)))
        or object(),
    )

    containers.deploy_image(stream_cfg)

    assert [event[0] for event in events] == [
        _PREFLIGHT_CALL,
        _STREAM_CALL,
        _RECREATE_CALL,
    ]
    conn, image, kwargs = events[1][1]  # type: ignore[misc]
    assert conn is _FakeSshConnection.instances[0]
    assert image == stream_cfg.image_ref
    assert kwargs == {
        "executor": runtime.EXECUTOR,
        "compressor": stream_cfg.delivery.compressor,
        "remote_load_command": _REMOTE_LOAD_COMMAND,
    }


def test_deploy_local_override_recreates_without_ssh(
    cfg: DeployConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    local_cfg = replace(
        cfg,
        env=replace(
            cfg.env,
            container=EnvContainerOverridesConfigAbc(
                delivery=ContainerDeliveryOverrideConfigAbc(mode="local")
            ),
        ),
    )
    events: list[tuple[str, object]] = []
    preflight_calls: list[object] = []
    _reset_fake_ssh()
    _patch_pipeline(monkeypatch, events)
    monkeypatch.setattr(containers, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(
        pipeline,
        "run_checked",
        lambda *args, **kwargs: preflight_calls.append((args, kwargs)),
    )

    containers.deploy_image(local_cfg)

    assert [event[0] for event in events] == [_RECREATE_CALL]
    assert preflight_calls == []
    assert _FakeSshConnection.instances == []
    conn, spec, kwargs = events[0][1]  # type: ignore[misc]
    assert conn is None
    assert spec.name == _CONTAINER_NAME
    assert kwargs == {"executor": runtime.EXECUTOR, "workdir": _WORKPATH}


def test_operations_delegate_to_containers(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[tuple[str, object]] = []
    monkeypatch.setattr(runtime, "say_it", lambda message: None)
    for name, target in (
        ("build", "build_image"),
        ("push", "push"),
        ("send", "send"),
        ("deploy", "deploy_image"),
    ):
        monkeypatch.setattr(
            containers,
            target,
            lambda config, action=name: calls.append((action, config)),
        )
        getattr(operations, f"cmd_{name}")(cfg)
    assert calls == [
        ("build", cfg),
        ("push", cfg),
        ("send", cfg),
        ("deploy", cfg),
    ]


def test_main_maps_deploy_errors_to_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail() -> None:
        raise ConfigError(_ERROR_MESSAGE)

    monkeypatch.setattr(cli_mod, "cli", fail)
    with pytest.raises(SystemExit) as caught:
        cli_mod.main()
    assert caught.value.code == 1
    assert f"[fail] deploy aborted: {_ERROR_MESSAGE}" in capsys.readouterr().err
