from dataclass_wizard import EnvWizard
from django_vises.django_settings.env_var import EnvVarAbc


class EnvVar(EnvVarAbc):
    class _(EnvWizard.Meta):  # type: ignore[no-untyped-call]
        env_file = True

    # project base
    CONFIG_TOML: str = "examples/ddns-clienter.toml"
    DATA_PATH: str = "."

    # project extra
    PBULIC_INSIDE_API: bool = True
    DEPLOY_IN_CONTAINER: bool = False
    DISABLE_CRON: bool = False


EV = EnvVar()
