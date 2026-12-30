<div align="center">

# TarkSutra ? तर्कसूत्र

Research language and proof system: systems programs with machine-checked correctness contracts.

![License](https://img.shields.io/github/license/BeastAyyG/TarkSutra?style=flat-square)
![Release](https://img.shields.io/github/v/release/BeastAyyG/TarkSutra?include_prereleases&style=flat-square)
![CI](https://img.shields.io/github/actions/workflow/status/BeastAyyG/TarkSutra/ci.yml?style=flat-square&label=ci)
![Rust](https://img.shields.io/badge/AnTT-Rust-DEA584?style=flat-square&logo=rust&logoColor=white)
![Status](https://img.shields.io/badge/status-research%20preview-orange?style=flat-square)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="antt/docs/images/example-dark.svg">
  <img alt="AnTT source code with a proof, rendered from the repository" src="antt/docs/images/example-light.svg" width="547">
</picture>

</div>

## About

तर्क और प्रमाण पर आधारित सिस्टम प्रोग्रामिंग।

TarkSutra is an experimental, self-hosting systems programming language. It lets you write Rust-like programs with mathematical contracts and proofs in AnTT, aimed at a formal model of x86-64 Linux. It is an independent continuation of [Anthropic's Rattle research preview](https://github.com/anthropics/rattle) and is not affiliated with or endorsed by Anthropic.

> [!WARNING]
> Research preview. The compiler executable is not formally verified or security-audited. Do not use it in production or to check untrusted code, binaries, build files or proof caches.

## Features

- Preconditions, postconditions and functional correctness stated next to the code (`requires` / `ensures`).
- Proof obligations checked against the compiler's intermediate representation (MIR) and a model of x86-64 Linux.
- AnTT, a dependent type theory and proof assistant written mainly in Rust ([antt/](antt/README.md)).
- Formal models of x86 processors and Linux processes in Lean and AnTT ([x86-model/](x86-model/README.md)).
- Source and `.rt` extension compatibility with Rattle; the `rattle` command name is kept next to `tarksutra-compiler`.

## Quick start

Download the Linux x86-64 compiler (AVX2 required) from the [v0.1.0-preview.1 release](https://github.com/BeastAyyG/TarkSutra/releases/tag/v0.1.0-preview.1). The full install, checksum check and first program are in [docs/PREVIEW-RELEASE.md](docs/PREVIEW-RELEASE.md).

| Platform | Status |
|---|---|
| Linux x86-64 with AVX2 | Released compiler, tested quickstart |
| Windows | WSL2 steps in the [install guide](docs/PREVIEW-RELEASE.md#windows-wsl2); not validated. No native Windows support |
| macOS / ARM | No released compiler |

The archive holds the compiler and notices only. The library and proof quickstart also needs the matching source checkout and Bazel. Help text still says `usage: rattle`; `--version` is not supported.

## Usage

Check a clone before you build on it (needs Python 3):

```bash
git clone https://github.com/BeastAyyG/TarkSutra.git
cd TarkSutra
python3 tools/check_windows_paths.py
python3 -m unittest discover -s tools -p test_tarksutra.py -v
```

The first command checks tracked paths for names Windows cannot use. The second runs the managed project SDK unit tests. Rust checks for the AnTT generators are listed in [CONTRIBUTING.md](CONTRIBUTING.md#checks).

A contract looks like this (TarkSutra syntax, shown with Rust highlighting; see the [full example](rattle/tests/programs/vec/vec/src/lib.rt)):

```rust
#[total]
pub fn at(&self, index: usize) -> &T
    requires { index < length self.now }
    ensures { specs.IsAt self.now index result.now }
{
    unsafe { &*self.buffer.as_ptr().add(index) }
}
```

Next: [managed project SDK](docs/LOCAL-SDK.md), [build from source](rattle/README.md#building-from-source), [language guide](rattle/docs/GUIDE.md), [AnTT primer](antt/docs/primer.md).

## How it works

```mermaid
flowchart LR
  A[".rt source"] --> B["Frontend (trusted)"] --> C["MIR"] --> D["Verified backend"] --> E["x86-64 Linux model"]
```

Proofs are stated over MIR and the x86-64 Linux model. The source-to-MIR frontend is trusted, and the self-hosting executable includes parts outside those theorems. Read the [threat model](rattle/docs/THREAT_MODEL.md), the [AnTT trusted base](antt/README.md#trusted-base) and the [soundness record](antt/docs/soundness-record.md).

## Project structure

| Folder | Contents |
|---|---|
| [rattle/](rattle/README.md) | Self-hosting compiler, program logic, standard library, examples |
| [antt/](antt/README.md) | Dependent type theory and proof assistant (Rust) |
| [x86-model/](x86-model/README.md) | Processor and Linux process models |
| [tools/](tools) | Managed SDK, release and check scripts |
| [docs/](docs) | Release, SDK, benchmarking, portability and proof-evidence notes |

## Status

Evidence for each claim is in the [ROADMAP](ROADMAP.md) ledger.

- [x] Linux compiler preview released (2026-12-23), see [run 51267354067](https://github.com/BeastAyyG/TarkSutra/actions/runs/51267354067)
- [x] Six-stage source bootstrap; the last two stages match byte for byte ([run 51047315984](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315984)). This is not a proof of the executable
- [x] Managed SDK acceptance on Linux ([run 51439962414](https://github.com/BeastAyyG/TarkSutra/actions/runs/51439962414))
- [ ] Full upstream-scale test and proof validation (planned, [issue #2](https://github.com/BeastAyyG/TarkSutra/issues/2))
- [ ] Native Windows support (planned, [issue #4](https://github.com/BeastAyyG/TarkSutra/issues/4))

Benchmark numbers from upstream Rattle are not TarkSutra measurements. See [docs/BENCHMARKING.md](docs/BENCHMARKING.md).

## Contributing

Focused, reproducible changes are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first, and report security issues as described in [SECURITY.md](SECURITY.md).

## License

Apache License 2.0 (see [LICENSE](LICENSE)), except where a folder's notice says otherwise. Copyright 2026 Anthropic PBC; original attribution and third-party notices are kept in [NOTICE](NOTICE). The upstream overview is at the [original pinned source](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56).
