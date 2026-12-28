"""Tests for the deploy-kit based DDNS Clienter deployment tool."""

from dataclasses import replace
from pathlib import Path
from typing import Self

import pytest
from click.testing import CliRunner
from deploy_kit.config import (
    DEFAULT_BASE_IMAGE,
    DEFAULT_CONTAINER_ENV_FILE,
    DEFAULT_CONTAINER_PLATFORM,
    DEFAULT_CONTAINER_RESTART_POLICY,
    ContainerMount,
    DeliveryMode,
    EnvContainerConfigAbc,
    EnvContainerDeliveryConfigAbc,
    PullPolicy,
)
from deploy_kit.docker import render_run_command
from deploy_kit.errors import CommandError, ConfigError, ValidationError

from ddns_clienter import __version__
from tools.deploy import cli as cli_mod
from tools.deploy import containers, operations, runtime
from tools.deploy.cli import cli
from tools.deploy.cli_args import DEFAULT_ENV
from tools.deploy.config import (
    APP_CONTAINER_KEY,
    APP_NAME,
    ENV_CHOICES,
    ENVS,
    DeployConfig,
)

_REGISTRY_HOST = "registry.example.com"
_REGISTRY_NAMESPACE = "example"
_SSH_HOST = "prd.example.com"
_SSH_PORT = 22
_SSH_USER = "user"
_WORKPATH = "/srv/ddns-clienter"
_CONTAINER_NAME = "test-container"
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
_EXAMPLE_CONTAINER_NAME = "example-app"
_EXAMPLE_CONTAINER_NETWORK = "example-network"
_EXAMPLE_CONTAINER_IP = "172.20.0.100"
_EXAMPLE_BUILD_ENV = "example"
_EXAMPLE_MOUNT_SOURCE = "/srv/ddns-clienter/ddns-clienter.toml"
_EXAMPLE_MOUNT_TARGET = "/etc/ddns-clienter.toml"
_EXAMPLE_RESOLV_SOURCE = "/srv/ddns-clienter/resolv.conf"
_EXAMPLE_RESOLV_TARGET = "/etc/resolv.conf"
_EXAMPLE_SSH_HOST = "prd.example.com"
_EXAMPLE_SSH_USER = "user"
_ENV = ENVS[0].value
_COMMANDS = ("build", "push", "send", "deploy")
_ERROR_MESSAGE = "boom"
_INVALID_IP = "not-an-ip"
_COLON_PATH = "/srv/ddns-clienter:ro"
_RELATIVE_WORKPATH = "relative/ddns-clienter"
_PREFLIGHT_COMMAND = "preflight"
_DISTRIBUTE_CALL = "distribute"
_RECREATE_CALL = "recreate"
_REQUIRED_CONTAINER_FIELDS = (
    "name",
    "env_file",
    "network",
    "platform",
    "restart_policy",
)

_CONFIG = f"""
[container.registry]
host = "{_REGISTRY_HOST}"
namespace = "{_REGISTRY_NAMESPACE}"
image = "{APP_NAME}"
untagged_env = "prd"

[container.build]
base_image = "{DEFAULT_BASE_IMAGE}"
platform = "{_REMOTE_PLATFORM}"
build_args = {{ BUILD_ENV = "{_BUILD_ENV}" }}
pull_base = "warn"
inspect_base = true
prune = "warn"

[env.prd]
workpath = "{_WORKPATH}"

[env.prd.containers.app]
name = "{_CONTAINER_NAME}"
env_file = "{DEFAULT_CONTAINER_ENV_FILE}"
network = "{_CONTAINER_NETWORK}"
platform = "{DEFAULT_CONTAINER_PLATFORM}"
restart_policy = "{DEFAULT_CONTAINER_RESTART_POLICY}"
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

[env.prd.container_delivery]
mode = "registry"
remote_pull = true
remote_pull_platform = "{_REMOTE_PLATFORM}"
"""


