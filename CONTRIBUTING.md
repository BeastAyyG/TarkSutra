# Contributing to TarkSutra

TarkSutra is an independent experimental derivative of Anthropic's Rattle release. We welcome focused, reproducible changes. The original Rattle repository is unmaintained; use this repository for TarkSutra proposals.

## Initial scope

- Preserve Rattle source and proof compatibility, including the existing `rattle` command.
- Make clean checkout and reproducible toolchain builds easier.
- Treat full compiler bootstrap, native Windows support, proof checking and release packaging as separate milestones.
- Preserve all upstream and third-party license and attribution notices. Clearly identify changed files and describe changes in each contribution.

## Checks

Use a complete clone (symlink targets and test fixtures are part of the source).

```sh
python3 tools/check_windows_paths.py
cd antt
cargo test --locked -p agda2antt --bin agda2antt -j 2
(cd mathlib/tools/port && cargo test --locked -j 2)
(cd mathlib/tools/translate && cargo test --locked -j 2)
```

Run on the Rust nightly pinned by `antt/rust-toolchain.toml`. The three generator suites passed on Linux at inherited commit `ea78cf8cdf4b0392346ca1b8050257198dd037f3` (172 + 1 + 1 tests). These checks are not a full compiler bootstrap, native Windows port, or verification of an untrusted program.

## Attribution and safety

The original Rattle source is by Anthropic PBC. See [LICENSE](LICENSE) and [NOTICE](NOTICE) and the third-party notices linked there. Read the [upstream threat model](rattle/docs/THREAT_MODEL.md) before relying on any proof or executable. Do not use this experimental toolchain for production or untrusted code. Report suspected security issues without publicly disclosing sensitive exploit details.
