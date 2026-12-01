# Support and maintenance

DDK is an **independent, community-maintained** project under the Apache-2.0
licence. It is not a Salesforce or MuleSoft product, and Salesforce and MuleSoft
do not support it. It is provided as-is, without warranty. This page says what
that means in practice, so you can decide what you are depending on.

  There is **no service-level agreement**. The figures below are targets the
  maintainers hold themselves to on a best-effort basis. They are not a promise
  of a fix, a date or a reply.

## Who maintains it

The two creators and a group of contributors, listed on the [Team](https://docs.donkey-kit.dev/community/team.md)
page. Maintainers review and merge pull requests, triage issues and cut every
release. The project has no paid support tier and no staffing guarantee.

## What the maintainers aim for

| | Target |
| --- | --- |
| First reply on a new issue (a label, a question, or a reason it is closed) | 5 business days |
| Issue triaged: type and priority set, and a release milestone or a stated reason for none | 10 business days |
| First review of a pull request | 5 business days |
| Security report: acknowledgement, then a first assessment | 5, then 10 business days. See [`SECURITY.md`](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/SECURITY.md) |

A report that carries the details [below](#what-to-include-in-a-report) is
triaged first, because a maintainer can reproduce it without a round trip.

## Releases

- **Minor releases** (`0.3.0`, `0.4.0`) ship about once a month. Each one is a
  milestone on the [Roadmap](https://docs.donkey-kit.dev/roadmap.md), and ships when the milestone has no open
  issues.
- **Patch releases** (`0.3.1`) ship when a fix is ready, not on a calendar. So
  far that has been about weekly after a minor release.
- **Pre-releases** (`.devN`, `rcN`) are published before a minor release so the
  build can be tried. Don't pin production to one.

DDK is **pre-1.0**. A minor release may change the provisional surface, and every
such change comes with a migration note in the [release notes](https://docs.donkey-kit.dev/release-notes.md).
Until 1.0, read the notes before moving to a new minor.

## Which versions get fixes

Fixes, security fixes included, land on `develop` and ship in the next release of
the **latest minor line**. Older lines get no backports. Upgrading to the
latest line is the supported way to pick up a fix.

Python and framework versions follow their own policies. A Python version is
dropped in the first minor release after its end of life, and the
[supported frameworks](https://docs.donkey-kit.dev/supported-frameworks.md) page lists the framework versions
that are tested.

## What this does not cover

- **A first-party support relationship.** Nobody at Salesforce or MuleSoft
  answers questions about this SDK, and the maintainers are not Salesforce
  support. See the [unsupported boundary](https://docs.donkey-kit.dev/reference/unsupported-boundary.md) for the
  platform APIs the SDK calls and how each is classified.
- **Your gateway, your policies and your model provider.** A problem with Omni
  Gateway, Anypoint or a provider account goes to that product's own channel.
  `donkey doctor` helps tell which side a failure is on.
- **Custom work, deadlines and backports.** A feature is built when a maintainer
  or a contributor takes it up. A pull request is the fastest route.

## Depending on it responsibly

- **Pin a minor line**, for example `donkey-kit~=0.3.0`, and move on purpose
  after reading the release notes.
- **The licence lets you fork.** Apache-2.0 allows you to vendor or fork the
  package if the project stops meeting your needs.
- **Releases are reproducible from the repository.** Every release is built and
  published by CI from a tagged commit on `main`, with a signed attestation.

## What to include in a report

The [bug-report form](https://github.com/Donkey-Development-Kit/donkey-development-kit/issues/new/choose)
asks for these. Remove credentials, tokens and tenant identifiers from anything
you paste.

1. **SDK version.** `donkey --version` (needs the `cli` extra), or
   `python -c "import donkey_kit; print(donkey_kit.__version__)"`.
2. **Extras and framework versions.** The install line you used, such as
   `pip install "donkey-kit[llm,langgraph]"`, and the version of the agent
   framework involved. `pip list` shows both.
3. **Correlation ID.** The id of a call that shows the problem: the id you gave
   `donkey.run(id=...)`, the `correlation_id` on a typed refusal, or the
   `x-correlation-id` response header. It lets a maintainer join your report to the
   gateway's own record. See [Correlation IDs](https://docs.donkey-kit.dev/correlation.md).
4. **A minimal script**, and the output of `donkey --json doctor` for a gateway or
   auth problem.

A vulnerability goes through
[private reporting](https://github.com/Donkey-Development-Kit/donkey-development-kit/security/advisories/new),
never a public issue.