def _write_config(tmp_path: Path, content: str) -> Path:
    config_path = tmp_path / "deploy.toml"
    config_path.write_text(content, encoding="utf-8")
    return config_path


@pytest.fixture
def cfg(tmp_path: Path) -> DeployConfig:
    return DeployConfig.from_toml(_write_config(tmp_path, _CONFIG), env=_ENV)


def _with_container(cfg: DeployConfig, **changes: object) -> DeployConfig:
    container = replace(cfg.env.containers[APP_CONTAINER_KEY], **changes)
    return replace(
        cfg,
        env=replace(cfg.env, containers={APP_CONTAINER_KEY: container}),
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


def test_cli_rejects_unknown_env() -> None:
    result = CliRunner().invoke(cli, ["--env", "staging", "deploy"])
    assert result.exit_code != 0
    assert _ENV in result.output


def test_env_choices_and_default_use_shared_enum() -> None:
    assert ENV_CHOICES == tuple(env.value for env in ENVS)
    assert DEFAULT_ENV == _ENV


def test_load_config_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="configuration file not found"):
        DeployConfig.from_toml(tmp_path / "deploy.toml", env=_ENV)


def test_load_config_prd(cfg: DeployConfig) -> None:
    assert cfg.name == APP_NAME
    assert cfg.env.name == _ENV
    assert cfg.env.ssh.host == _SSH_HOST
    assert cfg.env.ssh.port == _SSH_PORT
    assert cfg.env.ssh.user == _SSH_USER
    assert cfg.env.workpath == _WORKPATH
    assert cfg.ssh_target.host == _SSH_HOST
    assert cfg.image_full_name == f"{_REGISTRY_HOST}/{_REGISTRY_NAMESPACE}/{APP_NAME}"
    assert cfg.container.build.build_args == (("BUILD_ENV", _BUILD_ENV),)
    container = cfg.env.containers[APP_CONTAINER_KEY]
    assert isinstance(container, EnvContainerConfigAbc)
    assert container.name == _CONTAINER_NAME
    assert container.env_file == DEFAULT_CONTAINER_ENV_FILE
    assert container.network == _CONTAINER_NETWORK
    assert container.platform == DEFAULT_CONTAINER_PLATFORM
    assert container.restart_policy == DEFAULT_CONTAINER_RESTART_POLICY
    assert container.ip == _CONTAINER_IP
    assert container.publish == ""
    assert container.mounts == (
        ContainerMount(_CONTAINER_MOUNT_SOURCE, _CONTAINER_MOUNT_TARGET),
        ContainerMount(_CONTAINER_RO_MOUNT_SOURCE, _CONTAINER_RO_MOUNT_TARGET, True),
    )
    assert cfg.env.container_delivery.mode is DeliveryMode.REGISTRY
    assert cfg.env.container_delivery.remote_pull is True
    assert cfg.env.container_delivery.remote_pull_platform == _REMOTE_PLATFORM
    assert cfg.env.container_delivery.restart_command == ""


def test_load_config_build_defaults(tmp_path: Path) -> None:
    content = f"""
[container.registry]
host = "{_REGISTRY_HOST}"
namespace = "{_REGISTRY_NAMESPACE}"
image = "{APP_NAME}"

[env.prd]
workpath = "{_WORKPATH}"
"""
    cfg = DeployConfig.from_toml(_write_config(tmp_path, content), env=_ENV)
    build = cfg.container.build
    assert build.base_image == DEFAULT_BASE_IMAGE
    assert build.build_args == ()
    assert build.pull_base is PullPolicy.WARN
    assert build.inspect_base is True
    assert build.prune is PullPolicy.WARN


