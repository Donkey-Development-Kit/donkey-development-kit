"""``donkey_kit.registry.scan`` (#217, BG §2.5): a static, deterministic model of
a repository's agents, tools and MCP servers.

Every fixture is written to ``tmp_path`` and scanned without being imported:
several of them would fail or have side effects if they ran.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from donkey_kit.registry.scan import SCAN_FORMAT, ScanResult, scan


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, source in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source), encoding="utf-8")
    return root


GOV = """\
    from donkey_kit import Donkey

    donkey = Donkey.from_env()
"""

MAIN = """\
    raise SystemExit("scan must never import this module")

    from .gov import donkey


    @donkey.tool(server="sku-manager")
    def lookup_sku(sku: str, *, region: str = "eu") -> dict:
        \"\"\"Look up a SKU's price and stock level by its code.\"\"\"


    @donkey.tool(approval="required", risk="financial")
    async def issue_refund(order_id: str, amount: float) -> None:
        \"\"\"Issue a refund for an order, up to the order total.\"\"\"


    @donkey.agent(name="support-triage", skills=["triage", "draft-reply"])
    async def handle(task):
        \"\"\"Triage a support ticket and draft a reply for a human to send.\"\"\"
"""


def _repo(tmp_path: Path) -> Path:
    return _write(tmp_path, {"app/__init__.py": "", "app/gov.py": GOV, "app/main.py": MAIN})


def _kinds(result: ScanResult) -> list[str]:
    return [i.kind for i in result.issues]


def test_scan_finds_agents_tools_and_servers_without_importing(tmp_path: Path) -> None:
    result = scan(_repo(tmp_path))

    (agent,) = result.agents
    assert (agent.name, agent.qualname, agent.path, agent.is_async) == (
        "support-triage",
        "handle",
        "app/main.py",
        True,
    )
    assert agent.skills == ("triage", "draft-reply")
    assert [t.name for t in result.tools] == ["lookup_sku", "issue_refund"]
    lookup, refund = result.tools
    assert lookup.server == "sku-manager"
    assert [(p.name, p.annotation) for p in lookup.parameters] == [
        ("sku", "str"),
        ("region", "str"),
    ]
    assert (refund.server, refund.approval, refund.risk, refund.is_async) == (
        None,
        "required",
        "financial",
        True,
    )
    assert [(s.id, s.tools) for s in result.mcp_servers] == [("sku-manager", ("lookup_sku",))]
    assert result.unattributed == (refund,)
    assert result.issues == ()


def test_scan_output_is_byte_identical_across_runs(tmp_path: Path) -> None:
    root = _repo(tmp_path)

    first, second = scan(root).to_json(), scan(root).to_json()

    assert first == second
    assert first.endswith("\n")
    data = json.loads(first)
    assert data["scan_format"] == SCAN_FORMAT
    assert data["unattributed"] == ["issue_refund"]
    assert data["digest"] == scan(root).digest()


def test_digest_ignores_source_locations_but_not_content(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    before = scan(root).digest()

    main = root / "app/main.py"
    main.write_text("# moved down\n\n" + main.read_text(), encoding="utf-8")
    assert scan(root).digest() == before

    main.write_text(main.read_text().replace("price and stock", "stock"), encoding="utf-8")
    assert scan(root).digest() != before


@pytest.mark.parametrize(
    "imports",
    [
        "from donkey_kit import Donkey\n",
        "import donkey_kit\n",
        "from donkey_kit import Donkey as D\n",
    ],
)
def test_the_donkey_class_and_its_instances_are_receivers(tmp_path: Path, imports: str) -> None:
    cls = {"from donkey_kit import Donkey\n": "Donkey", "import donkey_kit\n": "donkey_kit.Donkey"}
    ref = cls.get(imports, "D")
    source = (
        imports
        + f"\ndk = {ref}()\n\n"
        + f'@{ref}.tool(server="a")\ndef one():\n    """Look up one record by its ID."""\n\n'
        + '@dk.tool(server="a")\ndef two():\n    """Look up two records by their IDs."""\n'
    )
    result = scan(_write(tmp_path, {"m.py": source}))

    assert [t.name for t in result.tools] == ["one", "two"]


def test_foreign_tool_decorators_are_ignored(tmp_path: Path) -> None:
    source = """\
        from mcp.server.fastmcp import FastMCP

        mcp = FastMCP("other")


        @mcp.tool()
        def not_ours():
            \"\"\"Belongs to another framework's server.\"\"\"
    """
    result = scan(_write(tmp_path, {"m.py": source}))

    assert result == ScanResult()


def test_instances_resolve_through_re_exports(tmp_path: Path) -> None:
    root = _write(
        tmp_path,
        {
            "src/pkg/__init__.py": "from .gov import donkey\n",
            "src/pkg/gov.py": GOV,
            "src/pkg/sub/__init__.py": "",
            "src/pkg/sub/tools.py": (
                "from pkg import donkey as dk\n\n"
                '@dk.tool(server="crm")\ndef find():\n    """Find a customer by email address."""\n'
            ),
            "src/pkg/sub/deep.py": (
                "from .. import donkey\n\n"
                '@donkey.tool(server="crm")\ndef list_all():\n    """List every customer."""\n'
            ),
        },
    )
    result = scan(root)

    assert [(t.path, t.name) for t in result.tools] == [
        ("src/pkg/sub/deep.py", "list_all"),
        ("src/pkg/sub/tools.py", "find"),
    ]
    assert result.mcp_servers[0].tools == ("find", "list_all")


def test_qualnames_follow_classes_and_locals(tmp_path: Path) -> None:
    source = """\
        from donkey_kit import Donkey


        class Tools:
            @Donkey.tool(server="inv")
            def count(self, sku: str, *rest, **extra):
                \"\"\"Count the units of a SKU in stock.\"\"\"


        def factory():
            @Donkey.tool(server="inv")
            def inner(x):
                \"\"\"An inner tool that a factory builds.\"\"\"
    """
    result = scan(_write(tmp_path, {"m.py": source}))

    count, inner = result.tools
    assert count.qualname == "Tools.count"
    assert [p.name for p in count.parameters] == ["sku", "*rest", "**extra"]
    assert inner.qualname == "factory.<locals>.inner"
    assert [p.name for p in inner.parameters] == ["x"]


def test_description_issues(tmp_path: Path) -> None:
    source = """\
        from donkey_kit import Donkey


        @Donkey.tool(server="a")
        def missing():
            pass


        @Donkey.tool(server="a")
        def issue_refund():
            \"\"\"issue_refund\"\"\"
    """
    result = scan(_write(tmp_path, {"m.py": source}))

    assert [(i.kind, i.subject) for i in result.issues] == [
        ("missing", "tool missing"),
        ("tautological", "tool issue_refund"),
    ]


def test_invalid_and_non_literal_arguments_are_reported(tmp_path: Path) -> None:
    source = """\
        from donkey_kit import Donkey

        SERVER = "a"


        @Donkey.tool(server="Bad_ID")
        def bad():
            \"\"\"A tool with an invalid server ID.\"\"\"


        @Donkey.tool(server=SERVER)
        def dynamic():
            \"\"\"A tool whose server is a variable.\"\"\"


        @Donkey.agent(name="Nope")
        def bad_agent():
            \"\"\"An agent with an invalid name.\"\"\"


        @Donkey.agent()
        def nameless():
            \"\"\"An agent with no name at all.\"\"\"


        @Donkey.agent(name="ok", skills=["a", "a"])
        def repeats():
            \"\"\"An agent that repeats a skill ID.\"\"\"
    """
    result = scan(_write(tmp_path, {"m.py": source}))

    assert _kinds(result) == [
        "invalid-service-id",
        "non-literal-argument",
        "invalid-service-id",
        "invalid-service-id",
        "invalid-skills",
    ]
    # Each of these raises when its module is imported, so none is recorded:
    # a guess (an unattributed tool, an agent with no skills) would scaffold
    # and publish something that does not exist (#1747).
    assert result.tools == ()
    assert result.agents == ()


def _issues(result: ScanResult) -> list[tuple[str, str]]:
    return [(i.kind, i.subject) for i in result.issues]


def test_arguments_the_decorator_rejects_are_reported_not_recorded(tmp_path: Path) -> None:
    source = """\
        from donkey_kit import Donkey

        donkey = Donkey()
        OPTS = {"server": "a"}


        @donkey.tool(**OPTS)
        def splat():
            \"\"\"A tool whose arguments are expanded from a dict.\"\"\"


        @donkey.tool("a")
        def positional():
            \"\"\"A tool given a positional argument.\"\"\"


        @donkey.tool(sever="a")
        def typo():
            \"\"\"A tool with a misspelled keyword.\"\"\"


        @donkey.tool(approval="yes")
        def approval():
            \"\"\"A tool with an approval value the decorator rejects.\"\"\"


        @donkey.tool(risk="")
        def risk():
            \"\"\"A tool with an empty risk label.\"\"\"


        @donkey.tool(approval="required", approval_timeout="soon")
        def timeout():
            \"\"\"A tool with an approval timeout that does not parse.\"\"\"


        @donkey.tool(approval=APPROVAL)
        def dynamic_approval():
            \"\"\"A tool whose approval is a variable.\"\"\"


        @donkey.agent(name="a", skills="triage")
        def string_skills():
            \"\"\"An agent whose skills are one string, not a list.\"\"\"


        @donkey.agent(name="b", role="x")
        def unknown():
            \"\"\"An agent with a keyword the decorator does not take.\"\"\"


        @donkey.tool(server="ok", approval="required", approval_timeout=TIMEOUT)
        def fine():
            \"\"\"A tool whose only non-literal is an unrecorded timeout.\"\"\"
    """
    result = scan(_write(tmp_path, {"m.py": source}))

    assert sorted(_issues(result)) == [
        ("invalid-argument", "approval"),
        ("invalid-argument", "positional"),
        ("invalid-argument", "risk"),
        ("invalid-argument", "timeout"),
        ("invalid-argument", "typo"),
        ("invalid-argument", "unknown"),
        ("invalid-skills", "string_skills"),
        ("non-literal-argument", "dynamic_approval"),
        ("non-literal-argument", "splat"),
    ]
    assert [t.qualname for t in result.tools] == ["fine"]
    assert result.agents == ()
    details = {i.subject: i.detail for i in result.issues}
    assert "**OPTS" in details["splat"]
    assert "no sever= argument" in details["typo"]


SHADOWED = """\
    from donkey_kit import Donkey

    donkey = Donkey()


    def parameter(donkey):
        @donkey.tool(server="a")
        def hidden_by_parameter():
            \"\"\"A tool on whatever the caller passed in.\"\"\"


    def local():
        donkey = make_something_else()

        @donkey.tool(server="a")
        def hidden_by_local():
            \"\"\"A tool on a local that is not a Donkey.\"\"\"


    class Holder:
        donkey = object()

        @donkey.tool(server="a")
        def hidden_by_class_attribute(self):
            \"\"\"A tool on a class attribute that is not a Donkey.\"\"\"


    def importer():
        from fastmcp import FastMCP as Donkey

        @Donkey.tool(server="a")
        def hidden_by_import():
            \"\"\"A tool on a class that is not donkey_kit's.\"\"\"


    def factory():
        d = Donkey()

        @d.tool(server="a")
        def local_instance():
            \"\"\"A tool on a Donkey built in the enclosing function.\"\"\"


    @donkey.tool(server="a")
    def module_level():
        \"\"\"A tool on the module-level Donkey.\"\"\"
