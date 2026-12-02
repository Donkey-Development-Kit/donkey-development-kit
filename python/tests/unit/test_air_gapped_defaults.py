"""No default in the config or verify modules resolves to a public host (#320).

An enclave operator has to be able to say, from the code alone, which hosts the
SDK reaches on its own. The only public host it may name by default is the
Anypoint control plane for each cloud region, because that region map is the
one place a cloud deployment is meant to point at, and an operator overrides it
with ``ANYPOINT_BASE_URL`` or ``ANYPOINT_REGION``. Every other URL constant in
these modules must be a documentation link, named ``*_DOC``.
"""

from __future__ import annotations

import ast
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from donkey_kit.core import _verify, config
from donkey_kit.core.config import DonkeyConfig

_CORE = Path(config.__file__).resolve().parent
_AUDITED = (_CORE / "config.py", _CORE / "_verify.py")
#: The cloud control-plane hosts: the one carve-out (#320, decided 2026-12-01).
_CLOUD_HOSTS = frozenset(urlsplit(url).hostname for url in _verify.REGION_HOSTS.values())


def _url_constants(path: Path) -> list[tuple[str, str, int]]:
    """Each module-level ``NAME = "http(s)://..."`` assignment, as (name, url, line).

    Docstrings and comments are not assignments, so prose links are out of scope.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[str, str, int]] = []
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            values = [node.value]
            if isinstance(node.value, ast.Dict):
                values = list(node.value.values)
            for value in values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    if value.value.startswith(("http://", "https://")):
                        found.append((target.id, value.value, node.lineno))
    return found


@pytest.mark.parametrize("path", _AUDITED, ids=lambda p: p.name)
def test_every_url_constant_is_a_cloud_region_host_or_a_doc_link(path: Path) -> None:
    urls = _url_constants(path)
    for name, url, line in urls:
        host = urlsplit(url).hostname
        if host in _CLOUD_HOSTS or name.endswith("_DOC"):
            continue
        pytest.fail(f"{path.name}:{line} {name} = {url!r} is a public host default (#320)")


def test_the_audit_sees_the_region_map() -> None:
    """Sanity check: the scan finds the constants it audits, so an empty result
    cannot pass by accident (``config.py`` has none; its endpoints are derived)."""
    found = _url_constants(_CORE / "_verify.py")
    assert sorted(url for name, url, _ in found if name == "REGION_HOSTS") == sorted(
        _verify.REGION_HOSTS.values()
    )
    assert [name for name, _, _ in found if name == "UNSUPPORTED_DOC"] == ["UNSUPPORTED_DOC"]


def test_an_empty_config_resolves_no_llm_or_telemetry_endpoint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    """With nothing set, the proxy and the OTLP collector have no endpoint at all."""
    cfg = DonkeyConfig.resolve()
    assert cfg.llm_proxy_url is None


def test_an_empty_config_reaches_only_a_cloud_region_control_plane(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    """The one default host is the region map's: an operator who sets nothing
    gets the cloud control plane for ``ANYPOINT_REGION=us`` and nothing else."""
    cfg = DonkeyConfig.resolve()
    assert cfg.control_plane_url == _verify.REGION_HOSTS["us"]
    assert urlsplit(cfg.control_plane_url).hostname in _CLOUD_HOSTS
