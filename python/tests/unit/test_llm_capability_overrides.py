"""An overridable capability table and a one-time heuristic warning (#1872).

``donkey.llm.resolve(model_id)`` reads the user's ``llm_capabilities`` (the
``[donkey.llm.capabilities."<id>"]`` tables and ``Donkey.from_env(llm_capabilities=...)``)
before the bundled heuristic, and logs one WARNING per model id it had to guess.
"""

from __future__ import annotations

import copy
import dataclasses
import logging
import os
from dataclasses import fields
from pathlib import Path

import pytest

from donkey_kit import Donkey
from donkey_kit.core.capability_overrides import CAPABILITY_FLAGS, CapabilityOverrides
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.errors import ConfigError
from donkey_kit.llm import catalog
from donkey_kit.llm.catalog import ModelCapabilities, resolve_capabilities

_LOGGER = "donkey_kit.llm.catalog"
_PROXY = {
    "llm_proxy_url": "https://proxy.example/sdk/",
    "llm_proxy_client_id": "cid",
    "llm_proxy_client_secret": "csecret",
}


@pytest.fixture(autouse=True)
def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for var in list(os.environ):
        if var.startswith(("ANYPOINT_", "DONKEY_")):
            monkeypatch.delenv(var)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(catalog, "_warned", set())


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == _LOGGER and r.levelno == logging.WARNING]


def test_the_flag_names_are_the_capability_fields() -> None:
    # core validates the names but cannot import llm, so this is the pin.
    names = tuple(f.name for f in fields(ModelCapabilities) if f.name != "is_heuristic")
    assert CAPABILITY_FLAGS == names


# --- the override is returned, and is not a heuristic ---------------------------------------


def test_a_code_override_is_returned_by_resolve() -> None:
    donkey = Donkey.from_env(
        **_PROXY, llm_capabilities={"acme-gpt4o-eu": {"vision": True, "json_output": True}}
    )
    caps = donkey.llm.resolve("acme-gpt4o-eu").capabilities
    assert caps == ModelCapabilities(
        function_calling=True, vision=True, json_output=True, is_heuristic=False
    )


def test_a_toml_override_is_returned_by_resolve(tmp_path: Path) -> None:
    (tmp_path / ".donkey-kit.toml").write_text(
        '[donkey.llm.capabilities."acme-gpt4o-eu"]\nvision = true\nfunction_calling = false\n'
    )
    caps = Donkey.from_env(**_PROXY).llm.resolve("acme-gpt4o-eu").capabilities
    assert (caps.vision, caps.function_calling, caps.is_heuristic) == (True, False, False)


def test_an_override_names_only_the_flags_it_changes() -> None:
    # gpt-4o's bundled row has json_output on; turning vision off leaves the rest.
    caps = resolve_capabilities("gpt-4o", {"gpt-4o": {"vision": False}})
    assert (caps.vision, caps.json_output, caps.function_calling) == (False, True, True)
    assert caps.is_heuristic is False


def test_code_wins_over_the_config_file_per_model_and_flag(tmp_path: Path) -> None:
    (tmp_path / ".donkey-kit.toml").write_text(
        '[donkey.llm.capabilities."a"]\nvision = true\njson_output = true\n'
        '[donkey.llm.capabilities."b"]\nvision = true\n'
    )
    cfg = DonkeyConfig.resolve(llm_capabilities={"a": {"vision": False}, "c": {"vision": True}})
    assert {key: dict(value) for key, value in cfg.llm_capabilities.items()} == {
        "a": {"json_output": True, "vision": False},
        "b": {"vision": True},
        "c": {"vision": True},
    }


def test_the_local_file_overrides_the_project_file_per_flag(tmp_path: Path) -> None:
    (tmp_path / ".donkey-kit.toml").write_text(
        '[donkey.llm.capabilities."a"]\nvision = true\njson_output = true\n'
    )
    (tmp_path / ".donkey-kit.local.toml").write_text(
        '[donkey.llm.capabilities."a"]\nvision = false\n'
    )
    assert dict(DonkeyConfig.resolve().llm_capabilities["a"]) == {
        "json_output": True,
        "vision": False,
    }


# --- one warning per heuristic id ------------------------------------------------------------