"""


def test_shadowed_receivers_are_ambiguous_not_markers(tmp_path: Path) -> None:
    result = scan(_write(tmp_path, {"m.py": SHADOWED}))

    assert sorted(_issues(result)) == [
        ("ambiguous-receiver", "Holder.hidden_by_class_attribute"),
        ("ambiguous-receiver", "importer.<locals>.hidden_by_import"),
        ("ambiguous-receiver", "local.<locals>.hidden_by_local"),
        ("ambiguous-receiver", "parameter.<locals>.hidden_by_parameter"),
    ]
    assert [t.qualname for t in result.tools] == [
        "factory.<locals>.local_instance",
        "module_level",
    ]


def test_a_rebound_module_receiver_is_ambiguous_everywhere(tmp_path: Path) -> None:
    gov = """\
        from donkey_kit import Donkey

        donkey = Donkey()
        if FLAG:
            donkey = something_else()
    """
    tools = """\
        from gov import donkey


        @donkey.tool(server="a")
        def imported():
            \"\"\"A tool on an import of the rebound name.\"\"\"
    """
    local = """\
        from donkey_kit import Donkey

        try:
            donkey = Donkey()
        except Exception:
            donkey = None


        @donkey.tool(server="a")
        def maybe():
            \"\"\"A tool on a name that may be None.\"\"\"
    """
    result = scan(_write(tmp_path, {"gov.py": gov, "tools.py": tools, "local.py": local}))

    assert _issues(result) == [
        ("ambiguous-receiver", "maybe"),
        ("ambiguous-receiver", "imported"),
    ]
    assert result.tools == ()


def test_scoping_follows_python_not_the_whole_file(tmp_path: Path) -> None:
    source = """\
        import donkey_kit


        def setup():
            global donkey
            donkey = donkey_kit.Donkey()


        @donkey.tool(server="a")
        def via_global():
            \"\"\"A tool on a Donkey bound through a global statement.\"\"\"


        def unrelated():
            from donkey_kit import Donkey
            other = Donkey()


        @other.tool(server="a")
        def foreign():
            \"\"\"other is only a Donkey inside unrelated(), not here.\"\"\"


        values = [donkey for donkey in range(3)]
        lam = lambda donkey: donkey
    """
    result = scan(_write(tmp_path, {"m.py": source}))

    assert result.issues == ()
    assert [t.qualname for t in result.tools] == ["via_global"]


def test_local_overlay_false_reads_the_project_file_alone(tmp_path: Path) -> None:
    _write(
        tmp_path,
        {
            "m.py": """\
                from donkey_kit import Donkey

                donkey = Donkey()


                @donkey.tool(server="hr-tools")
                def find(name: str) -> str:
                    \"\"\"Find an employee by name in the HR directory.\"\"\"
            """,
            ".donkey-kit.toml": '[donkey.mcp_servers.hr-tools]\ntransport = "streamable-http"\n',
            ".donkey-kit.local.toml": (
                '[donkey.mcp_servers.hr-tools]\nendpoint = "https://hr.internal/mcp"\n'
            ),
        },
    )

    (merged,) = scan(tmp_path).mcp_servers
    (project,) = scan(tmp_path, local_overlay=False).mcp_servers

    assert (merged.transport, merged.endpoint) == ("streamable-http", "https://hr.internal/mcp")
    assert (project.transport, project.endpoint) == ("streamable-http", None)


def test_duplicate_service_ids_and_tools(tmp_path: Path) -> None:
    source = """\
        from donkey_kit import Donkey


        @Donkey.agent(name="crm")
        def agent():
            \"\"\"An agent that clashes with a server ID.\"\"\"


        @Donkey.tool(server="crm")
        def find():
            \"\"\"Find a customer by email address.\"\"\"


        class Other:
            @Donkey.tool(server="crm")
            def find(self):
                \"\"\"Find a customer by phone number.\"\"\"
    """
    result = scan(_write(tmp_path, {"m.py": source}))

    assert [(i.kind, i.subject) for i in result.issues] == [
        ("duplicate-service-id", "agent crm"),
        ("duplicate-tool", "tool find"),
        ("duplicate-tool", "tool Other.find"),
    ]


def test_unparseable_files_are_issues_not_crashes(tmp_path: Path) -> None:
    root = _write(tmp_path, {"broken.py": "def (:\n"})
    (root / "latin.py").write_bytes(b"x = '\xff'\n")

    result = scan(root)

    assert [(i.kind, i.path) for i in result.issues] == [
        ("syntax-error", "broken.py"),
        ("unreadable", "latin.py"),
    ]


def test_a_deeply_nested_file_is_an_issue_and_the_rest_is_still_scanned(tmp_path: Path) -> None:
    """A generated file past the parser's or the walker's stack depth must not crash
    the scan (#2251): RecursionError / MemoryError become one file's issue."""
    tool = 'from donkey_kit import Donkey\n\n@Donkey.tool(server="a")\ndef t():\n    """Tool."""\n'
    root = _write(tmp_path, {"ok.py": tool})
    (root / "chain.py").write_text("x = " + "+".join(["1"] * 200_000) + "\n", encoding="utf-8")
    (root / "unary.py").write_text("x = " + "-" * 100_000 + "1\n", encoding="utf-8")
    (root / "nested.py").write_text("x = " + "(" * 150 + "1" + ")" * 150 + "\n", encoding="utf-8")

    result = scan(root)

    flagged = {i.path for i in result.issues if i.kind == "syntax-error"}
    assert {"chain.py", "unary.py"} <= flagged
    assert [t.name for t in result.tools] == ["t"]


def test_tool_caches_and_virtualenvs_are_not_walked(tmp_path: Path) -> None:
    tool = 'from donkey_kit import Donkey\n\n@Donkey.tool(server="a")\ndef t():\n    """Tool."""\n'
    root = _write(
        tmp_path,
        {f"{d}/m.py": tool for d in (".venv", "venv", "node_modules", "__pycache__", ".git")},
    )

    assert scan(root) == ScanResult()


def test_a_single_file_can_be_scanned(tmp_path: Path) -> None:
    root = _repo(tmp_path)

    result = scan(root / "app/gov.py")

    assert result == ScanResult()


def test_a_missing_path_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="nothing to scan"):
        scan(tmp_path / "absent")


