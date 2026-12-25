# TarkSutra engineering roadmap — तर्कसूत्र

**Mission:** sustain and extend the complete Rattle/AnTT research compiler, proof system, libraries and x86 model into a reproducible, open engineering project. TarkSutra is an independent Apache-2.0 derivative, not a new verifier built from scratch and not affiliated with Anthropic. We preserve the original source and semantics, rather than deleting tests/proofs or making cosmetic changes. An experimental language is not ready for production or hostile inputs.

## Evidence ledger (published preview and main; updated 2026-12-25)

| Milestone | Evidence | Status |
|---|---|---|
| Original source/history, attribution and license preserved | Public repository; upstream base `3237c1496bb7566637d2bacf51c67d8c984d4e56` | Established |
| Clean checkout on native Windows, generator suite | [Actions](https://github.com/BeastAyyG/TarkSutra/actions/runs/51113971995): 174 Rust generator tests, 3 carry-nat regression tests, Windows checkout | Passed |
| From-source Linux self-host | [Run 51047315984](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315984): six stages, last two equal byte-for-byte, CLI, cat sample | Passed |
| Downloadable Linux compiler | [v0.1.0-preview.1 release](https://github.com/BeastAyyG/TarkSutra/releases/tag/v0.1.0-preview.1); [successful split release run 51267354067](https://github.com/BeastAyyG/TarkSutra/actions/runs/51267354067) with matching compiler hash, checksum, notices and smoke checks | Published 2026-12-23 |
| Managed project SDK on main | [Merged PR #11](https://github.com/BeastAyyG/TarkSutra/pull/11); [actual Linux acceptance run](https://github.com/BeastAyyG/TarkSutra/actions/runs/51439962414) with positive, negative and public-release quickstart cases; [17 SDK unit tests](https://github.com/BeastAyyG/TarkSutra/actions/runs/51439962349) | Passed against the published compiler pin; not bundled in the release archive |
| Original AnTT landing gate / full Rust library unit suite / native host diagnosis | [Research validation workflow](.github/workflows/research-validation.yml) | Automation added; not yet a pass |
| Full Rattle source tests, logic/library/example proofs and compiler proof/verdict suites | Same workflow, starts after verified release; reads checksum-matched compiler on separate disposable runners | Pending |
| Full AnTT devloop and independent two-kernel Rattle compiler recheck | Original gate and [recheck instructions](rattle/bootstrap/recheck/README.md); upstream last recheck needs ~41 GB RAM with both kernels | Not established |
| Native Windows execution or formal Windows target | [Portability roadmap](docs/PORTABILITY-RESEARCH.md) | Research; native host baseline first |
| Limited re-measured example benchmarks | [Benchmark run 51333930121](https://github.com/BeastAyyG/TarkSutra/actions/runs/51333930121) completed expression compiler and zlib example checks; [methodology](docs/BENCHMARKING.md) | Initial baseline; not broad comparative performance, a security audit or production readiness |

## Workstreams

1. [Upstream-scale validation baseline](https://github.com/BeastAyyG/TarkSutra/issues/2): upstream test gates, reproducible logs, proof and negative tests. Separate test-count data from binary reproducibility and independent theorem evidence. Start with all original tests that available compute allows.
2. [Soundness/correctness and upstream patch intake](https://github.com/BeastAyyG/TarkSutra/issues/3): maintain an evidence-backed issue backlog, review relevant upstream PRs, improve fail-closed parsers and checked types without silently broadening trust.
3. [Native Windows support](https://github.com/BeastAyyG/TarkSutra/issues/4): WSL2 onboarding, Windows AnTT host, operating-system target abstraction and PE/Windows ABI/model. A native build is a different milestone from a verified native target.
4. [Developer experience, Hindi resources and performance](https://github.com/BeastAyyG/TarkSutra/issues/5): releases, external projects, diagnostics, editor/LSP, tutorial and benchmark harnesses. Measured correctness and maintainability before adding language syntax, changing the command, or launching a package registry.

## Release and acceptance policy

- Every substantive change has a testable defect or capability, a pinned base and a reviewable branch. Never merge a foreign PR in bulk. Preserve source/license notices and authorship.
- Regressions: known failing input or workload on the previous implementation; test the fixed one; add positive coverage to catch excessive rejection. Use fresh caches and do not trust externally supplied build artifacts.
- Compiler-changing PRs: run source tests and compiler proof/verdict suites. AnTT kernel/semantics/cache changes need the full affected devloop and relevant independent checks, not merely the landing subset.
- Proof claims identify the theorem and trusted base, enabled axioms/native extensions, target model and unproved components. Bootstrap equality does not prove the compiler executable. Never relax validation just to make CI green.
- Use free standard public runners, record hardware, time and disk for every gate, and bound jobs. If the upstream gate exceeds them, report the resource limit rather than mark it passed. Do not consume paid resources without approval.
- Each release has versioned source, public checksum, license/notice bundle, limitations, reproducible test logs, and a documented install path. No secret distribution, prebuilt third-party compiler or cache trust.
- Existing source-level goals (verified systems, performance, proof ergonomics) remain the north star. Do not advertise benchmarks copied from Rattle as TarkSutra measurements.

Next implementation order: maintain the published preview, get trustworthy baseline across original suites, resolve reproducible failures, then continuously advance the four workstreams. Native verified target and assurance research are substantial engineering work; evidence controls claims, not the size of the roadmap.
