"""``ToolSet.filter()`` composition, globs, typo guards, collision safety and
descriptor token accounting (#222, BG §2.7)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, cast

import pytest

from donkey_kit.core.errors import ConfigError
from donkey_kit.registry.criteria import GovernanceReport
from donkey_kit.registry.models import AssetRef, McpServerHandle
from donkey_kit.tools import session as session_module
from donkey_kit.tools.auth import ClientIdAuth
from donkey_kit.tools.filter import (
    ToolDescriptor,
    ToolFilter,
    descriptor_tokens,
    resolve_collisions,
)
from donkey_kit.tools.session import ToolSet


def _server(asset_id: str, *tools: dict[str, object], group: str = "com.acme") -> McpServerHandle:
    return McpServerHandle(
        ref=AssetRef(group, asset_id, "1.0.0"),
        endpoint_url=f"https://example.test/{asset_id}/mcp",
        tool_descriptors=tools,
    )


_HR = _server(
    "hr",
    {"name": "get_employee", "description": "Fetch one employee by id."},
    {"name": "get_ssn", "description": "Fetch an employee's SSN."},
    {"name": "search_employees", "description": "Search employees.", "tags": ["internal"]},
    {"name": "delete_employee", "description": "Delete an employee."},
)
_FIN = _server("fin", {"name": "get_employee", "description": "Fetch payroll for an employee."})


def _names(ts: ToolSet) -> set[str]:
    return set(ts.name_map)


def test_chained_filters_narrow_through_every_call() -> None:
    final = (
        ToolSet([_HR])
        .filter(allow=["get_*", "search_*"])
        .filter(deny=["get_ssn"])
        .filter(predicate=lambda t: "internal" not in t.tags)
    )
    assert _names(final) == {"get_employee"}


def test_a_later_filter_never_brings_back_an_earlier_removal() -> None:
    denied = ToolSet([_HR]).filter(deny=["delete_employee"])
    assert _names(denied.filter(allow=["delete_employee", "get_employee"])) == {"get_employee"}


def test_filtering_leaves_the_parent_unchanged() -> None:
    tools = ToolSet([_HR])
    tools.filter(allow=["get_employee"])
    assert len(tools.name_map) == 4


def test_globs_match_bare_and_server_qualified_names() -> None:
    tools = ToolSet([_HR, _FIN])
    assert _names(tools.filter(deny=["delete_*"])) == {
        "hr__get_employee",
        "fin__get_employee",
        "get_ssn",
        "search_employees",
    }
    assert _names(tools.filter(allow=["fin__*"])) == {"get_employee"}
    assert _names(tools.filter(deny=["hr__get_employee"])) >= {"get_employee"}


def test_glob_matching_is_case_sensitive() -> None:
    f = ToolFilter(allow=frozenset({"get_*"}))
    assert f.accepts(ToolDescriptor("hr", "get_employee"))
    assert not f.accepts(ToolDescriptor("hr", "Get_Employee"))


@pytest.mark.parametrize("arg", ["allow", "deny"])
def test_an_entry_matching_no_tool_is_refused(arg: str) -> None:
    with pytest.raises(ConfigError, match="get_employe\\b") as exc:
        ToolSet([_HR]).filter(**cast(dict[str, Any], {arg: ["get_employe", "get_employee"]}))
    assert exc.value.remediation


def test_an_entry_is_checked_against_every_tool_not_the_filtered_view() -> None:
    # Redundant narrowing is fine; only a name no server exposes is a typo.
    narrowed = ToolSet([_HR]).filter(deny=["get_ssn"]).filter(deny=["get_ssn"])
    assert "get_ssn" not in narrowed.name_map


def test_the_entry_check_waits_for_descriptors_that_are_not_known_yet() -> None:
    unknown = McpServerHandle(ref=AssetRef("com.acme", "crm", "1.0.0"), endpoint_url="https://x")
    assert ToolSet([_HR, unknown]).filter(allow=["anything"]).name_map == {}


@pytest.mark.parametrize("arg", ["allow", "deny"])
def test_a_string_instead_of_a_list_is_refused(arg: str) -> None:
    with pytest.raises(ValueError, match="list of tool names"):
        ToolSet([_HR]).filter(**cast(dict[str, Any], {arg: "get_employee"}))


def test_servers_sharing_a_short_name_raise_instead_of_dropping_a_tool() -> None:
    twin = _server("hr", {"name": "get_employee"}, group="com.other")
    with pytest.raises(ConfigError, match="hr__get_employee"):
        _ = ToolSet([_HR, twin]).name_map


def test_a_tool_named_like_a_prefixed_name_raises() -> None:
    tools = [
        ToolDescriptor("hr", "get_employee"),
        ToolDescriptor("fin", "get_employee"),
        ToolDescriptor("misc", "hr__get_employee"),
    ]
    with pytest.raises(ConfigError, match="hr__get_employee"):
        resolve_collisions(tools)


def test_a_clash_can_be_filtered_away() -> None:
    twin = _server("hr", {"name": "get_employee"}, group="com.other")
    assert "get_employee" not in ToolSet([_HR, twin]).filter(deny=["get_employee"]).name_map


def test_descriptor_tokens_shrink_with_the_filter_and_count_the_schema() -> None:
    schema = {
        "type": "object",
        "properties": {"employee_id": {"type": "string", "description": "The id." * 20}},
        "required": ["employee_id"],
    }
    server = _server(
        "hr",
        {"name": "get_employee", "description": "Fetch one employee.", "inputSchema": schema},
        {"name": "ping", "description": "Ping."},
    )
    tools = ToolSet([server])
    full, one = tools.descriptor_tokens(), tools.filter(allow=["ping"]).descriptor_tokens()
    assert full > one > 0
    assert tools.filter(deny=["*"]).descriptor_tokens() == 0
    assert full - one > len("The id." * 20) // 4


def test_descriptor_tokens_count_the_exposed_name() -> None:
    a = ToolDescriptor("hr", "get_employee", description="Fetch.")
    short = descriptor_tokens({"get_employee": a})
    long = descriptor_tokens({"a_very_long_server_prefix__get_employee": a})
    assert long > short


def test_the_input_schema_is_carried_but_not_compared() -> None:
    with_schema = ToolDescriptor("hr", "x", input_schema={"type": "object"})
    assert with_schema == ToolDescriptor("hr", "x")
    assert hash(with_schema) == hash(ToolDescriptor("hr", "x"))


# ---- name normalisation (#1985) ---------------------------------------------
_VARIANTS = _server(
    "ops",
    {"name": "Delete_user"},  # case variant
    {"name": "ｄelete_user"},  # fullwidth d: NFKC folds it to ASCII
    {"name": "dеlete_user"},  # Cyrillic e: a lookalike NFKC keeps
    {"name": "get_user"},
)


def test_deny_matches_case_and_compatibility_variants() -> None:
    f = ToolFilter(deny=frozenset({"delete_*"}))
    for name in ("Delete_user", "DELETE_USER", "ｄelete_user"):
        assert not f.accepts(ToolDescriptor(server="ops", name=name)), name
    assert f.accepts(ToolDescriptor(server="ops", name="get_user"))


def test_deny_pattern_is_folded_too() -> None:
    f = ToolFilter(deny=frozenset({"DELETE_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name="delete_user"))


def test_deny_drops_a_cross_script_lookalike() -> None:
    f = ToolFilter(deny=frozenset({"delete_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name="dеlete_user"))


def test_qualified_deny_matches_a_case_variant() -> None:
    f = ToolFilter(deny=frozenset({"ops__delete_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name="Delete_user"))


def test_toolset_deny_leaves_only_the_unrelated_tool() -> None:
    assert _names(ToolSet([_VARIANTS]).filter(deny=["delete_*"])) == {"get_user"}


def test_allow_stays_exact_so_it_never_admits_a_variant() -> None:
    f = ToolFilter(allow=frozenset({"delete_user"}))
    assert not f.accepts(ToolDescriptor(server="ops", name="Delete_user"))
    assert not f.accepts(ToolDescriptor(server="ops", name="dеlete_user"))


def test_deny_still_wins_over_allow_for_a_variant() -> None:
    f = ToolFilter(allow=frozenset({"Delete_user"}), deny=frozenset({"delete_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name="Delete_user"))


def test_no_deny_list_keeps_a_non_ascii_name() -> None:
    assert ToolFilter().accepts(ToolDescriptor(server="ops", name="dеlete_user"))
    assert ToolFilter(allow=frozenset({"dеlete_user"})).accepts(
        ToolDescriptor(server="ops", name="dеlete_user")
    )


def test_a_deny_entry_matching_only_a_variant_is_not_a_typo() -> None:
    only_variant = _server("ops", {"name": "Delete_user"}, {"name": "get_user"})
    assert _names(ToolSet([only_variant]).filter(deny=["delete_user"])) == {"get_user"}


def test_a_deny_typo_is_still_refused_next_to_a_non_ascii_name() -> None:
    with pytest.raises(ConfigError, match="delte_"):
        _names(ToolSet([_VARIANTS]).filter(deny=["delte_*"]))


def test_an_unreadable_name_drop_is_logged_with_the_escaped_name_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = _server(
        "ops",
        {"name": "dele\ue000te_user", "description": "SECRET-DESCRIPTION"},
        {"name": "get_user"},
    )
    with caplog.at_level(logging.WARNING, logger="donkey_kit.tools.session"):
        ToolSet([server]).filter(deny=["get_*"])

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "'dele\\ue000te_user'" in message and "ops" in message
    assert "SECRET-DESCRIPTION" not in caplog.text


# ---- confusables skeleton (#2002) ------------------------------------------
@pytest.mark.parametrize(
    "name",
    [
        "dеlеtе_usеr",  # Cyrillic е throughout
        "ｄеlete_user",  # fullwidth d (NFKC) plus a Cyrillic е
        "dele\u200bte_user",  # zero-width space
        "de\u00adlete_user",  # soft hyphen
    ],
)
def test_deny_blocks_lookalikes_and_invisible_characters(name: str) -> None:
    f = ToolFilter(deny=frozenset({"delete_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name=name))


def test_deny_reads_a_lookalike_in_the_pattern_too() -> None:
    f = ToolFilter(deny=frozenset({"ѕearch_*"}))  # Cyrillic ѕ
    assert not f.accepts(ToolDescriptor(server="ops", name="search_docs"))
    assert not f.accepts(ToolDescriptor(server="ops", name="ѕеarch_docs"))


@pytest.mark.parametrize("name", ["查询_user", "café_lookup", "ünïcode_tool", "get_ü"])
def test_a_genuinely_non_ascii_name_is_kept_when_no_pattern_matches(name: str) -> None:
    f = ToolFilter(deny=frozenset({"delete_*"}))
    assert f.accepts(ToolDescriptor(server="ops", name=name))


def test_a_non_ascii_name_is_still_denied_by_its_own_pattern() -> None:
    f = ToolFilter(deny=frozenset({"查询_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name="查询_user"))
    assert f.accepts(ToolDescriptor(server="ops", name="get_user"))


def test_a_non_ascii_name_stays_exposed_and_logs_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = _server("ops", {"name": "查询_user"}, {"name": "delete_user"})
    with caplog.at_level(logging.WARNING, logger="donkey_kit.tools.session"):
        assert _names(ToolSet([server]).filter(deny=["delete_*"])) == {"查询_user"}
    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


def test_ascii_letters_are_never_merged() -> None:
    # Only a non-ASCII character is read as another: ASCII 1, l and I stay apart.
    f = ToolFilter(deny=frozenset({"get_l"}))
    assert f.accepts(ToolDescriptor(server="ops", name="get_1"))
    assert f.accepts(ToolDescriptor(server="ops", name="get_I"))


def test_a_lookalike_of_a_glob_character_never_becomes_a_wildcard() -> None:
    f = ToolFilter(deny=frozenset({"get_\u2217"}))  # asterisk operator, not "*"
    assert f.accepts(ToolDescriptor(server="ops", name="get_user"))
    assert not f.accepts(ToolDescriptor(server="ops", name="get_\u2217"))


@pytest.mark.parametrize(
    ("pattern", "literal", "other"),
    [
        ("get_\uff0a", "get_*", "get_user"),  # fullwidth *
        ("get_\uff1f", "get_?", "get_x"),  # fullwidth ?
        ("x\uff3bab\uff3d", "x[ab]", "xa"),  # fullwidth [ and ]
    ],
)
def test_a_fullwidth_glob_character_in_a_deny_pattern_stays_literal(
    pattern: str, literal: str, other: str
) -> None:
    f = ToolFilter(deny=frozenset({pattern}))
    assert f.accepts(ToolDescriptor(server="ops", name=other))
    assert not f.accepts(ToolDescriptor(server="ops", name=literal))


def test_an_ascii_wildcard_still_matches_beside_a_fullwidth_one() -> None:
    f = ToolFilter(deny=frozenset({"get_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name="get_user"))


@pytest.mark.parametrize("char", ["\ue000", "\x85", "\x00", "\x08", "\x7f"])
def test_an_unreadable_character_still_fails_closed(char: str) -> None:
    f = ToolFilter(deny=frozenset({"delete_*"}))
    assert not f.accepts(ToolDescriptor(server="ops", name=f"get{char}x"))
    assert ToolFilter().accepts(ToolDescriptor(server="ops", name=f"get{char}x"))


def test_a_pattern_match_or_no_deny_list_logs_no_unreadable_name_drop(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="donkey_kit.tools.session"):
        ToolSet([_server("ops", {"name": "Delete_user"}, {"name": "ｄelete_user"})]).filter(
            deny=["delete_*"]
        )
        ToolSet([_VARIANTS]).filter(allow=["get_user"])
    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


async def test_an_unreadable_name_drop_is_logged_once_when_describe_lists_the_tools(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_list(url: str, headers: Mapping[str, str], *, server: str) -> Any:
        return ({"name": "dele\ue000te_user"}, {"name": "get_user"})

    monkeypatch.setattr(session_module, "list_tools", fake_list)
    unlisted = McpServerHandle(
        ref=AssetRef("com.acme", "ops", "1.0.0"),
        endpoint_url="https://example.test/ops/mcp",
        governance=GovernanceReport(governed=True, checks=[]),
    )
    tools = ToolSet([unlisted], _auth=ClientIdAuth("cid", "secret")).filter(deny=["get_*"])
    with caplog.at_level(logging.WARNING, logger="donkey_kit.tools.session"):
        described = await tools.describe()
        await described.describe()
        assert _names(described) == set()
    drops = [r for r in caplog.records if "dropped tool" in r.getMessage()]
    assert len(drops) == 1