def test_an_unknown_id_logs_exactly_one_warning_however_many_calls(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = Donkey.from_env(**_PROXY).llm
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        for _ in range(5):
            handle = llm.resolve("acme-gpt4o-eu")
    assert handle.capabilities.is_heuristic is True
    (record,) = _warnings(caplog)
    message = record.getMessage()
    assert "acme-gpt4o-eu" in message
    assert "llm_capabilities" in message
    assert "[donkey.llm.capabilities" in message


def test_each_heuristic_id_warns_once(caplog: pytest.LogCaptureFixture) -> None:
    llm = Donkey.from_env(**_PROXY).llm
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        for model_id in ("one", "two", "one", "gpt-4o", "two", "gpt-4o"):
            llm.resolve(model_id)
    assert [r.args[0] for r in _warnings(caplog) if r.args] == ["one", "two", "gpt-4o"]


def test_an_overridden_id_never_warns(caplog: pytest.LogCaptureFixture) -> None:
    llm = Donkey.from_env(**_PROXY, llm_capabilities={"acme-gpt4o-eu": {"vision": True}}).llm
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        llm.resolve("acme-gpt4o-eu")
        llm.resolve("acme-gpt4o-eu")
    assert _warnings(caplog) == []


def test_the_public_heuristic_lookup_does_not_warn(caplog: pytest.LogCaptureFixture) -> None:
    # heuristic_capabilities() is the heuristic by name; only resolve() guesses silently.
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        catalog.heuristic_capabilities("never-seen")
    assert _warnings(caplog) == []


# --- validation ------------------------------------------------------------------------------


def test_an_unknown_capability_in_code_names_the_typo() -> None:
    with pytest.raises(ConfigError, match=r"unknown capability 'vison'") as caught:
        DonkeyConfig.resolve(llm_capabilities={"acme-gpt4o-eu": {"vison": True}})
    assert "acme-gpt4o-eu" in str(caught.value)
    assert "function_calling, vision, json_output" in str(caught.value)


def test_an_unknown_capability_in_toml_names_the_typo(tmp_path: Path) -> None:
    (tmp_path / ".donkey-kit.toml").write_text(
        '[donkey.llm.capabilities."acme-gpt4o-eu"]\nvison = true\njson_otput = true\n'
    )
    with pytest.raises(ConfigError) as caught:
        Donkey.from_env()
    text = str(caught.value)
    assert "'vison'" in text
    assert "'json_otput'" in text  # every problem at once
    assert "[donkey.llm.capabilities]" in text


def test_the_construction_of_a_config_validates_too() -> None:
    with pytest.raises(ConfigError, match="'visoin'"):
        DonkeyConfig(llm_capabilities={"m": {"visoin": True}})
    with pytest.raises(ConfigError, match="'visoin'"):
        DonkeyConfig().with_overrides(llm_capabilities={"m": {"visoin": True}})


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ({"m": {"vision": "yes"}}, "sets vision to 'yes', not true or false"),
        ({"m": {"vision": 1}}, "sets vision to 1"),
        ({"m": "vision"}, "'m' must be a table of capability flags"),
        ({"": {"vision": True}}, "must be a non-empty string"),
        (["m"], "must be a table of model id to capability flags"),
    ],
)
def test_a_malformed_override_is_a_config_error(raw: object, fragment: str) -> None:
    with pytest.raises(ConfigError, match=fragment):
        DonkeyConfig(llm_capabilities=raw)  # type: ignore[arg-type]


def test_a_toml_llm_that_is_not_a_table_is_a_config_error(tmp_path: Path) -> None:
    (tmp_path / ".donkey-kit.toml").write_text('[donkey]\nllm = "x"\n')
    with pytest.raises(ConfigError, match=r"\[donkey.llm\] must be a table"):
        DonkeyConfig.resolve()


# --- the stored value ------------------------------------------------------------------------


def test_the_table_is_empty_by_default_and_read_only() -> None:
    cfg = DonkeyConfig(llm_capabilities={"m": {"vision": True}})
    assert len(DonkeyConfig().llm_capabilities) == 0
    with pytest.raises(TypeError):
        cfg.llm_capabilities["m"] = {}  # type: ignore[index]
    with pytest.raises(AttributeError):
        cfg.llm_capabilities._items = ()  # type: ignore[attr-defined]
    cfg.llm_capabilities["m"]  # a lookup returns a copy: changing it changes nothing
    dict(cfg.llm_capabilities["m"])["vision"] = False
    assert cfg.llm_capabilities["m"]["vision"] is True


def test_a_config_with_overrides_stays_hashable_copyable_and_comparable() -> None:
    cfg = DonkeyConfig(llm_capabilities={"m": {"vision": True}})
    assert hash(cfg) == hash(DonkeyConfig(llm_capabilities={"m": {"vision": True}}))
    assert cfg == DonkeyConfig(llm_capabilities={"m": {"vision": True}})
    assert cfg != DonkeyConfig(llm_capabilities={"m": {"vision": False}})
    assert copy.deepcopy(cfg) == cfg
    copied = dataclasses.asdict(cfg)["llm_capabilities"]  # asdict copies it as it is
    assert DonkeyConfig(llm_capabilities=copied) == cfg
    assert CapabilityOverrides(cfg.llm_capabilities) == cfg.llm_capabilities
