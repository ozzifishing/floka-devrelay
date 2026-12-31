# Contributing to FLOKA DevRelay

DevRelay is an early-stage project for coordinating trusted local workers. Useful contributions include reproductions of queue bugs, cross-platform testing, clearer examples, and improvements to the CLI's reliability.

## Before opening a pull request

1. Read the README, especially its local-filesystem and trust limitations.
2. Reproduce the behavior with synthetic tasks in a temporary database, never a production database.
3. Run `python -B -m unittest -v`, `python -B devrelay.py demo`, and `python -B -m examples.two_workers` from the repository root.
4. Add regression tests for code changes. Preserve existing database readability, token handling, atomicity, and CLI JSON output unless a change is documented.
5. Describe what changed, how it was tested, and known limitations. Keep pull requests focused; do not include sensitive logs, databases, tokens, or unrelated private code.

## Reporting a bug

Open a GitHub issue containing the version, Python/OS version, synthetic reproduction steps, the expected behavior, and the actual behavior. For potential vulnerabilities, see SECURITY.md instead.

## License

By proposing code for inclusion, confirm you are authorized to contribute it under the repository's MIT license. Disclose third-party material and its license; do not include content whose redistribution rights are unclear.