def test_load_config_example_file() -> None:
    example = Path(__file__).resolve().parents[2] / "deploy.toml.example"
    cfg = DeployConfig.from_toml(example, env=_ENV)
    assert cfg.name == APP_NAME
    assert cfg.env.workpath == _EXAMPLE_WORKPATH
    assert cfg.container.build.build_args == (("BUILD_ENV", _EXAMPLE_BUILD_ENV),)
    assert cfg.env.ssh.host == _EXAMPLE_SSH_HOST
    assert cfg.env.ssh.user == _EXAMPLE_SSH_USER
    container = cfg.env.containers[APP_CONTAINER_KEY]
    assert container.name == _EXAMPLE_CONTAINER_NAME
    assert container.env_file == DEFAULT_CONTAINER_ENV_FILE
    assert container.network == _EXAMPLE_CONTAINER_NETWORK
    assert container.platform == DEFAULT_CONTAINER_PLATFORM
    assert container.restart_policy == DEFAULT_CONTAINER_RESTART_POLICY
    assert container.ip == _EXAMPLE_CONTAINER_IP
    assert container.publish == ""
    assert container.mounts == (
        ContainerMount(_EXAMPLE_MOUNT_SOURCE, _EXAMPLE_MOUNT_TARGET, True),
        ContainerMount(_EXAMPLE_RESOLV_SOURCE, _EXAMPLE_RESOLV_TARGET, True),
    )
    assert cfg.env.container_delivery.mode is DeliveryMode.REGISTRY
    assert cfg.env.container_delivery.restart_command == ""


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
    connected: list[object] = []
    streamed: list[tuple[object, object, dict[str, object]]] = []

    class FakeSshConnection:
        def __init__(self, target: object) -> None:
            connected.append(target)

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def fake_stream(conn: object, image: object, **kwargs: object) -> None:
        streamed.append((conn, image, kwargs))

    monkeypatch.setattr(containers, "SshConnection", FakeSshConnection)
    monkeypatch.setattr(containers, "stream_image", fake_stream)
    monkeypatch.setattr(runtime, "say_it", lambda message: None)

    containers.send(cfg)
    assert connected == [cfg.ssh_target]
    assert len(streamed) == 1
    conn, image, kwargs = streamed[0]
    assert isinstance(conn, FakeSshConnection)
    assert image == cfg.image_ref
    assert kwargs == {
        "executor": runtime.EXECUTOR,
        "compressor": cfg.env.container_delivery.compressor,
        "remote_load_command": None,
    }


def test_app_container_spec_uses_kit_container_config(cfg: DeployConfig) -> None:
    spec = containers.app_container_spec(cfg)
    assert spec.image == cfg.image_full_name
    assert spec.name == _CONTAINER_NAME
    assert spec.network == _CONTAINER_NETWORK
    assert spec.ip == _CONTAINER_IP
    assert spec.platform == DEFAULT_CONTAINER_PLATFORM
    assert spec.env_file == DEFAULT_CONTAINER_ENV_FILE
    assert spec.env_vars == ()
    assert spec.publish == ""
    assert spec.restart_policy == DEFAULT_CONTAINER_RESTART_POLICY
    assert spec.mounts == (
        ContainerMount(_CONTAINER_MOUNT_SOURCE, _CONTAINER_MOUNT_TARGET),
        ContainerMount(_CONTAINER_RO_MOUNT_SOURCE, _CONTAINER_RO_MOUNT_TARGET, True),
    )
    command = render_run_command(spec, workdir=_WORKPATH)
    assert command.startswith(f"cd {_WORKPATH} && docker run")
    assert f"--network {_CONTAINER_NETWORK} --ip {_CONTAINER_IP}" in command
    assert f"--env-file {DEFAULT_CONTAINER_ENV_FILE}" in command
    assert f"-v {_CONTAINER_MOUNT_SOURCE}:{_CONTAINER_MOUNT_TARGET}" in command
    assert f"-v {_CONTAINER_RO_MOUNT_SOURCE}:{_CONTAINER_RO_MOUNT_TARGET}:ro" in command
    assert f"--name {_CONTAINER_NAME}" in command
    assert "--restart unless-stopped" in command
    assert f"--platform={DEFAULT_CONTAINER_PLATFORM}" in command
    assert cfg.image_full_name in command
    assert " -p " not in command
    assert " -e " not in command