# How an MCP server is reached is declared in .donkey-kit.toml, never read from
# code (#1193).

SERVERS = """\
    from donkey_kit import Donkey


    @Donkey.tool(server="hr-tools")
    def find_employee(email: str):
        \"\"\"Find an employee by their work email address.\"\"\"


    @Donkey.tool(server="sku-manager")
    def lookup_sku(sku: str):
        \"\"\"Look up a SKU's price and stock level by its code.\"\"\"
"""


def _servers(result: ScanResult) -> list[tuple[str, str | None, str | None]]:
    return [(s.id, s.transport, s.endpoint) for s in result.mcp_servers]


def test_an_undeclared_server_reports_no_transport_and_no_issue(tmp_path: Path) -> None:
    result = scan(_write(tmp_path, {"m.py": SERVERS}))

    assert _servers(result) == [("hr-tools", None, None), ("sku-manager", None, None)]
    assert result.issues == ()
    data = json.loads(result.to_json())
    assert data["mcp_servers"][0] == {
        "id": "hr-tools",
        "tools": ["find_employee"],
        "transport": None,
        "endpoint": None,
    }


def test_declared_transport_and_endpoint_are_read(tmp_path: Path) -> None:
    root = _write(
        tmp_path,
        {
            "m.py": SERVERS,
            ".donkey-kit.toml": """\
                [donkey]
                llm_proxy_url = "https://gw.example.com/ddk/"

                [donkey.mcp_servers.hr-tools]
                transport = "streamable-http"
                endpoint = "https://hr-tools.acme.com/mcp"

                [donkey.mcp_servers.sku-manager]
                transport = "stdio"
            """,
        },
    )
    result = scan(root)

    assert _servers(result) == [
        ("hr-tools", "streamable-http", "https://hr-tools.acme.com/mcp"),
        ("sku-manager", "stdio", None),
    ]
    assert result.issues == ()


