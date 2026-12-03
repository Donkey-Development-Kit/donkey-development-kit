"""An explicit run id is sent as a request header, so it follows the same rule as
an adopted inbound id (#1994): 1-128 of ``[A-Za-z0-9._:-]``."""

from __future__ import annotations

import pytest

from donkey_kit import Donkey, DonkeyConfig
from donkey_kit.core.correlation import _RUN_ID_PATTERN, current_correlation_id, run_scope
from donkey_kit.core.errors import ConfigError
from donkey_kit.core.inbound import correlation_id_from_headers


@pytest.mark.parametrize(
    "run_id",
    ["ticket-42", "a" * 128, "57168992316e4208a6b6d7f607b6a988", "ns:job_1.2", "x"],
)
def test_a_well_formed_run_id_binds(run_id: str) -> None:
    with run_scope(run_id):
        assert current_correlation_id() == run_id


@pytest.mark.parametrize(
    "run_id",
    ["", "a" * 129, "has space", "crlf\r\nX-Evil: 1", "nul\x00", "tab\t", "é-accented", "a/b"],
    ids=["empty", "too-long", "space", "crlf", "nul", "tab", "non-ascii", "slash"],
)
def test_a_malformed_run_id_is_a_config_error(run_id: str) -> None:
    with pytest.raises(ConfigError, match="run id must be 1 to 128 characters") as exc:
        run_scope(run_id)
    # The message does not echo the value: it may be the payload.
    assert run_id not in str(exc.value) or run_id == ""


def test_a_non_string_run_id_is_a_config_error() -> None:
    with pytest.raises(ConfigError):
        run_scope(42)  # type: ignore[arg-type]


def test_no_run_id_still_mints_one() -> None:
    with run_scope():
        minted = current_correlation_id()
    assert minted is not None
    assert _RUN_ID_PATTERN.fullmatch(minted)


def test_donkey_run_refuses_a_malformed_id() -> None:
    donkey = Donkey(DonkeyConfig())
    with pytest.raises(ConfigError):
        donkey.run(id="bad id")


def test_an_inbound_id_follows_the_same_rule() -> None:
    assert correlation_id_from_headers({"X-Correlation-Id": "ticket-42"}).source == "adopted"
    assert correlation_id_from_headers({"X-Correlation-Id": "bad id"}).source == "minted"
