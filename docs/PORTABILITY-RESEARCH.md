# Portability & upstream PR review (2026-12-22)

Scope: independently verified x86-64 Linux preview first, WSL2 usability next, native Windows as a separate research track. Upstream [anthropics/rattle](https://github.com/anthropics/rattle) is an archival research preview and does not accept contributions; do not chase its approval bots. Review and test compatible contributions in TarkSutra, with attribution and license retention. This is triage of selected PRs, not an exhaustive review of the 1,000+ upstream submissions.

## Evidence today

- [#49](https://github.com/anthropics/rattle/pull/49): already integrated, including all three generator fixes; Windows checkout and 174 Linux tests pass.
- [Full source build](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315984): stages 0–5, stage 4/5 identity, CLI help and Bazel cat all pass. SHA-256 `f4d876899f2d9836f8f09e56bfcf66f4159ca0611248b1d97a76530cc70f2a75`. Wall time about 4h40m on standard GitHub Linux runner. This is not security certification or verification of the compiler executable.
- [#51](https://github.com/anthropics/rattle/pull/51), BeastAyyG and original reporter YourWisemaker (#8/#14): import cleanup from the primer; prior author's before/after reports 3 to 0 warnings, same 97 admitted declarations. Carry into TarkSutra, with source-build CI recheck.

## Selected upstream candidates

| PR | Value | Gate before integration |
|---|---|---|
| [#1602](https://github.com/anthropics/rattle/pull/1602) | Safer carry-nat CLI; mistyped check must not write. Small tooling change. | Reproduce on copy, valid check preserved, wrong flag/extra argument exits without touching target; improve single-dash/duplicate flags if needed. |
| [#1575](https://github.com/anthropics/rattle/pull/1575) | Remove temporary dirs leaked by interface tests. | Run target tests with isolated TMPDIR; test cleanup both success and failure. |
| [#1623](https://github.com/anthropics/rattle/pull/1623) | Canonical bool decoding. | Test every possible byte and Option tag; review callers and old data compatibility. |
| [#1560](https://github.com/anthropics/rattle/pull/1560) | Reject overflowing interface integers and malformed fixities. | Boundary/round-trip tests and full AnTT integration; stronger rejection is not evidence of soundness by itself. |
| [#1667](https://github.com/anthropics/rattle/pull/1667) | Macro syntax fallback for comparison tokens. | Reproduce on stock; parser and macro tests, theorem checks, full bootstrap; no foreign binary as evidence for TarkSutra. |
| [#1666](https://github.com/anthropics/rattle/pull/1666) | Contract macro pattern review. | Treat as proof-sensitive: review semantics and tests, validate known-valid patterns and refusal cases, recheck theorem scope. |
| [#1605](https://github.com/anthropics/rattle/pull/1605) | Stage-0 memory reduction for names phase. | Author reports lower peak for 11 of 12 large crates but extra time and unchanged whole-build peak. Reproduce peak RSS, end-to-end time, and identical stage 4/5 output before adopting; no claim of faster bootstrapping. |
| [#1659](https://github.com/anthropics/rattle/pull/1659) | Experimental ARM64 Windows host and target subset. | Audit the 147-file change; isolate host fixes from experimental target and LLVM path. No x64 or full verification claim; validate on actual relevant architecture. |

Do not merge deletion/satire, unsolicited badges, license replacements, opaque binary drops or unrelated content. Do not merge compiler/proof-sensitive PRs simply because a proposer reports passing tests. Keep the original Apache-2.0 and third-party terms.

## Windows roadmap

1. **Windows checkout** (passed). Retain generator regressions and full tracked-path scan.
2. **WSL2 Linux usability**: provide a downloadable tested ELF and instructions for an x86-64 Windows host with WSL2/AVX2. Test actual Ubuntu WSL2 clone on its Linux filesystem, compiler help, Bazel cat sample, and document memory/disk requirements. A Windows-hosted Linux environment runs Linux binaries; it does not provide native Windows PE output. [Microsoft WSL interop](https://learn.microsoft.com/en-us/windows/wsl/interop).
3. **Native Windows AnTT host**: inventory host allocation, file/symlink semantics, process/signal and threading interfaces, Rust native target, and x64 Windows crate/test matrix. Review the isolated host changes proposed in #1659 and other Windows ports; test Win32 host code on native Windows x64 before adopting. Native AnTT is not a native Rattle compiler.
4. **Native Windows Rattle target**: separate host and target interfaces; implement PE32+ object/executable linking, Microsoft x64 calling convention (registers, stack and unwind), imports, TLS, memory management, file/process/thread/console APIs, and model Windows process/runtime assumptions. Update proof obligations from Linux to Windows; existing x86-Linux theorem does not automatically cover PE. Start with a bounded unverified experiment and clearly label it, then build and validate the model, backend soundness and formal checks. See [Microsoft PE format](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format), [x64 ABI](https://learn.microsoft.com/en-us/cpp/build/x64-software-conventions) and [Rattle refinement theorem](../rattle/compiler/backend/refinement/README.md).
5. **Quality gates**: build from fresh source, no trusted third-party compiler binary, known positive and negative tests, preserve license and attribution, CI matrix, reproducible artifacts, native smoke tests; never disable proof checks to claim Windows verified.

## Recommended order

Publish the verified Linux preview; validate WSL2 for existing users; integrate small individually reproduced tooling fixes on a reviewable branch; then investigate native AnTT. Track performance and proof-sensitive changes as separate hypotheses with before/after evidence. A truly verified native Windows target is a substantial compiler and formal-model project, not a rename or recompilation.