def test_the_local_file_overrides_the_project_file_key_by_key(tmp_path: Path) -> None:
    root = _write(
        tmp_path,
        {
            "m.py": SERVERS,
            ".donkey-kit.toml": """\
                [donkey.mcp_servers.hr-tools]
                transport = "streamable-http"
                endpoint = "https://hr-tools.acme.com/mcp"
            """,
            ".donkey-kit.local.toml": """\
                [donkey.mcp_servers.hr-tools]
                endpoint = "http://localhost:8080/mcp"
            """,
        },
    )
    result = scan(root)

    assert _servers(result)[0] == ("hr-tools", "streamable-http", "http://localhost:8080/mcp")


def test_the_declaration_is_part_of_the_digest(tmp_path: Path) -> None:
    root = _write(tmp_path, {"m.py": SERVERS})
    before = scan(root).digest()

    (root / ".donkey-kit.toml").write_text(
        '[donkey.mcp_servers.sku-manager]\ntransport = "stdio"\n', encoding="utf-8"
    )

    assert scan(root).digest() != before


def test_a_single_file_scan_reads_the_toml_beside_it(tmp_path: Path) -> None:
    root = _write(
        tmp_path,
        {"m.py": SERVERS, ".donkey-kit.toml": '[donkey.mcp_servers.hr-tools]\ntransport = "sse"\n'},
    )

    assert _servers(scan(root / "m.py"))[0] == ("hr-tools", "sse", None)