def test_app_container_spec_renders_configured_publish_and_rw_mount(
    cfg: DeployConfig,
) -> None:
    publish_cfg = _with_container(cfg, publish=_CONTAINER_PUBLISH)
    spec = containers.app_container_spec(publish_cfg)
    command = render_run_command(spec, workdir=_WORKPATH)
    assert f"-p {_CONTAINER_PUBLISH}" in command

    rw_mount = ContainerMount(_CONTAINER_MOUNT_SOURCE, _CONTAINER_MOUNT_TARGET, False)
    mount_cfg = _with_container(cfg, mounts=(rw_mount,))
    mount_command = render_run_command(
        containers.app_container_spec(mount_cfg), workdir=_WORKPATH
    )
    assert (
        f"-v {_CONTAINER_MOUNT_SOURCE}:{_CONTAINER_MOUNT_TARGET} "
        in f"{mount_command} "
    )
    assert f"{_CONTAINER_MOUNT_TARGET}:ro" not in mount_command


def test_app_container_spec_does_not_use_project_name(cfg: DeployConfig) -> None:
    renamed_project = replace(cfg, name="other-project-name")
    spec = containers.app_container_spec(renamed_project)
    assert spec.name == _CONTAINER_NAME
    assert "--name other-project-name" not in render_run_command(
        spec, workdir=_WORKPATH
    )


