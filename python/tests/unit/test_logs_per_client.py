"""Each client ships log records by its own ``telemetry_logs``, not another's (#2256)."""

from __future__ import annotations

import httpx
import pytest

from donkey_kit.core import logship
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.transport.headers import _apply_base_headers
from donkey_kit.core.transport.observe import _ships_logs


def _stamped(cfg: DonkeyConfig) -> httpx.Request:
    request = httpx.Request("POST", "https://proxy.test/v1/chat/completions")
    _apply_base_headers(cfg, request, "cid", correlation_header="x-correlation-id", ids_only=True)
    return request


@pytest.fixture(autouse=True)
def _reset() -> None:
    logship._reset_for_tests()


def test_a_logs_off_client_does_not_ship_while_another_client_does() -> None:
    logs_on = _stamped(DonkeyConfig(telemetry_logs=True))
    logs_off = _stamped(DonkeyConfig())
    logship.configure_log_export(DonkeyConfig(telemetry_logs=True))  # the process switch
    assert logship.active() is True
    assert _ships_logs(logs_on) is True
    assert _ships_logs(logs_off) is False


def test_nobody_ships_while_the_process_switch_is_off() -> None:
    assert _ships_logs(_stamped(DonkeyConfig(telemetry_logs=True))) is False