@pytest.mark.parametrize(
    ("entry", "kind", "detail"),
    [
        ('transport = "websocket"', "invalid-transport", "one of stdio, streamable-http, sse"),
        ("transport = 3", "invalid-transport", "not 3"),
        ('endpoint = "hr-tools.acme.com/mcp"', "invalid-endpoint", "http or https URL"),
        ('endpoint = "ftp://hr-tools.acme.com"', "invalid-endpoint", "http or https URL"),
        ('endpoint = "https://h:notaport/mcp"', "invalid-endpoint", "http or https URL"),
        ('endpoint = ["https://a"]', "invalid-endpoint", "http or https URL"),
        ('transport = "stdio"\nendpoint = "https://a.com"', "invalid-endpoint", "no endpoint"),
        ("port = 8080", "invalid-mcp-server", "unknown key 'port'"),
    ],
)
def test_invalid_declarations_are_issues_not_guesses(
    tmp_path: Path, entry: str, kind: str, detail: str
) -> None:
    root = _write(
        tmp_path, {"m.py": SERVERS, ".donkey-kit.toml": f"[donkey.mcp_servers.hr-tools]\n{entry}\n"}
    )
    result = scan(root)

    (issue,) = result.issues
    assert (issue.kind, issue.subject, issue.path, issue.line) == (
        kind,
        "mcp server hr-tools",
        ".donkey-kit.toml",
        0,
    )
    assert detail in issue.detail
    hr_tools = result.mcp_servers[0]
    # The valid half of an entry is kept; the invalid half is never substituted.
    assert hr_tools.transport in (None, "stdio")
    assert hr_tools.endpoint is None


