# TarkSutra · तर्कसूत्र

**Logic. Proof. Systems.**  
तर्क और प्रमाण पर आधारित सिस्टम प्रोग्रामिंग।

TarkSutra is an experimental, self-hosting systems programming language and open research project for building programs with explicit correctness guarantees. The language combines Rust-like programming with mathematical contracts and proofs in AnTT, targeting a formal model of x86-64 Linux.

**TarkSutra is the public language and project name.** This independent project continues the research and implementation of its upstream predecessor; it retains its source compatibility, formal definitions, original authorship and license. It is not affiliated with or endorsed by Anthropic.

> [!WARNING]
> Research preview. The compiler executable is not itself formally verified or security-audited. Do not use it for production deployment or to check untrusted code, binaries, build files or proof caches.

## Get started

**[Download v0.1.0-preview.1 (Linux x86-64)](https://github.com/BeastAyyG/TarkSutra/releases/tag/v0.1.0-preview.1)** · [Installation and first program](docs/PREVIEW-RELEASE.md)

The published archive contains the compiler and notices, not a standalone SDK or native Windows executable. The documented library/proof-enabled quickstart also requires the matching source checkout and Bazel.

- **Linux x86-64 + AVX2:** released compiler and tested Linux quickstart.
- **Windows:** WSL2 onboarding in the [installation guide](docs/PREVIEW-RELEASE.md#windows-wsl2); WSL2 execution has not been validated. Native Windows execution is not supported by this preview.
- **macOS / ARM:** no released compiler for these platforms.

For development: [Managed project SDK on main](docs/LOCAL-SDK.md) · [Build from source](rattle/README.md#building-from-source) · [Language guide](rattle/docs/GUIDE.md) · [AnTT primer](antt/docs/primer.md) · [Processor model](x86-model/README.md).

For contributors: [Contributing](CONTRIBUTING.md) · [Engineering roadmap](ROADMAP.md) · [Security policy](SECURITY.md).

### Compatibility during the transition

The released archive provides the byte-identical `tarksutra-compiler` and legacy `rattle` executable names. The help text still says `usage: rattle`; use `--help` (`--version` is not supported). The separate managed project SDK on main uses `tools/tarksutra.py`, not a new standalone executable shipped in the archive.

TarkSutra retains the `.rt` source extension, legacy build paths and source compatibility. A new source extension, native installer and editor integration are future work. Run `python3 tools/check_windows_paths.py` to check tracked paths on a native Windows checkout; this is not a native compiler test.

## What TarkSutra aims to do

- Express preconditions, postconditions and functional correctness in the same workflow as systems programming.
- Check programs against a mathematical model through their intermediate representation and backend proofs.
- Support efficient low-level programs without giving up explicit proof obligations.
- Enable reproducible, transparent compiler engineering and Hindi-friendly learning resources.

These are research goals, not promises of performance or security. Existing upstream benchmark claims are not new measurements of TarkSutra.

## An example

A vector accessor can use a contract to require that the caller establishes the index is in bounds.

```rust
#[total]
pub fn at(&self, index: usize) -> &T
    requires { index < length self.now }
    ensures { specs.IsAt self.now index result.now }
{
    unsafe { &*self.buffer.as_ptr().add(index) }
}
```

This is TarkSutra source syntax (shown with approximate Rust highlighting), not Rust. See the [actual example](rattle/tests/programs/vec/vec/src/lib.rt) and [language guide](rattle/docs/GUIDE.md).

The proof obligations are stated over the compiler's intermediate representation (MIR). The original verified backend work concerns that representation and a model of x86-64 Linux; the source-to-MIR frontend is trusted. The self-hosting compiler executable includes components outside those theorems.

## Research and engineering

| Component | What it contains |
|---|---|
| [Language and compiler](rattle/README.md) | Self-hosting compiler, program logic, standard library and examples |
| [AnTT](antt/README.md) | Dependent type theory and proof assistant, implemented primarily in Rust |
| [Processor model](x86-model/README.md) | Formal models of x86 processors and Linux processes using Lean and AnTT |

Explore inherited research examples: [expression compiler](rattle/examples/exprc/README.md), [zlib](rattle/examples/zlib/README.md), [ray tracer](rattle/examples/ray_tracer/README.md), [AnTT mathematics](antt/mathlib/README.md), and [processor model demos](x86-model/x86-examples/README.md). Their upstream results are not newly measured results for this derivative. See [benchmarking](docs/BENCHMARKING.md) for the measurement methodology.

### Current evidence

- [Published Linux compiler preview](https://github.com/BeastAyyG/TarkSutra/releases/tag/v0.1.0-preview.1) on 2026-12-23; [split source-bootstrap and release run](https://github.com/BeastAyyG/TarkSutra/actions/runs/51267354067). Downloadable compiler, pinned source and checksum; no claim of native Windows support or compiler proof.
- [Full source bootstrap](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315984): six stages finished on 2026-12-22; the last two matched byte for byte; a real compiled program printed `hello TarkSutra`. Bootstrap equality is not a formal proof of the compiler executable.
- [Generator and Windows checkout checks](https://github.com/BeastAyyG/TarkSutra/actions/runs/51113971995): 174 original generator tests plus 3 argument regressions passed; clean native Windows checkout passed.
- [Managed SDK acceptance](https://github.com/BeastAyyG/TarkSutra/actions/runs/51439962414): public-release quickstart plus positive and negative managed-project cases passed on Linux. [Limited example benchmark run](https://github.com/BeastAyyG/TarkSutra/actions/runs/51333930121) completed expression compiler and zlib checks; not a broad comparative benchmark.
- [Engineering roadmap](ROADMAP.md) and [issue tracker](https://github.com/BeastAyyG/TarkSutra/issues) distinguish completed tests from ongoing full validation, native Windows research, proof checking and performance work.
- [Portability research](docs/PORTABILITY-RESEARCH.md) documents the Windows filename fixes and further host/target work.

## Security and proof boundaries

Read the inherited [threat model](rattle/docs/THREAT_MODEL.md), [AnTT trusted base](antt/README.md#trusted-base), and [soundness record](antt/docs/soundness-record.md). The claims end at formal models under stated assumptions; they do not establish behavior on real hardware and operating systems in all conditions. Theorems about a compiler do not automatically cover its distributed executable or linked foreign code. A check does not defend against hostile build files, forged caches or unproved programs. Never share proof caches with untrusted producers.

## Upstream attribution and license

TarkSutra is an independent continuation of [Anthropic's Rattle research preview](https://github.com/anthropics/rattle), preserving its implementation, source history and research origins. The original project, AnTT and x86 model are credited to their authors. The full upstream overview and its preliminary research claims are available [at the original pinned source](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56).

The original related work and sources remain documented in [the language's bibliography](rattle/RELATED_WORK.md), [AnTT sources](antt/docs/sources.md), and [NOTICE](NOTICE). We do not claim to have invented the upstream language, compiler or proofs.

Copyright 2026 Anthropic PBC. Code under the [Apache License 2.0](LICENSE), except where a folder's notice or license specifies otherwise. All original attribution, copyright and third-party notices are retained.
