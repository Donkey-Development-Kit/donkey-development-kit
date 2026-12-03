# Roadmap

This page lists only what is still ahead. Each phase is a GitHub milestone with
a clear goal; the progress bars and issue lists below are loaded from those
milestones when you open the page. Delivered releases are on the
[release notes](https://docs.donkey-kit.dev/release-notes.md) page, and the newest release is the one on
[PyPI](https://pypi.org/project/donkey-kit/).

  Complete every issue in the milestone is closed ·{' '}
  In progress work has landed and more is open ·{' '}
  Planned designed, not started. Want to help
  move a phase forward? See [Contribute](https://docs.donkey-kit.dev/community/contribute.md).

## Enterprise readiness

  **Goal:** everything a security, compliance and platform team asks for
  before rolling DDK out broadly.

  Independent security review and supply-chain hardening, a latency and
  overhead budget enforced in CI, a full pass over every error message, the
  public API contract and deprecation policy, compliance evidence mapping (EU
  AI Act Art. 12, ISO 42001, OWASP LLM Top 10), opt-in OTLP log records, data residency,
  workload identity, air-gapped operation, opt-in gateway failover, a clear
  boundary against the platform's infrastructure-as-code, and a support model
  with a release cadence.

## Self-managed scanner support

  **Goal:** publish agents, MCP servers and REST APIs through a scanner you
  run yourself, with no hosted intake step in the way.

  A client that pushes, commits and unstages service bundles; bundles for
  agents and MCP servers; REST APIs published from their OpenAPI or RAML
  specs; `donkey publish` with a self-managed target; and a simulator that
  emulates the scanner's endpoints so you can test offline. A service
  registers through one path only, Exchange or the scanner, never both.
  Waiting on the scanner's general availability.

## Multi-language SDK

  **Goal:** a stable, multi-language SDK with guarantees.

  A TypeScript port of the core capabilities with conformance scenarios shared
  across Python and TypeScript, the remaining framework adapters brought to the
  full bar by demand, framework-docs partnerships and launch channels, and a
  stable release with compatibility guarantees.

## Cross-cutting tracks

These milestones run alongside every phase.

  Every endpoint, header, class name and constructor argument DDK relies on is
  checked against the real platform and the installed framework packages
  before features are built on it. The semantic-caching and semantic-routing
  header contracts are now live-captured; next up is scoping mTLS as a
  consumer auth option for the LLM proxy.

  Requests to the Omni Gateway team for platform capabilities DDK needs — such
  as a budget-query endpoint, policy discovery, a dry-run mode and richer
  guardrail verdicts — and to upstream libraries, such as an agent-framework SDK,
  when a feature is blocked on them. They land whenever upstream ships them.

## What DDK will not build

At each of these boundaries the job is to make the platform's own capability
reachable and typed, not to reproduce it:

- Client-side policy enforcement — the gateway is the enforcement point.
- Client-side semantic caching — DDK steers the gateway's semantic cache and
  reports hits, but never caches responses itself.
- A provisioning control plane competing with API Manager or Terraform. The
  one thing DDK creates is the gateway instance in front of your own agent
  or MCP server (`donkey expose`); everything else stays with your platform's
  infrastructure-as-code.
- Re-implementations of Agent Scanners, Kill Switch or Trusted Agent Identity.
- An approval UI or queue.
- An evaluation framework.
- The gateway inside your agent process.
- A home-grown A2A protocol implementation — the official `a2a-sdk` is used.