def test_an_endpoint_with_credentials_is_refused_without_echoing_them(tmp_path: Path) -> None:
    root = _write(
        tmp_path,
        {
            "m.py": SERVERS,
            ".donkey-kit.toml": (
                "[donkey.mcp_servers.hr-tools]\n"
                'transport = "streamable-http"\n'
                'endpoint = "https://svc:s3cret@hr-tools.acme.com/mcp"\n'
            ),
        },
    )
    (issue,) = scan(root).issues

    assert issue.kind == "invalid-endpoint"
    assert "s3cret" not in issue.detail


@pytest.mark.parametrize(
    "param",
    ["api_key", "X-Api-Key", "access_token", "client_secret", "client_id", "sig", "key", "pwd"],
)
def test_a_credential_in_the_query_string_is_refused_without_echoing_it(
    tmp_path: Path, param: str
) -> None:
    """The endpoint is published verbatim to Exchange and the agent card (#1443)."""
    root = _write(
        tmp_path,
        {
            "m.py": SERVERS,
            ".donkey-kit.toml": (
                "[donkey.mcp_servers.hr-tools]\n"
                'transport = "streamable-http"\n'
                f'endpoint = "https://hr-tools.acme.com/mcp?region=eu&{param}=s3cret"\n'
            ),
        },
    )
    result = scan(root)
    (issue,) = result.issues

    assert issue.kind == "invalid-endpoint"
    assert repr(param) in issue.detail
    assert "s3cret" not in issue.detail
    assert result.mcp_servers[0].endpoint is None