@pytest.mark.parametrize(
    ("change", "error_type", "match"),
    [
        (
            lambda cfg: replace(cfg, env=replace(cfg.env, containers={})),
            ConfigError,
            r"containers\.app: required",
        ),
        (
            lambda cfg: _with_container(cfg, name=""),
            ConfigError,
            r"containers\.app\.name: required",
        ),
        (
            lambda cfg: _with_container(cfg, env_file=""),
            ConfigError,
            r"containers\.app\.env_file: required",
        ),
        (
            lambda cfg: _with_container(cfg, network=""),
            ConfigError,
            r"containers\.app\.network: required",
        ),
        (
            lambda cfg: _with_container(cfg, platform=""),
            ConfigError,
            r"containers\.app\.platform: required",
        ),
        (
            lambda cfg: _with_container(cfg, restart_policy=""),
            ConfigError,
            r"containers\.app\.restart_policy: required",
        ),
        (
            lambda cfg: _with_container(cfg, ip=_INVALID_IP),
            ValidationError,
            "container ip",
        ),
        (
            lambda cfg: replace(cfg, env=replace(cfg.env, workpath=_RELATIVE_WORKPATH)),
            ValidationError,
            "absolute path",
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
def test_app_container_spec_rejects_invalid_config_before_side_effects(
    monkeypatch: pytest.MonkeyPatch,
    cfg: DeployConfig,
    change: object,
    error_type: type[Exception],
    match: str,
) -> None:
    invalid_cfg = change(cfg)  # type: ignore[operator]
    calls: list[object] = []
    monkeypatch.setattr(
        containers, "push_image", lambda *args, **kwargs: calls.append(args)
    )
    monkeypatch.setattr(
        containers, "stream_image", lambda *args, **kwargs: calls.append(args)
    )
    monkeypatch.setattr(
        containers, "pull_image", lambda *args, **kwargs: calls.append(args)
    )
    monkeypatch.setattr(
        containers, "recreate_container", lambda *args, **kwargs: calls.append(args)
    )

    with pytest.raises(error_type, match=match):
        containers.app_container_spec(invalid_cfg)
    with pytest.raises(error_type, match=match):
        operations.cmd_deploy(invalid_cfg)
    assert calls == []


def test_required_remote_files_uses_container_config(cfg: DeployConfig) -> None:
    assert containers.required_remote_files(cfg) == (
        f"{_WORKPATH}/{DEFAULT_CONTAINER_ENV_FILE}",
        _CONTAINER_MOUNT_SOURCE,
        _CONTAINER_RO_MOUNT_SOURCE,
    )

    tilde_mount = ContainerMount(_TILDE_MOUNT_SOURCE, _TILDE_MOUNT_TARGET, True)
    tilde_cfg = _with_container(cfg, mounts=(tilde_mount,))
    assert containers.required_remote_files(tilde_cfg) == (
        f"{_WORKPATH}/{DEFAULT_CONTAINER_ENV_FILE}",
        _TILDE_MOUNT_SOURCE,
    )


def test_distribute_registry_pushes_then_pulls(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[tuple[str, object, dict[str, object]]] = []
    conn = object()

    def fake_push(image: object, **kwargs: object) -> None:
        calls.append(("push", image, kwargs))

    def fake_pull(target: object, image: object, **kwargs: object) -> None:
        calls.append(("pull", (target, image), kwargs))

    monkeypatch.setattr(containers, "push_image", fake_push)
    monkeypatch.setattr(containers, "pull_image", fake_pull)

    containers.distribute(cfg, conn)  # type: ignore[arg-type]
    assert calls == [
        ("push", cfg.image_ref, {"executor": runtime.EXECUTOR}),
        (
            "pull",
            (conn, cfg.image_ref),
            {
                "executor": runtime.EXECUTOR,
                "platform": cfg.env.container_delivery.remote_pull_platform,
            },
        ),
    ]


def test_distribute_stream_uses_configured_delivery(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[tuple[object, object, dict[str, object]]] = []
    conn = object()

    def fake_stream(target: object, image: object, **kwargs: object) -> None:
        calls.append((target, image, kwargs))

    monkeypatch.setattr(containers, "stream_image", fake_stream)
    delivery = EnvContainerDeliveryConfigAbc(
        mode="stream",
        compressor="gzip",
        remote_load_command="gunzip -c | docker load",
    )
    stream_cfg = replace(cfg, env=replace(cfg.env, container_delivery=delivery))

    containers.distribute(stream_cfg, conn)  # type: ignore[arg-type]
    assert calls == [
        (
            conn,
            cfg.image_ref,
            {
                "executor": runtime.EXECUTOR,
                "compressor": delivery.compressor,
                "remote_load_command": delivery.remote_load_command,
            },
        )
    ]


def test_distribute_rejects_local_mode(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[object] = []
    monkeypatch.setattr(
        containers, "push_image", lambda *args, **kwargs: calls.append(args)
    )
    monkeypatch.setattr(
        containers, "stream_image", lambda *args, **kwargs: calls.append(args)
    )
    local_cfg = replace(
        cfg,
        env=replace(
            cfg.env,
            container_delivery=EnvContainerDeliveryConfigAbc(mode="local"),
        ),
    )

    with pytest.raises(ConfigError, match="container_delivery.mode: unsupported"):
        containers.distribute(local_cfg, object())  # type: ignore[arg-type]
    assert calls == []


def test_recreate_app_uses_deploy_kit(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[tuple[object, object, dict[str, object]]] = []
    conn = object()
    spec = containers.app_container_spec(cfg)

    monkeypatch.setattr(
        containers,
        "recreate_container",
        lambda target, container, **kwargs: calls.append((target, container, kwargs)),
    )

    containers.recreate_app(conn, cfg, spec)  # type: ignore[arg-type]
    assert calls == [
        (
            conn,
            spec,
            {
                "executor": runtime.EXECUTOR,
                "workdir": _WORKPATH,
            },
        )
    ]


def test_operations_delegate_to_containers(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[tuple[str, object]] = []
    for name, target in (
        ("build", "build_image"),
        ("push", "push"),
        ("send", "send"),
    ):
        monkeypatch.setattr(
            containers,
            target,
            lambda config, action=name: calls.append((action, config)),
        )
        getattr(operations, f"cmd_{name}")(cfg)
    assert calls == [("build", cfg), ("push", cfg), ("send", cfg)]


class _FakeSshConnection:
    targets: list[object] = []

    def __init__(self, target: object) -> None:
        self.target = target
        self.targets.append(target)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def test_cmd_deploy_preflights_then_distributes_and_recreates(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    events: list[tuple[str, object]] = []
    _FakeSshConnection.targets = []

    def fake_run_checked(conn: object, command: str, **kwargs: object) -> object:
        events.append((_PREFLIGHT_COMMAND, (conn, command, kwargs)))
        return object()

    monkeypatch.setattr(operations, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(runtime, "run_checked", fake_run_checked)
    monkeypatch.setattr(runtime, "say_it", lambda message: None)
    monkeypatch.setattr(
        containers,
        "distribute",
        lambda config, conn: events.append((_DISTRIBUTE_CALL, (config, conn))),
    )
    monkeypatch.setattr(
        containers,
        "recreate_app",
        lambda conn, config, spec: events.append(
            (_RECREATE_CALL, (conn, config, spec))
        ),
    )

    operations.cmd_deploy(cfg)

    assert [event[0] for event in events] == [
        _PREFLIGHT_COMMAND,
        _DISTRIBUTE_CALL,
        _RECREATE_CALL,
    ]
    assert _FakeSshConnection.targets == [cfg.ssh_target]
    conn, command, kwargs = events[0][1]  # type: ignore[misc]
    assert isinstance(conn, _FakeSshConnection)
    for expected_path in (
        f"{_WORKPATH}/{DEFAULT_CONTAINER_ENV_FILE}",
        _CONTAINER_MOUNT_SOURCE,
        _CONTAINER_RO_MOUNT_SOURCE,
    ):
        assert f"test -f {expected_path}" in command
    assert kwargs == {"quiet": True}
    assert events[1][1][0] == cfg  # type: ignore[index]
    assert events[2][1][1] == cfg  # type: ignore[index]


def test_cmd_deploy_preflight_expands_tilde_mount_path(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    commands: list[str] = []
    tilde_mount = ContainerMount(_TILDE_MOUNT_SOURCE, _TILDE_MOUNT_TARGET, True)
    tilde_cfg = _with_container(cfg, mounts=(tilde_mount,))

    def fake_run_checked(conn: object, command: str, **kwargs: object) -> object:
        commands.append(command)
        return object()

    monkeypatch.setattr(operations, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(runtime, "run_checked", fake_run_checked)
    monkeypatch.setattr(runtime, "say_it", lambda message: None)
    monkeypatch.setattr(containers, "distribute", lambda config, conn: None)
    monkeypatch.setattr(containers, "recreate_app", lambda conn, config, spec: None)

    operations.cmd_deploy(tilde_cfg)

    assert len(commands) == 1
    assert 'test -f "$HOME"/app/extra.conf' in commands[0]


def test_cmd_deploy_stops_before_distribute_when_preflight_fails(
    monkeypatch: pytest.MonkeyPatch, cfg: DeployConfig
) -> None:
    calls: list[str] = []
    _FakeSshConnection.targets = []

    def fail_run_checked(conn: object, command: str, **kwargs: object) -> object:
        raise CommandError(command, 1)

    monkeypatch.setattr(operations, "SshConnection", _FakeSshConnection)
    monkeypatch.setattr(runtime, "run_checked", fail_run_checked)
    monkeypatch.setattr(
        containers,
        "distribute",
        lambda config, conn: calls.append(_DISTRIBUTE_CALL),
    )
    monkeypatch.setattr(
        containers,
        "recreate_app",
        lambda conn, config, spec: calls.append(_RECREATE_CALL),
    )

    with pytest.raises(CommandError):
        operations.cmd_deploy(cfg)
    assert calls == []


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
