# Provenance and dependencies

The DevRelay CLI and tests were created from scratch using Codex, based on functional requirements for a local developer-task queue. The documentation and repository configuration were prepared with AI assistance. The candidate contains no copied application code, internal reports, task history, credentials, third-party source, assets, or runtime binaries. Demo and test records are synthetic.

| Component | Origin | Licensing status |
| --- | --- | --- |
| DevRelay CLI and tests | Newly authored for this candidate | MIT (see LICENSE) |
| Candidate documentation | Newly authored for this candidate | MIT (see LICENSE) |
| Python standard library, including sqlite3 | User-installed Python runtime | Governed by the runtime distribution's own notices |
| SQLite engine | Provided by the local Python runtime | No SQLite engine or runtime is redistributed in this archive |

There are no runtime pip dependencies. The optional packaging build uses setuptools and wheel, installed separately and governed by their own licenses. GitHub Actions uses the platform's separately distributed checkout and Python setup actions. No vendored source or binaries are included. The MIT license was approved for this release by Oleh Ozymok, the named copyright holder. See LICENSE for the full license and copyright notice.