@pytest.mark.parametrize("query", ["version=2", "region=eu&tenant=acme", "keyword=x", "monkey=1"])
def test_an_ordinary_query_string_is_kept(tmp_path: Path, query: str) -> None:
    url = f"https://hr-tools.acme.com/mcp?{query}"
    root = _write(
        tmp_path,
        {
            "m.py": SERVERS,
            ".donkey-kit.toml": f'[donkey.mcp_servers.hr-tools]\nendpoint = "{url}"\n',
        },
    )
    result = scan(root)
    assert result.issues == ()
    assert result.mcp_servers[0].endpoint == url


def test_a_declaration_no_tool_names_is_reported(tmp_path: Path) -> None:
    root = _write(
        tmp_path,
        {
            "m.py": SERVERS,
            ".donkey-kit.local.toml": '[donkey.mcp_servers.hr-tool]\ntransport = "stdio"\n',
        },
    )
    (issue,) = scan(root).issues

    assert (issue.kind, issue.subject, issue.path) == (
        "unknown-server",
        "mcp server hr-tool",
        ".donkey-kit.local.toml",
    )


@pytest.mark.parametrize(
    ("toml", "kind", "subject"),
    [
        ("[donkey\n", "syntax-error", ".donkey-kit.toml"),
        ('[donkey]\nmcp_servers = "hr-tools"\n', "invalid-mcp-server", "donkey.mcp_servers"),
        ('[donkey.mcp_servers]\nhr-tools = "stdio"\n', "invalid-mcp-server", "mcp server hr-tools"),
        (
            '[donkey.mcp_servers.HR_Tools]\ntransport = "stdio"\n',
            "invalid-service-id",
            "mcp server HR_Tools",
        ),
    ],
)
def test_malformed_toml_is_an_issue_not_a_crash(
    tmp_path: Path, toml: str, kind: str, subject: str
) -> None:
    root = _write(tmp_path, {"m.py": SERVERS, ".donkey-kit.toml": toml})

    result = scan(root)

    assert [(i.kind, i.subject) for i in result.issues] == [(kind, subject)]
    assert _servers(result) == [("hr-tools", None, None), ("sku-manager", None, None)]


def test_the_declaration_table_does_not_disturb_donkey_config(tmp_path: Path) -> None:
    from donkey_kit.core.config import DonkeyConfig

    toml = (
        _write(
            tmp_path,
            {
                ".donkey-kit.toml": """\
                [donkey]
                llm_proxy_url = "https://gw.example.com/ddk/"

                [donkey.mcp_servers.hr-tools]
                transport = "stdio"
            """
            },
        )
        / ".donkey-kit.toml"
    )

    assert DonkeyConfig.resolve(path=toml).llm_proxy_url == "https://gw.example.com/ddk/"


def test_an_unreadable_toml_is_an_issue(tmp_path: Path) -> None:
    root = _write(tmp_path, {"m.py": SERVERS})
    (root / ".donkey-kit.toml").write_bytes(b'[donkey]\nx = "\xff"\n')

    result = scan(root)

    assert [(i.kind, i.path) for i in result.issues] == [("unreadable", ".donkey-kit.toml")]


# How an agent is reached, and over which protocol, is declared the same way (#1260).

AGENTS = """\
    from donkey_kit import Donkey


    @Donkey.agent(name="support-triage")
    def handle(task):
        \"\"\"Triage a support ticket into the right queue by its content.\"\"\"
"""


