"""posture's sources, and which of their settings have been saved."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from posture import catalog

from env_store import EnvStore
from web.admin.health import names, split_list

# Settings whose saved value may be shown. Anything not listed is treated as a secret, so a
# setting posture adds later stays hidden until someone decides it is safe.
_VISIBLE = """
    admin_email api_endpoint api_hostname api_server api_url auth_type base_url board
    ca_bundle client_id console_url customer_id domain email endpoint gateway_url
    github_owner_id hosts identity_url insecure instance logon_type namespace organization
    organization_id page_size products region schema_file service_account_json_path
    snapshot_timeout subscription_id tenant_id token_url username
"""
VISIBLE_KEYS = frozenset(_VISIBLE.split())

CONFIGURED, PARTIAL, NOT_SET, NO_CREDENTIALS = (
    "Configured",
    "Incomplete",
    "Not set",
    "No credentials needed",
)
STATUS_ORDER = (CONFIGURED, PARTIAL, NOT_SET, NO_CREDENTIALS)
# without these settings there is nothing to judge the data by
INCOMPLETE_STATUSES = (PARTIAL, NOT_SET)


@dataclass(frozen=True)
class Field:
    name: str  # the environment variable
    label: str
    required: bool
    secret: bool
    is_set: bool
    value: str  # always empty for a secret, so it can't reach a page


@dataclass(frozen=True)
class Source:
    key: str
    title: str
    fields: tuple[Field, ...]
    resources: tuple[str, ...]  # its tables

    @property
    def status(self) -> str:
        required = [f.is_set for f in self.fields if f.required]
        if not required:
            return NO_CREDENTIALS
        if all(required):
            return CONFIGURED
        return PARTIAL if any(f.is_set for f in self.fields) else NOT_SET


def build_source(key: str, info: Mapping, saved: Mapping[str, str]) -> Source:
    fields = []
    for required, group in ((True, "required_config"), (False, "optional_config")):
        for setting, name in info.get(group, {}).items():
            secret = setting not in VISIBLE_KEYS
            value = saved.get(name, "")
            fields.append(
                Field(
                    name=name,
                    label=setting.replace("_", " ").capitalize(),
                    required=required,
                    secret=secret,
                    is_set=bool(value),
                    value="" if secret else value,
                )
            )
    return Source(key, info["display_name"], tuple(fields), tuple(info["resources"]))


def list_sources(store: EnvStore) -> list[Source]:
    """Every source, those with settings first."""
    saved = store.read_all()
    sources = [build_source(key, info, saved) for key, info in catalog().items()]
    return sorted(
        sources, key=lambda s: (STATUS_ORDER.index(s.status), s.title.lower())
    )


def get_source(store: EnvStore, key: str) -> Source | None:
    info = catalog().get(key)
    return None if info is None else build_source(key, info, store.read_all())


def save_source(store: EnvStore, source: Source, form: Mapping[str, str]) -> list[str]:
    """Write the source's settings that were filled in and differ; a blank keeps what is saved.

    Only the source's own variables are read from the form. Returns the names written.
    """
    saved = store.read_all()
    changes = {}
    for field in source.fields:
        value = form.get(field.name, "").strip()
        if value and value != saved.get(field.name):
            changes[field.name] = value
    for name, value in changes.items():
        store.write(name, value)
    return list(changes)


def is_collected(source: Source, saved: dict[str, str]) -> bool:
    """Has settings saved or, needing no credentials, is named to be collected."""
    if any(f.is_set for f in source.fields):
        return True
    named = split_list(saved.get("POSTURE_ALSO", ""))
    named += split_list(saved.get("POSTURE_INCLUDE", ""))
    return not any(f.required for f in source.fields) and any(
        names(named, source.key, r)
        or any(n.startswith(f"{source.key}.") for n in named)
        for r in source.resources
    )


def has_collectors(store: EnvStore) -> bool:
    saved = store.read_all()
    return any(is_collected(source, saved) for source in list_sources(store))
