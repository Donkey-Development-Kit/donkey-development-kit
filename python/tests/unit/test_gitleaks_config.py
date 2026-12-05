"""The secret-scan config catches the credential shapes this org uses (#2096).

The upstream gitleaks rules miss ``DONKEY_LLM_PROXY_CLIENT_SECRET=<hex>``,
``DONKEY_LLM_PROXY_KEY=...``, ``ANYPOINT_PASSWORD=...`` and the provisioning
repo's ``Anypoint Password: ...`` lines. ``.gitleaks.toml`` adds one rule,
``ddk-credential-assignment``, for a credential-named variable assigned a long
literal. These checks keep it honest from both sides: a seeded credential in each
shape must be reported, and placeholders, identifiers and test sentinels must not.

The values are computed here, not written out, so no literal in this file looks like
a credential and the repository's own scan does not flag its test. The scan itself
needs the ``gitleaks`` binary (CI installs it in ``secret-scan.yml``, which runs the
same seeded check); the structure checks run everywhere.
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_CONFIG = _REPO / ".gitleaks.toml"
_RULE = "ddk-credential-assignment"

pytestmark = pytest.mark.skipif(not _CONFIG.is_file(), reason="not a repo checkout")

_DIGEST = hashlib.sha256(b"ddk-2096-seed").digest()
_HEX = _DIGEST.hex()[:32]
_B64 = base64.b64encode(_DIGEST).decode()
_PASSWORD = "Qx7$$" + _DIGEST.hex()[32:44]

#: One line per shape the org's env files use. Each must be reported.
_SEEDED = {
    "acceptance client secret": f"DONKEY_LLM_PROXY_CLIENT_SECRET={_HEX}",
    "acceptance proxy key": f"DONKEY_LLM_PROXY_KEY={_B64}",
    "acceptance password, quoted": f"ANYPOINT_PASSWORD='{_PASSWORD}'",
    "token, double quoted": f'GRAFANA_TOKEN="{_B64}"',
    "provisioning password": f"Anypoint Password: {_PASSWORD}",
    "provisioning client secret": f"Anypoint Client Secret: {_HEX}",
    "python assignment": f'client_secret = "{_B64}"',
}

#: Look-alikes that are not credentials. None may be reported.
_BENIGN = {
    "empty": "DONKEY_LLM_PROXY_CLIENT_SECRET=",
    "placeholder": "DONKEY_LLM_PROXY_CLIENT_SECRET=your-client-secret-here",
    "angle placeholder": "GRAFANA_TOKEN=<your-grafana-token-goes-here>",
    "angle password": "Anypoint Password: <password>",
    "variable reference": "API_TOKEN=${API_TOKEN_FROM_VAULT_ENV}",
    "filler": "password = " + '"' + "x" * 24 + '"',
    "environment lookup": 'client_secret = os.environ["DONKEY_LLM_PROXY_CLIENT_SECRET"]',
    "attribute reference": "client_secret: cfg.llm_proxy_client_secret",
    "header name": 'UPSTREAM_TOKEN_LIMIT_HEADER = "x-ratelimit-limit-tokens"',
    "kebab label": 'llm_proxy_client_secret="proxy-client-secret"',
    "secret reference": "upstreamAuth: ${secret:anypoint-secrets-manager/hr-api-key}",
    "url path": 'OAUTH_TOKEN_PATH = "/accounts/api/v2/oauth2/token"',
}


def _config() -> dict[str, object]:
    # tomllib is 3.11+; the SDK's CI also runs 3.10, and adding tomli would be a new
    # dependency. The scan tests below run on every interpreter.
    import tomllib

    return tomllib.loads(_CONFIG.read_text(encoding="utf-8"))


@pytest.mark.skipif(sys.version_info < (3, 11), reason="tomllib needs Python 3.11+")
def test_the_org_rule_extends_the_upstream_defaults() -> None:
    config = _config()
    assert config["extend"] == {"useDefault": True}, "the upstream rules must stay on"
    rules = {rule["id"]: rule for rule in config["rules"]}  # type: ignore[index, attr-defined]
    rule = rules[_RULE]
    # The secret is group 1: without it the allowlists would test the whole match,
    # `Password: ` included, and a placeholder check would never see the value.
    assert rule["secretGroup"] == 1
    assert rule["entropy"] > 0, "an entropy floor keeps filler values out"
    assert rule["keywords"], "keywords let gitleaks skip files that cannot match"


def _scan(directory: Path, tmp_path: Path) -> list[dict[str, object]]:
    report = tmp_path / "report.json"
    subprocess.run(
        [
            "gitleaks",
            "dir",
            "--no-banner",
            "--redact",
            "--config",
            str(_CONFIG),
            "--report-format",
            "json",
            "--report-path",
            str(report),
            str(directory),
        ],
        check=False,  # exit 1 means "leaks found"; the report is what is checked
        capture_output=True,
    )
    return json.loads(report.read_text(encoding="utf-8")) if report.exists() else []


needs_gitleaks = pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks not on PATH")


@needs_gitleaks
@pytest.mark.parametrize("shape", sorted(_SEEDED))
def test_a_seeded_credential_is_reported(shape: str, tmp_path: Path) -> None:
    seeded = tmp_path / "seeded"
    seeded.mkdir()
    (seeded / "seed.env").write_text(_SEEDED[shape] + "\n", encoding="utf-8")

    findings = _scan(seeded, tmp_path)

    assert [f["RuleID"] for f in findings if f["RuleID"] == _RULE], (
        f"{shape!r} was not reported by {_RULE}; the org's credential shape is uncovered"
    )


@needs_gitleaks
@pytest.mark.parametrize("shape", sorted(_BENIGN))
def test_a_look_alike_is_not_reported(shape: str, tmp_path: Path) -> None:
    benign = tmp_path / "benign"
    benign.mkdir()
    (benign / "benign.env").write_text(_BENIGN[shape] + "\n", encoding="utf-8")

    findings = _scan(benign, tmp_path)

    assert not [f for f in findings if f["RuleID"] == _RULE], (
        f"{shape!r} is not a credential but {_RULE} reported it"
    )


@needs_gitleaks
def test_a_test_sentinel_is_allowed_only_inside_a_tests_directory(tmp_path: Path) -> None:
    """The sentinel allowlist needs both the path and the shape (an AND condition)."""
    sentinel = 'CLIENT_SECRET = "csecret-logging-test-9b1e"\n'
    inside = tmp_path / "inside" / "tests"
    outside = tmp_path / "outside" / "src"
    inside.mkdir(parents=True)
    outside.mkdir(parents=True)
    (inside / "t.py").write_text(sentinel, encoding="utf-8")
    (outside / "s.py").write_text(sentinel, encoding="utf-8")
    # A hex-shaped secret inside tests/ is not a sentinel and stays reported.
    (inside / "real.py").write_text(f'CLIENT_SECRET = "{_HEX}"\n', encoding="utf-8")

    reported = {
        Path(str(f["File"])).name for f in _scan(tmp_path, tmp_path) if f["RuleID"] == _RULE
    }

    assert reported == {"s.py", "real.py"}