def _agent(result: ScanResult) -> tuple[str | None, str | None]:
    (agent,) = result.agents
    return agent.protocol, agent.endpoint


def test_an_undeclared_agent_reports_no_protocol_and_no_issue(tmp_path: Path) -> None:
    result = scan(_write(tmp_path, {"m.py": AGENTS}))

    assert _agent(result) == (None, None)
    assert result.issues == ()
    data = json.loads(result.to_json())
    assert (data["agents"][0]["protocol"], data["agents"][0]["endpoint"]) == (None, None)


def test_declared_protocol_and_endpoint_are_read_and_digested(tmp_path: Path) -> None:
    root = _write(tmp_path, {"m.py": AGENTS})
    before = scan(root).digest()
    (root / ".donkey-kit.toml").write_text(
        '[donkey.agents.support-triage]\nprotocol = "a2a_v1"\n'
        'endpoint = "https://agents.acme.com/support/"\n',
        encoding="utf-8",
    )
    (root / ".donkey-kit.local.toml").write_text(
        '[donkey.agents.support-triage]\nendpoint = "http://localhost:8000/"\n',
        encoding="utf-8",
    )
    result = scan(root)

    assert _agent(result) == ("a2a_v1", "http://localhost:8000/")
    assert result.issues == ()
    assert result.digest() != before


@pytest.mark.parametrize(
    ("entry", "kind", "detail"),
    [
        ('protocol = "a2a"', "invalid-protocol", "A2A 0.3"),
        ('protocol = "mcp"', "invalid-protocol", "one of a2a_v1, other"),
        ('protocol = "other"\nendpoint = "agents.acme.com"', "invalid-endpoint", "http or https"),
        ('protocol = "a2a_v1"', "invalid-agent", "needs an endpoint"),
        ("port = 8080", "invalid-agent", "unknown key 'port'"),
    ],
)
def test_invalid_agent_declarations_are_issues_not_guesses(
    tmp_path: Path, entry: str, kind: str, detail: str
) -> None:
    root = _write(
        tmp_path,
        {"m.py": AGENTS, ".donkey-kit.toml": f"[donkey.agents.support-triage]\n{entry}\n"},
    )
    result = scan(root)

    (issue,) = result.issues
    assert (issue.kind, issue.subject, issue.path, issue.line) == (
        kind,
        "agent support-triage",
        ".donkey-kit.toml",
        0,
    )
    assert detail in issue.detail
    assert _agent(result)[1] is None


@pytest.mark.parametrize(
    ("toml", "kind", "subject"),
    [
        (
            '[donkey.agents.support-triag]\nprotocol = "other"\n',
            "unknown-agent",
            "agent support-triag",
        ),
        ('[donkey]\nagents = "support-triage"\n', "invalid-agent", "donkey.agents"),
        ('[donkey.agents]\nsupport-triage = "a2a_v1"\n', "invalid-agent", "agent support-triage"),
    ],
)
def test_a_malformed_or_unknown_agent_table_is_an_issue(
    tmp_path: Path, toml: str, kind: str, subject: str
) -> None:
    result = scan(_write(tmp_path, {"m.py": AGENTS, ".donkey-kit.toml": toml}))

    assert [(i.kind, i.subject) for i in result.issues] == [(kind, subject)]
    assert _agent(result) == (None, None)


def test_an_agent_endpoint_with_a_query_credential_is_refused(tmp_path: Path) -> None:
    toml = (
        "[donkey.agents.support-triage]\n"
        'protocol = "other"\n'
        'endpoint = "https://agents.acme.com/triage/?token=s3cret"\n'
    )
    result = scan(_write(tmp_path, {"m.py": AGENTS, ".donkey-kit.toml": toml}))

    (issue,) = result.issues
    assert (issue.kind, issue.subject) == ("invalid-endpoint", "agent support-triage")
    assert "'token'" in issue.detail
    assert "s3cret" not in issue.detail
    assert _agent(result) == ("other", None)
