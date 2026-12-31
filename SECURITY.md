# Security policy

FLOKA DevRelay is an early-stage local utility, not a security boundary. It does not execute tasks, authenticate users, encrypt the database, or support untrusted workers. Use only a trusted local directory with appropriate operating-system permissions and keep sensitive information out of task fields. A worker with database access can read or change the data directly.

## Reporting a vulnerability

Do not publish working exploitation steps, tokens, databases, secrets, or private data in a public GitHub issue. If the repository's Security tab offers private vulnerability reporting, use that option. Otherwise, open a minimal public issue asking the maintainer for a private reporting channel without disclosing sensitive details. Include the affected version and a synthetic reproduction when communicating privately.

The latest release candidate is the intended target for fixes. Response and remediation times are not guaranteed.
